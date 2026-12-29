// 10.12: рецентриране като в играта. При рецентриране слоят запомня главата (само позиция и посока по хоризонтала,
// без наклон) като „седалката“; всяко наместване на волана после е спрямо нея. Следващото рецентриране от същото
// място (главата пак в позиция за каране) мести волана със същото изместване, с което се е преместила главата:
// ако пространството на очилата се е разместило (свалени очила), воланът идва точно върху истинския.
// Файл %LOCALAPPDATA%\PRacing-MR\seat.ini (метри и градуси, в STAGE като wheel_pose.ini):
//   [seat]
//   position = x y z
//   yaw = 4.05
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp.
#pragma once
#include "pracing/ini.h"
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>

#include "pracing/space_watch.h"
#include "pracing/wheel_pose.h"

namespace pracing {

struct SeatFrame {
  Vec3 p{0, 0, 0};
  float yaw_deg = 0;  // около +Y; 0 = главата гледа към -Z
};

inline Pose SeatPose(const SeatFrame& s) { return {QuatAxisAngle({0, 1, 0}, s.yaw_deg * kDegToRad), s.p}; }

// Седалката от позата на главата: посоката на погледа, сведена до хоризонтала (наклонът на главата не влиза,
// иначе гледане надолу към волана при рецентриране би накривило всичко).
inline SeatFrame SeatFromHead(const Pose& head) {
  Vec3 f = Rotate(head.q, {0, 0, -1});
  SeatFrame s;
  s.p = head.p;
  if (std::fabs(f.x) + std::fabs(f.z) > 1e-6f) s.yaw_deg = std::atan2(-f.x, -f.z) / kDegToRad;
  return s;
}

// Изместването от старата седалка към новата (стари координати -> нови).
inline Pose SeatShift(const SeatFrame& before, const SeatFrame& after) {
  return ComposePose(SeatPose(after), InversePose(SeatPose(before)));
}

// Воланът (и всичко, вързано за седалката) след рецентриране: същото място спрямо новата седалка.
inline WheelPlacement RecenterPlacement(const SeatFrame& before, const SeatFrame& after, const WheelPlacement& w) {
  return ShiftPlacement(SeatShift(before, after), w);
}

// Седалката след изместване на пространството (тя е място в стаята, както воланът).
inline SeatFrame ShiftSeat(const Pose& shift, const SeatFrame& s) { return SeatFromHead(ComposePose(shift, SeatPose(s))); }

// Изместването на пространството от скока на главата (преди -> след), само по хоризонтала: нулирането не накланя
// стаята. 28.12: с пълното завъртане наклонът на главата влизаше във волана (-7.4° стана -12.6° след един скок) и
// мястото му спрямо седалката се разваляше; така воланът, седалката и записаното се местят като едно цяло.
inline Pose LevelShift(const Pose& head_before, const Pose& head_after) {
  return SeatShift(SeatFromHead(head_before), SeatFromHead(head_after));
}

// 28.12: седалката, с която се записва мястото (Save). Старата, ако главата е още при нея (рецентрирал е и после е
// нагласил); иначе тя е от друго сядане и главата сега е по-вярна.
inline SeatFrame SeatForSave(const SeatFrame& seat, bool valid, const Pose& head) {
  float dp = 0, dr = 0;
  const SeatFrame here = SeatFromHead(head);
  PoseDelta(SeatPose(here), SeatPose(seat), &dp, &dr);
  return valid && dp <= 0.10f && dr <= 10.0f ? seat : here;
}

// 29.12: кой малък скок (SpaceWatch::step) е нулиране. Само по събитието не стига: в лога на iRacing при зареждане
// обикновеното движение на главата мина за скокове и воланът се завъртя с 20°. Нулирането слага началото при главата
// (в лога: до 1 см и 1° след него), идва до ~40 ms от събитието и е едно на събитие.
struct ResetSteps {
  double before_s = 0.10, after_s = 0.05;
  double event_at = -1e9, step_at = -1e9;
  Pose pending{};

  static bool AtOrigin(const Pose& head) {
    const SeatFrame h = SeatFromHead(head);
    return std::sqrt(h.p.x * h.p.x + h.p.z * h.p.z) <= 0.02f && std::fabs(h.yaw_deg) <= 3.0f;
  }
  bool OnStep(double now, const Pose& head, const Pose& shift, Pose* apply) {
    if (!AtOrigin(head)) return false;
    if (now - event_at <= after_s) {
      event_at = -1e9;
      *apply = shift;
      return true;
    }
    pending = shift;
    step_at = now;
    return false;
  }
  bool OnEvent(double now, Pose* apply) {
    if (now - step_at <= before_s) {
      step_at = event_at = -1e9;
      *apply = pending;
      return true;
    }
    event_at = now;
    return false;
  }
};

inline std::string FormatSeat(const SeatFrame& s) {
  char buf[96];
  std::snprintf(buf, sizeof(buf), "position %.5f %.5f %.5f\nyaw %.3f\n", s.p.x, s.p.y, s.p.z, s.yaw_deg);
  return IniText("seat", buf);
}

inline bool ParseSeat(const std::string& text, SeatFrame* out) {
  SeatFrame s;
  std::string lines, key;
  if (!IniLines(text, "seat", &lines)) return false;
  std::istringstream in(lines);
  bool pos = false, yaw = false;
  while (in >> key) {
    if (key == "position") pos = static_cast<bool>(in >> s.p.x >> s.p.y >> s.p.z);
    else if (key == "yaw") yaw = static_cast<bool>(in >> s.yaw_deg);
    else { std::string rest; std::getline(in, rest); continue; }  // непознат ключ
    if (!in) return false;
  }
  if (!pos || !yaw) return false;
  *out = s;
  return true;
}

}  // namespace pracing
