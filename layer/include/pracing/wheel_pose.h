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
