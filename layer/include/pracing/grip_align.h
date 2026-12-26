// 21.12 (потребителят): воланът да се връща на ръцете. Quest при събуждане (свалени и сложени очила, отиване до
// работния плот и обратно) намира стаята наново с няколко см грешка и не казва на играта: воланът остава на старото
// място в STAGE, а истинският е другаде. Ръцете се виждат от същите камери: където държиш волана, там е той.
//
// Учене: след ръчно нагласяне (overlay-ът, Studio) „сега е точно“. Докато караш, дланите се пресмятат в рамката на
// въртящия се волан (ъгълът от Studio): хванатата ръка стои на едно място в нея, колкото и да въртиш. Научено е, когато
// има достатъчно проби, близо една до друга, и воланът е въртян поне малко (иначе ръката може и да не го държи).
// Пази се в grip.ini (важи и в следващите дни, докато воланът не се нагласи наново на ръка).
//
// Следене: двете длани спрямо научените места. Ако очилата са преместили картата си, двете ръце са изместени ЕДНАКВО
// (твърдо тяло); друга хватка ги мести различно и не се брои. Изместване, което се държи ~3 s и е над шума на
// проследяването, мести волана (плавно, в слоя). До near_shift_m стига това; по-далеч (воланът е „някъде“) трябва и
// да е въртян в прозореца: така ръцете със сигурност го държат.
// Само логика (без OpenXR/D3D): тества се в test_layer.cpp.
#pragma once
#include "pracing/ini.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <deque>
#include <sstream>
#include <string>
#include <vector>

#include "pracing/wheel_pose.h"

namespace pracing {

struct GripParams {
  double sample_every_s = 0.1;    // 10 проби в секунда
  int learn_samples = 300;        // ~30 s с двете ръце на волана
  float learn_spread_m = 0.020f;  // медианното отклонение на пробите на ръка (хватката е една и съща)
  float learn_turn_deg = 20.0f;   // въртян поне толкова, докато се учи
  float near_m = 0.30f;           // дланта е до волана (от центъра му) при учене
  float max_rate_dps = 90.0f;     // при по-бързо въртене проследяването на ръцете изостава: пробата не се брои
  double window_s = 3.0;          // изместването трябва да се държи толкова
  int window_min = 20;            // проби в прозореца
  float rigid_m = 0.025f;         // двете ръце изместени еднакво до толкова
  float spread_m = 0.012f;        // разсейване на изместването в прозореца
  float min_shift_m = 0.012f;     // под това е шум
  float near_shift_m = 0.15f;     // до толкова без въртене
  float far_turn_deg = 10.0f;     // над near_shift_m: въртян поне толкова в прозореца
  float max_shift_m = 1.5f;       // повече е нещо друго (грешна поза)
};

// Какво пише в grip.ini: включено ли е и научената хватка (дланите в рамката на волана при ъгъл 0)
struct GripMemory {
  bool enabled = true;
  bool learned = false;
  Vec3 hand[2] = {{0, 0, 0}, {0, 0, 0}};  // лява, дясна
};

inline std::string FormatGrip(const GripMemory& g) {
  char b[200];
  int n = std::snprintf(b, sizeof(b), "enabled %d\n", g.enabled ? 1 : 0);
  if (g.learned && n > 0)
    std::snprintf(b + n, sizeof(b) - n, "left %.5f %.5f %.5f\nright %.5f %.5f %.5f\n", g.hand[0].x, g.hand[0].y,
                  g.hand[0].z, g.hand[1].x, g.hand[1].y, g.hand[1].z);
  return IniText("grip", b);
}

inline bool ParseGrip(const std::string& text, GripMemory* out) {
  std::string lines, key;
  if (!IniLines(text, "grip", &lines)) return false;
  std::istringstream in(lines);
  GripMemory g;
  bool left = false, right = false;
  while (in >> key) {
    if (key == "enabled") {
      int v = 1;
      if (!(in >> v)) return false;
      g.enabled = v != 0;
    } else if (key == "left" || key == "right") {
      Vec3& p = g.hand[key == "left" ? 0 : 1];
      if (!(in >> p.x >> p.y >> p.z) || !std::isfinite(p.x) || !std::isfinite(p.y) || !std::isfinite(p.z))
        return false;
      (key == "left" ? left : right) = true;
    } else {
      std::string rest;
      std::getline(in, rest);  // непознат ключ (по-нова версия)
    }
  }
  g.learned = left && right;
  *out = g;
  return true;
}

// Точка от STAGE в рамката на волана с ъгъл angle_deg (въртящата се рамка: хванатата ръка стои в нея)
inline Vec3 ToWheelFrame(const WheelPlacement& w, float angle_deg, Vec3 p) {
  return ComposePose(InversePose(ToPose(w, angle_deg)), Pose{{0, 0, 0, 1}, p}).p;
}
inline Vec3 FromWheelFrame(const WheelPlacement& w, float angle_deg, Vec3 q) {
  return ComposePose(ToPose(w, angle_deg), Pose{{0, 0, 0, 1}, q}).p;
}

inline float Len(Vec3 v) { return std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z); }

class GripAlign {
 public:
  enum class State { kOff, kWaiting, kLearning, kLearned };

  GripParams params;
  GripMemory memory;

  // Ръчно нагласен волан: старата хватка вече не важи, учи се наново.
  void StartLearning() {
    memory.learned = false;
    learning_ = true;
    learn_[0].clear(), learn_[1].clear();
    learn_angles_.clear();
    window_.clear();
    have_prev_ = false;
  }
  // Воланът е преместен от нас (по ръцете, по нулиране на пространството): прозорецът започва отначало.
  void Restart() {
    window_.clear();
    have_prev_ = false;
  }
  // Очилата са свалени/пространството е скочило по време на ученето: наученото дотук може да е в друга „карта“.
  // Връща true, ако е учило (ученето спира; ново започва при следващото ръчно нагласяне).
  bool AbortLearning() {
    const bool was = learning_;
    learning_ = false;
    learn_[0].clear(), learn_[1].clear();
    learn_angles_.clear();
    Restart();
    return was;
  }
  bool Learning() const { return learning_; }
  // Време ли е за проба (за да не се питат ставите на ръцете всеки кадър)
  bool Due(double t) const { return memory.enabled && (!have_prev_ || t - prev_t_ >= params.sample_every_s); }

  State GetState() const {
    if (!memory.enabled) return State::kOff;
    if (memory.learned) return State::kLearned;
    return learning_ && !learn_[0].empty() ? State::kLearning : State::kWaiting;
  }
  float LearnProgress() const {
    return std::min(1.0f, static_cast<float>(learn_[0].size()) / static_cast<float>(params.learn_samples));
  }
  bool JustLearned() {  // веднъж след научаване (за лога и записа)
    const bool r = just_learned_;
    just_learned_ = false;
    return r;
  }

  // Една проба (викай всеки кадър; сама брои 10 в секунда). palm[h] = nullptr: ръката не се вижда.
  // Връща true и shift (в STAGE), когато воланът трябва да отиде при ръцете.
  bool Feed(double t, const WheelPlacement& w, float angle_deg, const Vec3* palm_left, const Vec3* palm_right,
            Vec3* shift) {
    if (!memory.enabled) return false;
    if (have_prev_ && t - prev_t_ < params.sample_every_s) return false;
    const float rate = have_prev_ && t > prev_t_ ? static_cast<float>(std::fabs(angle_deg - prev_angle_) / (t - prev_t_))
                                                 : 0.0f;
    const bool first = !have_prev_;
    prev_t_ = t, prev_angle_ = angle_deg, have_prev_ = true;
    if (first || !palm_left || !palm_right || rate > params.max_rate_dps) return false;
    const Vec3* palm[2] = {palm_left, palm_right};
    if (learning_) {
      Learn(w, angle_deg, palm);
      return false;
    }
    if (!memory.learned) return false;
    return Follow(t, w, angle_deg, palm, shift);
  }

 private:
  bool learning_ = false, just_learned_ = false;
  std::deque<Vec3> learn_[2];
  std::deque<float> learn_angles_;
  struct Sample {
    double t;
    Vec3 d;
    float angle;
  };
  std::deque<Sample> window_;
  double prev_t_ = 0;
  float prev_angle_ = 0;
  bool have_prev_ = false;

  static float Median(std::vector<float> v) {
    std::nth_element(v.begin(), v.begin() + v.size() / 2, v.end());
    return v[v.size() / 2];
  }

  void Learn(const WheelPlacement& w, float angle_deg, const Vec3* const palm[2]) {
    Vec3 q[2];
    for (int h = 0; h < 2; ++h) {
      q[h] = ToWheelFrame(w, angle_deg, *palm[h]);
      if (Len(q[h]) > params.near_m) return;  // ръката не е на волана
    }
    for (int h = 0; h < 2; ++h) learn_[h].push_back(q[h]);
    learn_angles_.push_back(angle_deg);
    if (static_cast<int>(learn_[0].size()) < params.learn_samples) return;
    Vec3 med[2];
    bool tight = true;
    for (int h = 0; h < 2 && tight; ++h) {
      std::vector<float> xs, ys, zs, dev;
      for (const Vec3& p : learn_[h]) xs.push_back(p.x), ys.push_back(p.y), zs.push_back(p.z);
      med[h] = {Median(xs), Median(ys), Median(zs)};
      for (const Vec3& p : learn_[h]) dev.push_back(Len(Sub(p, med[h])));
      tight = Median(dev) <= params.learn_spread_m;
    }
    const auto mm = std::minmax_element(learn_angles_.begin(), learn_angles_.end());
    if (tight && *mm.second - *mm.first >= params.learn_turn_deg) {
      memory.hand[0] = med[0], memory.hand[1] = med[1];
      memory.learned = true;
      learning_ = false;
      just_learned_ = true;
      learn_[0].clear(), learn_[1].clear();
      learn_angles_.clear();
      return;
    }
    // още не: най-старите 10 % излизат, ученето продължава с новите проби
    const int drop = std::max(1, params.learn_samples / 10);
    for (int i = 0; i < drop; ++i) learn_[0].pop_front(), learn_[1].pop_front(), learn_angles_.pop_front();
  }

  bool Follow(double t, const WheelPlacement& w, float angle_deg, const Vec3* const palm[2], Vec3* shift) {
    Vec3 d[2];
    for (int h = 0; h < 2; ++h) d[h] = Sub(*palm[h], FromWheelFrame(w, angle_deg, memory.hand[h]));
    while (!window_.empty() && t - window_.front().t > params.window_s) window_.pop_front();
    if (Len(Sub(d[0], d[1])) > params.rigid_m) return false;  // различно изместени: друга хватка, не картата
    window_.push_back({t, Scale(Add(d[0], d[1]), 0.5f), angle_deg});
    if (static_cast<int>(window_.size()) < params.window_min) return false;
    Vec3 mean{0, 0, 0};
    float lo = window_.front().angle, hi = lo;
    for (const Sample& s : window_) {
      mean = Add(mean, s.d);
      lo = std::min(lo, s.angle), hi = std::max(hi, s.angle);
    }
    mean = Scale(mean, 1.0f / window_.size());
    float var = 0;
    for (const Sample& s : window_) {
      const float e = Len(Sub(s.d, mean));
      var += e * e;
    }
    const float spread = std::sqrt(var / window_.size()), size = Len(mean);
    if (spread > params.spread_m || size < params.min_shift_m || size > params.max_shift_m) return false;
    if (size > params.near_shift_m && hi - lo < params.far_turn_deg) return false;  // далече: само ако е въртян
    *shift = mean;
    window_.clear();
    return true;
  }
};

// Плавното отиване до ръцете: smoothstep за glide_s секунди (без подскок пред очите)
struct WheelGlide {
  bool active = false;
  WheelPlacement from, to;
  double start_s = 0, length_s = 0.8;

  void Start(const WheelPlacement& w, Vec3 shift, double now_s) {
    from = w;
    to = w;
    to.p = Add(w.p, shift);
    start_s = now_s;
    active = true;
  }
  // Позата сега; done = стигнал е (последният кадър на плъзгането)
  WheelPlacement At(double now_s, bool* done) const {
    double k = length_s > 0 ? (now_s - start_s) / length_s : 1.0;
    *done = k >= 1.0;
    k = std::clamp(k, 0.0, 1.0);
    const float e = static_cast<float>(k * k * (3 - 2 * k));
    WheelPlacement w = to;
    w.p = Add(from.p, Scale(Sub(to.p, from.p), e));
    return w;
  }
};

}  // namespace pracing
