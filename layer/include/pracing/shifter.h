// 26.12: скоростен лост с кулиса (H): кутия + лост, изрязани в цвета на ключа като волана.
// Мястото му е спрямо волана (rig_place.h). Лостът се накланя към включената предавка (Studio я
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
//   gate_mm = 16.3               (между два канала на кулисата, наляво/надясно, пак при плочата)
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp. Огледало: studio/pracing_mr/shifter.py.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>

#include "pracing/ini.h"
#include "pracing/rig_place.h"

namespace pracing {

constexpr int kGearNeutral = 0, kGearReverse = 7;  // 1..6 = предавките
constexpr int kGearNone = 8;                       // 29.12: в Studio няма избран (или свързан) лост: моделът стои прав
constexpr float kShifterPivotM = 0.076f;           // оста на лоста е толкова под горната плоча
constexpr float kMinShifterTravelM = 0.0f, kMaxShifterTravelM = 0.05f, kMaxShifterGateM = 0.04f;

struct ShifterSettings : RigPlace {
  ShifterSettings() { p = {0.36f, -0.14f, 0.02f}; }
  bool reverse_right = true;
  float travel_m = 0.018f, gate_m = 0.0163f;
};

inline ShifterSettings ClampShifter(ShifterSettings s) {
  ClampRigPlace(&s);
  s.travel_m = std::clamp(s.travel_m, kMinShifterTravelM, kMaxShifterTravelM);
  s.gate_m = std::clamp(s.gate_m, 0.0f, kMaxShifterGateM);
  return s;
}

// Каналът (ляво/дясно) и посоката (напред = -z) на предавката. Четири канала: задната е в крайния ляв или десен.
struct GearSlot {
  float x = 0, z = 0;  // при горната плоча, метри
};
inline GearSlot SlotOf(int gear, const ShifterSettings& s) {
  if (gear < 1 || gear > kGearReverse) return {};
  const int column = gear == kGearReverse ? (s.reverse_right ? 3 : 0) : (gear - 1) / 2 + (s.reverse_right ? 0 : 1);
  const bool forward = gear == kGearReverse ? !s.reverse_right : gear % 2 == 1;
  return {(static_cast<float>(column) - 1.5f) * s.gate_m, forward ? -s.travel_m : s.travel_m};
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
  char buf[64];
  std::snprintf(buf, sizeof(buf), "reverse %s\ntravel_mm %.1f\ngate_mm %.1f\n", s.reverse_right ? "right" : "left", s.travel_m * 1000.0f,
                s.gate_m * 1000.0f);
  return IniText("shifter", FormatRigPlace(s) + buf);
}

// Липсващите ключове остават по подразбиране; счупена стойност = невалиден файл (out не се пипа).
inline bool ParseShifter(const std::string& text, ShifterSettings* out) {
  std::string lines, key, word;
  if (!IniLines(text, "shifter", &lines)) return false;
  std::istringstream in(lines);
  ShifterSettings s;
  while (in >> key) {
    if (ReadRigPlace(key, in, &s)) {
    } else if (key == "travel_mm") {
      if (in >> s.travel_m) s.travel_m /= 1000.0f;
    } else if (key == "gate_mm") {
      if (in >> s.gate_m) s.gate_m /= 1000.0f;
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
  if (!FiniteRigPlace(s) || !std::isfinite(s.travel_m) || !std::isfinite(s.gate_m)) return false;
  *out = ClampShifter(s);
  return true;
}

}  // namespace pracing
