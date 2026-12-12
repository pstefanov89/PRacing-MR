// Поза на волана в пространството на слоя (STAGE): позиция + yaw + наклон (pitch).
// Пази се в текстов файл, за да остане след рестарт на играта.
#pragma once
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>

#include "pracing/xr_math.h"

namespace pracing {

struct WheelPlacement {
  Vec3 p{0, 0, 0};
  float yaw_deg = 0;    // около +Y; 0 = лицето (+Z) гледа към +Z
  float pitch_deg = 0;  // около локалната ос X; + = горният край към пилота
};

constexpr float kDegToRad = 0.0174532925f;

inline Quat YawQuat(const WheelPlacement& w) { return QuatAxisAngle({0, 1, 0}, w.yaw_deg * kDegToRad); }

inline Pose ToPose(const WheelPlacement& w) {
  return {QuatMul(YawQuat(w), QuatAxisAngle({1, 0, 0}, w.pitch_deg * kDegToRad)), w.p};
}

// Поза на меша с ъгъл на волана: въртене около локалната ос Z (оста на волана, към пилота).
// + ъгъл = надясно, т.е. по часовниковата стрелка, гледано от пилота.
inline Pose ToPose(const WheelPlacement& w, float steer_deg) {
  Pose p = ToPose(w);
  p.q = QuatMul(p.q, QuatAxisAngle({0, 0, 1}, -steer_deg * kDegToRad));
  return p;
}

inline Quat QuatConj(Quat q) { return {-q.x, -q.y, -q.z, q.w}; }

inline Pose InversePose(const Pose& p) {
  Quat qi = QuatConj(p.q);
  return {qi, Scale(Rotate(qi, p.p), -1.0f)};
}

// Поза -> позиция, yaw и наклон на волана (завъртането около оста на волана е кормуването и се пропуска).
// 12.12: беше GrabFollow в controller_grab.h (махнато местене с контролер); ползва се при рецентриране.
inline WheelPlacement PlacementFromPose(const Pose& p) {
  Vec3 f = Rotate(p.q, {0, 0, 1});  // лицето на волана (ToPose: yaw * наклон -> (sin y cos p, -sin p, cos y cos p))
  WheelPlacement w;
  w.p = p.p;
  w.pitch_deg = -std::asin(f.y < -1.0f ? -1.0f : f.y > 1.0f ? 1.0f : f.y) / kDegToRad;
  w.yaw_deg = std::atan2(f.x, f.z) / kDegToRad;
  return w;
}

// Пред главата, с лице към човека (по хоризонтала), без наклон.
inline WheelPlacement PlaceWheelInFront(const Pose& head, float dist, float drop) {
  Pose pose = PlaceInFront(head, dist, drop);
  WheelPlacement w;
  w.p = pose.p;
  w.yaw_deg = 2 * std::atan2(pose.q.y, pose.q.w) / kDegToRad;
  return w;
}

// 11.12: по дланите (XR_HAND_JOINT_PALM_EXT) с ръце на венеца на 9 и 3, воланът прав. Центърът е между
// дланите, малко напред (дланта е пред оста на венеца); yaw по линията ляво -> дясно (локалната +X на волана е
// надясно за пилота); наклонът остава. false: ръцете не са на волан (разстояние или лицето не гледа към главата).
constexpr float kPalmToRim = 0.02f;
constexpr float kPalmsMin = 0.20f, kPalmsMax = 0.50f;

inline bool PlaceWheelFromPalms(Vec3 left, Vec3 right, Vec3 head, float pitch_deg, WheelPlacement* out) {
  Vec3 r = Sub(right, left);
  const float span = std::sqrt(r.x * r.x + r.y * r.y + r.z * r.z);
  const float flat = std::sqrt(r.x * r.x + r.z * r.z);
  if (span < kPalmsMin || span > kPalmsMax || flat < 0.8f * span) return false;  // ръцете не са една до друга
  WheelPlacement w;
  w.yaw_deg = std::atan2(-r.z, r.x) / kDegToRad;
  w.pitch_deg = pitch_deg;
  Vec3 face = Rotate(YawQuat(w), {0, 0, 1});
  Vec3 mid = Scale(Add(left, right), 0.5f);
  Vec3 to_head = Sub(head, mid);
  if (to_head.x * face.x + to_head.z * face.z <= 0) return false;  // ръцете кръстосани или пилотът е отзад
  w.p = Sub(mid, Scale(face, kPalmToRim));
  *out = w;
  return true;
}

// Местене в рамката на волана (по yaw): right = надясно за пилота, up = нагоре, toward = към пилота.
inline void MoveWheel(WheelPlacement& w, float right, float up, float toward) {
  Quat q = YawQuat(w);
  w.p = Add(w.p, Add(Scale(Rotate(q, {1, 0, 0}), right), Scale(Rotate(q, {0, 0, 1}), toward)));
  w.p.y += up;
}

inline std::string FormatPlacement(const WheelPlacement& w) {
  char buf[160];
  std::snprintf(buf, sizeof(buf), "pracing-wheel-pose 1\n%.5f %.5f %.5f %.3f %.3f\n", w.p.x, w.p.y, w.p.z, w.yaw_deg,
                w.pitch_deg);
  return buf;
}

inline bool ParsePlacement(const std::string& text, WheelPlacement* out) {
  WheelPlacement w;
  std::istringstream in(text);
  std::string tag;
  int version = 0;
  if (!(in >> tag >> version >> w.p.x >> w.p.y >> w.p.z >> w.yaw_deg >> w.pitch_deg) ||
      tag != "pracing-wheel-pose" || version != 1)
    return false;
  *out = w;
  return true;
}

}  // namespace pracing
