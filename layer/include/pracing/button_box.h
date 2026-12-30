// 27.12 (потребителят): бутон бокс, изрязан в цвета на ключа като волана: един неподвижен модел (button_box.obj),
// закачен за волана както скоростният лост (rig_place.h). Началото на модела е средата му, лицето е към пилота (+z).
// Файл %LOCALAPPDATA%\PRacing-MR\button_box.ini, секция [button_box]: position, yaw, pitch, scale (мести го overlay-ът).
//   stretch = 1 1 1    (29.12: ширина, височина, дебелина спрямо файла: габаритите се мерят в играта, от overlay-а)
//   resizable = 0      (1 = проста кутия: само тогава overlay-ът показва габаритите; пише го Studio)
//   behind = 0         (1 = нещата от играта, които са пред бокса, го закриват; трябва играта да дава дълбочина)
// Огледало: studio/pracing_mr/buttonbox.py.
#pragma once
#include <sstream>
#include <string>

#include "pracing/ini.h"
#include "pracing/rig_place.h"

namespace pracing {

struct ButtonBoxPlace : RigPlace {
  ButtonBoxPlace() { p = {-0.34f, -0.06f, 0.0f}; }  // вляво: лостът обикновено е вдясно
  float stretch[3] = {1, 1, 1};
  bool resizable = false, behind = false;
};

constexpr float kMinStretch = 0.1f, kMaxStretch = 10.0f;

inline std::string FormatButtonBox(const ButtonBoxPlace& s) {
  char buf[120];
  std::snprintf(buf, sizeof(buf), "stretch %.4f %.4f %.4f\nresizable %d\nbehind %d\n", s.stretch[0], s.stretch[1],
                s.stretch[2], s.resizable ? 1 : 0, s.behind ? 1 : 0);
  return IniText("button_box", FormatRigPlace(s) + buf);
}

// Липсващите ключове остават по подразбиране, непознатите се пропускат; счупена стойност: out не се пипа.
inline bool ParseButtonBox(const std::string& text, ButtonBoxPlace* out) {
  std::string lines, key, rest;
  if (!IniLines(text, "button_box", &lines)) return false;
  std::istringstream in(lines);
  ButtonBoxPlace s;
  while (in >> key) {
    if (key == "stretch") in >> s.stretch[0] >> s.stretch[1] >> s.stretch[2];
    else if (key == "resizable") in >> s.resizable;
    else if (key == "behind") in >> s.behind;
    else if (!ReadRigPlace(key, in, &s)) {
      std::getline(in, rest);
      continue;
    }
    if (!in) return false;
  }
  if (!FiniteRigPlace(s)) return false;
  for (float& v : s.stretch) {
    if (!std::isfinite(v)) return false;
    v = std::clamp(v, kMinStretch, kMaxStretch);
  }
  ClampRigPlace(&s);
  *out = s;
  return true;
}

}  // namespace pracing
