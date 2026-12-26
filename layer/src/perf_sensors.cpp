#include "perf_sensors.h"

#include <dxgi1_4.h>
#include <pdh.h>
#include <pdhmsg.h>
#include <wrl/client.h>

#include <algorithm>
#include <cstdlib>
#include <cwchar>
#include <string>
#include <vector>

#include "log.h"

namespace pracing {

namespace {
// Само нужното от nvml.h (стабилен C интерфейс на драйвера на NVIDIA)
using NvDevice = void*;
struct NvUtilization {
  unsigned gpu, memory;
};
struct NvMemory {
  unsigned long long total, free, used;
};
struct NvPci {
  char bus_id_legacy[16];
  unsigned domain, bus, device, pci_device_id, pci_subsystem_id;
  char bus_id[32];
};

struct Nvml {
  HMODULE dll = nullptr;
  NvDevice device = nullptr;
  int (*Shutdown)() = nullptr;
  int (*Utilization)(NvDevice, NvUtilization*) = nullptr;
  int (*Temperature)(NvDevice, int, unsigned*) = nullptr;
  int (*Power)(NvDevice, unsigned*) = nullptr;
  int (*Clock)(NvDevice, int, unsigned*) = nullptr;
  int (*Memory)(NvDevice, NvMemory*) = nullptr;
  int (*Encoder)(NvDevice, unsigned*, unsigned*) = nullptr;

  template <class T>
  bool Get(const char* name, T* fn) {
    *fn = reinterpret_cast<T>(reinterpret_cast<void*>(GetProcAddress(dll, name)));
    return *fn != nullptr;
  }

  bool Open(const DXGI_ADAPTER_DESC& gpu) {
    dll = LoadLibraryExW(L"nvml.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!dll) return false;
    int (*init)() = nullptr;
    int (*count)(unsigned*) = nullptr;
    int (*by_index)(unsigned, NvDevice*) = nullptr;
    int (*pci)(NvDevice, NvPci*) = nullptr;
    if (!Get("nvmlInit_v2", &init) || !Get("nvmlShutdown", &Shutdown) || !Get("nvmlDeviceGetCount_v2", &count) ||
        !Get("nvmlDeviceGetHandleByIndex_v2", &by_index) || !Get("nvmlDeviceGetPciInfo_v3", &pci) || init() != 0) {
      Shutdown = nullptr;
      return false;
    }
    Get("nvmlDeviceGetUtilizationRates", &Utilization);
    Get("nvmlDeviceGetTemperature", &Temperature);
    Get("nvmlDeviceGetPowerUsage", &Power);
    Get("nvmlDeviceGetClockInfo", &Clock);
    Get("nvmlDeviceGetMemoryInfo", &Memory);
    Get("nvmlDeviceGetEncoderUtilization", &Encoder);
    unsigned n = 0;
    count(&n);
    for (unsigned i = 0; i < n; ++i) {
      NvDevice d = nullptr;
      NvPci p{};
      if (by_index(i, &d) == 0 && pci(d, &p) == 0 && p.pci_device_id == ((gpu.DeviceId << 16) | gpu.VendorId)) {
        device = d;
        break;
      }
    }
    return device != nullptr;
  }
  ~Nvml() {
    if (Shutdown) Shutdown();
    if (dll) FreeLibrary(dll);
  }
};
}  // namespace

struct PerfSensors::Impl {
  std::wstring pid = L"pid_" + std::to_wstring(GetCurrentProcessId()) + L"_";
  std::wstring luid;  // „luid_0x00000000_0x0000D1A5“: името на картата в броячите на Windows
  DXGI_ADAPTER_DESC desc{};
  Nvml nv;
  bool nvidia = false;
  PDH_HQUERY query = nullptr;
  PDH_HCOUNTER cores = nullptr, perf = nullptr, mhz = nullptr, vram = nullptr, engines = nullptr;

  ~Impl() {
    if (query) PdhCloseQuery(query);
  }
  PDH_HCOUNTER Add(const wchar_t* path) {
    PDH_HCOUNTER c = nullptr;
    return PdhAddEnglishCounterW(query, path, 0, &c) == ERROR_SUCCESS ? c : nullptr;
  }
  static float Value(PDH_HCOUNTER c) {
    PDH_FMT_COUNTERVALUE v{};
    if (!c || PdhGetFormattedCounterValue(c, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, nullptr, &v) != ERROR_SUCCESS) return -1;
    return static_cast<float>(v.doubleValue);
  }
  // fn(името, стойността) за всеки екземпляр на брояч с *
  template <class F>
  static void Each(PDH_HCOUNTER c, F fn) {
    DWORD size = 0, count = 0;
    if (!c || PdhGetFormattedCounterArrayW(c, PDH_FMT_DOUBLE, &size, &count, nullptr) != static_cast<LONG>(PDH_MORE_DATA) || !size)
      return;
    std::vector<unsigned char> buf(size);
    auto* items = reinterpret_cast<PDH_FMT_COUNTERVALUE_ITEM_W*>(buf.data());
    if (PdhGetFormattedCounterArrayW(c, PDH_FMT_DOUBLE, &size, &count, items) != ERROR_SUCCESS) return;
    for (DWORD i = 0; i < count; ++i)
      if (items[i].szName && (items[i].FmtValue.CStatus == ERROR_SUCCESS ||
                              items[i].FmtValue.CStatus == static_cast<DWORD>(PDH_CSTATUS_NEW_DATA)))
        fn(items[i].szName, items[i].FmtValue.doubleValue);
  }
};

PerfSensors::PerfSensors(LUID adapter) : impl_(std::make_unique<Impl>()) {
  Impl& s = *impl_;
  wchar_t name[64];
  std::swprintf(name, 64, L"luid_0x%08X_0x%08X", static_cast<unsigned>(adapter.HighPart),
                static_cast<unsigned>(adapter.LowPart));
  s.luid = name;
  Microsoft::WRL::ComPtr<IDXGIFactory4> factory;
  Microsoft::WRL::ComPtr<IDXGIAdapter> a;
  if (SUCCEEDED(CreateDXGIFactory1(IID_PPV_ARGS(&factory))) &&
      SUCCEEDED(factory->EnumAdapterByLuid(adapter, IID_PPV_ARGS(&a))))
    a->GetDesc(&s.desc);
  char* off = nullptr;  // PRACING_NO_NVML=1: като без NVIDIA (за проверка)
  size_t len = 0;
  const bool no_nvml = _dupenv_s(&off, &len, "PRACING_NO_NVML") == 0 && off && off[0] == '1';
  std::free(off);
  s.nvidia = !no_nvml && s.desc.VendorId == 0x10DE && s.nv.Open(s.desc);
  if (PdhOpenQueryW(nullptr, 0, &s.query) == ERROR_SUCCESS) {
    s.cores = s.Add(L"\\Processor Information(*)\\% Processor Time");
    s.perf = s.Add(L"\\Processor Information(_Total)\\% Processor Performance");
    s.mhz = s.Add(L"\\Processor Information(_Total)\\Processor Frequency");
    s.vram = s.Add(L"\\GPU Adapter Memory(*)\\Dedicated Usage");
    s.engines = s.Add(L"\\GPU Engine(*)\\Utilization Percentage");
    PdhCollectQueryData(s.query);  // първото четене е само основа
  } else {
    s.query = nullptr;
  }
  Log("performance: sensors: %s, Windows counters %s", s.nvidia ? "NVIDIA (nvml)" : "no NVIDIA data",
      s.query ? "yes" : "no");
}

PerfSensors::~PerfSensors() = default;

void PerfSensors::Read(PerfNumbers* n) {
  Impl& s = *impl_;
  constexpr float kGb = 1024.0f * 1024.0f * 1024.0f;
  if (s.query && PdhCollectQueryData(s.query) == ERROR_SUCCESS) {
    // „0,3“ = ядро 3 на процесор 0; „_Total“ = всички; „0,_Total“ = процесор 0
    float core = -1;
    Impl::Each(s.cores, [&](const wchar_t* name, double v) {
      if (std::wcscmp(name, L"_Total") == 0) n->cpu_load = static_cast<float>(v);
      else if (!std::wcsstr(name, L"_Total")) core = (std::max)(core, static_cast<float>(v));
    });
    n->cpu_core = core;
    const float perf = Impl::Value(s.perf), mhz = Impl::Value(s.mhz);
    n->cpu_ghz = perf > 0 && mhz > 0 ? mhz * perf / 100.0f / 1000.0f : -1;
    double used = -1;
    Impl::Each(s.vram, [&](const wchar_t* name, double v) {
      if (std::wcsstr(name, s.luid.c_str())) used = (std::max)(used, 0.0) + v;
    });
    if (used >= 0) n->vram_used_gb = static_cast<float>(used / kGb);
    if (s.engines) {  // 3D частта на тази карта: всички програми и само играта
      double load = -1, game = -1, encoder = -1;
      Impl::Each(s.engines, [&](const wchar_t* name, double v) {
        if (!std::wcsstr(name, s.luid.c_str())) return;
        if (std::wcsstr(name, L"ncode")) encoder = (std::max)(encoder, v);  // „VideoEncode“, при AMD „Video Encode“
        if (!std::wcsstr(name, L"engtype_3D")) return;
        load = (std::max)(load, 0.0) + v;
        if (std::wcsncmp(name, s.pid.c_str(), s.pid.size()) == 0) game = (std::max)(game, 0.0) + v;
      });
      n->game_gpu_share = static_cast<float>((std::min)(game, 100.0));
      n->gpu_load = static_cast<float>((std::min)(load, 100.0));
      n->encoder_load = static_cast<float>((std::min)(encoder, 100.0));
    }
  }
  if (s.desc.DedicatedVideoMemory) n->vram_total_gb = static_cast<float>(s.desc.DedicatedVideoMemory) / kGb;
  if (!s.nvidia) return;
  NvUtilization u{};
  NvMemory m{};
  unsigned v = 0;
  n->gpu_load = s.nv.Utilization && s.nv.Utilization(s.nv.device, &u) == 0 ? static_cast<float>(u.gpu) : -1;
  n->gpu_temp = s.nv.Temperature && s.nv.Temperature(s.nv.device, 0, &v) == 0 ? static_cast<float>(v) : -1;
  n->gpu_watt = s.nv.Power && s.nv.Power(s.nv.device, &v) == 0 ? static_cast<float>(v) / 1000.0f : -1;
  n->gpu_mhz = s.nv.Clock && s.nv.Clock(s.nv.device, 0, &v) == 0 ? static_cast<float>(v) : -1;
  unsigned period = 0;
  if (s.nv.Encoder && s.nv.Encoder(s.nv.device, &v, &period) == 0) n->encoder_load = static_cast<float>(v);
  if (s.nv.Memory && s.nv.Memory(s.nv.device, &m) == 0 && m.total) {
    n->vram_used_gb = static_cast<float>(static_cast<double>(m.used) / kGb);
    n->vram_total_gb = static_cast<float>(static_cast<double>(m.total) / kGb);
  }
}

}  // namespace pracing
