// 24.12: времето на видеокартата за кадъра на играта: отметка при xrBeginFrame и при xrEndFrame, в опашката на
// играта (D3D11 или D3D12). Чете се без чакане, няколко кадъра по-късно. Между двете отметки картата може и да
// чака процесора: при игра, която бави от CPU, времето е по-дълго от чистата работа (така мерят и другите).
#pragma once
#include "xr_common.h"  // първи: NOMINMAX преди windows.h

#include <wrl/client.h>

#include <vector>

namespace pracing {

class GpuFrameTimer {
 public:
  ~GpuFrameTimer() { Release(); }
  void Init11(ID3D11Device* device);
  void Init12(ID3D12Device* device, ID3D12CommandQueue* queue);
  void Release();
  void Begin();
  void End();
  // Готовите времена (ms) от последното викане насам
  void Poll(std::vector<float>* ms);

 private:
  template <class T>
  using ComPtr = Microsoft::WRL::ComPtr<T>;
  static constexpr int kSlots = 8;  // кадрите, които картата още не е стигнала

  struct Slot11 {
    ComPtr<ID3D11Query> disjoint, start, end;
    bool pending = false;
  };
  struct Slot12 {
    ComPtr<ID3D12CommandAllocator> alloc[2];
    ComPtr<ID3D12GraphicsCommandList> list[2];
    UINT64 fence = 0;
    bool pending = false;
  };
  bool Stamp12(int slot, int which);

  bool failed_ = false, open_ = false;
  int next_ = 0;
  ComPtr<ID3D11Device> dev11_;
  ComPtr<ID3D11DeviceContext> ctx11_;
  Slot11 s11_[kSlots];
  ComPtr<ID3D12Device> dev12_;
  ComPtr<ID3D12CommandQueue> queue_;
  ComPtr<ID3D12QueryHeap> heap_;
  ComPtr<ID3D12Resource> readback_;
  ComPtr<ID3D12Fence> fence_;
  UINT64 fence_value_ = 0, frequency_ = 0;
  Slot12 s12_[kSlots];
};

}  // namespace pracing
