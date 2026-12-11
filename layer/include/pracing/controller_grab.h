// Местене на модела на волана с контролер (09.12): grip + trigger на една ръка хваща волана, той следва
// контролера (позиция, yaw, наклон; завъртането около оста на волана е кормуването и се пропуска), пускане
// записва позата. Тук е само математиката и кога е хванат; входът (OpenXR действия) е в layer.cpp.
#pragma once
#include <algorithm>
#include <cmath>

#include "pracing/wheel_pose.h"
#include "pracing/xr_math.h"

namespace pracing {

constexpr float kGrabPress = 0.7f;    // и двата бутона над това: хваща
constexpr float kGrabRelease = 0.4f;  // хванат, докато и двата са над това (без трептене около прага)

inline Quat QuatConj(Quat q) { return {-q.x, -q.y, -q.z, q.w}; }

inline Pose InversePose(const Pose& p) {
  Quat qi = QuatConj(p.q);
  return {qi, Scale(Rotate(qi, p.p), -1.0f)};
}

// Хванат ли е след този кадър (held = бил ли е хванат досега).
inline bool GrabHeld(bool held, float squeeze, float trigger) {
  float t = held ? kGrabRelease : kGrabPress;
  return squeeze > t && trigger > t;
}

// В началото: позата на волана в осите на контролера.
inline Pose GrabOffset(const Pose& controller, const WheelPlacement& w) {
  return ComposePose(InversePose(controller), ToPose(w));
}

// Докато е хванат: воланът там, където контролерът го носи; от завъртането остават yaw и наклон.
inline WheelPlacement GrabFollow(const Pose& controller, const Pose& offset) {
  Pose p = ComposePose(controller, offset);
  Vec3 f = Rotate(p.q, {0, 0, 1});  // лицето на волана (ToPose: yaw * наклон -> (sin y cos p, -sin p, cos y cos p))
  WheelPlacement w;
  w.p = p.p;
  w.pitch_deg = -std::asin(std::clamp(f.y, -1.0f, 1.0f)) / kDegToRad;
  w.yaw_deg = std::atan2(f.x, f.z) / kDegToRad;
  return w;
}

}  // namespace pracing
