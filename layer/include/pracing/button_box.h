// 27.12 (потребителят): бутон бокс, изрязан в цвета на ключа като волана: един неподвижен модел (button_box.obj),
// закачен за волана както скоростният лост (rig_place.h). Началото на модела е средата му, лицето е към пилота (+z).
// Файл %LOCALAPPDATA%\PRacing-MR\button_box.ini, секция [button_box]: position, yaw, pitch, scale (мести го overlay-ът).
// Огледало: studio/pracing_mr/buttonbox.py.
#pragma once
#include <sstream>
#include <string>

#include "pracing/ini.h"
#include "pracing/rig_place.h"

namespace pracing {

struct ButtonBoxPlace : RigPlace {
  ButtonBoxPlace() { p = {-0.34f, -0.06f, 0.0f}; }  // вляво: лостът обикновено е вдясно
};

inline std::string FormatButtonBox(const ButtonBoxPlace& s) { return IniText("button_box", FormatRigPlace(s)); }

// Липсващите ключове остават по подразбиране, непознатите се пропускат; счупена стойност: out не се пипа.
inline bool ParseButtonBox(const std::string& text, ButtonBoxPlace* out) {
  std::string lines, key, rest;
  if (!IniLines(text, "button_box", &lines)) return false;
  std::istringstream in(lines);
  ButtonBoxPlace s;
  while (in >> key) {
    if (!ReadRigPlace(key, in, &s)) std::getline(in, rest);
    else if (!in) return false;
  }
  if (!FiniteRigPlace(s)) return false;
  ClampRigPlace(&s);
  *out = s;
  return true;
}

}  // namespace pracing
