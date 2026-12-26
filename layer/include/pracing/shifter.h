// 26.12: скоростен лост с кулиса (H): кутия + лост, изрязани в цвета на ключа като волана.
// Мястото му е спрямо волана (позицията и завъртането му наляво/надясно, без наклона): рецентрирането, нулирането на
// пространството и всяко друго местене на волана носят и лоста. Лостът се накланя към включената предавка (Studio я
// чете от бутоните на лоста, ShmBlock::gear), иначе изрезката стои до истинската топка.
// Моделите: shifter.obj (кутията; началото е средата на горната плоча, x надясно, y нагоре, z към пилота) и
// shifter_lever.obj (в същите оси, лостът прав). Без Studio не се вижда, както воланът.
// Файл %LOCALAPPDATA%\PRacing-MR\shifter.ini (мести го overlay-ът, другото е от Studio):
//   [shifter]
//   position = 0.36 -0.14 0.02   (метри спрямо волана: надясно, нагоре, към пилота)
//   yaw = 0                      (градуси; + = наляво, както при волана)
//   pitch = 0                    (+ = горният край към пилота)
//   scale = 1
//   reverse = right              (къде е задната: left = горе вляво, right = долу вдясно)
//   travel_mm = 18               (колко се мести лостът напред/назад при плочата)
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp. Огледало: studio/pracing_mr/shifter.py.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>

#include "pracing/ini.h"
#include "pracing/wheel_pose.h"

namespace pracing {

constexpr int kGearNeutral = 0, kGearReverse = 7;  // 1..6 = предавките
constexpr float kShifterPivotM = 0.076f;           // оста на лоста е толкова под горната плоча
constexpr float kShifterGateM = 0.0163f;           // между два канала на кулисата
constexpr float kMinShifterTravelM = 0.0f, kMaxShifterTravelM = 0.05f;
constexpr float kMinShifterScale = 0.5f, kMaxShifterScale = 2.0f;

struct ShifterSettings {
  Vec3 p{0.36f, -0.14f, 0.02f};
  float yaw_deg = 0, pitch_deg = 0;
  float scale = 1.0f;
  bool reverse_right = true;
  float travel_m = 0.018f;
};

inline ShifterSettings ClampShifter(ShifterSettings s) {
  for (float* v : {&s.p.x, &s.p.y, &s.p.z}) *v = std::clamp(*v, -1.5f, 1.5f);
  s.pitch_deg = std::clamp(s.pitch_deg, -90.0f, 90.0f);
  s.yaw_deg = std::clamp(s.yaw_deg, -180.0f, 180.0f);
  s.scale = std::clamp(s.scale, kMinShifterScale, kMaxShifterScale);
  s.travel_m = std::clamp(s.travel_m, kMinShifterTravelM, kMaxShifterTravelM);
  return s;
}

// Кутията в стаята.
inline Pose ShifterPose(const WheelPlacement& wheel, const ShifterSettings& s) {
  const Quat q = QuatMul(QuatAxisAngle({0, 1, 0}, s.yaw_deg * kDegToRad), QuatAxisAngle({1, 0, 0}, s.pitch_deg * kDegToRad));
  return ComposePose({YawQuat(wheel), wheel.p}, {q, s.p});
}

// 26.12 (потребителят): мести се само воланът: другото остава, където е в стаята (мястото му спрямо волана се мени).
inline void KeepInRoom(const WheelPlacement& before, const WheelPlacement& after, ShifterSettings* s) {
  const Vec3 room = ShifterPose(before, *s).p;
  s->p = Rotate(QuatConj(YawQuat(after)), Sub(room, after.p));
  s->yaw_deg = std::remainder(s->yaw_deg + before.yaw_deg - after.yaw_deg, 360.0f);
}

// Каналът (ляво/дясно) и посоката (напред = -z) на предавката. Четири канала: задната е в крайния ляв или десен.
struct GearSlot {
  float x = 0, z = 0;  // при горната плоча, метри
};
inline GearSlot SlotOf(int gear, const ShifterSettings& s) {
  if (gear < 1 || gear > kGearReverse) return {};
  const int column = gear == kGearReverse ? (s.reverse_right ? 3 : 0) : (gear - 1) / 2 + (s.reverse_right ? 0 : 1);
  const bool forward = gear == kGearReverse ? !s.reverse_right : gear % 2 == 1;
  return {(static_cast<float>(column) - 1.5f) * kShifterGateM, forward ? -s.travel_m : s.travel_m};
}

// Лостът спрямо кутията. Без предавка: в средата на канала на последната (last), както остава истинският.
inline Pose LeverPose(int gear, int last, const ShifterSettings& s) {
  GearSlot g = SlotOf(gear == kGearNeutral ? last : gear, s);
  if (gear == kGearNeutral) g.z = 0;
  const float len = std::sqrt(g.x * g.x + g.z * g.z + kShifterPivotM * kShifterPivotM);
  // от {0, 1, 0} към посоката на лоста: q = (up x dir, 1 + up . dir), нормиран
  const Vec3 d{g.x / len, kShifterPivotM / len, g.z / len};
  Quat q{d.z, 0, -d.x, 1 + d.y};
  const float n = std::sqrt(q.x * q.x + q.z * q.z + q.w * q.w);
  q = {q.x / n, 0, q.z / n, q.w / n};
  const Vec3 pivot{0, -kShifterPivotM, 0};
  return {q, Sub(pivot, Rotate(q, pivot))};
}

inline std::string FormatShifter(const ShifterSettings& s) {
  char buf[256];
  std::snprintf(buf, sizeof(buf), "position %.5f %.5f %.5f\nyaw %.3f\npitch %.3f\nscale %.4f\nreverse %s\ntravel_mm %.1f\n",
                s.p.x, s.p.y, s.p.z, s.yaw_deg, s.pitch_deg, s.scale, s.reverse_right ? "right" : "left",
                s.travel_m * 1000.0f);
  return IniText("shifter", buf);
}

// Липсващите ключове остават по подразбиране; счупена стойност = невалиден файл (out не се пипа).
inline bool ParseShifter(const std::string& text, ShifterSettings* out) {
  std::string lines, key, word;
  if (!IniLines(text, "shifter", &lines)) return false;
  std::istringstream in(lines);
  ShifterSettings s;
  while (in >> key) {
    if (key == "position") in >> s.p.x >> s.p.y >> s.p.z;
    else if (key == "yaw") in >> s.yaw_deg;
    else if (key == "pitch") in >> s.pitch_deg;
    else if (key == "scale") in >> s.scale;
    else if (key == "travel_mm") {
      if (in >> s.travel_m) s.travel_m /= 1000.0f;
    } else if (key == "reverse") {
      if (!(in >> word) || (word != "left" && word != "right")) return false;
      s.reverse_right = word == "right";
    } else {
      std::string rest;
      std::getline(in, rest);
      continue;  // непознат ключ
    }
    if (!in) return false;
  }
  for (float v : {s.p.x, s.p.y, s.p.z, s.yaw_deg, s.pitch_deg, s.scale, s.travel_m})
    if (!std::isfinite(v)) return false;
  *out = ClampShifter(s);
  return true;
}

}  // namespace pracing
