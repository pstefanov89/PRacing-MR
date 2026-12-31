// 30.12 (идея на потребителя), експериментално: целите ръце до раменете, не само китките. Изрезката свършваше на
// китката и когато ръката минава пред волана, на мястото на предмишницата се виждаше играта.
//
// Лактите и раменете идват от проследяването на тялото (XR_FB_body_tracking; Virtual Desktop го дава на Quest 3).
// Измерено на живо на 30.12: при видяна ръка китката на тялото съвпада с китката на ръката и до лакътя има 25 см. При
// изгубена китката стои, където е била, а лакътят отива другаде (54 см). Затова:
//  - лакътят се взима спрямо китката на тялото и се лепи за китката, която рисуваме (пространството не е от значение);
//  - учи се само от видяна ръка и правдоподобна дължина;
//  - изгубена ръка, която още се рисува (hold_ms, ръкавиците), ползва последния добър лакът: предмишницата остава
//    толкова дълга и сочи към мястото му, т.е. завива с ръката, която държи волана.
// Само логика и меш (без OpenXR/D3D): тества се в test_layer.cpp.
#pragma once
#include <algorithm>
#include <cmath>
#include <vector>

#include "pracing/hand_mesh.h"

namespace pracing {

struct ArmPoints {  // една ръка, както я дава проследяването на тялото
  Vec3 wrist{0, 0, 0}, elbow{0, 0, 0}, shoulder{0, 0, 0};
  bool wrist_ok = false, elbow_ok = false, shoulder_ok = false;
};

struct ArmShape {  // за рисуване: от китката на ръката нататък
  Vec3 elbow{0, 0, 0}, shoulder{0, 0, 0};
  bool has_shoulder = false;
};

struct ArmParams {
  float fore_min_m = 0.16f, fore_max_m = 0.36f;    // лакът - китка; извън това проследяването греши
  float upper_min_m = 0.16f, upper_max_m = 0.42f;  // рамо - лакът
  double keep_s = 0.5;  // ръката се вижда, а лакътят е грешен: толкова остава последният добър
  double gap_s = 1.0;   // толкова без кадри (скрити ръце, свалени очила): последният не важи
};

class ArmHold {
 public:
  ArmParams params;

  void Reset() {
    have_ = live_ = false;
    last_t_ = -1e9;
  }
  bool Live() const { return live_; }        // лакътят е от този кадър, не запомнен
  float ForearmM() const { return fore_m_; }  // последната добра дължина
  float UpperM() const { return upper_m_; }   // 0 = раменете не се виждат

  // Всеки кадър, в който ръката се рисува. wrist: нарисуваната китка (видяна сега или задържана); seen: очилата я
  // виждат в този кадър. false = само ръката, както без тази функция.
  bool Update(double now, const ArmPoints& in, bool seen, Vec3 wrist, ArmShape* out) {
    if (now - last_t_ > params.gap_s) have_ = false;
    last_t_ = now;
    live_ = seen && Learn(in, wrist);
    if (live_ || !seen) wrong_since_ = now;  // срокът тече само докато ръката се вижда
    if (!have_ || now - wrong_since_ > params.keep_s) return have_ = false;
    out->elbow = elbow_;
    if (!live_) {  // задържана: същата дължина, към последното място на лакътя
      const Vec3 d = Sub(elbow_, wrist);
      const float len = hand_detail::Length(d);
      if (len < 1e-3f) return false;
      out->elbow = Add(wrist, Scale(d, fore_m_ / len));
    }
    out->shoulder = shoulder_;
    out->has_shoulder = upper_m_ > 0;
    return true;
  }

 private:
  bool have_ = false, live_ = false;
  Vec3 elbow_{0, 0, 0}, shoulder_{0, 0, 0};  // последните добри, в пространството на рисуването
  float fore_m_ = 0, upper_m_ = 0;
  double last_t_ = -1e9, wrong_since_ = 0;

  bool Learn(const ArmPoints& in, Vec3 wrist) {
    if (!in.wrist_ok || !in.elbow_ok) return false;
    const Vec3 fore = Sub(in.elbow, in.wrist);
    const float f = hand_detail::Length(fore);
    if (!(f >= params.fore_min_m && f <= params.fore_max_m)) return false;
    elbow_ = Add(wrist, fore);
    fore_m_ = f;
    const Vec3 upper = Sub(in.shoulder, in.elbow);
    const float u = hand_detail::Length(upper);
    const bool ok = in.shoulder_ok && u >= params.upper_min_m && u <= params.upper_max_m;
    shoulder_ = Add(elbow_, upper);
    upper_m_ = ok ? u : 0;
    return have_ = true;
  }
};

namespace arm_detail {

// Полуширина на предмишницата по ширината на китката (a) и по дебелината ѝ (b), на част t от китката до лакътя.
// Възрастна ръка без ръкав; запасът (HandStyle::arm_margin_m) се добавя отгоре.
struct Section {
  float t, a, b;
};
constexpr Section kForearm[] = {{0.0f, 0.030f, 0.021f}, {0.35f, 0.036f, 0.030f}, {0.70f, 0.045f, 0.042f}, {1.0f, 0.045f, 0.045f}};
constexpr int kForearmSections = sizeof(kForearm) / sizeof(kForearm[0]);
constexpr float kElbowM = 0.045f, kShoulderM = 0.055f, kMinArmM = 0.008f;

}  // namespace arm_detail

// Ръката от китката нататък, към меша на AppendHand (същото пространство). hand: нарисуваните стави. Китката е
// по-широка, отколкото дебела, и се върти с дланта, затова сечението там е елипса. Връща броя триъгълници.
inline size_t AppendArm(std::vector<Vec3>& tris, const JointSample (&hand)[kHandJoints], const ArmShape& arm,
                        const HandStyle& style, std::vector<Vec3>* normals = nullptr) {
  using namespace hand_detail;
  using namespace arm_detail;
  if (!hand[kWrist].valid) return 0;
  const Vec3 wrist = hand[kWrist].p, along = Sub(arm.elbow, wrist);
  if (Length(along) < 0.02f) return 0;
  const Vec3 axis = Normalize(along);
  // Ширината: от показалеца към кутрето, перпендикулярно на предмишницата
  Vec3 u, v;
  Basis(axis, &u, &v);
  if (hand[kIndexProximal].valid && hand[kLittleProximal].valid) {
    const Vec3 w = Sub(hand[kLittleProximal].p, hand[kIndexProximal].p);
    const Vec3 flat = Sub(w, Scale(axis, Dot(w, axis)));
    if (Length(flat) > 0.01f) {
      u = Normalize(flat);
      v = Cross(axis, u);
    }
  }
  const size_t start = tris.size();
  Out out{tris, normals};
  const int seg = std::max(6, style.segments);
  const float kTwoPi = 6.28318530718f;
  auto size = [&](float r) { return std::max(r + style.arm_margin_m, kMinArmM); };
  auto point = [&](const Section& s, int j, Vec3* n) {
    const float p = kTwoPi * (j % seg) / seg, a = size(s.a), b = size(s.b);
    *n = Normalize(Add(Scale(u, std::cos(p) / a), Scale(v, std::sin(p) / b)));
    return Add(Add(wrist, Scale(along, s.t)), Add(Scale(u, a * std::cos(p)), Scale(v, b * std::sin(p))));
  };
  for (int j = 0; j < seg; ++j) {
    Vec3 n0, n1, m0, m1;
    Vec3 p0 = point(kForearm[0], j, &n0), p1 = point(kForearm[0], j + 1, &n1);
    const Vec3 to_hand = Scale(axis, -1.0f);
    out.Tri(wrist, p1, p0, to_hand, to_hand, to_hand);  // краят към дланта е затворен
    for (int k = 1; k < kForearmSections; ++k) {
      Vec3 q0 = point(kForearm[k], j, &m0), q1 = point(kForearm[k], j + 1, &m1);
      out.Tri(p0, p1, q1, n0, n1, m1);
      out.Tri(p0, q1, q0, n0, m1, m0);
      p0 = q0, p1 = q1, n0 = m0, n1 = m1;
    }
  }
  Sphere(out, arm.elbow, size(kElbowM), seg);
  if (arm.has_shoulder) {
    Frustum(out, arm.elbow, size(kElbowM), arm.shoulder, size(kShoulderM), seg);
    Sphere(out, arm.shoulder, size(kShoulderM), seg);
  }
  return (tris.size() - start) / 3;
}

}  // namespace pracing
