// Действия на слоя в играта и клавишите им. Клавишите се четат от слоя (GetAsyncKeyState, работят и без Studio);
// бутоните от волана/бутон бокса ги чете Studio и праща кои действия са натиснати в ShmBlock::actions (бит = индекс).
// Файл %LOCALAPPDATA%\PRacing-MR\bindings.ini (пише го Studio; слоят го презарежда сам):
//   [bindings]
//   wheel_toggle = ctrl+alt+M
//   pause = none               (без клавиш; бутонът от Studio пак работи)
// Липсващо действие = клавишът по подразбиране. Shift не е част от клавиша: държан, прави стъпките по-фини.
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp. Огледало: studio/pracing_mr/bindings.py.
#pragma once
#include "pracing/ini.h"
#include <cctype>
#include <cstdint>
#include <cstdlib>
#include <sstream>
#include <string>

namespace pracing {

enum Action {
  kActWheelToggle,
  // 14.12: overlay в играта (overlay_menu.h) вместо клавишите за местене и „постави по ръцете“; menu_* работят само
  // при отворен overlay. Битовете в ShmBlock::actions са по този ред (Studio и слоят са от една версия).
  kActOverlay, kActMenuUp, kActMenuDown, kActMenuLeft, kActMenuRight,
  kActMenuSelect,  // 15.12: натиска бутона на реда (Save, Load, Recenter, ...)
  // 16.12: махнати reload, hands_margin_less/more, hands_mode (запасът и видът на ръцете са в overlay-а) и border
  // (черната рамка е автоматична: само където играта рисува по-тясно поле)
  kActHandsToggle, kActPause,
  kActRecenter,  // 10.12: воланът при седалката (seat.h)
  kActPerfToggle,  // 24.12: панелът с производителността (perf.h)
  kActShifterToggle,  // 26.12: скоростният лост (shifter.h); новите са само накрая: битовете на другите остават
  kActButtonBoxToggle,  // 27.12: бутон боксът (button_box.h)
  kActLegsToggle, kActLegsCompare,  // 27.12: отворът към краката (legs.h) и сравняването на седалките
  kActionCount
};
static_assert(kActionCount <= 32, "actions must fit ShmBlock::actions");

// Виртуални кодове на клавиши (като VK_* в Windows; тук без windows.h, за тестовете)
namespace vk {
constexpr int kPrior = 0x21, kNext = 0x22, kEnd = 0x23, kHome = 0x24, kLeft = 0x25, kUp = 0x26, kRight = 0x27,
              kDown = 0x28, kInsert = 0x2D, kDelete = 0x2E, kF1 = 0x70, kOem4 = 0xDB, kOem6 = 0xDD,
              kOem1 = 0xBA, kOemPlus = 0xBB, kOemComma = 0xBC, kOemMinus = 0xBD, kOemPeriod = 0xBE, kOem2 = 0xBF,
              kOem5 = 0xDC, kOem7 = 0xDE, kSpace = 0x20, kReturn = 0x0D;
}

struct KeyCombo {
  bool ctrl = false, alt = false;
  int key = 0;  // 0 = без клавиш
};

struct ActionInfo {
  const char* name;
  KeyCombo key;
};

inline const ActionInfo* ActionTable() {
  static const ActionInfo t[kActionCount] = {
      {"wheel_toggle", {true, true, 'M'}},
      {"overlay", {true, false, vk::kF1 + 11}},     {"menu_up", {true, false, vk::kUp}},
      {"menu_down", {true, false, vk::kDown}},      {"menu_left", {true, false, vk::kLeft}},
      {"menu_right", {true, false, vk::kRight}},     {"menu_select", {true, false, vk::kReturn}},
      {"hands_toggle", {true, true, 'H'}},          {"pause", {true, true, 'P'}},
      {"recenter", {true, true, vk::kSpace}},       {"perf_toggle", {true, true, 'F'}},
      {"shifter_toggle", {true, true, 'G'}},        {"buttonbox_toggle", {true, true, 'B'}},
      {"legs_toggle", {true, true, 'L'}},           {"legs_compare", {true, true, 'C'}},
  };
  return t;
}

// Имена на клавишите (същите в Python и в Studio)
inline std::string KeyName(int key) {
  if ((key >= 'A' && key <= 'Z') || (key >= '0' && key <= '9')) return std::string(1, static_cast<char>(key));
  if (key >= vk::kF1 && key < vk::kF1 + 12) return "F" + std::to_string(key - vk::kF1 + 1);
  switch (key) {
    case vk::kLeft: return "Left";
    case vk::kRight: return "Right";
    case vk::kUp: return "Up";
    case vk::kDown: return "Down";
    case vk::kPrior: return "PageUp";
    case vk::kNext: return "PageDown";
    case vk::kHome: return "Home";
    case vk::kEnd: return "End";
    case vk::kInsert: return "Insert";
    case vk::kDelete: return "Delete";
    case vk::kSpace: return "Space";
    case vk::kReturn: return "Enter";
    case vk::kOem4: return "[";
    case vk::kOem6: return "]";
    case vk::kOem1: return ";";
    case vk::kOem7: return "'";
    case vk::kOem5: return "\\";
    case vk::kOemComma: return ",";
    case vk::kOemPeriod: return ".";
    case vk::kOem2: return "/";
    case vk::kOemMinus: return "-";
    case vk::kOemPlus: return "=";
  }
  return "";
}

inline int KeyFromName(const std::string& n) {
  if (n.size() == 1) {
    char c = static_cast<char>(std::toupper(static_cast<unsigned char>(n[0])));
    if ((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) return c;
  }
  if (n.size() >= 2 && (n[0] == 'F' || n[0] == 'f')) {
    int k = std::atoi(n.c_str() + 1);
    if (k >= 1 && k <= 12 && n.find_first_not_of("0123456789", 1) == std::string::npos) return vk::kF1 + k - 1;
  }
  for (int key = 1; key < 256; ++key)
    if (KeyName(key) == n) return key;
  return 0;
}

inline std::string FormatCombo(const KeyCombo& c) {
  if (!c.key) return "none";
  return std::string(c.ctrl ? "ctrl+" : "") + (c.alt ? "alt+" : "") + KeyName(c.key);
}

inline bool ParseCombo(const std::string& text, KeyCombo* out) {
  if (text == "none") {
    *out = KeyCombo{};
    return true;
  }
  KeyCombo c;
  std::string rest = text;
  for (;;) {
    if (rest.rfind("ctrl+", 0) == 0) c.ctrl = true, rest = rest.substr(5);
    else if (rest.rfind("alt+", 0) == 0) c.alt = true, rest = rest.substr(4);
    else break;
  }
  c.key = KeyFromName(rest);
  if (!c.key) return false;
  *out = c;
  return true;
}

// 29.12 (потребителят): отваря overlay-а с Ctrl+F9 (клавишът му е F9), държи Ctrl и стрелките не работят, докато не
// го пусне и натисне пак: след F9 Windows казва, че Ctrl е пуснат. Отворен с Ctrl = Ctrl се брои за натиснат до
// следващото му истинско натискане или до затварянето.
struct CtrlLatch {
  bool latched = false, down = false;
  double down_at = -1e9;
  void Update(double now, bool ctrl) {
    if (ctrl && !down) latched = false;
    down = ctrl;
    if (ctrl) down_at = now;
  }
  void Opened(double now) { latched = now - down_at <= 0.5; }
  void Closed() { latched = false; }
};

struct Bindings {
  KeyCombo keys[kActionCount];
  Bindings() {
    for (int i = 0; i < kActionCount; ++i) keys[i] = ActionTable()[i].key;
  }
};

inline std::string FormatBindings(const Bindings& b) {
  std::string s;
  for (int i = 0; i < kActionCount; ++i) s += std::string(ActionTable()[i].name) + " " + FormatCombo(b.keys[i]) + "\n";
  return IniText("bindings", s);
}

// Непознатите действия се пропускат (по-нов Studio); счупен клавиш = невалиден файл (out не се пипа).
inline bool ParseBindings(const std::string& text, Bindings* out) {
  std::string lines, name, combo;
  if (!IniLines(text, "bindings", &lines)) return false;
  std::istringstream in(lines);
  Bindings b;  // липсващите остават по подразбиране
  while (in >> name) {
    if (!(in >> combo)) return false;
    KeyCombo c;
    if (!ParseCombo(combo, &c)) return false;
    for (int i = 0; i < kActionCount; ++i)
      if (name == ActionTable()[i].name) b.keys[i] = c;
  }
  *out = b;
  return true;
}

}  // namespace pracing
