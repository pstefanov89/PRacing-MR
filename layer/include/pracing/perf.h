// 24.12 (потребителят): отделен малък панел с производителността (fps, време на CPU и GPU, запас, видео памет...).
// Всеки ред се включва и изключва; стои в кокпита (завъртиш ли глава, остава на мястото си) или върви с главата.
// Настройките са в %LOCALAPPDATA%\PRacing-MR\perf.ini (пишат го Studio и overlay-ът в играта; слоят го следи):
//   [perf]
//   on = 1
//   fixed_to = cockpit              (или head)
//   cockpit = 0.43 -0.23 0.75       (метри от седалката: надясно, нагоре, напред)
//   cockpit_angle = 0.0 0.0 0.0     (градуси: завъртане надясно, наклон и въртене в равнината; 0 = с лице към човека)
//   head = 0.18 0.16 0.87           (същото, но от погледа)
//   head_angle = 0.0 0.0 0.0
//   size = 0.25                     (ширина в метри)
//   opacity = 0.80
//   over = 30s                      (1% low и изпуснатите: 30s, 5min или session)
//   show = fps limit gpu_time       (или none)
// Тук са само настройките, сметките и текстът: без OpenXR/D3D/Windows зависимост, тества се в test_layer.cpp.
// Огледало на настройките: studio/pracing_mr/perf.py.
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <sstream>
#include <string>
#include <vector>

#include "pracing/ini.h"
#include "pracing/xr_math.h"

namespace pracing {

enum PerfItem {
  kPerfFps, kPerfLow, kPerfHeadset, kPerfLimit, kPerfCpuTime, kPerfCpuLeft, kPerfCpuLoad, kPerfCpuCore, kPerfCpuClock,
  kPerfGpuTime, kPerfGpuLeft, kPerfGpuLoad, kPerfGpuTemp, kPerfGpuPower, kPerfGpuClock, kPerfEncoder, kPerfVram, kPerfResolution,
  kPerfApi, kPerfDropped, kPerfGraph,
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
      {"limit", "What limits you"},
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
      {"encoder", "Video encoding load"},
      {"vram", "Video memory"},
      {"resolution", "Resolution per eye"},
      {"api", "Direct3D version"},
      {"dropped", "Dropped frames"},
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

// 27.12 (потребителят): за колко време назад са 1% low и изпуснатите кадри; Session = откакто панелът е включен
enum PerfOver { kPerfOver30s, kPerfOver5min, kPerfOverSession, kPerfOverCount };
inline const char* PerfOverKey(int o) { return o == kPerfOver5min ? "5min" : o == kPerfOverSession ? "session" : "30s"; }
inline const char* PerfOverName(int o) {
  return o == kPerfOver5min ? "Last 5 min" : o == kPerfOverSession ? "Whole session" : "Last 30 s";
}

// Мястото на панела спрямо седалката или погледа. turn/tilt са към „с лице към човека“: 0 = гледа точно към него,
// където и да е; turn + = по часовниковата стрелка, гледано отгоре, tilt + = горният край към човека (като при волана).
struct PerfPlace {
  float x = 0, y = 0, z = 0;  // надясно, нагоре, напред
  float turn_deg = 0, tilt_deg = 0;
  float roll_deg = 0;  // 29.12 (потребителят): около оста към човека, + = по часовника
};

struct PerfConfig {
  bool on = false;
  bool head = false;                                 // false = в кокпита
  // 27.12 (потребителят): отместване в метри, не ъгли, и свой наклон
  PerfPlace cockpit{0.43f, -0.23f, 0.75f}, front{0.18f, 0.16f, 0.87f};
  float size_m = 0.25f;  // ширината на пълния панел
  float opacity = 0.8f;  // на фона; текстът е винаги плътен
  int over = kPerfOver30s;
  uint32_t show = kPerfMedium;

  PerfPlace& Place() { return head ? front : cockpit; }
  const PerfPlace& Place() const { return head ? front : cockpit; }
};
constexpr float kMaxPerfAside = 1.5f, kMaxPerfAhead = 3.0f, kMinPerfDistM = 0.25f;
constexpr float kMaxPerfAngle = 90.0f;
constexpr float kMinPerfSize = 0.08f, kMaxPerfSize = 1.5f;
constexpr float kMinPerfOpacity = 0.0f, kMaxPerfOpacity = 1.0f;

inline PerfConfig ClampPerf(PerfConfig c) {
  for (PerfPlace* p : {&c.cockpit, &c.front}) {
    p->x = std::clamp(p->x, -kMaxPerfAside, kMaxPerfAside);
    p->y = std::clamp(p->y, -kMaxPerfAside, kMaxPerfAside);
    // в кокпита може и точно встрани; пред погледа и твърде близо до окото няма смисъл
    p->z = std::clamp(p->z, p == &c.front ? kMinPerfDistM : 0.0f, kMaxPerfAhead);
    if (p->x * p->x + p->y * p->y + p->z * p->z < kMinPerfDistM * kMinPerfDistM) p->z = kMinPerfDistM;
    p->turn_deg = std::clamp(p->turn_deg, -kMaxPerfAngle, kMaxPerfAngle);
    p->tilt_deg = std::clamp(p->tilt_deg, -kMaxPerfAngle, kMaxPerfAngle);
    p->roll_deg = std::clamp(p->roll_deg, -180.0f, 180.0f);
  }
  c.size_m = std::clamp(c.size_m, kMinPerfSize, kMaxPerfSize);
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
  char b[400];
  const PerfPlace &p = c.cockpit, &q = c.front;
  std::snprintf(b, sizeof(b),
                "on %d\nfixed_to %s\ncockpit %.3f %.3f %.3f\ncockpit_angle %.1f %.1f %.1f\nhead %.3f %.3f %.3f\n"
                "head_angle %.1f %.1f %.1f\nsize %.3f\nopacity %.2f\nover %s\n",
                c.on ? 1 : 0, c.head ? "head" : "cockpit", p.x, p.y, p.z, p.turn_deg, p.tilt_deg, p.roll_deg, q.x, q.y, q.z,
                q.turn_deg, q.tilt_deg, q.roll_deg, c.size_m, c.opacity, PerfOverKey(c.over));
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
    } else if (key == "over") {
      std::string o;
      in >> o;
      c.over = kPerfOverCount;
      for (int i = 0; i < kPerfOverCount; ++i)
        if (o == PerfOverKey(i)) c.over = i;
      if (c.over == kPerfOverCount) return false;
    } else if (key == "show") {
      c.show = 0;
      std::string name;
      while (in >> name)
        for (int i = 0; i < kPerfItemCount; ++i)
          if (name == PerfItems()[i].name) c.show |= PerfBit(i);
    } else if (key == "cockpit" || key == "head") {
      float u = 0;
      if (!(in >> v >> w) || !std::isfinite(v) || !std::isfinite(w)) return false;
      if (!(in >> u)) continue;  // две числа: ъглите от тестовите версии до 27.12; мястото остава по подразбиране
      if (!std::isfinite(u)) return false;
      PerfPlace& p = key == "head" ? c.front : c.cockpit;
      p.x = v, p.y = w, p.z = u;
    } else if (key == "cockpit_angle" || key == "head_angle") {
      if (!(in >> v >> w) || !std::isfinite(v) || !std::isfinite(w)) return false;
      PerfPlace& p = key == "head_angle" ? c.front : c.cockpit;
      p.turn_deg = v, p.tilt_deg = w;
      float r = 0;
      p.roll_deg = in >> r && std::isfinite(r) ? r : 0.0f;  // третото е от 29.12
    } else if (key == "on" || key == "size" || key == "opacity") {
      if (!(in >> v) || !std::isfinite(v)) return false;
      if (key == "on") c.on = v != 0;
      else if (key == "size") c.size_m = v;
      else c.opacity = v;
    }
  }
  *out = ClampPerf(c);
  return true;
}

// Панелът спрямо това, за което е закачен (главата или седалката): лицето му (+Z) гледа към човека, после своят наклон.
inline Pose PerfLocalPose(const PerfConfig& c) {
  const float rad = 3.14159265f / 180.0f;
  const PerfPlace& p = c.Place();
  const float flat = std::sqrt(p.x * p.x + p.z * p.z);
  const float yaw = flat > 1e-4f ? std::atan2(-p.x, p.z) : 0.0f, pitch = std::atan2(p.y, flat);
  const Quat face = QuatMul(QuatAxisAngle({0, 1, 0}, yaw - p.turn_deg * rad),
                            QuatAxisAngle({1, 0, 0}, pitch + p.tilt_deg * rad));
  return {QuatMul(face, QuatAxisAngle({0, 0, 1}, -p.roll_deg * rad)),
          {p.x, p.y, -p.z}};
}

// „Put it where I look“: на същото разстояние, по погледа. Режимът остава (27.12; преди винаги минаваше в кокпита):
// закачен за погледа отива в средата му. Наклонът остава.
inline void PlacePerfWhereLooking(PerfConfig* c, const Pose& seat, const Pose& head) {
  PerfPlace& p = c->Place();
  const float dist = std::sqrt(p.x * p.x + p.y * p.y + p.z * p.z);
  if (c->head) {
    p.x = p.y = 0, p.z = dist;
  } else {
    const Vec3 at = Add(head.p, Rotate(head.q, {0, 0, -dist}));
    const Vec3 v = Rotate(Quat{-seat.q.x, -seat.q.y, -seat.q.z, seat.q.w}, Sub(at, seat.p));
    p.x = v.x, p.y = v.y, p.z = -v.z;
  }
  *c = ClampPerf(*c);
}

// ---------- сметките ----------

struct PerfFrame {
  float interval_ms = 0;  // от предишния xrEndFrame
  float cpu_ms = 0;       // 0 = не се знае
  int periods = 1;        // през колко опреснявания на дисплея е този кадър (от displayTime); 1 = всяко
  float sent_ms = 0;      // само до xrEndFrame (за сравнение с други инструменти, в лога)
};

constexpr double kPerfWindowS = 30.0;    // 1% low и изпуснатите кадри са за последните 30 s
constexpr double kPerfAverageS = 0.5;    // fps е средното за 0.5 s (27.12; беше 1 s и падането се виждаше късно)
// 27.12 (потребителят: „числото не е истината, на графиката подскача“): времената са за последните 0.25 s, колкото е
// и паузата между две рисувания (беше 1 s)
constexpr double kPerfTimesS = 0.25;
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

// По-дългите прозорци за 1% low и изпуснатите: последните 5 минути и всичко от включването. Дълга дупка (зареждане) не
// ги нулира, само не се брои. Не е за няколко нишки.
class PerfTotals {
 public:
  void Push(const PerfFrame& f) {
    if (f.interval_ms <= 0) return;
    if (f.interval_ms > kPerfPauseMs) {
      waiting_.clear();
      twos_ = 0;
      return;
    }
    waiting_.push_back(f);
    twos_ += f.periods == 2;
    if (waiting_.size() <= kLook) return;
    // Кадърът се брои секунда по-късно: по следващите се вижда дали играта е минала на половината херци
    const PerfFrame old = waiting_.front();
    waiting_.pop_front();
    twos_ -= old.periods == 2;
    Add(old.interval_ms, (std::max)(0, old.periods - (twos_ * 10 >= kLook * 9 ? 2 : 1)));
  }
  void Clear() { *this = PerfTotals{}; }

  // 1% low (0 = още няма 100 кадъра) и изпуснатите; over: kPerfOver5min или kPerfOverSession
  void Get(int over, float* low, int* dropped) const {
    const Bins& b = over == kPerfOver5min ? recent_ : all_;
    *dropped = static_cast<int>(b.dropped);
    *low = 0;
    if (b.frames < 100) return;
    uint64_t left = b.frames / 100;
    const double take = static_cast<double>(left);
    double sum = 0;
    for (size_t i = kBins; i-- > 0 && left > 0;) {
      const uint64_t n = b.count[i];
      if (!n) continue;
      const uint64_t k = (std::min)(n, left);
      sum += b.sum[i] / static_cast<double>(n) * static_cast<double>(k);
      left -= k;
    }
    if (sum > 0) *low = static_cast<float>(1000.0 * take / sum);
  }

 private:
  static constexpr size_t kLook = 90, kBins = 2001;  // по 0.1 ms; последното е всичко над 200 ms
  static constexpr double kRecentMs = 300000;
  struct Bins {
    std::array<uint32_t, kBins> count{};
    std::array<double, kBins> sum{};
    uint64_t frames = 0;
    int64_t dropped = 0;
  };
  struct Kept {
    float ms;
    int dropped;
  };
  static size_t Bin(float ms) { return (std::min)(static_cast<size_t>(ms * 10.0f), kBins - 1); }
  static void Count(Bins* b, const Kept& k, int sign) {
    const size_t i = Bin(k.ms);
    b->count[i] += sign;
    b->sum[i] = b->count[i] ? b->sum[i] + sign * static_cast<double>(k.ms) : 0;
    b->frames += sign;
    b->dropped += sign * k.dropped;
  }
  void Add(float ms, int dropped) {
    const Kept k{ms, dropped};
    Count(&all_, k, 1);
    Count(&recent_, k, 1);
    kept_.push_back(k);
    kept_ms_ += ms;
    while (kept_ms_ > kRecentMs) {
      Count(&recent_, kept_.front(), -1);
      kept_ms_ -= kept_.front().ms;
      kept_.pop_front();
    }
  }
  std::deque<PerfFrame> waiting_;
  size_t twos_ = 0;
  std::deque<Kept> kept_;
  double kept_ms_ = 0;
  Bins all_, recent_;
};

enum class PerfLimiter { kUnknown, kNone, kCpu, kGpu, kEncoder };

struct PerfNumbers {
  float fps = 0, low = 0, hz = 0;  // 0 = не се знае
  bool half_rate = false;          // играта върви точно на половината херци
  float budget_ms = 0;             // времето за кадър на дисплея (90 Hz: 11.1)
  float cpu_ms = 0, gpu_ms = 0, sent_ms = 0;
  float cpu_max_ms = 0, gpu_max_ms = 0;  // най-бавният кадър от показаните в графиката (2 s)
  PerfLimiter limiter = PerfLimiter::kUnknown;
  int over = kPerfOver30s;         // за колко време са low и dropped
  int dropped = 0;
  uint32_t width = 0, height = 0;  // на око
  bool d3d12 = false;
  // датчиците (perf_sensors): < 0 = не се знае
  float cpu_load = -1, cpu_core = -1, cpu_ghz = -1;
  float gpu_load = -1, gpu_temp = -1, gpu_watt = -1, gpu_mhz = -1, encoder_load = -1;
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

// 27.12 (потребителят): fps пада и от енкодинга или мрежата, тогава виновен не е GPU. Играта не стига херците, а и
// двете ѝ времена се побират. Пълна карта = другите програми (и самият Virtual Desktop) не ѝ оставят време: GPU. Пълен
// енкодер: той. Иначе не знаем (мрежата не се вижда оттук) и панелът не казва нищо.
inline PerfLimiter FindOutsideLimiter(float gpu_load, float encoder_load) {
  if (gpu_load >= 95) return PerfLimiter::kGpu;
  return encoder_load >= 90 ? PerfLimiter::kEncoder : PerfLimiter::kNone;
}

// 27.12, числата на потребителя за 90 Hz: 90-89 държи ги, 88-86 малко под тях, 85 и надолу далеч. За другите херци
// границата е същият дял (1/18): 72: 68, 80: 76, 96: 91, 100: 94, 120: 113, 144: 136. Сравняват се закръглените числа,
// колкото се виждат на панела.
inline int PerfMissing(float fps, float hz) { return static_cast<int>(std::lround(hz) - std::lround(fps)); }
inline bool PerfHolds(float fps, float hz) { return PerfMissing(fps, hz) <= 1; }
inline bool PerfFar(float fps, float hz) { return PerfMissing(fps, hz) >= std::lround(hz / 18.0f); }

// Колко % от времето за кадър остават; отрицателно = не стига
inline float PerfLeft(float ms, float budget_ms) { return budget_ms > 0 ? 100.0f * (1.0f - ms / budget_ms) : 0; }

constexpr size_t kPerfGraphFrames = 180;  // 2 s при 90 fps

// Попълва сметнатото от кадрите; n->hz и датчиците трябва вече да са вътре.
inline void FillPerfNumbers(const PerfHistory& h, PerfNumbers* n) {
  n->budget_ms = n->hz > 0 ? 1000.0f / n->hz : 0;
  std::vector<float> all;
  double sum = 0, recent = 0, cpu = 0, sent = 0;
  double share_ms = 0;  // кадрите от последната секунда: колкото е средното на Windows за натоварването
  int share_n = 0;
  int recent_n = 0, times_n = 0, cpu_n = 0, twos = 0, checked = 0;
  size_t used = 0;
  for (; used < h.Size() && sum < kPerfWindowS * 1000; ++used) {
    const PerfFrame& f = h.At(used);
    if (sum < kPerfAverageS * 1000) {
      recent += f.interval_ms;
      ++recent_n;
    }
    if (sum < 1000) share_ms += f.interval_ms, ++share_n;
    if (sum < kPerfTimesS * 1000) {
      ++times_n;
      if (f.cpu_ms > 0) cpu += f.cpu_ms, sent += f.sent_ms, ++cpu_n;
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
  n->sent_ms = cpu_n ? static_cast<float>(sent / cpu_n) : 0;
  n->half_rate = checked >= 40 && twos * 10 >= checked * 9;
  const int expected = n->half_rate ? 2 : 1;
  n->dropped = 0;
  for (size_t i = 0; i < used; ++i) {
    n->dropped += (std::max)(0, h.At(i).periods - expected);
  }
  // 1% low: средното от най-бавния 1 % от кадрите; под 100 кадъра няма смисъл
  n->low = 0;
  if (all.size() >= 100) {
    const size_t k = (std::max)(static_cast<size_t>(1), all.size() / 100);
    std::nth_element(all.begin(), all.begin() + (k - 1), all.end(), [](float a, float b) { return a > b; });
    double worst = 0;
    for (size_t i = 0; i < k; ++i) worst += all[i];
    n->low = static_cast<float>(1000.0 * k / worst);
  }
  // GPU: пристига няколко кадъра по-късно
  double gpu = 0;
  const size_t gn = (std::min)(h.GpuSize(), static_cast<size_t>((std::max)(times_n, 1)));
  for (size_t i = 0; i < gn; ++i) gpu += h.Gpu(i);
  n->gpu_ms = gn ? static_cast<float>(gpu / static_cast<double>(gn)) : 0;
  // Отметките мерят от началото до края на кадъра, с паузите, в които картата чака процесора. Windows знае колко от
  // времето тя е работила за играта: оттам е делът на истинската работа. 27.12 (потребителят: „не отразява спайковете“):
  // делът се смята от цяла секунда, колкото е и средното на Windows, и се прилага на всеки кадър; преди самото число се
  // режеше до средното и върховете изчезваха. Малка разлика (броячите не са точни) не се пипа.
  float busy = 1;
  double second = 0;
  const size_t sn = (std::min)(h.GpuSize(), static_cast<size_t>((std::max)(share_n, 1)));
  for (size_t i = 0; i < sn; ++i) second += h.Gpu(i);
  if (n->game_gpu_share >= 1 && share_n > 0 && second > 0) {
    const float ratio = n->game_gpu_share / 100.0f * static_cast<float>(share_ms / share_n / (second / static_cast<double>(sn)));
    busy = ratio >= 0.9f ? 1.0f : ratio > 0.7f ? 0.7f + (ratio - 0.7f) * 1.5f : ratio;
    n->gpu_ms *= busy;
  }
  n->limiter = FindLimiter(n->cpu_ms, n->gpu_ms, n->budget_ms, n->gpu_load);
  if (n->limiter == PerfLimiter::kNone && !n->half_rate && n->fps > 0 && !PerfHolds(n->fps, n->hz))
    n->limiter = FindOutsideLimiter(n->gpu_load, n->encoder_load);

  n->graph_cpu.clear();
  n->graph_gpu.clear();
  n->graph_dropped.clear();
  for (size_t i = (std::min)(h.Size(), kPerfGraphFrames); i-- > 0;) {
    n->graph_cpu.push_back(h.At(i).cpu_ms);
    n->graph_dropped.push_back(h.At(i).periods > expected);
  }
  for (size_t i = (std::min)(h.GpuSize(), kPerfGraphFrames); i-- > 0;) n->graph_gpu.push_back(h.Gpu(i) * busy);
  auto top = [](const std::vector<float>& v) { return v.empty() ? 0.0f : *std::max_element(v.begin(), v.end()); };
  n->cpu_max_ms = top(n->graph_cpu);
  n->gpu_max_ms = top(n->graph_gpu);
}

// CPU времето на кадър. Една нишка: от връщането на xrWaitFrame до следващото му викане. Игра с отделна нишка за
// рисуване: по-дългото от това и от xrBeginFrame -> xrEndFrame. Чакането вътре в runtime-а и (27.12) работата на нашия
// слой в xrEndFrame не се броят: това е времето на играта.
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
    sent_s_ = wait_exit_ > 0 ? (std::max)(0.0, t - wait_exit_ - sim_blocked_) : 0;
    return static_cast<float>((std::max)(render, sim_s_) * 1000.0);
  }

  // Само от връщането на xrWaitFrame до xrEndFrame: без това, което играта прави после (физика, прозорецът)
  float SentMs() const { return static_cast<float>(sent_s_ * 1000.0); }

 private:
  double sent_s_ = 0;
  double wait_exit_ = 0, begin_exit_ = 0, sim_s_ = 0, sim_blocked_ = 0, render_blocked_ = 0;
  uint32_t wait_thread_ = 0, begin_thread_ = 0;
};

// ---------- текстът ----------

enum class PerfTone { kNormal, kGood, kWarn, kBad };
struct PerfCell {
  std::string label, value;
  PerfTone tone = PerfTone::kNormal;
};
struct PerfUnit {  // колоната на CPU или GPU
  std::string label, time, left;       // „CPU“, „6.2 ms“, „44 % free“
  std::vector<std::string> details;    // „83 % · 64°C · 250 W“
};

// 27.12 (потребителят: „много неща ще светнат и ще разсейва“): цветен е само fps (и почти пълна видео памет)
// 27.12 (потребителят: „една идея по-прибран“): fps с херците до него, CPU и GPU един до друг, другото по две на ред
struct PerfText {
  std::string fps, hz, low;             // „88“, „90 Hz“, „1% low 71“
  PerfTone fps_tone = PerfTone::kNormal;
  PerfLimiter limiter = PerfLimiter::kNone;  // кой пише в note (за цвета му)
  std::string note;                     // „GPU limit“, „Encoding limit“; нищо, ако играта държи херците или не знаем
  std::vector<PerfUnit> units;
  std::vector<PerfCell> cells;
  bool graph = false;
  bool Header() const { return !fps.empty() || !hz.empty() || !low.empty() || !note.empty(); }
};

// Зелено: държи херците; оранжево: малко под тях; червено: далеч. Цветът е само за числото, което се вижда:
// 27.12 оранжевото оставаше 1 s след изпуснат кадър и потребителят виждаше оранжево 90 (бъг за него; махнато, изпуснатото
// се вижда в числото за 0.5 s, в графиката и в „Dropped“). На половин честота се сравнява с половината: 45 при 90 Hz е зелено (решение
// на потребителя, 27.12; ще се гледа пак след тестове).
inline PerfTone FpsTone(float fps, float hz, bool half_rate) {
  if (fps <= 0 || hz <= 0) return PerfTone::kNormal;
  if (half_rate) hz /= 2;
  if (PerfFar(fps, hz)) return PerfTone::kBad;
  return PerfHolds(fps, hz) ? PerfTone::kGood : PerfTone::kWarn;
}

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

// Включените неща като текст (UTF-8). Непознатото не се показва (напр. температура без NVIDIA), освен времената.
inline PerfText MakePerfText(const PerfConfig& c, const PerfNumbers& n) {
  using perf_detail::Fmt;
  using perf_detail::Join;
  auto on = [&](int item) { return (c.show & PerfBit(item)) != 0; };
  PerfText t;
  if (on(kPerfFps)) {
    t.fps = n.fps > 0 ? Fmt("%.0f", n.fps) : "-";
    t.fps_tone = FpsTone(n.fps, n.hz, n.half_rate);
  }
  if (on(kPerfHeadset) && n.hz > 0) t.hz = Fmt("%.0f Hz", n.hz);
  if (on(kPerfLow)) t.low = n.low > 0 ? Fmt("1%% low %.0f", n.low) : "1% low -";
  if (on(kPerfLimit)) {
    // Половината херци при свободно време: другите кадри най-вероятно идват от Virtual Desktop/SteamVR (те не го
    // казват). Без свободно време играта може и просто да не смогва.
    const bool spare = n.cpu_ms > 0 && n.cpu_ms < n.budget_ms && n.gpu_ms < n.budget_ms;
    if (n.half_rate && spare) {
      t.note = "half rate";
    } else if ((n.half_rate || FpsTone(n.fps, n.hz, false) != PerfTone::kGood) && n.limiter > PerfLimiter::kNone) {
      t.limiter = n.limiter;
      t.note = n.limiter == PerfLimiter::kCpu   ? "CPU limit"
               : n.limiter == PerfLimiter::kGpu ? "GPU limit"
                                                : "Encoding limit";
    }
  }
  auto unit = [&](const char* label, bool time, float ms, bool left, std::vector<std::string> details) {
    PerfUnit u;
    u.label = label;
    if (time) u.time = ms > 0 ? Fmt("%.1f ms", ms) : "- ms";
    const float l = PerfLeft(ms, n.budget_ms);
    const bool known = ms > 0 && n.budget_ms > 0;
    if (left && known) u.left = l >= 0 ? Fmt("%.0f %% free", l) : Fmt("%.0f %%", (std::min)(l, -1.0f));  // над времето: с минус
    for (std::string& d : details)
      if (!d.empty()) u.details.push_back(std::move(d));
    if (time || !u.left.empty() || !u.details.empty()) t.units.push_back(std::move(u));
  };
  std::string load, more;
  if (on(kPerfCpuLoad) && n.cpu_load >= 0) load = Fmt("all %.0f %%", n.cpu_load);
  if (on(kPerfCpuCore) && n.cpu_core >= 0) Join(&load, Fmt("top core %.0f %%", n.cpu_core));
  if (on(kPerfCpuClock) && n.cpu_ghz > 0) more = Fmt("%.1f GHz", n.cpu_ghz);
  unit("CPU", on(kPerfCpuTime), n.cpu_ms, on(kPerfCpuLeft), {load, more});
  load.clear(), more.clear();
  if (on(kPerfGpuLoad) && n.gpu_load >= 0) load = Fmt("%.0f %%", n.gpu_load);
  if (on(kPerfGpuTemp) && n.gpu_temp >= 0) Join(&load, Fmt("%.0f\u00B0C", n.gpu_temp));
  if (on(kPerfGpuPower) && n.gpu_watt >= 0) Join(&load, Fmt("%.0f W", n.gpu_watt));
  if (on(kPerfGpuClock) && n.gpu_mhz >= 0) more = Fmt("%.0f MHz", n.gpu_mhz);
  if (on(kPerfEncoder) && n.encoder_load >= 0) Join(&more, Fmt("enc %.0f %%", n.encoder_load));
  unit("GPU", on(kPerfGpuTime), n.gpu_ms, on(kPerfGpuLeft), {load, more});
  if (on(kPerfVram) && n.vram_used_gb >= 0 && n.vram_total_gb > 0)
    t.cells.push_back({"VRAM", Fmt("%.1f / %.0f GB", n.vram_used_gb, n.vram_total_gb),
                       n.vram_used_gb > 0.95f * n.vram_total_gb ? PerfTone::kBad : PerfTone::kNormal});
  if (on(kPerfDropped))
    t.cells.push_back({"Dropped", Fmt("%d in %s", n.dropped, n.over == kPerfOver5min ? "5 min" : n.over == kPerfOverSession ? "session" : "30 s")});
  if (on(kPerfResolution) && n.width) t.cells.push_back({"", Fmt("%u \u00D7 %u", n.width, n.height)});
  if (on(kPerfApi)) t.cells.push_back({"", n.d3d12 ? "D3D12" : "D3D11"});
  t.graph = on(kPerfGraph);
  return t;
}

}  // namespace pracing
