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

#include "pracing/button_box.h"
#include "pracing/fov_crop.h"
#include "pracing/legs.h"
#include "pracing/perf.h"
#include "pracing/shifter.h"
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
  bool move_all = true;     // 26.12: местенето на волана носи целия кокпит (лоста и следващите предмети)
  // 31.12 (потребителят: „като мърдам глава, горният рим излиза извън модела“): камерите на Quest показват близкия волан
  // уголемен около посоката на погледа (измерено 1.12); изрезката на волана се рисува със същото. 1 = изключено.
  float wheel_stretch = 1.0f;
  // 31.12: рисуваният волан (wheel_picture.h): 0 = само камерите, 1 = целият рисуван, между тях: от венеца навътре
  float wheel_picture = 0.0f;
  // Ръка зад рисувания волан: колко зад него може да е и пак да се вижда (проследяването греши); < 0 = винаги се вижда
  float hands_behind_m = 0.015f;
  float timeout_s = 15.0f;  // 15.12: затваря се сам след толкова секунди без клавиш; 0 = никога
};
constexpr float kMinPanelXY = -0.6f, kMaxPanelXY = 0.6f;
constexpr float kMinPanelDistM = 0.5f, kMaxPanelDistM = 3.0f;
constexpr float kMinPanelSize = 0.15f, kMaxPanelSize = 0.50f;
constexpr float kMinPanelOpacity = 0.30f, kMaxPanelOpacity = 1.0f;
constexpr float kMinWheelStretch = 1.0f, kMaxWheelStretch = 1.25f;
constexpr float kHandsBehindStepM = 0.005f, kMaxHandsBehindM = 0.06f;
constexpr float kMinOverlayTimeoutS = 5.0f, kMaxOverlayTimeoutS = 60.0f;

inline PanelPlace ClampPanel(PanelPlace p) {
  p.x = std::clamp(p.x, kMinPanelXY, kMaxPanelXY);
  p.y = std::clamp(p.y, kMinPanelXY, kMaxPanelXY);
  p.distance_m = std::clamp(p.distance_m, kMinPanelDistM, kMaxPanelDistM);
  p.size = std::clamp(p.size, kMinPanelSize, kMaxPanelSize);
  p.opacity = std::clamp(p.opacity, kMinPanelOpacity, kMaxPanelOpacity);
  p.wheel_stretch = std::clamp(p.wheel_stretch, kMinWheelStretch, kMaxWheelStretch);
  p.wheel_picture = std::clamp(p.wheel_picture, 0.0f, 1.0f);
  p.hands_behind_m = p.hands_behind_m < 0 ? -kHandsBehindStepM : (std::min)(p.hands_behind_m, kMaxHandsBehindM);
  p.timeout_s = p.timeout_s < kMinOverlayTimeoutS ? 0.0f : std::min(p.timeout_s, kMaxOverlayTimeoutS);
  return p;
}

// overlay.ini ([overlay], %LOCALAPPDATA%\PRacing-MR): пише се от overlay-а; липсващ ред = по подразбиране
inline std::string FormatPanelPlace(const PanelPlace& p) {
  char b[360];
  std::snprintf(b, sizeof(b), "x %.3f\ny %.3f\ndistance %.2f\nsize %.3f\nopacity %.2f\ntimeout %.0f\nmove_all %d\nwheel_stretch %.3f\nwheel_picture %.2f\nhands_behind %.4f\n",
                p.x, p.y, p.distance_m, p.size, p.opacity, p.timeout_s, p.move_all ? 1 : 0, p.wheel_stretch,
                p.wheel_picture, p.hands_behind_m);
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
    else if (key == "move_all") p.move_all = v != 0;
    else if (key == "wheel_stretch") p.wheel_stretch = v;
    else if (key == "wheel_picture") p.wheel_picture = v;
    else if (key == "hands_behind") p.hands_behind_m = v;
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
  float turn_zero_deg = 0;  // 29.12: накъде гледа седалката: Turn е спрямо нея, не спрямо стаята
  bool placed = false;  // без поставен волан местенето не прави нищо
  bool* wheel_visible = nullptr;
  bool* hands_visible = nullptr;
  int* hand_mode = nullptr;  // 0 истинските ръце (ключ), 1 силует (HandMode в hand_mesh.h)
  float* hand_margin_m = nullptr;
  float min_margin_m = -0.01f, max_margin_m = 0.02f;
  float* hand_finger_m = nullptr;  // 16.12: дължина на пръстите (HandStyle::finger_m)
  float min_finger_m = -0.02f, max_finger_m = 0.01f;
  bool* gloves = nullptr;  // 24.12: ръкавици, експериментално (HandStyle::gloves)
  bool* arms = nullptr;    // 30.12: целите ръце, експериментално (HandStyle::arms)
  float* arm_margin_m = nullptr;
  float min_arm_margin_m = -0.015f, max_arm_margin_m = 0.04f;
  int arms_state = 0;  // 0 = може, 1 = чак след рестарт на играта, 2 = няма проследяване на тялото
  PanelPlace* panel = nullptr;
  PerfConfig* perf = nullptr;  // 24.12: панелът с производителността
  bool has_saved = false;  // има записана поза (Save): Load я връща
  // 26.12: таб Shifter; го има само ако лостът е включен в Studio (nullptr = без таб)
  ShifterSettings* shifter = nullptr;
  bool* shifter_visible = nullptr;
  ButtonBoxPlace* button_box = nullptr;  // 27.12: таб Button box, по същия начин
  Vec3 button_box_size{};  // колко е голям моделът във файла (м, с ореола)
  int game_depth = -1;     // дава ли играта дълбочина: -1 още не се знае, 0 не, 1 да
  bool* button_box_visible = nullptr;
  LegsOpening* legs = nullptr;  // 27.12: таб Legs
  bool* legs_visible = nullptr;
  int* legs_compare = nullptr;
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
  kOvShifter = 8192,     // мястото/размерът на скоростния лост: да се запише
  kOvButtonBox = 16384,  // 27.12: мястото/размерът на бутон бокса: да се запише
  kOvLegs = 32768,       // 27.12: отворът към краката: да се запише и направи наново
  kOvFovSave = 512,   // „Save“ в таб View: прегледът -> fov.ini (важи след рестарт)
};

enum class OvRow {
  kTabs,
  kShowWheel, kSide, kHeight, kDistance, kTilt, kTurn, kWheelScale, kWheelStretch, kWheelPicture, kHandsBehind, kSave, kLoad, kRecenter, kPlaceFront,
  kShowHands, kHandLook, kHandMargin, kHandFinger, kGloves, kArms, kArmMargin,
  kPanelSide, kPanelHeight, kPanelDistance, kPanelSize, kPanelOpacity, kPanelTimeout,
  kFovOuter, kFovInner, kFovTop, kFovBottom, kFovResolution, kFovSave, kFovUndo,
  // предметите до волана: табът казва кой е (лостът или бутон боксът)
  kMoveAll, kShowObject, kObjectSide, kObjectHeight, kObjectDistance, kObjectTilt, kObjectTurn, kObjectScale, kObjectReset,
  kLegsWidth, kLegsSides, kLegsBack, kLegsCompare,
  kBoxWidth, kBoxHeight, kBoxDepth, kBoxBehind,  // 29.12 (потребителят): габаритите на простата кутия; закриване от играта
  kShifterTravel, kShifterGate,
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
  enum Tab { kTabWheel, kTabHands, kTabView, kTabPanel, kTabStats, kTabStatsList, kTabShifter, kTabButtonBox, kTabLegs, kTabCount };

  bool open = false;
  int tab = kTabWheel;
  bool box_resizable = false;  // проста кутия: редовете с габаритите
  bool has_shifter = false, has_button_box = false, has_legs = false;  // 26-27.12: табовете им са последни и само ако ги има
  std::vector<int> Tabs() const {
    std::vector<int> t = {kTabWheel, kTabHands, kTabView, kTabPanel, kTabStats, kTabStatsList};
    if (has_shifter) t.push_back(kTabShifter);
    if (has_button_box) t.push_back(kTabButtonBox);
    if (has_legs) t.push_back(kTabLegs);
    return t;
  }
  bool arms_on = false;  // 30.12: редът с дебелината на ръцете
  void SetArms(bool on) {
    arms_on = on;
    row = (std::min)(row, static_cast<int>(Rows().size()) - 1);
  }
  bool picture_on = false;  // 31.12: редът за ръката зад рисувания волан (стои след своя, избраният ред не се мени)
  void SetPicture(bool on) {
    if (tab == kTabWheel && open && on != picture_on && Current() > OvRow::kWheelPicture) row += on ? 1 : Current() == OvRow::kHandsBehind ? 0 : -1;
    picture_on = on;
    row = (std::min)(row, static_cast<int>(Rows().size()) - 1);
  }
  void SetBoxResizable(bool on) {
    box_resizable = on;
    row = (std::min)(row, static_cast<int>(Rows().size()) - 1);  // Studio е сменило модела, докато табът е отворен
  }
  void SetObjects(bool shifter, bool button_box, bool legs = false) {
    has_shifter = shifter, has_button_box = button_box, has_legs = legs;
    if ((!shifter && tab == kTabShifter) || (!button_box && tab == kTabButtonBox) || (!legs && tab == kTabLegs)) tab = kTabWheel, row = 1;
    row = (std::min)(row, static_cast<int>(Rows().size()) - 1);
  }
  int row = 1;  // индекс в Rows(); 0 = табовете

  static const char* TabName(int t) {
    return t == kTabHands       ? "Hands"
           : t == kTabView      ? "View"
           : t == kTabPanel     ? "Panel"
           : t == kTabStats     ? "Stats"
           : t == kTabStatsList ? "Stats list"
           : t == kTabShifter   ? "Shifter"
           : t == kTabButtonBox ? "Button box"
           : t == kTabLegs      ? "Legs"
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
    if (tab == kTabHands) {
      std::vector<OvRow> r = {OvRow::kTabs,       OvRow::kShowHands, OvRow::kHandLook, OvRow::kHandMargin,
                              OvRow::kHandFinger, OvRow::kGloves,    OvRow::kArms};
      if (arms_on) r.push_back(OvRow::kArmMargin);
      return r;
    }
    if (tab == kTabView)
      return {OvRow::kTabs,      OvRow::kFovOuter,      OvRow::kFovInner, OvRow::kFovTop,
              OvRow::kFovBottom, OvRow::kFovResolution, OvRow::kFovSave,  OvRow::kFovUndo};
    if (tab == kTabLegs)
      return {OvRow::kTabs,      OvRow::kShowObject, OvRow::kLegsCompare, OvRow::kObjectHeight, OvRow::kObjectDistance,
              OvRow::kLegsWidth, OvRow::kObjectSide, OvRow::kLegsSides,   OvRow::kLegsBack,     OvRow::kObjectReset};
    if (tab == kTabShifter || tab == kTabButtonBox) {
      std::vector<OvRow> r = {OvRow::kTabs,       OvRow::kShowObject, OvRow::kObjectSide,  OvRow::kObjectHeight, OvRow::kObjectDistance,
                              OvRow::kObjectTilt, OvRow::kObjectTurn, OvRow::kObjectScale, OvRow::kObjectReset};
      if (tab == kTabShifter) r.insert(r.end() - 1, {OvRow::kShifterTravel, OvRow::kShifterGate});
      else if (box_resizable) {  // габаритите вместо общия размер
        r.erase(std::find(r.begin(), r.end(), OvRow::kObjectScale));
        r.insert(r.end() - 1, {OvRow::kBoxWidth, OvRow::kBoxHeight, OvRow::kBoxDepth});
      }
      if (tab == kTabButtonBox) r.insert(r.end() - 1, OvRow::kBoxBehind);
      return r;
    }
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
    std::vector<OvRow> wheel = {OvRow::kTabs, OvRow::kShowWheel, OvRow::kSide,     OvRow::kHeight,    OvRow::kDistance,
            OvRow::kTilt,       OvRow::kTurn,        OvRow::kWheelScale, OvRow::kWheelStretch, OvRow::kWheelPicture, OvRow::kSave,  OvRow::kLoad,
            OvRow::kRecenter,   OvRow::kPlaceFront};
    if (picture_on) wheel.insert(std::find(wheel.begin(), wheel.end(), OvRow::kSave), OvRow::kHandsBehind);
    // само ако има какво да се мести с волана
    if (has_shifter || has_button_box || has_legs) wheel.insert(wheel.begin() + 2, OvRow::kMoveAll);
    return wheel;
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
    if (tab == kTabLegs && t.legs_compare && *t.legs_compare)
      return "COMPARE \u00B7 stripes of your room and of the game \u00B7 turn it off to drive";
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
    const WheelPlacement before = *t.wheel;
    unsigned ch = ApplyRow(k, t);
    if ((ch & kOvPose) && !t.panel->move_all) {
      if (t.shifter) KeepInRoom(before, *t.wheel, t.shifter), ch |= kOvShifter;
      if (t.button_box) KeepInRoom(before, *t.wheel, t.button_box), ch |= kOvButtonBox;
      if (t.legs) KeepInRoom(before, *t.wheel, t.legs), ch |= kOvLegs;
    }
    return ch;
  }

  unsigned ApplyRow(const OverlayKeys& k, OverlayTarget& t) {
    if (!open) return kOvNone;
    const int n = static_cast<int>(Rows().size());
    if (k.up) row = (row + n - 1) % n;
    if (k.down) row = (row + 1) % n;
    int dir = (k.right ? 1 : 0) - (k.left ? 1 : 0);
    if (!dir && k.select) {  // Enter: бутоните и превключвателите (вкл./изкл., вид), не числата
      const OvRow r = Current();
      if (r == OvRow::kShowWheel || r == OvRow::kShowHands || r == OvRow::kHandLook || r == OvRow::kSave ||
          r == OvRow::kLoad || r == OvRow::kRecenter || r == OvRow::kPlaceFront || r == OvRow::kFovSave ||
          r == OvRow::kFovUndo || r == OvRow::kGloves || r == OvRow::kArms || r == OvRow::kShowObject || r == OvRow::kObjectReset || r == OvRow::kMoveAll || r == OvRow::kBoxBehind ||
          r == OvRow::kLegsCompare || r == OvRow::kPerfOn || r == OvRow::kPerfView || r == OvRow::kPerfFixed ||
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
      {
        const std::vector<int> all = Tabs();
        const int n_tabs = static_cast<int>(all.size());
        int at = 0;
        for (int i = 0; i < n_tabs; ++i)
          if (all[i] == tab) at = i;
        tab = all[(at + n_tabs + dir) % n_tabs];
        return kOvNone;
      }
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
      case OvRow::kWheelStretch:  // мястото не се мени: нито поза, нито седалка
        t.panel->wheel_stretch = std::clamp(t.panel->wheel_stretch + StepScale(k.fine) * dir, kMinWheelStretch, kMaxWheelStretch);
        return kOvPanel;
      case OvRow::kWheelPicture:
        t.panel->wheel_picture = std::clamp(std::round(t.panel->wheel_picture * 100 + (k.fine ? 1 : 5) * dir) / 100, 0.0f, 1.0f);
        return kOvPanel;
      case OvRow::kHandsBehind: {
        const int step = static_cast<int>(std::lround(t.panel->hands_behind_m / kHandsBehindStepM)) + dir;
        t.panel->hands_behind_m = std::clamp(step, -1, static_cast<int>(std::lround(kMaxHandsBehindM / kHandsBehindStepM))) * kHandsBehindStepM;
        return kOvPanel;
      }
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
      case OvRow::kGloves:
        if (!t.gloves) return kOvNone;
        *t.gloves = !*t.gloves;
        return kOvHands;
      case OvRow::kArms:
        if (!t.arms) return kOvNone;
        *t.arms = !*t.arms;
        SetArms(*t.arms);
        return kOvHands;
      case OvRow::kArmMargin:
        if (!t.arm_margin_m) return kOvNone;
        *t.arm_margin_m = std::clamp(*t.arm_margin_m + StepMargin(k.fine) * dir, t.min_arm_margin_m, t.max_arm_margin_m);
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
      case OvRow::kMoveAll:
        t.panel->move_all = !t.panel->move_all;
        return kOvPanel;
      case OvRow::kShowObject: {
        bool* shown = ShownOf(t);
        if (!shown) return kOvNone;
        *shown = !*shown;
        return kOvShown;
      }
      case OvRow::kLegsWidth:
      case OvRow::kLegsSides:
      case OvRow::kLegsBack: {
        if (!t.legs) return kOvNone;
        const OvRow r = Current();
        (r == OvRow::kLegsWidth ? t.legs->width_m : r == OvRow::kLegsSides ? t.legs->sides_m : t.legs->back_m) +=
            r == OvRow::kLegsWidth ? 2 * m : r == OvRow::kLegsSides ? -m : m;  // праговете: надясно = нагоре
        ClampLegs(t.legs);
        return kOvLegs;
      }
      case OvRow::kLegsCompare:
        if (!t.legs_compare) return kOvNone;
        *t.legs_compare = (*t.legs_compare + kLegsCompareCount + dir) % kLegsCompareCount;
        if (*t.legs_compare && t.legs_visible) *t.legs_visible = true;
        return kOvLegs;
      case OvRow::kShifterTravel:
      case OvRow::kShifterGate:
        if (!t.shifter) return kOvNone;
        (Current() == OvRow::kShifterGate ? t.shifter->gate_m : t.shifter->travel_m) += StepMargin(k.fine) * dir;
        *t.shifter = ClampShifter(*t.shifter);
        return kOvShifter;
      case OvRow::kBoxBehind:
        if (!t.button_box) return kOvNone;
        t.button_box->behind = !t.button_box->behind;
        return kOvButtonBox;
      case OvRow::kBoxWidth:
      case OvRow::kBoxHeight:
      case OvRow::kBoxDepth: {  // в милиметри: стъпката е еднаква, колкото и голяма да е кутията
        if (!t.button_box) return kOvNone;
        const int axis = Current() == OvRow::kBoxWidth ? 0 : Current() == OvRow::kBoxHeight ? 1 : 2;
        const float whole = BoxMeters(t, axis);
        if (whole <= 0) return kOvNone;
        float& v = t.button_box->stretch[axis];
        v = std::clamp(v * (std::max)(0.01f, whole + m) / whole, kMinStretch, kMaxStretch);
        return kOvButtonBox;
      }
      case OvRow::kObjectSide:
      case OvRow::kObjectHeight:
      case OvRow::kObjectDistance:
      case OvRow::kObjectTilt:
      case OvRow::kObjectTurn:
      case OvRow::kObjectScale:
      case OvRow::kObjectReset: {
        const bool box = tab == kTabButtonBox, legs = tab == kTabLegs;
        RigPlace* place = legs ? static_cast<RigPlace*>(t.legs) : box ? static_cast<RigPlace*>(t.button_box) : t.shifter;
        if (!place) return kOvNone;
        RigPlace& g = *place;
        switch (Current()) {
          case OvRow::kObjectSide: g.p.x += m; break;
          case OvRow::kObjectHeight: g.p.y += m; break;
          case OvRow::kObjectDistance: g.p.z += m; break;  // 29.12: надясно = по-близо, както при волана
          case OvRow::kObjectTilt: g.pitch_deg -= deg; break;
          case OvRow::kObjectTurn: g.yaw_deg -= deg; break;
          case OvRow::kObjectScale: g.scale += StepScale(k.fine) * dir; break;
          default: {
            if (legs) {  // целият отвор отначало
              *t.legs = LegsOpening{};
              return kOvLegs;
            }
            // Reset: мястото и наклонът; каквото е от Studio (задната, ходът) и размерът остават
            const RigPlace d = box ? static_cast<const RigPlace&>(ButtonBoxPlace{}) : static_cast<const RigPlace&>(ShifterSettings{});
            g.p = d.p, g.yaw_deg = d.yaw_deg, g.pitch_deg = d.pitch_deg;
          }
        }
        ClampRigPlace(&g);
        return legs ? kOvLegs : box ? kOvButtonBox : kOvShifter;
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
        case OvRow::kTurn: l = Line("Turn", Deg(std::remainder(t.turn_zero_deg - w.yaw_deg, 360.0f))); break;
        case OvRow::kWheelScale: l = Line("Model size", Pct(w.scale)); break;
        case OvRow::kWheelStretch: l = Line("Follow the cameras (experimental)", t.panel->wheel_stretch < 1.0005f ? "Off" : Pct(t.panel->wheel_stretch)); break;
        case OvRow::kWheelPicture: {
          const int pct = static_cast<int>(std::lround(t.panel->wheel_picture * 100));
          l = Line("Drawn wheel (experimental)", pct == 0 ? "Off (cameras)" : pct == 100 ? "All of it" : std::to_string(pct) + " %, rim first");
          break;
        }
        case OvRow::kHandsBehind:
          l = Line("Hide hands behind it", t.panel->hands_behind_m < 0 ? "Off" : "From " + std::to_string(std::lround(t.panel->hands_behind_m * 1000)) + " mm");
          break;
        case OvRow::kSave: l = Line("Save this position", "Save"), l.button = true; break;
        case OvRow::kLoad:
          l = Line("Last saved position", t.has_saved ? "Load" : "Nothing saved"), l.button = t.has_saved;
          break;
        case OvRow::kRecenter: l = Line("Recenter (like the wheel button)", "Recenter"), l.button = true; break;
        case OvRow::kPlaceFront: l = Line("Start position (in front of me)", "Reset"), l.button = true; break;
        case OvRow::kShowHands: l = Line("Show the hands", *t.hands_visible ? "On" : "Off"); break;
        case OvRow::kHandLook: l = Line("Look", *t.hand_mode == 1 ? "Silhouette" : "Real (camera)"); break;
        case OvRow::kHandMargin: l = Line("Margin around the hands", Mm(*t.hand_margin_m, false)); break;
        case OvRow::kHandFinger: l = Line("Finger length", Mm(*t.hand_finger_m, false)); break;
        case OvRow::kGloves:
          // силует: режимът не работи (призракът щеше да се вижда), затова го казва
          l = Line("Gloves (experimental)",
                   !t.gloves || !*t.gloves ? "Off" : *t.hand_mode == 1 ? "On (real hands only)" : "On");
          break;
        case OvRow::kArms:
          l = Line("Show my arms (experimental)", !t.arms || !*t.arms   ? "Off"
                                                  : t.arms_state == 1 ? "After a game restart"
                                                  : t.arms_state == 2 ? "Not available"
                                                                      : "On");
          break;
        case OvRow::kArmMargin: l = Line("Margin around the arms", Mm(t.arm_margin_m ? *t.arm_margin_m : 0.0f, false)); break;
        case OvRow::kMoveAll: l = Line("Moving it moves", t.panel->move_all ? "The whole cockpit" : "Only the wheel"); break;
        case OvRow::kShowObject: l = Line(tab == kTabLegs ? "Show my legs and pedals" : tab == kTabButtonBox ? "Show the button box" : "Show the shifter", ShownOf(t) && *ShownOf(t) ? "On" : "Off"); break;
        case OvRow::kObjectSide: l = Line(tab == kTabLegs ? "Opening: left / right" : "Left / right of the wheel", Mm(PlaceOf(t).p.x)); break;
        case OvRow::kObjectHeight: l = Line(tab == kTabLegs ? "Dashboard edge: down / up" : "Below / above the wheel", Mm(PlaceOf(t).p.y)); break;
        case OvRow::kObjectDistance: l = Line(tab == kTabLegs ? "Dashboard edge: farther / closer" : "Farther / closer than the wheel", Mm(PlaceOf(t).p.z)); break;
        case OvRow::kObjectTilt: l = Line("Tilt", Deg(-PlaceOf(t).pitch_deg)); break;
        case OvRow::kObjectTurn: l = Line("Turn", Deg(-PlaceOf(t).yaw_deg)); break;
        case OvRow::kObjectScale: l = Line("Model size", Pct(PlaceOf(t).scale)); break;
        case OvRow::kBoxWidth: l = Line("Width of the box", Mm(BoxMeters(t, 0), false)); break;
        case OvRow::kBoxHeight: l = Line("Height of the box", Mm(BoxMeters(t, 1), false)); break;
        case OvRow::kBoxDepth: l = Line("Thickness, with the buttons", Mm(BoxMeters(t, 2), false)); break;
        case OvRow::kBoxBehind:
          l = Line("Things in the game can cover it",
                   !(t.button_box && t.button_box->behind) ? "Off" : t.game_depth == 0 ? "Not in this game" : "On");
          break;
        case OvRow::kShifterTravel: l = Line("Lever: forward / back", Mm(t.shifter ? t.shifter->travel_m : 0.0f, false)); break;
        case OvRow::kShifterGate: l = Line("Lever: left / right", Mm(t.shifter ? t.shifter->gate_m : 0.0f, false)); break;
        case OvRow::kObjectReset: l = Line(tab == kTabLegs ? "Start shape and position" : tab == kTabButtonBox ? "Start position (left of the wheel)" : "Start position (right of the wheel)", "Reset"), l.button = true; break;
        case OvRow::kLegsWidth: l = Line("Opening: width", Mm(t.legs ? t.legs->width_m : 0.0f, false)); break;
        case OvRow::kLegsSides: l = Line("Sides: below that edge", Mm(t.legs ? t.legs->sides_m : 0.0f, false)); break;
        case OvRow::kLegsBack: l = Line("Reaches towards me", Mm(t.legs ? t.legs->back_m : 0.0f, false)); break;
        case OvRow::kLegsCompare: {
          const int c = t.legs_compare ? *t.legs_compare : 0;
          l = Line("Compare the seats (stripes)", c ? std::to_string(c * 100 / kLegsCompareCount) + " % room" : std::string("Off"));
          break;
        }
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
  // предметът на отворения таб
  RigPlace PlaceOf(const OverlayTarget& t) const {
    const RigPlace* p = tab == kTabLegs ? static_cast<const RigPlace*>(t.legs) : tab == kTabButtonBox ? static_cast<const RigPlace*>(t.button_box) : t.shifter;
    return p ? *p : RigPlace{};
  }
  // колко голям се вижда боксът по тази ос
  static float BoxMeters(const OverlayTarget& t, int axis) {
    if (!t.button_box) return 0;
    const float size[3] = {t.button_box_size.x, t.button_box_size.y, t.button_box_size.z};
    return size[axis] * t.button_box->stretch[axis] * t.button_box->scale;
  }
  bool* ShownOf(const OverlayTarget& t) const {
    return tab == kTabLegs ? t.legs_visible : tab == kTabButtonBox ? t.button_box_visible : t.shifter_visible;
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
