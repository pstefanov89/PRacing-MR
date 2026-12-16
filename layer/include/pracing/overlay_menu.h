// 14.12: overlay в играта: настройка на волана и ръцете от мястото за каране, с очилата на главата.
// 15.12: „Model height“ махнато (не помагаше: ръбът на волана пасваше, разликите бяха при главината); вместо него
// мащаб на целия модел (рязане по дълбочина: не, потребителят иска бързото закрепване да се вижда). Таб Panel: къде е
// панелът (беше твърде близо и тъмен): разстояние (стерео), място, размер, непрозрачност; overlay.txt.
// 15.12 (потребителят): Save / Load last saved за позата на волана; Recenter (като бутона от волана) остава;
// Reset (обратно в началната позиция) само тук, не на клавиш. Ctrl+Enter натиска бутона на реда.
// Отваря се с действие (Ctrl+F12 по подразбиране, bindings.txt); Ctrl+стрелки: нагоре/надолу избира ред,
// наляво/надясно сменя стойността (Shift: по-фино) или натиска бутона на реда. Най-горният ред са табовете
// (Wheel, Hands; по-късно и другите обекти от Studio -> Cockpit). Само логиката и текстът на редовете: рисува се
// в слоя (overlay_draw), тук е без OpenXR/D3D/Windows зависимост и се тества в test_layer.cpp.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>
#include <vector>

#include "pracing/wheel_pose.h"

namespace pracing {

// Мащабът на модела (WheelPlacement::scale): по-малък = истинският волан се реже по ръба, но около него не се
// вижда стаята (15.12, потребителят предпочита така)
constexpr float kMinWheelScale = 0.80f, kMaxWheelScale = 1.10f;

// Панелът на overlay-а: закачен към главата, на разстояние (двете очи го виждат различно: стерео). x, y: центърът в
// тангенти от погледа напред (+ = надясно/нагоре); size: половин ширина в тангенти; opacity 0..1.
struct PanelPlace {
  float x = 0.0f, y = 0.08f;
  float distance_m = 1.2f;
  float size = 0.30f;
  float opacity = 0.85f;
  float timeout_s = 15.0f;  // 15.12: затваря се сам след толкова секунди без клавиш; 0 = никога
};
constexpr float kMinPanelXY = -0.6f, kMaxPanelXY = 0.6f;
constexpr float kMinPanelDistM = 0.5f, kMaxPanelDistM = 3.0f;
constexpr float kMinPanelSize = 0.15f, kMaxPanelSize = 0.50f;
constexpr float kMinPanelOpacity = 0.30f, kMaxPanelOpacity = 1.0f;
constexpr float kMinOverlayTimeoutS = 5.0f, kMaxOverlayTimeoutS = 60.0f;

inline PanelPlace ClampPanel(PanelPlace p) {
  p.x = std::clamp(p.x, kMinPanelXY, kMaxPanelXY);
  p.y = std::clamp(p.y, kMinPanelXY, kMaxPanelXY);
  p.distance_m = std::clamp(p.distance_m, kMinPanelDistM, kMaxPanelDistM);
  p.size = std::clamp(p.size, kMinPanelSize, kMaxPanelSize);
  p.opacity = std::clamp(p.opacity, kMinPanelOpacity, kMaxPanelOpacity);
  p.timeout_s = p.timeout_s < kMinOverlayTimeoutS ? 0.0f : std::min(p.timeout_s, kMaxOverlayTimeoutS);
  return p;
}

// overlay.txt (%LOCALAPPDATA%\PRacing-MR): пише се от overlay-а; липсващ ред = по подразбиране
inline std::string FormatPanelPlace(const PanelPlace& p) {
  char b[240];
  std::snprintf(b, sizeof(b), "pracing-overlay 1\nx %.3f\ny %.3f\ndistance %.2f\nsize %.3f\nopacity %.2f\ntimeout %.0f\n",
                p.x, p.y, p.distance_m, p.size, p.opacity, p.timeout_s);
  return b;
}
inline bool ParsePanelPlace(const std::string& text, PanelPlace* out) {
  std::istringstream in(text);
  std::string magic, key;
  int version = 0;
  if (!(in >> magic >> version) || magic != "pracing-overlay" || version != 1) return false;
  PanelPlace p;
  float v = 0;
  while (in >> key >> v) {
    if (!std::isfinite(v)) return false;
    if (key == "x") p.x = v;
    else if (key == "y") p.y = v;
    else if (key == "distance") p.distance_m = v;
    else if (key == "size") p.size = v;
    else if (key == "timeout") p.timeout_s = v;
    else if (key == "opacity") p.opacity = v;  // непознат ключ: пропуска се (по-нова версия)
  }
  if (!in.eof()) return false;
  *out = ClampPanel(p);
  return true;
}

// Центърът на панела в тангентите на едно око. eye: окото спрямо средата между очите, в рамката на главата
// (x надясно, y нагоре, z назад; лявото око ~ (-0.032, 0, 0)). Панелът е на distance_m напред.
inline void PanelEyeCenter(const PanelPlace& p, float eye_x, float eye_y, float eye_z, float* tx, float* ty) {
  const float d = p.distance_m, depth = d + eye_z;
  *tx = (p.x * d - eye_x) / depth;
  *ty = (p.y * d - eye_y) / depth;
}

// Какво мени overlay-ът: живото състояние на слоя (указателите са задължителни)
struct OverlayTarget {
  WheelPlacement* wheel = nullptr;
  bool placed = false;  // без поставен волан местенето не прави нищо
  bool* wheel_visible = nullptr;
  bool* hands_visible = nullptr;
  int* hand_mode = nullptr;  // 0 истинските ръце (ключ), 1 силует (HandMode в hand_mesh.h)
  float* hand_margin_m = nullptr;
  float min_margin_m = -0.01f, max_margin_m = 0.02f;
  PanelPlace* panel = nullptr;
  bool has_saved = false;  // има записана поза (Save): Load я връща
};

// Натиснатото в този кадър (с повторение при задържане, вж. RepeatKey в слоя)
struct OverlayKeys {
  bool up = false, down = false, left = false, right = false;
  bool select = false;  // Ctrl+Enter: натиска бутона / превключва
  bool fine = false;    // Shift
  bool Any() const { return up || down || left || right || select; }
};

// Резултат от Apply (битове)
enum OverlayChange : unsigned {
  kOvNone = 0,
  kOvPose = 1,        // позата на волана (и височината) е сменена: да се запише
  kOvHands = 2,       // видът/запасът на ръцете: да се запише и приложи
  kOvRecenter = 4,    // „Recenter“: воланът при седалката
  kOvPlaceFront = 8,  // „Put it in front of me“: воланът наново пред главата
  kOvShown = 16,      // показан/скрит волан или ръце
  kOvPanel = 32,      // мястото/видът на панела: да се запише
  kOvSave = 64,       // „Save“: текущата поза -> записаната
  kOvLoad = 128,      // „Load last saved“: записаната поза -> текущата
};

enum class OvRow {
  kTabs,
  kShowWheel, kSide, kHeight, kDistance, kTilt, kTurn, kWheelScale, kSave, kLoad, kRecenter, kPlaceFront,
  kShowHands, kHandLook, kHandMargin,
  kPanelSide, kPanelHeight, kPanelDistance, kPanelSize, kPanelOpacity, kPanelTimeout,
};

struct OverlayLine {
  std::string label, value;
  bool selected = false;
  bool button = false;  // ред-бутон: стрелка наляво/надясно го натиска
};

class OverlayMenu {
 public:
  enum Tab { kTabWheel, kTabHands, kTabPanel, kTabCount };

  bool open = false;
  int tab = kTabWheel;
  int row = 1;  // индекс в Rows(); 0 = табовете

  static const char* TabName(int t) { return t == kTabHands ? "Hands" : t == kTabPanel ? "Panel" : "Wheel"; }

  void Open() {
    open = true;
    moved_[0] = moved_[1] = moved_[2] = 0;
    row = std::min(row, static_cast<int>(Rows().size()) - 1);
  }
  void Close() { open = false; }
  void Toggle() { open ? Close() : Open(); }

  std::vector<OvRow> Rows() const {
    if (tab == kTabHands) return {OvRow::kTabs, OvRow::kShowHands, OvRow::kHandLook, OvRow::kHandMargin};
    if (tab == kTabPanel)
      return {OvRow::kTabs,      OvRow::kPanelSide, OvRow::kPanelHeight, OvRow::kPanelDistance,
              OvRow::kPanelSize, OvRow::kPanelOpacity, OvRow::kPanelTimeout};
    return {OvRow::kTabs,       OvRow::kShowWheel,   OvRow::kSide,     OvRow::kHeight,    OvRow::kDistance,
            OvRow::kTilt,       OvRow::kTurn,        OvRow::kWheelScale, OvRow::kSave,  OvRow::kLoad,
            OvRow::kRecenter,   OvRow::kPlaceFront};
  }
  OvRow Current() const { return Rows()[row]; }

  // Стъпки: мм/градуси/проценти; Shift = по-фино (като клавишите досега)
  static float StepM(bool fine) { return fine ? 0.001f : 0.005f; }
  static float StepDeg(bool fine) { return fine ? 0.2f : 1.0f; }
  static float StepScale(bool fine) { return fine ? 0.002f : 0.01f; }
  static float StepMargin(bool fine) { return fine ? 0.0005f : 0.001f; }

  unsigned Apply(const OverlayKeys& k, OverlayTarget& t) {
    if (!open) return kOvNone;
    const int n = static_cast<int>(Rows().size());
    if (k.up) row = (row + n - 1) % n;
    if (k.down) row = (row + 1) % n;
    int dir = (k.right ? 1 : 0) - (k.left ? 1 : 0);
    if (!dir && k.select) {  // Enter: бутоните и превключвателите (вкл./изкл., вид), не числата
      const OvRow r = Current();
      if (r == OvRow::kShowWheel || r == OvRow::kShowHands || r == OvRow::kHandLook || r == OvRow::kSave ||
          r == OvRow::kLoad || r == OvRow::kRecenter || r == OvRow::kPlaceFront)
        dir = 1;
    }
    if (!dir) return kOvNone;
    WheelPlacement& w = *t.wheel;
    const float m = StepM(k.fine) * dir, deg = StepDeg(k.fine) * dir;
    switch (Current()) {
      case OvRow::kTabs:
        tab = (tab + kTabCount + dir) % kTabCount;
        return kOvNone;
      case OvRow::kShowWheel:
        *t.wheel_visible = !*t.wheel_visible;
        return kOvShown;
      case OvRow::kSide:
      case OvRow::kHeight:
      case OvRow::kDistance: {
        if (!t.placed) return kOvNone;
        const int axis = Current() == OvRow::kSide ? 0 : Current() == OvRow::kHeight ? 1 : 2;
        MoveWheel(w, axis == 0 ? m : 0, axis == 1 ? m : 0, axis == 2 ? -m : 0);  // надясно = по-далеч
        moved_[axis] += m;
        return kOvPose;
      }
      case OvRow::kTilt:
        if (!t.placed) return kOvNone;
        w.pitch_deg += deg;
        return kOvPose;
      case OvRow::kTurn:
        if (!t.placed) return kOvNone;
        w.yaw_deg -= deg;  // надясно = завърта надясно (като „Turn right“ досега)
        return kOvPose;
      case OvRow::kWheelScale:
        w.scale = std::clamp(w.scale + StepScale(k.fine) * dir, kMinWheelScale, kMaxWheelScale);
        return kOvPose;
      case OvRow::kSave:
        return t.placed ? kOvSave : kOvNone;
      case OvRow::kLoad:
        return t.has_saved ? kOvLoad : kOvNone;
      case OvRow::kRecenter:
        return kOvRecenter;
      case OvRow::kPlaceFront:
        return kOvPlaceFront;
      case OvRow::kShowHands:
        *t.hands_visible = !*t.hands_visible;
        return kOvShown;
      case OvRow::kHandLook:
        *t.hand_mode = *t.hand_mode == 1 ? 0 : 1;
        return kOvHands;
      case OvRow::kHandMargin:
        *t.hand_margin_m =
            std::clamp(*t.hand_margin_m + StepMargin(k.fine) * dir, t.min_margin_m, t.max_margin_m);
        return kOvHands;
      case OvRow::kPanelSide:
      case OvRow::kPanelHeight:
      case OvRow::kPanelDistance:
      case OvRow::kPanelSize:
      case OvRow::kPanelOpacity:
      case OvRow::kPanelTimeout: {
        PanelPlace& p = *t.panel;
        const float f = k.fine ? 0.2f : 1.0f;
        switch (Current()) {
          case OvRow::kPanelSide: p.x += 0.02f * f * dir; break;
          case OvRow::kPanelHeight: p.y += 0.02f * f * dir; break;
          case OvRow::kPanelDistance: p.distance_m += 0.1f * f * dir; break;
          case OvRow::kPanelSize: p.size += 0.01f * f * dir; break;
          case OvRow::kPanelTimeout:  // винаги по 5 s (и със Shift): под 5 s = Off
            p.timeout_s = (p.timeout_s <= 0 && dir > 0 ? kMinOverlayTimeoutS : p.timeout_s + 5.0f * dir);
            break;
          default: p.opacity += 0.05f * f * dir; break;
        }
        p = ClampPanel(p);
        return kOvPanel;
      }
    }
    return kOvNone;
  }

  // Табовете (с избрания) и редовете на текущия таб; текстът е UTF-8.
  std::vector<OverlayLine> Lines(const OverlayTarget& t) const {
    std::vector<OverlayLine> out;
    const std::vector<OvRow> rows = Rows();
    for (size_t i = 0; i < rows.size(); ++i) {
      OverlayLine l;
      l.selected = static_cast<int>(i) == row;
      const WheelPlacement& w = *t.wheel;
      switch (rows[i]) {
        case OvRow::kTabs: l.label = TabName(tab); break;
        case OvRow::kShowWheel: l = Line("Show the wheel", *t.wheel_visible ? "On" : "Off"); break;
        case OvRow::kSide: l = Line("Left / right", Mm(moved_[0])); break;
        case OvRow::kHeight: l = Line("Down / up", Mm(moved_[1])); break;
        case OvRow::kDistance: l = Line("Closer / farther", Mm(moved_[2])); break;
        case OvRow::kTilt: l = Line("Tilt", Deg(w.pitch_deg)); break;
        case OvRow::kTurn: l = Line("Turn", Deg(-w.yaw_deg)); break;
        case OvRow::kWheelScale: l = Line("Model size", Pct(w.scale)); break;
        case OvRow::kSave: l = Line("Save this position", "Save"), l.button = true; break;
        case OvRow::kLoad:
          l = Line("Last saved position", t.has_saved ? "Load" : "Nothing saved"), l.button = t.has_saved;
          break;
        case OvRow::kRecenter: l = Line("Recenter (like the wheel button)", "Recenter"), l.button = true; break;
        case OvRow::kPlaceFront: l = Line("Start position (in front of me)", "Reset"), l.button = true; break;
        case OvRow::kShowHands: l = Line("Show the hands", *t.hands_visible ? "On" : "Off"); break;
        case OvRow::kHandLook: l = Line("Look", *t.hand_mode == 1 ? "Silhouette" : "Real (camera)"); break;
        case OvRow::kHandMargin: l = Line("Margin around the hands", Mm(*t.hand_margin_m, false)); break;
        case OvRow::kPanelSide: l = Line("Left / right", Deg(std::atan(t.panel->x) * 57.2957795f)); break;
        case OvRow::kPanelHeight: l = Line("Down / up", Deg(std::atan(t.panel->y) * 57.2957795f)); break;
        case OvRow::kPanelDistance: l = Line("Distance", M(t.panel->distance_m)); break;
        case OvRow::kPanelSize: l = Line("Size", Deg(2 * std::atan(t.panel->size) * 57.2957795f) + " wide"); break;
        case OvRow::kPanelOpacity: l = Line("Opacity", Pct0(t.panel->opacity)); break;
        case OvRow::kPanelTimeout:
          l = Line("Close after", t.panel->timeout_s > 0 ? Secs(t.panel->timeout_s) : std::string("Off (never)"));
          break;
      }
      l.selected = static_cast<int>(i) == row;
      out.push_back(l);
    }
    return out;
  }

 private:
  float moved_[3] = {0, 0, 0};  // ляво/дясно, нагоре, по-далеч от отварянето насам (м), за показване

  static OverlayLine Line(const char* label, std::string value) {
    OverlayLine l;
    l.label = label;
    l.value = std::move(value);
    return l;
  }
  static std::string Secs(float s) {
    char b[24];
    std::snprintf(b, sizeof(b), "%.0f s", s);
    return b;
  }
  static std::string Mm(float m, bool sign = true) {
    char b[32];
    std::snprintf(b, sizeof(b), sign ? "%+.0f mm" : "%.1f mm", m * 1000.0f + 0.0f);
    if (sign && std::string(b) == "-0 mm") return "+0 mm";
    return b;
  }
  static std::string Deg(float d) {
    char b[32];
    std::snprintf(b, sizeof(b), "%.1f\xC2\xB0", d + 0.0f);  // UTF-8 знак за градус
    if (std::string(b) == "-0.0\xC2\xB0") return "0.0\xC2\xB0";
    return b;
  }
  static std::string Pct(float f) {
    char b[32];
    std::snprintf(b, sizeof(b), "%.1f %%", f * 100.0f);
    return b;
  }
  static std::string Pct0(float f) {
    char b[32];
    std::snprintf(b, sizeof(b), "%.0f %%", f * 100.0f);
    return b;
  }
  static std::string M(float m) {
    char b[32];
    std::snprintf(b, sizeof(b), "%.1f m", m);
    return b;
  }
};


// 15.12: overlay-ът се затваря сам, ако timeout_s секунди не е натиснат клавиш (0 = никога)
inline bool OverlayIdleExpired(double now_s, double last_key_s, float timeout_s) {
  return timeout_s > 0 && now_s - last_key_s >= timeout_s;
}
}  // namespace pracing
