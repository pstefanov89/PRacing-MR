// 24.12 (идея на потребителя от 20.12), експериментално: ръкавици. Quest често губи ръка с ръкавица, докато тя стои на
// волана (по няколко секунди, не само 40-300 ms като при HandStyle::hold_ms), и изрезката за нея изчезва.
// Ръката държи рима, значи знаем къде е и без очилата: помни се в рамката на въртящия се волан и се рисува оттам,
// т.е. завива заедно с него.
//
// Хватка: дланта е до рима и стои на едно място спрямо волана поне steady_s. Помнят се ставите от последния такъв
// момент, не от последния кадър: точно преди да изгубят ръката, очилата често я пращат накриво.
// Загубена ръка с хватка: рисува се от нея, без ограничение във времето. Край: очилата пак я виждат (тогава важи
// истинската) и тя е другаде поне release_s. Къси грешни проблясъци на проследяването не развалят хватката.
// При голямо завъртане ръцете се прехвърлят по рима: над max_turn_deg от загубата нищо, при връщане пак се рисува.
//
// Само за истинските ръце (ключа): ако ръката вече не е там, се вижда просто рим през камерата. При силует щеше да
// стои нарисуван призрак, затова там важи само hold_ms (решение на потребителя: „ако е призрачната, нека изчезва“).
// Само логика (без OpenXR/D3D): тества се в test_layer.cpp.
#pragma once
#include <algorithm>
#include <cmath>
#include <deque>

#include "pracing/hand_mesh.h"
#include "pracing/wheel_pose.h"

namespace pracing {

struct GloveParams {
  float rim_inside_m = 0.08f;   // дланта е между (радиуса на рима - inside) и (радиуса + outside) от оста...
  float rim_outside_m = 0.07f;
  float rim_depth_m = 0.10f;    // ...и толкова пред или зад лицето на волана
  double steady_s = 0.25;       // стои на едно място спрямо волана поне толкова
  float steady_m = 0.04f;       // „едно място“: проследяването и ъгълът на волана не са съвсем едновременни
  float near_m = 0.08f;         // проследена ръка, толкова близо до хватката: още държи
  double release_s = 0.15;      // проследена и по-далеч поне толкова: пуснала е волана
  float max_turn_deg = 200.0f;
  double gap_s = 1.0;           // толкова без кадри (скрити ръце, пауза, свалени очила): хватката не важи
};

class GloveHold {
 public:
  GloveParams params;

  void Reset() {
    grip_ = holding_ = false;
    track_.clear();
    last_t_ = -1e9;
  }
  bool HasGrip() const { return grip_; }
  bool Holding() const { return holding_; }

  // Всеки кадър, за една ръка. joints: както ги дава проследяването (STAGE); невалидните стави се попълват от
  // хватката, ако я има. wheel: ToPose(поставянето, ъгъла); rim_radius_m: от оста до външния ръб (с мащаба).
  // angle_fresh: ъгълът е от Studio сега (без него воланът стои на 0 и рамката е грешна: не се учи).
  // Връща true, ако ръката (цялата) се рисува от хватката.
  bool Update(double now, const Pose& wheel, float angle_deg, bool angle_fresh, float rim_radius_m,
              JointSample (&joints)[kHandJoints]) {
    if (now - last_t_ > params.gap_s) Reset();
    last_t_ = now;
    const bool tracked = joints[kWrist].valid && joints[kPalm].valid;
    const Pose inv = InversePose(wheel);
    if (tracked) {
      holding_ = false;
      lost_angle_ = angle_deg;
      const Vec3 palm = Add(Rotate(inv.q, joints[kPalm].p), inv.p);
      Learn(now, inv, palm, angle_fresh, rim_radius_m, joints);
      if (!grip_) return false;
      if (Dist(palm, local_[kPalm].p) <= params.near_m) near_t_ = now;
      else if (now - near_t_ > params.release_s) grip_ = false;
      if (near_t_ == now) Fill(wheel, joints);  // отделни изгубени пръсти на ръка, която държи
      return false;
    }
    track_.clear();
    near_t_ = now;  // срокът за пускане тече само докато ръката се вижда
    holding_ = grip_ && std::fabs(angle_deg - lost_angle_) <= params.max_turn_deg;
    if (!holding_) return false;
    for (JointSample& j : joints) j.valid = false;
    Fill(wheel, joints);
    return true;
  }

 private:
  struct Sample {
    double t;
    Vec3 palm;
  };
  bool grip_ = false, holding_ = false;
  JointSample local_[kHandJoints];  // хватката, в рамката на въртящия се волан
  std::deque<Sample> track_;        // дланта в същата рамка, последните steady_s
  double last_t_ = -1e9, near_t_ = 0;
  float lost_angle_ = 0;

  static float Dist(Vec3 a, Vec3 b) {
    const Vec3 d = Sub(a, b);
    return std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z);
  }

  void Learn(double now, const Pose& inv, Vec3 palm, bool angle_fresh, float rim, const JointSample (&joints)[kHandJoints]) {
    const float r = std::sqrt(palm.x * palm.x + palm.y * palm.y);
    const bool on_rim = angle_fresh && r >= rim - params.rim_inside_m && r <= rim + params.rim_outside_m &&
                        std::fabs(palm.z) <= params.rim_depth_m;
    if (!on_rim) {
      track_.clear();
      return;
    }
    track_.push_back({now, palm});
    // Най-старата проба остава поне steady_s назад: така се знае, че прозорецът е пълен
    while (track_.size() > 2 && now - track_[1].t >= params.steady_s) track_.pop_front();
    if (now - track_.front().t < params.steady_s) return;
    for (const Sample& s : track_)
      if (Dist(s.palm, palm) > params.steady_m) return;
    for (const JointSample& j : joints)
      if (!j.valid) return;  // само цяла ръка става за хватка
    for (int i = 0; i < kHandJoints; ++i) {
      local_[i] = joints[i];
      local_[i].p = Add(Rotate(inv.q, joints[i].p), inv.p);
    }
    grip_ = true;
    near_t_ = now;
  }

  void Fill(const Pose& wheel, JointSample (&joints)[kHandJoints]) const {
    for (int i = 0; i < kHandJoints; ++i) {
      if (joints[i].valid) continue;
      joints[i] = local_[i];
      joints[i].p = Add(Rotate(wheel.q, local_[i].p), wheel.p);
    }
  }
};

}  // namespace pracing
