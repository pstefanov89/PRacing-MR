#include "perf_watch.h"

#include <chrono>

#include "log.h"
#include "perf_sensors.h"

namespace pracing {

namespace {
// Процесът излиза, без играта да е затворила сесията: Windows вече е спрял нишките ни и mutex-ът може да е взет.
bool ProcessExiting() {
  auto fn = reinterpret_cast<BOOLEAN(NTAPI*)()>(
      reinterpret_cast<void*>(GetProcAddress(GetModuleHandleW(L"ntdll.dll"), "RtlDllShutdownInProgress")));
  return fn && fn();
}
}  // namespace

PerfWatch::~PerfWatch() {
  if (thread_.joinable() && ProcessExiting()) thread_.detach();
  else Stop();
}

void PerfWatch::Start(LUID adapter, const PerfConfig& config) {
  if (Running()) return;
  stop_ = fresh_ = false;
  redraw_ = true;
  config_ = config;
  history_.Clear();
  totals_.Clear();
  numbers_ = PerfNumbers{};
  thread_ = std::thread([this, adapter] { Run(adapter); });
}

void PerfWatch::Stop() {
  if (!thread_.joinable()) return;
  {
    std::lock_guard<std::mutex> lock(mutex_);
    stop_ = true;
  }
  wake_.notify_all();
  thread_.join();
}

void PerfWatch::SetConfig(const PerfConfig& config) {
  {
    std::lock_guard<std::mutex> lock(mutex_);
    config_ = config;
    redraw_ = true;
  }
  wake_.notify_all();
}

void PerfWatch::Frame(const PerfFrame& f, const PerfInfo& info) {
  std::lock_guard<std::mutex> lock(mutex_);
  history_.Push(f);
  totals_.Push(f);
  info_ = info;
}

void PerfWatch::Gpu(float ms) {
  std::lock_guard<std::mutex> lock(mutex_);
  history_.PushGpu(ms);
}

void PerfWatch::Reset() {
  {
    std::lock_guard<std::mutex> lock(mutex_);
    history_.Clear();
    totals_.Clear();
    redraw_ = true;
  }
  wake_.notify_all();
}

bool PerfWatch::TakeImage(PerfImage* out) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!fresh_) return false;
  fresh_ = false;
  std::swap(*out, image_);
  return true;
}

PerfNumbers PerfWatch::Numbers() {
  std::lock_guard<std::mutex> lock(mutex_);
  return numbers_;
}

void PerfWatch::Run(LUID adapter) {
  SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);
  PerfSensors sensors(adapter);
  PerfNumbers n;
  bool failed = false;
  for (int tick = 0;; ++tick) {
    PerfHistory h;
    PerfConfig c;
    PerfInfo info;
    float low = 0;
    int dropped = 0;
    {
      // цифрите се сменят четири пъти в секунда (27.12; бяха два); нова настройка - веднага
      std::unique_lock<std::mutex> lock(mutex_);
      wake_.wait_for(lock, std::chrono::milliseconds(250), [this] { return stop_ || redraw_; });
      if (stop_) return;
      redraw_ = false;
      h = history_;
      c = config_;
      info = info_;
      if (c.over != kPerfOver30s) totals_.Get(c.over, &low, &dropped);
    }
    if (tick % 4 == 0) sensors.Read(&n);
    n.hz = info.hz;
    n.width = info.width;
    n.height = info.height;
    n.d3d12 = info.d3d12;
    FillPerfNumbers(h, &n);
    n.over = c.over;
    if (c.over != kPerfOver30s) n.low = low, n.dropped = dropped;
    PerfImage img;
    const bool ok = DrawPerfPanel(MakePerfText(c, n), n, c.opacity, &img);
    if (!ok && !failed) Log("performance: cannot draw the panel");
    failed = !ok;
    std::lock_guard<std::mutex> lock(mutex_);
    numbers_ = n;
    if (ok) {
      image_ = std::move(img);
      fresh_ = true;
    }
  }
}

}  // namespace pracing
