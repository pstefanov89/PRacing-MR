// 24.12: датчиците за панела с производителността. Процесорът: броячите на Windows (температура и ватове няма:
// искат драйвер, който античийтовете не обичат). NVIDIA: nvml.dll от драйвера. Други карти: само натоварването и
// паметта, от броячите на Windows (AMD с температура и ватове: по-късно, няма на какво да се провери).
#pragma once
#include <memory>

#include "pracing/perf.h"
#include "xr_common.h"

namespace pracing {

class PerfSensors {
 public:
  explicit PerfSensors(LUID adapter);  // видеокартата на играта
  ~PerfSensors();
  void Read(PerfNumbers* out);  // бавно (няколко ms): само от нишката на панела

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace pracing
