#include "vram_watch.h"

#include <dxgi1_4.h>
#include <pdh.h>
#include <pdhmsg.h>
#include <wrl/client.h>

#include <algorithm>
#include <cwchar>
#include <string>
#include <vector>

#include "log.h"

namespace pracing {

using Microsoft::WRL::ComPtr;

struct VramWatch::Impl {
  ComPtr<IDXGIAdapter3> adapter;
  std::wstring luid;  // „luid_0x00000000_0x0000D1A5“: името на картата в броячите на Windows
  PDH_HQUERY query = nullptr;
  PDH_HCOUNTER counter = nullptr;

  ~Impl() {
    if (query) PdhCloseQuery(query);
  }

  // Заетото от всички програми на тази карта; false, ако броячът не работи
  bool AllPrograms(uint64_t* out) {
    if (!query || PdhCollectQueryData(query) != ERROR_SUCCESS) return false;
    DWORD size = 0, count = 0;
    if (PdhGetFormattedCounterArrayW(counter, PDH_FMT_LARGE, &size, &count, nullptr) != PDH_MORE_DATA || !size)
      return false;
    std::vector<unsigned char> buf(size);
    auto* items = reinterpret_cast<PDH_FMT_COUNTERVALUE_ITEM_W*>(buf.data());
    if (PdhGetFormattedCounterArrayW(counter, PDH_FMT_LARGE, &size, &count, items) != ERROR_SUCCESS) return false;
    uint64_t sum = 0;
    bool found = false;
    for (DWORD i = 0; i < count; ++i) {
      if (!items[i].szName || std::wcsstr(items[i].szName, luid.c_str()) == nullptr) continue;
      if (items[i].FmtValue.CStatus != ERROR_SUCCESS && items[i].FmtValue.CStatus != PDH_CSTATUS_NEW_DATA) continue;
      sum += static_cast<uint64_t>((std::max)(items[i].FmtValue.largeValue, 0LL));
      found = true;
    }
    *out = sum;
    return found;
  }
};

bool VramWatch::Start(ID3D11Device* device) {
  if (impl_ || !device) return false;
  ComPtr<IDXGIDevice> dxgi;
  ComPtr<IDXGIAdapter> adapter;
  auto* impl = new Impl;
  if (FAILED(device->QueryInterface(IID_PPV_ARGS(&dxgi))) || FAILED(dxgi->GetAdapter(&adapter)) ||
      FAILED(adapter.As(&impl->adapter))) {
    delete impl;
    Log("vram: the graphics card gives no memory data (no IDXGIAdapter3)");
    return false;
  }
  DXGI_ADAPTER_DESC desc{};
  impl->adapter->GetDesc(&desc);
  stats_.gpu = desc.DedicatedVideoMemory;
  wchar_t luid[64];
  std::swprintf(luid, 64, L"luid_0x%08X_0x%08X", static_cast<unsigned>(desc.AdapterLuid.HighPart),
                static_cast<unsigned>(desc.AdapterLuid.LowPart));
  impl->luid = luid;
  if (PdhOpenQueryW(nullptr, 0, &impl->query) != ERROR_SUCCESS ||
      PdhAddEnglishCounterW(impl->query, L"\\GPU Adapter Memory(*)\\Dedicated Usage", 0, &impl->counter) !=
          ERROR_SUCCESS) {
    if (impl->query) PdhCloseQuery(impl->query);
    impl->query = nullptr;
    Log("vram: Windows GPU memory counters not available (only the game's own use is measured)");
  } else {
    PdhCollectQueryData(impl->query);  // първото четене е само основа
  }
  impl_ = impl;
  thread_ = std::thread([this] { Run(); });
  return true;
}

void VramWatch::Stop() {
  {
    std::lock_guard<std::mutex> lock(mutex_);
    stop_ = true;
  }
  wake_.notify_all();
  if (thread_.joinable()) thread_.join();
  delete impl_;
  impl_ = nullptr;
}

void VramWatch::SetLayerBytes(uint64_t bytes) {
  std::lock_guard<std::mutex> lock(mutex_);
  layer_now_ = bytes;
}

VramStats VramWatch::Stats() {
  std::lock_guard<std::mutex> lock(mutex_);
  return stats_;
}

void VramWatch::Run() {
  for (;;) {
    {
      std::unique_lock<std::mutex> lock(mutex_);
      if (wake_.wait_for(lock, std::chrono::seconds(5), [this] { return stop_; })) return;
    }
    if (!in_car_) continue;
    DXGI_QUERY_VIDEO_MEMORY_INFO info{};
    const bool game = SUCCEEDED(impl_->adapter->QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_LOCAL, &info));
    uint64_t all = 0;
    const bool all_ok = impl_->AllPrograms(&all);
    std::lock_guard<std::mutex> lock(mutex_);
    if (game) stats_.peak_game = (std::max)(stats_.peak_game, static_cast<uint64_t>(info.CurrentUsage));
    if (all_ok) {
      stats_.peak_all = (std::max)(stats_.peak_all, all);
      stats_.all_known = true;
    }
    stats_.layer = (std::max)(stats_.layer, layer_now_);
    if (game || all_ok) ++stats_.samples;
  }
}

}  // namespace pracing
