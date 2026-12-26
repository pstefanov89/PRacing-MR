// 21.12: видео паметта, докато играта е в колата (vram.h: какво и как се пише). Нишка на всеки 5 s: процесът на
// играта (DXGI QueryVideoMemoryInfo, с нашия слой вътре) и целият GPU (брояч „GPU Adapter Memory\Dedicated Usage“
// на Windows, всички програми: играта, Virtual Desktop, браузърът...). Своите текстури слоят брои сам (SetLayerBytes).
#pragma once
#include <d3d11.h>

#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <mutex>
#include <thread>

#include "pracing/vram.h"

namespace pracing {

class VramWatch {
 public:
  ~VramWatch() { Stop(); }
  // false: картата не дава данни (стар Windows/драйвер): нищо не се мери
  bool Start(ID3D11Device* device);
  void Stop();
  void SetInCar(bool in_car) { in_car_ = in_car; }
  void SetLayerBytes(uint64_t bytes);
  VramStats Stats();

 private:
  void Run();
  struct Impl;
  Impl* impl_ = nullptr;
  std::thread thread_;
  std::mutex mutex_;
  std::condition_variable wake_;
  bool stop_ = false;
  std::atomic<bool> in_car_{false};
  VramStats stats_;
  uint64_t layer_now_ = 0;
};

}  // namespace pracing
