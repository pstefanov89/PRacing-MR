// 27.12: мястото на предмет от кокпита (скоростният лост, бутон боксът) спрямо волана: позицията и завъртането му
// наляво/надясно, без наклона. Рецентрирането, нулирането на пространството и всяко друго местене на волана носят и
// предметите. Осите: x надясно, y нагоре, z към пилота, в метри. В INI файла на предмета:
//   position = 0.36 -0.14 0.02   (надясно, нагоре, към пилота)
//   yaw = 0                      (градуси; + = наляво, както при волана)
//   pitch = 0                    (+ = горният край към пилота)
//   scale = 1
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <istream>
#include <string>

#include "pracing/wheel_pose.h"

namespace pracing {

constexpr float kMinRigScale = 0.5f, kMaxRigScale = 2.0f;

struct RigPlace {
  Vec3 p{};
  float yaw_deg = 0, pitch_deg = 0;
  float scale = 1.0f;
};

inline void ClampRigPlace(RigPlace* s) {
  for (float* v : {&s->p.x, &s->p.y, &s->p.z}) *v = std::clamp(*v, -1.5f, 1.5f);
  s->pitch_deg = std::clamp(s->pitch_deg, -90.0f, 90.0f);
  s->yaw_deg = std::clamp(s->yaw_deg, -180.0f, 180.0f);
  s->scale = std::clamp(s->scale, kMinRigScale, kMaxRigScale);
}

// Предметът в стаята.
inline Pose RigPose(const WheelPlacement& wheel, const RigPlace& s) {
  const Quat q = QuatMul(QuatAxisAngle({0, 1, 0}, s.yaw_deg * kDegToRad), QuatAxisAngle({1, 0, 0}, s.pitch_deg * kDegToRad));
  return ComposePose({YawQuat(wheel), wheel.p}, {q, s.p});
}

// 26.12 (потребителят): мести се само воланът: другото остава, където е в стаята (мястото му спрямо волана се мени).
inline void KeepInRoom(const WheelPlacement& before, const WheelPlacement& after, RigPlace* s) {
  const Vec3 room = RigPose(before, *s).p;
  s->p = Rotate(QuatConj(YawQuat(after)), Sub(room, after.p));
  s->yaw_deg = std::remainder(s->yaw_deg + before.yaw_deg - after.yaw_deg, 360.0f);
}

inline std::string FormatRigPlace(const RigPlace& s) {
  char buf[200];
  std::snprintf(buf, sizeof(buf), "position %.5f %.5f %.5f\nyaw %.3f\npitch %.3f\nscale %.4f\n", s.p.x, s.p.y, s.p.z,
                s.yaw_deg, s.pitch_deg, s.scale);
  return buf;
}

// true = ключът е за мястото (прочетен е; счупена стойност оставя потока невалиден)
inline bool ReadRigPlace(const std::string& key, std::istream& in, RigPlace* s) {
  if (key == "position") in >> s->p.x >> s->p.y >> s->p.z;
  else if (key == "yaw") in >> s->yaw_deg;
  else if (key == "pitch") in >> s->pitch_deg;
  else if (key == "scale") in >> s->scale;
  else return false;
  return true;
}

inline bool FiniteRigPlace(const RigPlace& s) {
  for (float v : {s.p.x, s.p.y, s.p.z, s.yaw_deg, s.pitch_deg, s.scale})
    if (!std::isfinite(v)) return false;
  return true;
}

}  // namespace pracing
