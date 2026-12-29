// Засичане на скок на пространство (нулиране на позицията в очилата / Virtual Desktop).
// Слоят следи всеки кадър две пози: главата в STAGE и STAGE в LOCAL. Естествено движение на главата е под ~2 см и
// няколко градуса за кадър; нулирането мести пространството наведнъж. Така се разбира кое пространство се мести при
// нулиране (VDXR: неизвестно, затова тестът, 03.12) и с колко: волана тогава се връща на мястото му в стаята.
// Без OpenXR зависимост: тества се в test_layer.cpp.
#pragma once
#include <algorithm>
#include <cmath>
#include <utility>
#include <vector>

#include "pracing/wheel_pose.h"
#include "pracing/xr_math.h"

namespace pracing {

// Разликата между две пози: разстояние (м) и ъгъл на завъртане (градуси).
inline void PoseDelta(const Pose& a, const Pose& b, float* dpos_m, float* drot_deg) {
  float dx = a.p.x - b.p.x, dy = a.p.y - b.p.y, dz = a.p.z - b.p.z;
  *dpos_m = std::sqrt(dx * dx + dy * dy + dz * dz);
  float dot = std::fabs(a.q.x * b.q.x + a.q.y * b.q.y + a.q.z * b.q.z + a.q.w * b.q.w);
  dot = std::min(1.0f, dot);
  *drot_deg = 2.0f * std::acos(dot) * 57.2957795f;
}

// Накъде отива главата: позата след k пъти по толкова време, колкото е мярката на скоростта (vp, ос*ъгъл в радиани).
inline Pose MoveOn(const Pose& p, const Vec3& vp, const Vec3& vr, float k) {
  const float a = std::sqrt(vr.x * vr.x + vr.y * vr.y + vr.z * vr.z);
  Pose r = p;
  r.p = Add(p.p, Scale(vp, k));
  if (a * k > 1e-7f) r.q = QuatMul(QuatAxisAngle(Scale(vr, 1.0f / a), a * k), p.q);
  return r;
}

struct SpaceWatch {
  float jump_m = 0.05f;      // над 5 см за един кадър: скок (главата не се мести толкова за ~11 ms)
  float jump_deg = 15.0f;    // или над 15° за кадър
  // 18.12 (AC EVO при зареждане): кадри през стотици ms, главата се мести 5-20 см между тях. Над толкова между
  // двете пози не се знае скок ли е или движение: не е скок.
  double max_gap_s = 0.05;
  bool has = false;
  Pose last{};
  Pose prev{};               // позата преди последната (при скок: откъде)
  double last_t = -1;
  // 29.12 (iRacing, лога на потребителя): нулиране с под 5 см и под 15° не се виждаше и воланът оставаше завъртян
  // спрямо стаята. Около събитието се гледа и малкото: разликата от очакваната поза (движението от предишния кадър
  // продължава), не от предишната. Сама главата не ускорява толкова за кадър.
  bool step = false;         // малък скок (само заедно със събитие значи нещо)
  bool slow = false;         // голяма дупка между двете пози
  Pose expected{};           // къде щеше да е главата без скока
  bool has_v = false;
  Vec3 vp{0, 0, 0}, vr{0, 0, 0};  // за секунда

  // Нова поза (t_s: времето ѝ в секунди; < 0 = не се знае, без проверка); true = скок спрямо предишната
  // (dpos/drot казват колко).
  bool Update(const Pose& p, float* dpos_m, float* drot_deg, double t_s = -1) {
    *dpos_m = 0;
    *drot_deg = 0;
    const double dt = t_s >= 0 && last_t >= 0 ? t_s - last_t : 0;
    slow = dt > max_gap_s;
    const bool step_before = step;
    step = false;
    last_t = t_s;
    if (!has) {
      has = true;
      last = p;
      has_v = false;
      return false;
    }
    PoseDelta(p, last, dpos_m, drot_deg);
    prev = last;
    last = p;
    const bool jump = !slow && (*dpos_m > jump_m || *drot_deg > jump_deg);
    expected = has_v && !slow && dt > 0 ? MoveOn(prev, vp, vr, static_cast<float>(dt)) : prev;
    if (slow || dt <= 0) {
      has_v = false;
      return jump;
    }
    float ep = 0, er = 0;
    PoseDelta(p, expected, &ep, &er);
    const bool fast = dt <= 0.016;  // изпуснат кадър: грешката на очакваното е по-голяма
    const bool twice = step_before;  // два поред: главата наистина тръгна, не е нулиране; скоростта се взима наново
    step = has_v && !jump && !twice && (ep > (fast ? 0.008f : 0.015f) || er > (fast ? 1.5f : 3.0f));
    if (!jump && !step) {  // при скок скоростта на главата остава старата
      vp = Scale(Sub(p.p, prev.p), static_cast<float>(1.0 / dt));
      Quat d = QuatMul(p.q, Quat{-prev.q.x, -prev.q.y, -prev.q.z, prev.q.w});
      if (d.w < 0) d = {-d.x, -d.y, -d.z, -d.w};
      const float n = std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z);
      const float a = 2.0f * std::atan2(n, d.w);
      vr = n > 1e-7f ? Scale(Vec3{d.x, d.y, d.z}, a / n / static_cast<float>(dt)) : Vec3{0, 0, 0};
      has_v = true;
    }
    return jump;
  }

  void Reset() { has = has_v = step = slow = false; }
};

// 09.12 (AC): свалени и сложени очила -> Virtual Desktop нулира: STAGE (към него е воланът) се мести (238 мм), а
// VDXR не казва с колко (pose valid 0). Истинската глава за един кадър не мърда: скокът на главата в STAGE е самото
// изместване. Старите координати -> новите = главата след * (главата преди)^-1.
inline Pose SpaceShift(const Pose& head_before, const Pose& head_after) {
  return ComposePose(head_after, InversePose(head_before));
}

// Кои скокове са от нулиране: само около събитието за смяна на пространството (преди или след него; в лога на
// AC: скок 10 ms преди събитието, после още два, после второ събитие). Скок без събитие (бързо завъртане,
// загубено проследяване) не мести волана.
struct RecenterFollow {
  double before_s = 1.0;   // скок до толкова преди събитието е от нулирането
  double after_s = 1.5;    // и до толкова след него
  double until = -1e9;
  // 18.12 (AC EVO + OFXR при старта): глава на 19 м и на 10 км за кадър и обратно; половината двойка влезе в
  // прозореца и воланът отиде на 20 м. Нулирането мести пространството с метри най-много: по-голям скок е грешна
  // поза. Не се прилага и трие чакащите (другата половина на двойката може да е там).
  float max_shift_m = 3.0f;
  std::vector<std::pair<double, Pose>> pending;

  bool Plausible(const Pose& shift) const {
    const Vec3& v = shift.p;
    return std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z) <= max_shift_m;
  }

  // Скок на главата (shift = SpaceShift): true = прилага се сега (*apply), иначе чака събитие.
  bool OnJump(double now, const Pose& shift, Pose* apply) {
    if (!Plausible(shift)) {
      pending.clear();
      return false;
    }
    if (now <= until) {
      *apply = shift;
      return true;
    }
    pending.erase(std::remove_if(pending.begin(), pending.end(),
                                 [&](const std::pair<double, Pose>& j) { return now - j.first > before_s; }),
                  pending.end());
    pending.push_back({now, shift});
    return false;
  }

  // Събитие за смяна: true = скоковете малко преди него, събрани в едно (*apply).
  bool OnEvent(double now, Pose* apply) {
    until = now + after_s;
    Pose acc{{0, 0, 0, 1}, {0, 0, 0}};   // без изместване
    bool any = false;
    for (const auto& j : pending) {
      if (now - j.first > before_s) continue;
      acc = ComposePose(j.second, acc);   // по реда им: последният е най-отвън
      any = true;
    }
    pending.clear();
    *apply = acc;
    return any;
  }
};

// Воланът след изместването на пространството (yaw и наклон; завъртането около оста му не се пази, както при
// хващането с контролера).
inline WheelPlacement ShiftPlacement(const Pose& shift, const WheelPlacement& w) {
  WheelPlacement r = PlacementFromPose(ComposePose(shift, ToPose(w)));
  r.scale = w.scale;  // мащабът е на модела, не на мястото
  return r;
}

}  // namespace pracing
