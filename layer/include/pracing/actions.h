// Действия на слоя в играта и клавишите им. Клавишите се четат от слоя (GetAsyncKeyState, работят и без Studio);
// бутоните от волана/бутон бокса ги чете Studio и праща кои действия са натиснати в ShmBlock::actions (бит = индекс).
// Файл %LOCALAPPDATA%\PRacing-MR\bindings.txt (пише го Studio; слоят го презарежда сам):
//   pracing-bindings 1
//   wheel_toggle ctrl+alt+M
//   move_left ctrl+alt+Left
//   pause none                 (без клавиш; бутонът от Studio пак работи)
// Липсващо действие = клавишът по подразбиране. Shift не е част от клавиша: държан, прави стъпките по-фини.
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp. Огледало: studio/pracing_mr/bindings.py.
#pragma once
#include <cctype>
#include <cstdint>
#include <cstdlib>
#include <sstream>
#include <string>

namespace pracing {

enum Action {
  kActWheelToggle, kActWheelPlace,
  kActMoveLeft, kActMoveRight, kActMoveUp, kActMoveDown, kActMoveToward, kActMoveAway,
  kActTiltUp, kActTiltDown, kActYawLeft, kActYawRight,
  kActReload, kActHandsToggle, kActHandsMarginLess, kActHandsMarginMore, kActHandsMode,
  kActPause, kActBorder,
  kActRecenter,  // 10.12: воланът при седалката (seat.h); накрая, за да не се местят битовете на старите
  kActionCount
};
static_assert(kActionCount <= 32, "actions must fit ShmBlock::actions");

// Виртуални кодове на клавиши (като VK_* в Windows; тук без windows.h, за тестовете)
namespace vk {
constexpr int kPrior = 0x21, kNext = 0x22, kEnd = 0x23, kHome = 0x24, kLeft = 0x25, kUp = 0x26, kRight = 0x27,
              kDown = 0x28, kInsert = 0x2D, kDelete = 0x2E, kF1 = 0x70, kOem4 = 0xDB, kOem6 = 0xDD,
              kOem1 = 0xBA, kOemPlus = 0xBB, kOemComma = 0xBC, kOemMinus = 0xBD, kOemPeriod = 0xBE, kOem2 = 0xBF,
              kOem5 = 0xDC, kOem7 = 0xDE, kSpace = 0x20;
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
      {"wheel_toggle", {true, true, 'M'}},          {"wheel_place", {true, true, 'C'}},
      {"move_left", {true, true, vk::kLeft}},        {"move_right", {true, true, vk::kRight}},
      {"move_up", {true, true, vk::kUp}},            {"move_down", {true, true, vk::kDown}},
      {"move_toward", {true, true, vk::kPrior}},     {"move_away", {true, true, vk::kNext}},
      {"tilt_up", {true, true, vk::kHome}},          {"tilt_down", {true, true, vk::kEnd}},
      {"yaw_left", {true, true, vk::kInsert}},       {"yaw_right", {true, true, vk::kDelete}},
      {"reload", {true, true, 'R'}},                 {"hands_toggle", {true, true, 'H'}},
      {"hands_margin_less", {true, true, vk::kOem4}}, {"hands_margin_more", {true, true, vk::kOem6}},
      {"hands_mode", {true, true, 'V'}},             {"pause", {true, true, 'P'}},
      {"border", {true, true, 'B'}},               {"recenter", {true, true, vk::kSpace}},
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

struct Bindings {
  KeyCombo keys[kActionCount];
  Bindings() {
    for (int i = 0; i < kActionCount; ++i) keys[i] = ActionTable()[i].key;
  }
};

inline std::string FormatBindings(const Bindings& b) {
  std::string s = "pracing-bindings 1\n";
  for (int i = 0; i < kActionCount; ++i) s += std::string(ActionTable()[i].name) + " " + FormatCombo(b.keys[i]) + "\n";
  return s;
}

// Непознатите действия се пропускат (по-нов Studio); счупен клавиш = невалиден файл (out не се пипа).
inline bool ParseBindings(const std::string& text, Bindings* out) {
  std::istringstream in(text);
  std::string magic, name, combo;
  int version = 0;
  if (!(in >> magic >> version) || magic != "pracing-bindings" || version != 1) return false;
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
