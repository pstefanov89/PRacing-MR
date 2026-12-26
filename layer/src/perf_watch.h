// 24.12: панелът с производителността (perf.h): събира кадрите от куките на слоя, датчиците (натоварване, клок,
// температура, видео памет) и рисува картината. Всичко бавно е в отделна нишка: играта само взима готовата картина.
// Нишката работи само докато панелът е включен.
#pragma once
#include <condition_variable>
#include <mutex>
#include <string>
#include <thread>

#include "perf_draw.h"
#include "pracing/perf.h"
#include "xr_common.h"

namespace pracing {

struct PerfInfo {  // каквото слоят знае за кадъра
  float hz = 0;
  uint32_t width = 0, height = 0;
  bool d3d12 = false;
  std::string vr = "Headset";
};

class PerfWatch {
 public:
  ~PerfWatch();
  void Start(LUID adapter, const PerfConfig& config);
  void Stop();
  bool Running() const { return thread_.joinable(); }
  void SetConfig(const PerfConfig& config);
  void Frame(const PerfFrame& f, const PerfInfo& info);
  void Gpu(float ms);
  void Reset();  // 1% low, изпуснатите и графиката отначало
  // Нова картина от последното викане насам
  bool TakeImage(PerfImage* out);
  PerfNumbers Numbers();  // последните сметнати (за лога)

 private:
  void Run(LUID adapter);
  std::thread thread_;
  std::mutex mutex_;
  std::condition_variable wake_;
  bool stop_ = false, redraw_ = false, fresh_ = false;
  PerfConfig config_;
  PerfHistory history_;
  PerfInfo info_;
  PerfImage image_;
  PerfNumbers numbers_;
};

}  // namespace pracing
