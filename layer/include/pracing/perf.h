// 24.12 (потребителят): отделен малък панел с производителността (fps, време на CPU и GPU, запас, видео памет...).
// Всеки ред се включва и изключва; стои в кокпита (завъртиш ли глава, остава на мястото си) или върви с главата.
// Настройките са в %LOCALAPPDATA%\PRacing-MR\perf.ini (пишат го Studio и overlay-ът в играта; слоят го следи):
//   [perf]
//   on = 1
//   fixed_to = cockpit              (или head)
//   cockpit = 30.0 -15.0            (градуси надясно и нагоре от седалката)
//   head = 12.0 10.0                (същото, но от погледа)
//   distance = 0.90
//   width = 16.0                    (градуси)
//   opacity = 0.80
//   show = fps limit gpu_time       (или none)
// Тук са само настройките, сметките и текстът: без OpenXR/D3D/Windows зависимост, тества се в test_layer.cpp.
// Огледало на настройките: studio/pracing_mr/perf.py.
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <sstream>
#include <string>
#include <vector>

#include "pracing/ini.h"
#include "pracing/xr_math.h"

namespace pracing {

enum PerfItem {
  kPerfFps, kPerfLow, kPerfHeadset, kPerfLimit, kPerfCpuTime, kPerfCpuLeft, kPerfCpuLoad, kPerfCpuCore, kPerfCpuClock,
  kPerfGpuTime, kPerfGpuLeft, kPerfGpuLoad, kPerfGpuTemp, kPerfGpuPower, kPerfGpuClock, kPerfVram, kPerfResolution,
  kPerfApi, kPerfDropped, kPerfLayer, kPerfGraph,
  kPerfItemCount
};
static_assert(kPerfItemCount <= 32, "perf items must fit a mask");

struct PerfItemInfo {
  const char *name, *label;
};
inline const PerfItemInfo* PerfItems() {
  static const PerfItemInfo t[kPerfItemCount] = {
      {"fps", "Frames per second"},
      {"low", "1% low"},
      {"headset", "Headset refresh rate"},
      {"limit", "What limits you (CPU or GPU)"},
      {"cpu_time", "CPU frame time"},
      {"cpu_left", "CPU headroom"},
      {"cpu_load", "CPU load"},
      {"cpu_core", "Busiest CPU core"},
      {"cpu_clock", "CPU clock"},
      {"gpu_time", "GPU frame time"},
      {"gpu_left", "GPU headroom"},
      {"gpu_load", "GPU load"},
      {"gpu_temp", "GPU temperature"},
      {"gpu_power", "GPU power"},
      {"gpu_clock", "GPU clock"},
      {"vram", "Video memory"},
      {"resolution", "Resolution per eye"},
      {"api", "Direct3D version"},
      {"dropped", "Dropped frames"},
      {"layer", "PRacing MR's own cost"},
      {"graph", "Frame time graph"},
  };
  return t;
}
constexpr uint32_t PerfBit(int item) { return 1u << item; }

// Готовите изгледи; всяка друга комбинация е „Custom“
constexpr uint32_t kPerfSmall = PerfBit(kPerfFps) | PerfBit(kPerfLimit);
constexpr uint32_t kPerfMedium = kPerfSmall | PerfBit(kPerfLow) | PerfBit(kPerfHeadset) | PerfBit(kPerfCpuTime) |
                                 PerfBit(kPerfCpuLeft) | PerfBit(kPerfGpuTime) | PerfBit(kPerfGpuLeft) |
                                 PerfBit(kPerfGraph);
constexpr uint32_t kPerfFull = (1u << kPerfItemCount) - 1;

struct PerfConfig {
  bool on = false;
  bool head = false;                                 // false = в кокпита
  float cockpit_side = 30.0f, cockpit_up = -15.0f;  // градуси от седалката: + надясно, + нагоре
  float head_side = 12.0f, head_up = 10.0f;         // градуси от погледа
  float distance_m = 0.9f;
  float width_deg = 16.0f;
  float opacity = 0.8f;  // на фона; текстът е винаги плътен
  uint32_t show = kPerfMedium;

  float& Side() { return head ? head_side : cockpit_side; }
  float& Up() { return head ? head_up : cockpit_up; }
  float Side() const { return head ? head_side : cockpit_side; }
  float Up() const { return head ? head_up : cockpit_up; }
};
constexpr float kMaxPerfCockpitSide = 90.0f, kMinPerfCockpitUp = -60.0f, kMaxPerfCockpitUp = 45.0f;
constexpr float kMaxPerfHeadSide = 35.0f, kMaxPerfHeadUp = 30.0f;
constexpr float kMinPerfDistM = 0.4f, kMaxPerfDistM = 3.0f;
constexpr float kMinPerfWidth = 8.0f, kMaxPerfWidth = 45.0f;
constexpr float kMinPerfOpacity = 0.0f, kMaxPerfOpacity = 1.0f;

inline PerfConfig ClampPerf(PerfConfig c) {
  c.cockpit_side = std::clamp(c.cockpit_side, -kMaxPerfCockpitSide, kMaxPerfCockpitSide);
  c.cockpit_up = std::clamp(c.cockpit_up, kMinPerfCockpitUp, kMaxPerfCockpitUp);
  c.head_side = std::clamp(c.head_side, -kMaxPerfHeadSide, kMaxPerfHeadSide);
  c.head_up = std::clamp(c.head_up, -kMaxPerfHeadUp, kMaxPerfHeadUp);
  c.distance_m = std::clamp(c.distance_m, kMinPerfDistM, kMaxPerfDistM);
  c.width_deg = std::clamp(c.width_deg, kMinPerfWidth, kMaxPerfWidth);
  c.opacity = std::clamp(c.opacity, kMinPerfOpacity, kMaxPerfOpacity);
  c.show &= kPerfFull;
  return c;
}

inline const char* PerfViewName(uint32_t show) {
  return show == kPerfSmall ? "Small" : show == kPerfMedium ? "Medium" : show == kPerfFull ? "Full" : "Custom";
}
// Следващият готов изглед; от „Custom“ отива на Small (напред) или Full (назад)
inline uint32_t NextPerfView(uint32_t show, int dir) {
  const uint32_t views[3] = {kPerfSmall, kPerfMedium, kPerfFull};
  for (int i = 0; i < 3; ++i)
    if (views[i] == show) return views[(i + 3 + dir) % 3];
  return dir > 0 ? kPerfSmall : kPerfFull;
}

inline std::string FormatPerf(const PerfConfig& c) {
  char b[320];
  std::snprintf(b, sizeof(b),
                "on %d\nfixed_to %s\ncockpit %.1f %.1f\nhead %.1f %.1f\ndistance %.2f\nwidth %.1f\nopacity %.2f\n",
                c.on ? 1 : 0, c.head ? "head" : "cockpit", c.cockpit_side, c.cockpit_up, c.head_side, c.head_up,
                c.distance_m, c.width_deg, c.opacity);
  std::string s = b, show;
  for (int i = 0; i < kPerfItemCount; ++i)
    if (c.show & PerfBit(i)) show += std::string(" ") + PerfItems()[i].name;
  return IniText("perf", s + "show" + (show.empty() ? " none" : show) + "\n");
}

// Непознат ключ или ред на панела: пропуска се (по-нова версия); счупена стойност = невалиден файл (out не се пипа)
inline bool ParsePerf(const std::string& text, PerfConfig* out) {
  std::string lines, line, key;
  if (!IniLines(text, "perf", &lines)) return false;
  std::istringstream all(lines);
  PerfConfig c;
  while (std::getline(all, line)) {
    std::istringstream in(line);
    in >> key;
    float v = 0, w = 0;
    if (key == "fixed_to") {
      std::string where;
      in >> where;
      if (where != "head" && where != "cockpit") return false;
      c.head = where == "head";
    } else if (key == "show") {
      c.show = 0;
      std::string name;
      while (in >> name)
        for (int i = 0; i < kPerfItemCount; ++i)
          if (name == PerfItems()[i].name) c.show |= PerfBit(i);
    } else if (key == "cockpit" || key == "head") {
      if (!(in >> v >> w) || !std::isfinite(v) || !std::isfinite(w)) return false;
      (key == "head" ? c.head_side : c.cockpit_side) = v;
      (key == "head" ? c.head_up : c.cockpit_up) = w;
    } else if (key == "on" || key == "distance" || key == "width" || key == "opacity") {
      if (!(in >> v) || !std::isfinite(v)) return false;
      if (key == "on") c.on = v != 0;
      else if (key == "distance") c.distance_m = v;
      else if (key == "width") c.width_deg = v;
      else c.opacity = v;
    }
  }
  *out = ClampPerf(c);
  return true;
}

// Мястото на панела спрямо това, за което е закачен (главата или седалката): лицето му (+Z) гледа към човека.
inline Pose PerfLocalPose(const PerfConfig& c) {
  const float rad = 3.14159265f / 180.0f;
  Quat q = QuatMul(QuatAxisAngle({0, 1, 0}, -c.Side() * rad), QuatAxisAngle({1, 0, 0}, c.Up() * rad));
  return {q, Rotate(q, {0, 0, -c.distance_m})};
}
inline float PerfWidthM(const PerfConfig& c) {
  return 2.0f * c.distance_m * std::tan(c.width_deg * 0.5f * 3.14159265f / 180.0f);
}

// „Put it where I look“: точката на distance_m по погледа, като градуси и разстояние от седалката.
inline void PlacePerfWhereLooking(PerfConfig* c, const Pose& seat, const Pose& head) {
  Vec3 p = Add(head.p, Rotate(head.q, {0, 0, -c->distance_m}));
  Quat inv{-seat.q.x, -seat.q.y, -seat.q.z, seat.q.w};
  Vec3 v = Rotate(inv, Sub(p, seat.p));
  const float deg = 180.0f / 3.14159265f, flat = std::sqrt(v.x * v.x + v.z * v.z);
  c->head = false;
  c->cockpit_side = std::atan2(v.x, -v.z) * deg;
  c->cockpit_up = std::atan2(v.y, flat) * deg;
  c->distance_m = std::sqrt(flat * flat + v.y * v.y);
  *c = ClampPerf(*c);
}

// ---------- сметките ----------

struct PerfFrame {
  float interval_ms = 0;  // от предишния xrEndFrame
  float cpu_ms = 0;       // 0 = не се знае
  int periods = 1;        // през колко опреснявания на дисплея е този кадър (от displayTime); 1 = всяко
};

constexpr double kPerfWindowS = 30.0;    // 1% low и изпуснатите кадри са за последните 30 s
constexpr double kPerfAverageS = 1.0;    // показваните времена са средни за 1 s
constexpr float kPerfPauseMs = 1000.0f;  // по-дълга дупка е зареждане, не кадър: брои се отначало

// Последните кадри (пръстен). Не е за няколко нишки: пази го викащият.
class PerfHistory {
 public:
  void Push(const PerfFrame& f) {
    if (f.interval_ms <= 0) return;
    if (f.interval_ms > kPerfPauseMs) {
      frames_.clear();
      head_ = 0;
      return;
    }
    Put(frames_, head_, f);
  }
  void PushGpu(float ms) { Put(gpu_, gpu_head_, ms); }
  size_t Size() const { return frames_.size(); }
  // i = 0 е най-новият
  const PerfFrame& At(size_t i) const { return frames_[Index(i, frames_.size(), head_)]; }
  size_t GpuSize() const { return gpu_.size(); }
  float Gpu(size_t i) const { return gpu_[Index(i, gpu_.size(), gpu_head_)]; }
  void Clear() {
    frames_.clear();
    gpu_.clear();
    head_ = gpu_head_ = 0;
  }

 private:
  static constexpr size_t kMax = 4500;  // 30 s при 144 Hz
  template <class T>
  static void Put(std::vector<T>& v, size_t& head, const T& x) {
    if (v.size() < kMax) {
      v.push_back(x);
      head = v.size() % kMax;
    } else {
      v[head] = x;
      head = (head + 1) % kMax;
    }
  }
  static size_t Index(size_t i, size_t n, size_t head) { return (head + 2 * n - 1 - i) % n; }
  std::vector<PerfFrame> frames_;
  std::vector<float> gpu_;
  size_t head_ = 0, gpu_head_ = 0;
};

enum class PerfLimiter { kUnknown, kNone, kCpu, kGpu };

struct PerfNumbers {
  float fps = 0, low = 0, hz = 0;  // 0 = не се знае
  bool half_rate = false;          // играта върви точно на половината херци
  float budget_ms = 0;             // времето за кадър на дисплея (90 Hz: 11.1)
  float cpu_ms = 0, gpu_ms = 0;
  PerfLimiter limiter = PerfLimiter::kUnknown;
  int dropped = 0;                 // за последните 30 s
  float layer_cpu_ms = -1, layer_gpu_ms = -1;
  uint32_t width = 0, height = 0;  // на око
  bool d3d12 = false;
  // датчиците (perf_sensors): < 0 = не се знае
  float cpu_load = -1, cpu_core = -1, cpu_ghz = -1;
  float gpu_load = -1, gpu_temp = -1, gpu_watt = -1, gpu_mhz = -1;
  float vram_used_gb = -1, vram_total_gb = -1;
  float game_gpu_share = -1;  // % от времето, в което картата работи за процеса на играта
  // графиката: най-старото е първо
  std::vector<float> graph_cpu, graph_gpu;
  std::vector<bool> graph_dropped;
};

// Кой бави. Под границата и двамата: никой. Двамата над нея: решава натоварването на картата, ако се знае
// (времето на GPU може да включва и чакането му за CPU).
inline PerfLimiter FindLimiter(float cpu_ms, float gpu_ms, float budget_ms, float gpu_load) {
  if (cpu_ms <= 0 || gpu_ms <= 0 || budget_ms <= 0) return PerfLimiter::kUnknown;
  const bool cpu = cpu_ms > budget_ms, gpu = gpu_ms > budget_ms;
  if (!cpu && !gpu) return PerfLimiter::kNone;
  if (cpu != gpu) return cpu ? PerfLimiter::kCpu : PerfLimiter::kGpu;
  if (gpu_load >= 90) return PerfLimiter::kGpu;
  return gpu_ms > cpu_ms * 1.1f ? PerfLimiter::kGpu : PerfLimiter::kCpu;
}

// Колко % от времето за кадър остават; отрицателно = не стига
inline float PerfLeft(float ms, float budget_ms) { return budget_ms > 0 ? 100.0f * (1.0f - ms / budget_ms) : 0; }

constexpr size_t kPerfGraphFrames = 180;  // 2 s при 90 fps

// Попълва сметнатото от кадрите; n->hz и датчиците трябва вече да са вътре.
inline void FillPerfNumbers(const PerfHistory& h, PerfNumbers* n) {
  n->budget_ms = n->hz > 0 ? 1000.0f / n->hz : 0;
  std::vector<float> all;
  double sum = 0, recent = 0, cpu = 0;
  int recent_n = 0, cpu_n = 0, twos = 0, checked = 0;
  size_t used = 0;
  for (; used < h.Size() && sum < kPerfWindowS * 1000; ++used) {
    const PerfFrame& f = h.At(used);
    if (sum < kPerfAverageS * 1000) {
      recent += f.interval_ms;
      ++recent_n;
      if (f.cpu_ms > 0) cpu += f.cpu_ms, ++cpu_n;
    }
    if (sum < 2000) {
      ++checked;
      if (f.periods == 2) ++twos;
    }
    sum += f.interval_ms;
    all.push_back(f.interval_ms);
  }
  n->fps = recent > 0 ? static_cast<float>(1000.0 * recent_n / recent) : 0;
  n->cpu_ms = cpu_n ? static_cast<float>(cpu / cpu_n) : 0;
  n->half_rate = checked >= 40 && twos * 10 >= checked * 9;
  const int expected = n->half_rate ? 2 : 1;
  n->dropped = 0;
  for (size_t i = 0; i < used; ++i) n->dropped += (std::max)(0, h.At(i).periods - expected);
  // 1% low: средното от най-бавния 1 % от кадрите; под 100 кадъра няма смисъл
  n->low = 0;
  if (all.size() >= 100) {
    const size_t k = (std::max)(static_cast<size_t>(1), all.size() / 100);
    std::nth_element(all.begin(), all.begin() + (k - 1), all.end(), [](float a, float b) { return a > b; });
    double worst = 0;
    for (size_t i = 0; i < k; ++i) worst += all[i];
    n->low = static_cast<float>(1000.0 * k / worst);
  }
  // GPU: пристига няколко кадъра по-късно; за 1 s грешката е без значение
  double gpu = 0;
  const size_t gn = (std::min)(h.GpuSize(), static_cast<size_t>((std::max)(recent_n, 1)));
  for (size_t i = 0; i < gn; ++i) gpu += h.Gpu(i);
  n->gpu_ms = gn ? static_cast<float>(gpu / static_cast<double>(gn)) : 0;
  // Отметките мерят от началото до края на кадъра, с паузите, в които картата чака процесора. Windows знае колко от
  // времето тя е работила за играта: повече от това не може да е било.
  float busy = 1;
  if (n->game_gpu_share >= 1 && n->fps > 0 && n->gpu_ms > 0) {
    const float busy_ms = n->game_gpu_share / 100.0f * 1000.0f / n->fps;
    if (busy_ms < n->gpu_ms) {
      busy = busy_ms / n->gpu_ms;
      n->gpu_ms = busy_ms;
    }
  }
  n->limiter = FindLimiter(n->cpu_ms, n->gpu_ms, n->budget_ms, n->gpu_load);

  n->graph_cpu.clear();
  n->graph_gpu.clear();
  n->graph_dropped.clear();
  for (size_t i = (std::min)(h.Size(), kPerfGraphFrames); i-- > 0;) {
    n->graph_cpu.push_back(h.At(i).cpu_ms);
    n->graph_dropped.push_back(h.At(i).periods > expected);
  }
  for (size_t i = (std::min)(h.GpuSize(), kPerfGraphFrames); i-- > 0;) n->graph_gpu.push_back(h.Gpu(i) * busy);
}

// CPU времето на кадър. Една нишка: от връщането на xrWaitFrame до следващото му викане. Игра с отделна нишка за
// рисуване: по-дългото от това и от xrBeginFrame -> xrEndFrame. Чакането вътре в runtime-а не се брои.
// Времената са в секунди; thread е номерът на нишката. Не е за няколко нишки: пази го викащият.
class CpuFrameClock {
 public:
  void WaitEnter(double t) {
    if (wait_exit_ > 0) sim_s_ = (std::max)(0.0, t - wait_exit_ - sim_blocked_);
  }
  void WaitExit(double t, uint32_t thread) {
    wait_exit_ = t;
    wait_thread_ = thread;
    sim_blocked_ = 0;
  }
  void BeginExit(double t, uint32_t thread) {
    begin_exit_ = t;
    begin_thread_ = thread;
    render_blocked_ = 0;
  }
  void Blocked(double seconds, uint32_t thread) {
    if (thread == wait_thread_) sim_blocked_ += seconds;
    if (thread == begin_thread_) render_blocked_ += seconds;
  }
  // xrEndFrame е извикан: времето на този кадър в ms (0 = не се знае)
  float EndEnter(double t) {
    const double render = begin_exit_ > 0 ? (std::max)(0.0, t - begin_exit_ - render_blocked_) : 0;
    begin_exit_ = 0;
    return static_cast<float>((std::max)(render, sim_s_) * 1000.0);
  }

 private:
  double wait_exit_ = 0, begin_exit_ = 0, sim_s_ = 0, sim_blocked_ = 0, render_blocked_ = 0;
  uint32_t wait_thread_ = 0, begin_thread_ = 0;
};

// ---------- текстът ----------

enum class PerfTone { kNormal, kGood, kBad };
struct PerfRow {
  std::string label, value;
  PerfTone tone = PerfTone::kNormal;
};

struct PerfText {
  std::string big, big_unit, big_note;  // голямото число отгоре („88“, „fps“, „1% low 71“)
  std::string limit;                    // „GPU limit“, „CPU limit“, „On target“
  PerfTone limit_tone = PerfTone::kNormal;
  std::vector<PerfRow> rows;
  bool graph = false;
};

namespace perf_detail {
template <class... A>
std::string Fmt(const char* f, A... a) {
  char b[96];
  std::snprintf(b, sizeof(b), f, a...);
  return b;
}
inline void Join(std::string* s, const std::string& part) {
  if (part.empty()) return;
  if (!s->empty()) *s += " \u00B7 ";
  *s += part;
}
}  // namespace perf_detail

// Включените редове като текст (UTF-8). Непознатото не се показва (напр. температура без NVIDIA), освен времената.
inline PerfText MakePerfText(const PerfConfig& c, const PerfNumbers& n) {
  using perf_detail::Fmt;
  using perf_detail::Join;
  auto on = [&](int item) { return (c.show & PerfBit(item)) != 0; };
  PerfText t;
  if (on(kPerfFps)) {
    t.big = n.fps > 0 ? Fmt("%.0f", n.fps) : "-";
    t.big_unit = "fps";
  }
  if (on(kPerfLow)) t.big_note = n.low > 0 ? Fmt("1%% low %.0f", n.low) : "1% low -";
  if (on(kPerfLimit)) {
    t.limit = n.limiter == PerfLimiter::kCpu    ? "CPU limit"
              : n.limiter == PerfLimiter::kGpu  ? "GPU limit"
              : n.limiter == PerfLimiter::kNone ? "On target"
                                                : "";
    t.limit_tone = n.limiter == PerfLimiter::kNone ? PerfTone::kGood : PerfTone::kBad;
  }
  if (on(kPerfHeadset) && n.hz > 0) {
    // Половината херци при свободно време: другите кадри идват от Virtual Desktop/SteamVR (те не го казват, затова
    // „probably“). Без свободно време играта може и просто да не смогва.
    const bool spare = n.cpu_ms > 0 && n.cpu_ms < n.budget_ms && n.gpu_ms < n.budget_ms;
    t.rows.push_back({"Headset", Fmt("%.0f Hz", n.hz) + (!n.half_rate ? ""
                                                         : spare      ? " \u00B7 probably generated"
                                                                      : " \u00B7 game at half")});
  }
  auto unit = [&](const char* label, bool time, float ms, bool left, const std::string& load, const std::string& rest) {
    std::string v;
    if (time) Join(&v, ms > 0 ? Fmt("%.1f ms", ms) : "- ms");
    const bool known = ms > 0 && n.budget_ms > 0;
    const float l = PerfLeft(ms, n.budget_ms);
    if (left && known) Join(&v, l >= 0 ? Fmt("%.0f %% free", l) : Fmt("%.0f %% over", -l));
    if (!v.empty()) t.rows.push_back({label, v, (time || left) && known && l < 0 ? PerfTone::kBad : PerfTone::kNormal});
    std::string second;
    Join(&second, load);
    Join(&second, rest);
    if (!second.empty()) t.rows.push_back({v.empty() ? label : "", second});
  };
  std::string cpu_load, cpu_rest;
  if (on(kPerfCpuLoad) && n.cpu_load >= 0) cpu_load = Fmt("%.0f %%", n.cpu_load);
  if (on(kPerfCpuCore) && n.cpu_core >= 0) Join(&cpu_rest, Fmt("core %.0f %%", n.cpu_core));
  if (on(kPerfCpuClock) && n.cpu_ghz > 0) Join(&cpu_rest, Fmt("%.1f GHz", n.cpu_ghz));
  unit("CPU", on(kPerfCpuTime), n.cpu_ms, on(kPerfCpuLeft), cpu_load, cpu_rest);
  std::string gpu_load, gpu_rest;
  if (on(kPerfGpuLoad) && n.gpu_load >= 0) gpu_load = Fmt("%.0f %%", n.gpu_load);
  if (on(kPerfGpuTemp) && n.gpu_temp >= 0) Join(&gpu_rest, Fmt("%.0f\u00B0C", n.gpu_temp));
  if (on(kPerfGpuPower) && n.gpu_watt >= 0) Join(&gpu_rest, Fmt("%.0f W", n.gpu_watt));
  if (on(kPerfGpuClock) && n.gpu_mhz >= 0) Join(&gpu_rest, Fmt("%.0f MHz", n.gpu_mhz));
  unit("GPU", on(kPerfGpuTime), n.gpu_ms, on(kPerfGpuLeft), gpu_load, gpu_rest);
  if (on(kPerfVram) && n.vram_used_gb >= 0 && n.vram_total_gb > 0)
    t.rows.push_back({"VRAM", Fmt("%.1f of %.1f GB", n.vram_used_gb, n.vram_total_gb),
                      n.vram_used_gb > 0.95f * n.vram_total_gb ? PerfTone::kBad : PerfTone::kNormal});
  std::string picture;
  if (on(kPerfResolution) && n.width) Join(&picture, Fmt("%u \u00D7 %u", n.width, n.height));
  if (on(kPerfApi)) Join(&picture, n.d3d12 ? "D3D12" : "D3D11");
  if (!picture.empty()) t.rows.push_back({on(kPerfResolution) && n.width ? "Per eye" : "Graphics", picture});
  if (on(kPerfDropped))
    t.rows.push_back({"Dropped", Fmt("%d in 30 s", n.dropped), n.dropped ? PerfTone::kBad : PerfTone::kNormal});
  if (on(kPerfLayer) && n.layer_cpu_ms >= 0) {
    std::string v = Fmt("CPU %.1f ms", n.layer_cpu_ms);
    if (n.layer_gpu_ms >= 0) Join(&v, Fmt("GPU %.1f ms", n.layer_gpu_ms));
    t.rows.push_back({"PRacing MR", v});
  }
  t.graph = on(kPerfGraph);
  return t;
}

}  // namespace pracing
