// 27.12 (потребителят): „като махна ръцете се вижда празната седалка... да виждам себе си, крака, педалите, но не
// директно, все едно таблото на колата да закрива педалите“. Отвор към стаята с формата на мястото за краката в кола.
//
// Отворът е повърхност в цвета на ключа. Краят ѝ отпред е долният ръб на таблото: над него погледът минава извън
// повърхността (вижда се таблото на играта), под него - през нея (истинските крака и педали). Затова педалите се
// скриват и показват с движението на главата като в кола, без отделен закриващ предмет. От ръба повърхността слиза до
// праговете (sides_m под ръба), върви по седалката към пилота (back_m) и се качва зад него като облегалка.
//
// Compare: ивици от предно-заден ход, редуват се стаята и играта, за да се види съвпада ли седалката на играта с
// истинската. Смесване няма как (Virtual Desktop показва стаята само на плътния цвят). Таблото тогава не закрива.
//
// Мястото е на средата на ръба на таблото спрямо волана (rig_place.h). Файл %LOCALAPPDATA%\PRacing-MR\legs.ini,
// секция [legs]: position, yaw, pitch, scale + width, sides, back (метри). Compare не се записва: при ново пускане
// на играта е изключен. Без OpenXR/D3D зависимост: тества се в test_layer.cpp.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>
#include <vector>

#include "pracing/ini.h"
#include "pracing/rig_place.h"

namespace pracing {

struct LegsOpening : RigPlace {
  LegsOpening() { p = {0.0f, -0.20f, -0.10f}; }  // седнал: бедрата и коленете цели, педалите наполовина
  float width_m = 0.56f;
  float sides_m = 0.22f;  // колко под ръба на таблото са праговете (и седалката)
  float back_m = 0.85f;   // докъде към пилота
};

constexpr float kMinLegsWidth = 0.20f, kMaxLegsWidth = 1.20f;
constexpr float kMinLegsSides = 0.05f, kMaxLegsSides = 0.60f;
constexpr float kMinLegsBack = 0.25f, kMaxLegsBack = 1.20f;
constexpr int kLegsCompareCount = 4;  // 0 = изключено, после 25, 50, 75 % стая
constexpr float kLegsStripe = 0.04f;  // една ивица стая + една ивица игра

inline void ClampLegs(LegsOpening* s) {
  ClampRigPlace(s);
  s->width_m = std::clamp(s->width_m, kMinLegsWidth, kMaxLegsWidth);
  s->sides_m = std::clamp(s->sides_m, kMinLegsSides, kMaxLegsSides);
  s->back_m = std::clamp(s->back_m, kMinLegsBack, kMaxLegsBack);
}

inline std::string FormatLegs(const LegsOpening& s) {
  char b[100];
  std::snprintf(b, sizeof(b), "width %.4f\nsides %.4f\nback %.4f\n", s.width_m, s.sides_m, s.back_m);
  return IniText("legs", FormatRigPlace(s) + b);
}

// Липсващите ключове остават по подразбиране, непознатите се пропускат; счупена стойност: out не се пипа.
inline bool ParseLegs(const std::string& text, LegsOpening* out) {
  std::string lines, key, rest;
  if (!IniLines(text, "legs", &lines)) return false;
  std::istringstream in(lines);
  LegsOpening s;
  while (in >> key) {
    if (ReadRigPlace(key, in, &s)) {
    } else if (key == "width") in >> s.width_m;
    else if (key == "sides") in >> s.sides_m;
    else if (key == "back") in >> s.back_m;
    else {
      std::getline(in, rest);
      continue;
    }
    if (!in) return false;
  }
  if (!FiniteRigPlace(s) || !std::isfinite(s.width_m) || !std::isfinite(s.sides_m) || !std::isfinite(s.back_m)) return false;
  ClampLegs(&s);
  *out = s;
  return true;
}

// Триъгълниците на отвора; началото е средата на ръба на таблото, x надясно, y нагоре, z към пилота.
inline std::vector<Vec3> LegsMesh(const LegsOpening& s, int compare) {
  struct Point { float y, z, half; };
  std::vector<Point> line;  // от таблото назад, с половин ширина
  float half = s.width_m * 0.5f;
  const float slope_z = (std::min)(0.12f, s.back_m * 0.5f);
  if (compare) {  // таблото не закрива: напред до педалите, и малко по-широко, да се види ръбът на седалката
    half += 0.10f;
    line.push_back({0, -0.90f, half});
    line.push_back({0, 0, half});
  } else {  // заоблени ъгли при таблото
    const float r = (std::min)(0.08f, half * 0.5f), len = std::sqrt(slope_z * slope_z + s.sides_m * s.sides_m);
    const float corner = (std::min)(r, len);
    for (int i = 0; i <= 8; ++i) {
      const float d = corner * i / 8.0f, t = d / len, u = 1.0f - d / corner;
      line.push_back({-s.sides_m * t, slope_z * t, half - r * (1.0f - std::sqrt((std::max)(0.0f, 1.0f - u * u)))});
    }
  }
  line.push_back({-s.sides_m, slope_z, half});
  line.push_back({-s.sides_m, s.back_m, half});
  line.push_back({0.15f, s.back_m, half});

  std::vector<std::pair<float, float>> strips;  // ляв и десен край на всяка ивица
  if (compare) {
    const float room = kLegsStripe * compare / static_cast<float>(kLegsCompareCount);
    for (int i = static_cast<int>(std::floor(-half / kLegsStripe)); i * kLegsStripe < half; ++i) {
      const float a = (std::max)(i * kLegsStripe, -half), b = (std::min)(i * kLegsStripe + room, half);
      if (b > a) strips.push_back({a, b});
    }
  } else {
    strips.push_back({-half, half});
  }
  std::vector<Vec3> out;
  for (const auto& [a, b] : strips)
    for (size_t i = 0; i + 1 < line.size(); ++i) {
      const Point &p = line[i], &q = line[i + 1];
      const Vec3 v[4] = {{(std::max)(a, -p.half), p.y, p.z}, {(std::min)(b, p.half), p.y, p.z},
                         {(std::min)(b, q.half), q.y, q.z}, {(std::max)(a, -q.half), q.y, q.z}};
      for (int k : {0, 1, 2, 0, 2, 3}) out.push_back(v[k]);
    }
  return out;
}

}  // namespace pracing
