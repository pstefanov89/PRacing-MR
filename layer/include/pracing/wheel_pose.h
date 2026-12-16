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
  // 15.12 (вместо височината от 14.12, която не помагаше): мащаб на целия модел около началото му (центъра на
  // лицето); по-малък = истинският волан се реже по ръба, но около него не се вижда стаята. От overlay-а.
  float scale = 1.0f;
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

// Местене в рамката на волана (по yaw): right = надясно за пилота, up = нагоре, toward = към пилота.
inline void MoveWheel(WheelPlacement& w, float right, float up, float toward) {
  Quat q = YawQuat(w);
  w.p = Add(w.p, Add(Scale(Rotate(q, {1, 0, 0}), right), Scale(Rotate(q, {0, 0, 1}), toward)));
  w.p.y += up;
}

// Мащабът (6-то число) се пише само ако не е 1: файлът без него е като преди.
inline std::string FormatPlacement(const WheelPlacement& w) {
  char buf[160];
  if (std::fabs(w.scale - 1.0f) < 1e-6f)
    std::snprintf(buf, sizeof(buf), "pracing-wheel-pose 1\n%.5f %.5f %.5f %.3f %.3f\n", w.p.x, w.p.y, w.p.z,
                  w.yaw_deg, w.pitch_deg);
  else
    std::snprintf(buf, sizeof(buf), "pracing-wheel-pose 1\n%.5f %.5f %.5f %.3f %.3f %.4f\n", w.p.x, w.p.y, w.p.z,
                  w.yaw_deg, w.pitch_deg, w.scale);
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
  float v = 0;
  if (in >> v) {
    if (!(v >= 0.5f && v <= 2.0f)) return false;
    w.scale = v;
  } else if (!in.eof()) {
    return false;
  }
  std::string rest;
  if (in.clear(), in >> rest) return false;  // 7-мо число или боклук
  *out = w;
  return true;
}

}  // namespace pracing
