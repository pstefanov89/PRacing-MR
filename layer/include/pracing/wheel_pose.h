// Поза на волана в пространството на слоя (STAGE): позиция + yaw + наклон (pitch).
// Пази се във wheel_pose.ini (и wheel_pose_saved.ini, „Save“ в overlay-а), за да остане след рестарт на играта:
//   [wheel_pose]
//   position = x y z       (метри)
//   yaw = 4.917            (градуси)
//   pitch = -6.179
//   scale = 0.97           (само ако не е 1)
#pragma once
#include "pracing/ini.h"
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

// Мащабът се пише само ако не е 1.
inline std::string FormatPlacement(const WheelPlacement& w) {
  char buf[160];
  int n = std::snprintf(buf, sizeof(buf), "position %.5f %.5f %.5f\nyaw %.3f\npitch %.3f\n", w.p.x, w.p.y, w.p.z,
                        w.yaw_deg, w.pitch_deg);
  if (std::fabs(w.scale - 1.0f) >= 1e-6f && n > 0 && n < static_cast<int>(sizeof(buf)))
    std::snprintf(buf + n, sizeof(buf) - n, "scale %.4f\n", w.scale);
  return IniText("wheel_pose", buf);
}

inline bool ParsePlacement(const std::string& text, WheelPlacement* out) {
  WheelPlacement w;
  std::string lines, key;
  if (!IniLines(text, "wheel_pose", &lines)) return false;
  std::istringstream in(lines);
  bool pos = false, yaw = false, pitch = false;
  while (in >> key) {
    if (key == "position") pos = static_cast<bool>(in >> w.p.x >> w.p.y >> w.p.z);
    else if (key == "yaw") yaw = static_cast<bool>(in >> w.yaw_deg);
    else if (key == "pitch") pitch = static_cast<bool>(in >> w.pitch_deg);
    else if (key == "scale") {
      if (!(in >> w.scale) || !(w.scale >= 0.5f && w.scale <= 2.0f)) return false;
    }
    else { std::string rest; std::getline(in, rest); continue; }  // непознат ключ
    if (!in) return false;
  }
  if (!pos || !yaw || !pitch) return false;
  *out = w;
  return true;
}

}  // namespace pracing
