// 14.12: overlay в играта: настройка на волана и ръцете от мястото за каране, с очилата на главата.
// 15.12: „Model height“ махнато (не помагаше: ръбът на волана пасваше, разликите бяха при главината); вместо него
// мащаб на целия модел (рязане по дълбочина: не, потребителят иска бързото закрепване да се вижда). Таб Panel: къде е
// панелът (беше твърде близо и тъмен): разстояние (стерео), място, размер, непрозрачност; overlay.ini.
// 15.12 (потребителят): Save / Load last saved за позата на волана; Recenter (като бутона от волана) остава;
// Reset (обратно в началната позиция) само тук, не на клавиш. Ctrl+Enter натиска бутона на реда.
// Отваря се с действие (Ctrl+F12 по подразбиране, bindings.ini); Ctrl+стрелки: нагоре/надолу избира ред,
// наляво/надясно сменя стойността (Shift: по-фино) или натиска бутона на реда. Най-горният ред са табовете
// (Wheel, Hands; по-късно и другите обекти от Studio -> Cockpit). Само логиката и текстът на редовете: рисува се
// в слоя (overlay_draw), тук е без OpenXR/D3D/Windows зависимост и се тества в test_layer.cpp.
// 17.12 (потребителят): таб View: намаленото поле (fov.ini, като в Studio: 50 % = цялата половина) с преглед
// (слоят рисува черно на новите граници, докато табът е отворен), резолюцията, която играта ще рисува, Save
// (пише fov.ini; важи след рестарт на играта, резолюцията се избира при старта) и Undo (обратно към текущото).
// 29.12 (потребителят: „closer и tilt работят наобратно“): надясно = по-близо и горният край назад (като наклона на
// истински волан), за волана и за панела с производителността. Числото расте надясно.
// 24.12 (потребителят): таб Stats: панелът с производителността (perf.h): вид, къде е закачен, място; таб Stats
// list: всеки ред поотделно. Двата таба пишат perf.ini.
#pragma once
#include "pracing/ini.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>
#include <vector>

#include "pracing/fov_crop.h"
#include "pracing/perf.h"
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

// overlay.ini ([overlay], %LOCALAPPDATA%\PRacing-MR): пише се от overlay-а; липсващ ред = по подразбиране
inline std::string FormatPanelPlace(const PanelPlace& p) {
  char b[240];
  std::snprintf(b, sizeof(b), "x %.3f\ny %.3f\ndistance %.2f\nsize %.3f\nopacity %.2f\ntimeout %.0f\n",
                p.x, p.y, p.distance_m, p.size, p.opacity, p.timeout_s);
  return IniText("overlay", b);
}
inline bool ParsePanelPlace(const std::string& text, PanelPlace* out) {
  std::string lines, key;
  if (!IniLines(text, "overlay", &lines)) return false;
  std::istringstream in(lines);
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
  float* hand_finger_m = nullptr;  // 16.12: дължина на пръстите (HandStyle::finger_m)
  float min_finger_m = -0.02f, max_finger_m = 0.01f;
  PanelPlace* panel = nullptr;
  PerfConfig* perf = nullptr;  // 24.12: панелът с производителността
  bool has_saved = false;  // има записана поза (Save): Load я връща
  // 17.12: таб View. fov_edit = прегледът (мени се тук), fov_running = с което играта е тръгнала, fov_file = какво
  // пише в fov.ini. Резолюцията на око (ширина, височина; 0 = още не се знае) я смята слоят.
  FovCrop* fov_edit = nullptr;
  const FovCrop* fov_running = nullptr;
  const FovCrop* fov_file = nullptr;
  uint32_t res_full[2] = {0, 0}, res_now[2] = {0, 0}, res_edit[2] = {0, 0};
};

// Еднакви ли са страните на две намалявания (цветът и прозорецът не се гледат: overlay-ът не ги мени).
inline bool SameCropSides(const FovCrop& a, const FovCrop& b) {
  return std::fabs(a.outer - b.outer) < 1e-4f && std::fabs(a.inner - b.inner) < 1e-4f &&
         std::fabs(a.up - b.up) < 1e-4f && std::fabs(a.down - b.down) < 1e-4f;
}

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
  kOvFov = 256,       // прегледът на полето е сменен (още не е записан)
  kOvPerf = 1024,     // настройка на панела с производителността: да се запише
  kOvPerfReset = 4096,  // 27.12: 1% low и изпуснатите отначало
  kOvPerfHere = 2048,  // „Put it where I look“
  kOvFovSave = 512,   // „Save“ в таб View: прегледът -> fov.ini (важи след рестарт)
};

enum class OvRow {
  kTabs,
  kShowWheel, kSide, kHeight, kDistance, kTilt, kTurn, kWheelScale, kSave, kLoad, kRecenter, kPlaceFront,
  kShowHands, kHandLook, kHandMargin, kHandFinger,
  kPanelSide, kPanelHeight, kPanelDistance, kPanelSize, kPanelOpacity, kPanelTimeout,
  kFovOuter, kFovInner, kFovTop, kFovBottom, kFovResolution, kFovSave, kFovUndo,
  kPerfOn, kPerfView, kPerfFixed, kPerfSide, kPerfUp, kPerfDistance, kPerfTilt, kPerfTurn, kPerfRoll, kPerfSize, kPerfOpacity, kPerfHere, kPerfOver, kPerfReset,
  kPerfItem,  // последен: kPerfItem + i е ред i от PerfItems() (таб Stats list)
};

struct OverlayLine {
  std::string label, value;
  bool selected = false;
  bool button = false;  // ред-бутон: стрелка наляво/надясно го натиска
};

class OverlayMenu {
 public:
  enum Tab { kTabWheel, kTabHands, kTabView, kTabPanel, kTabStats, kTabStatsList, kTabCount };

  bool open = false;
  int tab = kTabWheel;
  int row = 1;  // индекс в Rows(); 0 = табовете

  static const char* TabName(int t) {
    return t == kTabHands       ? "Hands"
           : t == kTabView      ? "View"
           : t == kTabPanel     ? "Panel"
           : t == kTabStats     ? "Stats"
           : t == kTabStatsList ? "Stats list"
                                : "Wheel";
  }

  void Open() {
    open = true;
    moved_[0] = moved_[1] = moved_[2] = 0;
    row = std::min(row, static_cast<int>(Rows().size()) - 1);
  }
  void Close() { open = false; }
  void Toggle() { open ? Close() : Open(); }

  std::vector<OvRow> Rows() const {
    if (tab == kTabHands)
      return {OvRow::kTabs, OvRow::kShowHands, OvRow::kHandLook, OvRow::kHandMargin, OvRow::kHandFinger};
    if (tab == kTabView)
      return {OvRow::kTabs,      OvRow::kFovOuter,      OvRow::kFovInner, OvRow::kFovTop,
              OvRow::kFovBottom, OvRow::kFovResolution, OvRow::kFovSave,  OvRow::kFovUndo};
    if (tab == kTabPanel)
      return {OvRow::kTabs,      OvRow::kPanelSide, OvRow::kPanelHeight, OvRow::kPanelDistance,
              OvRow::kPanelSize, OvRow::kPanelOpacity, OvRow::kPanelTimeout};
    if (tab == kTabStats)
      return {OvRow::kTabs,   OvRow::kPerfOn,   OvRow::kPerfView,     OvRow::kPerfFixed, OvRow::kPerfSide,
              OvRow::kPerfUp, OvRow::kPerfHere, OvRow::kPerfDistance, OvRow::kPerfTilt, OvRow::kPerfTurn, OvRow::kPerfRoll, OvRow::kPerfSize,  OvRow::kPerfOpacity,
              OvRow::kPerfOver, OvRow::kPerfReset};
    if (tab == kTabStatsList) {
      std::vector<OvRow> rows{OvRow::kTabs};
      for (int i = 0; i < kPerfItemCount; ++i) rows.push_back(ItemRow(i));
      return rows;
    }
    return {OvRow::kTabs,       OvRow::kShowWheel,   OvRow::kSide,     OvRow::kHeight,    OvRow::kDistance,
            OvRow::kTilt,       OvRow::kTurn,        OvRow::kWheelScale, OvRow::kSave,  OvRow::kLoad,
            OvRow::kRecenter,   OvRow::kPlaceFront};
  }
  OvRow Current() const { return Rows()[row]; }
  static OvRow ItemRow(int item) { return static_cast<OvRow>(static_cast<int>(OvRow::kPerfItem) + item); }
  // Редът от PerfItems(); отрицателно, ако не е от таб Stats list
  static int ItemOf(OvRow r) { return static_cast<int>(r) - static_cast<int>(OvRow::kPerfItem); }

  // Стъпки: мм/градуси/проценти; Shift = по-фино (като клавишите досега)
  static float StepM(bool fine) { return fine ? 0.001f : 0.005f; }
  static float StepDeg(bool fine) { return fine ? 0.2f : 1.0f; }
  static float StepScale(bool fine) { return fine ? 0.002f : 0.01f; }
  static float StepMargin(bool fine) { return fine ? 0.0005f : 0.001f; }
  static float StepCrop(bool fine) { return fine ? 0.01f : 0.02f; }  // 1 % (Shift 0.5 %) в процентите на Studio

  // Прегледът на полето се рисува само докато е отворен таб View
  bool FovPreview() const { return open && tab == kTabView; }

  // Мигащият надпис в таб View (празно = нищо за казване)
  std::string Notice(const OverlayTarget& t) const {
    if (tab != kTabView || !t.fov_edit || !t.fov_running) return "";
    const bool now = SameCropSides(*t.fov_edit, *t.fov_running);
    const bool saved = t.fov_file && SameCropSides(*t.fov_edit, *t.fov_file);
    if (now && saved) return "";
    if (now) return "Another cut is saved: it applies after a restart \u00B7 Save keeps this one";
    std::string run = t.res_now[0] ? " (now " + Res(t.res_now) + ")" : "";
    return saved ? "Saved \u00B7 restart the game to apply" + run
                 : "PREVIEW \u00B7 Save, then restart the game to apply" + run;
  }

  unsigned Apply(const OverlayKeys& k, OverlayTarget& t) {
    if (!open) return kOvNone;
    const int n = static_cast<int>(Rows().size());
    if (k.up) row = (row + n - 1) % n;
    if (k.down) row = (row + 1) % n;
    int dir = (k.right ? 1 : 0) - (k.left ? 1 : 0);
    if (!dir && k.select) {  // Enter: бутоните и превключвателите (вкл./изкл., вид), не числата
      const OvRow r = Current();
      if (r == OvRow::kShowWheel || r == OvRow::kShowHands || r == OvRow::kHandLook || r == OvRow::kSave ||
          r == OvRow::kLoad || r == OvRow::kRecenter || r == OvRow::kPlaceFront || r == OvRow::kFovSave ||
          r == OvRow::kFovUndo || r == OvRow::kPerfOn || r == OvRow::kPerfView || r == OvRow::kPerfFixed ||
          r == OvRow::kPerfHere || r == OvRow::kPerfOver || r == OvRow::kPerfReset || ItemOf(r) >= 0)
        dir = 1;
    }
    if (!dir) return kOvNone;
    if (ItemOf(Current()) >= 0) {
      if (!t.perf) return kOvNone;
      t.perf->show ^= PerfBit(ItemOf(Current()));
      return kOvPerf;
    }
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
        MoveWheel(w, axis == 0 ? m : 0, axis == 1 ? m : 0, axis == 2 ? m : 0);  // надясно = по-близо
        moved_[axis] += m;
        return kOvPose;
      }
      case OvRow::kTilt:
        if (!t.placed) return kOvNone;
        w.pitch_deg -= deg;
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
      case OvRow::kHandFinger:
        *t.hand_finger_m =
            std::clamp(*t.hand_finger_m + StepMargin(k.fine) * dir, t.min_finger_m, t.max_finger_m);
        return kOvHands;
      case OvRow::kFovOuter:
      case OvRow::kFovInner:
      case OvRow::kFovTop:
      case OvRow::kFovBottom: {
        if (!t.fov_edit) return kOvNone;
        FovCrop& c = *t.fov_edit;
        float& v = Current() == OvRow::kFovOuter ? c.outer
                   : Current() == OvRow::kFovInner ? c.inner
                   : Current() == OvRow::kFovTop   ? c.up
                                                   : c.down;
        const float before = v;
        v = std::clamp(std::round((v + StepCrop(k.fine) * dir) * 200.0f) / 200.0f, kMinFovCrop, 1.0f);
        return v != before ? kOvFov : kOvNone;
      }
      case OvRow::kFovResolution:
        return kOvNone;
      case OvRow::kFovSave:
        return t.fov_edit ? kOvFovSave : kOvNone;
      case OvRow::kFovUndo: {
        if (!t.fov_edit || !t.fov_running || SameCropSides(*t.fov_edit, *t.fov_running)) return kOvNone;
        FovCrop& c = *t.fov_edit;
        c.outer = t.fov_running->outer, c.inner = t.fov_running->inner;
        c.up = t.fov_running->up, c.down = t.fov_running->down;
        return kOvFov;
      }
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
      case OvRow::kPerfHere:  // мястото го смята слоят (трябва му главата)
        return t.perf ? kOvPerfHere : kOvNone;
      case OvRow::kPerfReset:
        return t.perf && t.perf->on ? kOvPerfReset : kOvNone;
      case OvRow::kPerfOn:
      case OvRow::kPerfView:
      case OvRow::kPerfFixed:
      case OvRow::kPerfSide:
      case OvRow::kPerfUp:
      case OvRow::kPerfDistance:
      case OvRow::kPerfTilt:
      case OvRow::kPerfTurn:
      case OvRow::kPerfRoll:
      case OvRow::kPerfSize:
      case OvRow::kPerfOver:
      case OvRow::kPerfOpacity: {
        if (!t.perf) return kOvNone;
        PerfConfig& p = *t.perf;
        const float f = k.fine ? 0.2f : 1.0f;
        switch (Current()) {
          case OvRow::kPerfOn: p.on = !p.on; break;
          case OvRow::kPerfView: p.show = NextPerfView(p.show, dir); break;
          case OvRow::kPerfFixed: p.head = !p.head; break;
          case OvRow::kPerfOver: p.over = (p.over + kPerfOverCount + dir) % kPerfOverCount; break;
          case OvRow::kPerfSide: p.Place().x += 0.01f * f * dir; break;
          case OvRow::kPerfUp: p.Place().y += 0.01f * f * dir; break;
          case OvRow::kPerfDistance: p.Place().z -= 0.01f * f * dir; break;
          case OvRow::kPerfTilt: p.Place().tilt_deg -= 1.0f * f * dir; break;
          case OvRow::kPerfTurn: p.Place().turn_deg += 1.0f * f * dir; break;
          case OvRow::kPerfRoll: p.Place().roll_deg += 1.0f * f * dir; break;
          case OvRow::kPerfSize: p.size_m += 0.01f * f * dir; break;
          default: p.opacity += 0.05f * f * dir; break;
        }
        p = ClampPerf(p);
        return kOvPerf;
      }
      case OvRow::kPerfItem:
        break;  // по-горе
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
      const PerfConfig pc = t.perf ? *t.perf : PerfConfig{};
      if (ItemOf(rows[i]) >= 0) {
        const int item = ItemOf(rows[i]);
        l = Line(PerfItems()[item].label, pc.show & PerfBit(item) ? "On" : "Off");
        l.selected = static_cast<int>(i) == row;
        out.push_back(l);
        continue;
      }
      switch (rows[i]) {
        case OvRow::kTabs: l.label = TabName(tab); break;
        case OvRow::kShowWheel: l = Line("Show the wheel", *t.wheel_visible ? "On" : "Off"); break;
        case OvRow::kSide: l = Line("Left / right", Mm(moved_[0])); break;
        case OvRow::kHeight: l = Line("Down / up", Mm(moved_[1])); break;
        case OvRow::kDistance: l = Line("Farther / closer", Mm(moved_[2])); break;
        case OvRow::kTilt: l = Line("Tilt", Deg(-w.pitch_deg)); break;
        case OvRow::kTurn: l = Line("Turn", Deg(-w.yaw_deg)); break;
        case OvRow::kWheelScale: l = Line("Model size", Pct(w.scale)); break;
        case OvRow::kSave: l = Line("Save this position", "Save"), l.button = true; break;
        case OvRow::kLoad:
          l = Line("Last saved position", t.has_saved ? "Load" : "Nothing saved"), l.button = t.has_saved;
          break;
        case OvRow::kRecenter: l = Line("Bring the wheel to where I sit now", "Recenter"), l.button = true; break;
        case OvRow::kPlaceFront: l = Line("Start position (in front of me)", "Reset"), l.button = true; break;
        case OvRow::kShowHands: l = Line("Show the hands", *t.hands_visible ? "On" : "Off"); break;
        case OvRow::kHandLook: l = Line("Look", *t.hand_mode == 1 ? "Silhouette" : "Real (camera)"); break;
        case OvRow::kHandMargin: l = Line("Margin around the hands", Mm(*t.hand_margin_m, false)); break;
        case OvRow::kHandFinger: l = Line("Finger length", Mm(*t.hand_finger_m, false)); break;
        case OvRow::kPanelSide: l = Line("Left / right", Deg(std::atan(t.panel->x) * 57.2957795f)); break;
        case OvRow::kPanelHeight: l = Line("Down / up", Deg(std::atan(t.panel->y) * 57.2957795f)); break;
        case OvRow::kPanelDistance: l = Line("Distance", M(t.panel->distance_m)); break;
        case OvRow::kPanelSize: l = Line("Size", Deg(2 * std::atan(t.panel->size) * 57.2957795f) + " wide"); break;
        case OvRow::kPanelOpacity: l = Line("Opacity", Pct0(t.panel->opacity)); break;
        case OvRow::kPanelTimeout:
          l = Line("Close after", t.panel->timeout_s > 0 ? Secs(t.panel->timeout_s) : std::string("Off (never)"));
          break;
        case OvRow::kFovOuter: l = Line("Outer (to the ear)", CropPct(t, &FovCrop::outer)); break;
        case OvRow::kFovInner: l = Line("Inner (to the nose)", CropPct(t, &FovCrop::inner)); break;
        case OvRow::kFovTop: l = Line("Top", CropPct(t, &FovCrop::up)); break;
        case OvRow::kFovBottom: l = Line("Bottom", CropPct(t, &FovCrop::down)); break;
        case OvRow::kFovResolution: {
          std::string v = "start a race first";
          if (t.res_edit[0] && t.res_full[0]) {
            char b[24];
            std::snprintf(b, sizeof(b), " \u00B7 %.0f %%",
                          100.0 * t.res_edit[0] * t.res_edit[1] / (double(t.res_full[0]) * t.res_full[1]));
            v = Res(t.res_edit) + b;
          }
          l = Line("Game renders per eye", v);
          break;
        }
        case OvRow::kFovSave: l = Line("Save (applies after a restart)", "Save"), l.button = true; break;
        case OvRow::kFovUndo: {
          const bool diff = t.fov_edit && t.fov_running && !SameCropSides(*t.fov_edit, *t.fov_running);
          l = Line("Back to what the game uses now", diff ? "Undo" : "Same"), l.button = diff;
          break;
        }
        case OvRow::kPerfOn: l = Line("Show performance", pc.on ? "On" : "Off"); break;
        case OvRow::kPerfView: l = Line("View (each row: tab Stats list)", PerfViewName(pc.show)); break;
        case OvRow::kPerfFixed: l = Line("Stays in", pc.head ? "My view (turns with me)" : "The cockpit"); break;
        case OvRow::kPerfSide: l = Line("Left / right", Cm(pc.Place().x)); break;
        case OvRow::kPerfUp: l = Line("Down / up", Cm(pc.Place().y)); break;
        case OvRow::kPerfHere: l = Line("Put it where I look", "Place"), l.button = true; break;
        case OvRow::kPerfOver: l = Line("1% low and dropped frames for", PerfOverName(pc.over)); break;
        case OvRow::kPerfReset: l = Line("1% low and dropped frames", "Reset"), l.button = pc.on; break;
        case OvRow::kPerfDistance: l = Line("Farther / closer", Cm(pc.Place().z)); break;
        case OvRow::kPerfTilt: l = Line("Tilt (0 = faces me)", Deg(-pc.Place().tilt_deg)); break;
        case OvRow::kPerfTurn: l = Line("Turn (0 = faces me)", Deg(pc.Place().turn_deg)); break;
        case OvRow::kPerfRoll: l = Line("Rotate (0 = level)", Deg(pc.Place().roll_deg)); break;
        case OvRow::kPerfSize: l = Line("Size", Cm(pc.size_m) + " wide"); break;
        case OvRow::kPerfOpacity: l = Line("Background", Pct0(pc.opacity)); break;
        case OvRow::kPerfItem: break;  // по-горе
      }
      l.selected = static_cast<int>(i) == row;
      out.push_back(l);
    }
    return out;
  }

 private:
  float moved_[3] = {0, 0, 0};  // ляво/дясно, нагоре, по-близо от отварянето насам (м), за показване

  static OverlayLine Line(const char* label, std::string value) {
    OverlayLine l;
    l.label = label;
    l.value = std::move(value);
    return l;
  }
  static std::string Res(const uint32_t r[2]) {
    char b[40];
    std::snprintf(b, sizeof(b), "%u \u00D7 %u", r[0], r[1]);
    return b;
  }
  static std::string CropPct(const OverlayTarget& t, float FovCrop::*side) {
    if (!t.fov_edit) return "-";
    char b[24];
    std::snprintf(b, sizeof(b), "%.1f %%", (*t.fov_edit).*side * 50.0f);
    return b;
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
  static std::string Cm(float m) {
    char b[32];
    std::snprintf(b, sizeof(b), "%.1f cm", m * 100.0f + 0.0f);
    return std::string(b) == "-0.0 cm" ? "0.0 cm" : b;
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
