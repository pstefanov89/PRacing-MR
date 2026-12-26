#include "gpu_frame_timer.h"

#include "log.h"

namespace pracing {

void GpuFrameTimer::Init11(ID3D11Device* device) {
  dev11_ = device;
  dev11_->GetImmediateContext(&ctx11_);
}

void GpuFrameTimer::Init12(ID3D12Device* device, ID3D12CommandQueue* queue) {
  dev12_ = device;
  queue_ = queue;
  D3D12_QUERY_HEAP_DESC qd{D3D12_QUERY_HEAP_TYPE_TIMESTAMP, 2 * kSlots, 0};
  D3D12_HEAP_PROPERTIES hp{D3D12_HEAP_TYPE_READBACK};
  D3D12_RESOURCE_DESC rd{};
  rd.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
  rd.Width = 2 * kSlots * sizeof(UINT64);
  rd.Height = rd.DepthOrArraySize = rd.MipLevels = 1;
  rd.SampleDesc.Count = 1;
  rd.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
  if (queue->GetDesc().Type != D3D12_COMMAND_LIST_TYPE_DIRECT || FAILED(queue->GetTimestampFrequency(&frequency_)) ||
      !frequency_ || FAILED(device->CreateQueryHeap(&qd, IID_PPV_ARGS(&heap_))) ||
      FAILED(device->CreateCommittedResource(&hp, D3D12_HEAP_FLAG_NONE, &rd, D3D12_RESOURCE_STATE_COPY_DEST, nullptr,
                                             IID_PPV_ARGS(&readback_))) ||
      FAILED(device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence_)))) {
    Log("performance: no GPU frame time (D3D12 timestamps not available)");
    failed_ = true;
  }
}

void GpuFrameTimer::Release() {
  if (fence_ && fence_->GetCompletedValue() < fence_value_) {
    // картата още изпълнява наш списък: изчаква се кратко; иначе алокаторите се оставят (по-добре от срив)
    HANDLE done = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    bool ok = done && SUCCEEDED(fence_->SetEventOnCompletion(fence_value_, done)) &&
              WaitForSingleObject(done, 200) == WAIT_OBJECT_0;
    if (!ok) {
      for (Slot12& s : s12_)
        for (int i = 0; i < 2; ++i) s.alloc[i].Detach(), s.list[i].Detach();
      heap_.Detach();
      readback_.Detach();
      fence_.Detach();
    } else {
      CloseHandle(done);
    }
  }
  for (Slot11& s : s11_) s = Slot11{};
  for (Slot12& s : s12_) s = Slot12{};
  heap_.Reset();
  readback_.Reset();
  fence_.Reset();
  queue_.Reset();
  dev12_.Reset();
  ctx11_.Reset();
  dev11_.Reset();
  open_ = false;
}

bool GpuFrameTimer::Stamp12(int slot, int which) {
  Slot12& s = s12_[slot];
  HRESULT hr = S_OK;
  if (!s.alloc[which]) {
    hr = dev12_->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&s.alloc[which]));
    if (SUCCEEDED(hr))
      hr = dev12_->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, s.alloc[which].Get(), nullptr,
                                     IID_PPV_ARGS(&s.list[which]));
  } else {
    hr = s.alloc[which]->Reset();
    if (SUCCEEDED(hr)) hr = s.list[which]->Reset(s.alloc[which].Get(), nullptr);
  }
  const UINT first = static_cast<UINT>(2 * slot);
  if (SUCCEEDED(hr)) {
    s.list[which]->EndQuery(heap_.Get(), D3D12_QUERY_TYPE_TIMESTAMP, first + which);
    if (which == 1)
      s.list[which]->ResolveQueryData(heap_.Get(), D3D12_QUERY_TYPE_TIMESTAMP, first, 2, readback_.Get(),
                                      first * sizeof(UINT64));
    hr = s.list[which]->Close();
  }
  if (FAILED(hr)) {
    Log("performance: GPU timestamp failed 0x%08lx, no GPU frame time", static_cast<unsigned long>(hr));
    failed_ = true;
    return false;
  }
  ID3D12CommandList* lists[] = {s.list[which].Get()};
  queue_->ExecuteCommandLists(1, lists);
  s.fence = ++fence_value_;  // и след началото: кадър без край не бива да нулира алокатор, който още се изпълнява
  queue_->Signal(fence_.Get(), s.fence);
  return true;
}

void GpuFrameTimer::Begin() {
  if (failed_ || open_) return;
  if (dev12_) {
    Slot12& s = s12_[next_];
    if (s.pending || (s.fence && fence_->GetCompletedValue() < s.fence)) return;  // още не е стигнала: без мерене
    open_ = Stamp12(next_, 0);
    return;
  }
  if (!dev11_) return;
  Slot11& s = s11_[next_];
  if (s.pending) return;
  if (!s.disjoint) {
    D3D11_QUERY_DESC dj{D3D11_QUERY_TIMESTAMP_DISJOINT, 0}, ts{D3D11_QUERY_TIMESTAMP, 0};
    if (FAILED(dev11_->CreateQuery(&dj, &s.disjoint)) || FAILED(dev11_->CreateQuery(&ts, &s.start)) ||
        FAILED(dev11_->CreateQuery(&ts, &s.end))) {
      Log("performance: no GPU frame time (D3D11 timestamps not available)");
      failed_ = true;
      return;
    }
  }
  ctx11_->Begin(s.disjoint.Get());
  ctx11_->End(s.start.Get());
  open_ = true;
}

void GpuFrameTimer::End() {
  if (!open_) return;
  open_ = false;
  if (dev12_) {
    if (!Stamp12(next_, 1)) return;
    s12_[next_].pending = true;
  } else {
    Slot11& s = s11_[next_];
    ctx11_->End(s.end.Get());
    ctx11_->End(s.disjoint.Get());
    s.pending = true;
  }
  next_ = (next_ + 1) % kSlots;
}

void GpuFrameTimer::Poll(std::vector<float>* ms) {
  if (failed_) return;
  for (int k = 0; k < kSlots; ++k) {
    const int i = (next_ + k) % kSlots;  // от най-стария
    if (dev12_) {
      Slot12& s = s12_[i];
      if (!s.pending || fence_->GetCompletedValue() < s.fence) continue;
      s.pending = false;
      const D3D12_RANGE read{2 * i * sizeof(UINT64), (2 * i + 2) * sizeof(UINT64)}, none{0, 0};
      void* p = nullptr;
      if (FAILED(readback_->Map(0, &read, &p))) continue;
      const UINT64* t = static_cast<const UINT64*>(p) + 2 * i;
      if (t[1] > t[0]) ms->push_back(static_cast<float>(static_cast<double>(t[1] - t[0]) * 1000.0 / static_cast<double>(frequency_)));
      readback_->Unmap(0, &none);
      continue;
    }
    Slot11& s = s11_[i];
    if (!s.pending) continue;
    D3D11_QUERY_DATA_TIMESTAMP_DISJOINT dj;
    UINT64 a = 0, b = 0;
    if (ctx11_->GetData(s.disjoint.Get(), &dj, sizeof(dj), D3D11_ASYNC_GETDATA_DONOTFLUSH) != S_OK ||
        ctx11_->GetData(s.start.Get(), &a, sizeof(a), D3D11_ASYNC_GETDATA_DONOTFLUSH) != S_OK ||
        ctx11_->GetData(s.end.Get(), &b, sizeof(b), D3D11_ASYNC_GETDATA_DONOTFLUSH) != S_OK)
      continue;
    s.pending = false;
    if (!dj.Disjoint && dj.Frequency && b > a)
      ms->push_back(static_cast<float>(static_cast<double>(b - a) * 1000.0 / static_cast<double>(dj.Frequency)));
  }
}

}  // namespace pracing
