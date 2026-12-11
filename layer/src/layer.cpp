// PRacing MR: OpenXR API layer.
// Рисува 3D меша на волана (%LOCALAPPDATA%\PRacing-MR\wheel.obj, от `pracing-mesh`) в цвета на ключа (128, 0, 128)
// като допълнителен projection слой с alpha. Virtual Desktop (VR Passthrough + chroma key) пробива цвета до пасстру,
// т.е. на мястото на меша се вижда истинският волан. Без wheel.obj рисува тестови фигури (квадрат и пръстен).
// Позата на волана е в STAGE и се пази в %LOCALAPPDATA%\PRacing-MR\wheel_pose.txt.
// Ъгълът на волана идва от PRacing MR Studio през споделената памет (shm_layout.h) и мешът се върти около оста си
// със забавяне, равно на закъснението на камерата. Без студио мешът стои прав. wheel.obj и wheel_pose.txt се
// презареждат сами, когато студиото ги промени.
//
// Клавиши по подразбиране (работят и без фокус; Ctrl+Shift+F9/F10 са заети от nextlevelfps). Със Shift стъпката е
// по-фина. Сменят се от Studio (bindings.txt, actions.h); там се връзват и бутони от волана/бутон бокса.
//   Ctrl+Alt+M              показва/скрива волана
//   Ctrl+Alt+C              слага волана пред главата (60 см напред, 25 см надолу)
//   Ctrl+Alt+стрелки        ляво/дясно/горе/долу (5 мм, Shift: 1 мм)
//   Ctrl+Alt+PgUp/PgDn      към пилота / от пилота (5 мм, Shift: 1 мм)
//   Ctrl+Alt+Home/End       наклон (1 градус, Shift: 0.2)
//   Ctrl+Alt+Insert/Delete  завъртане около вертикалата (1 градус, Shift: 0.2)
//   Ctrl+Alt+R              презарежда wheel.obj (след нов `pracing-mesh`)
//   Ctrl+Alt+H              показва/скрива ръцете
//   Ctrl+Alt+[ / ]          запас около ръцете -/+ 1 мм (Shift: 0.5 мм), пази се в hands.txt
//   Ctrl+Alt+V              ръцете: истинските (камерата) <-> силует като Quest, пази се в hands.txt
//   Ctrl+Alt+P              пауза на целия слой (кадърът на играта минава непипнат) вкл./изкл.
//   Ctrl+Alt+B              черна рамка, където играта не рисува (по-тясно поле, напр. NextLevelFPS) вкл./изкл.
// Контролери (09.12): grip + trigger на една ръка хваща модела на волана, той следва контролера; пускане = запис
// в wheel_pose.txt (controller_grab.h). PRACING_NO_CONTROLLERS=1 изключва това.
// Слоят на играта: ако е с BLEND_TEXTURE_SOURCE_ALPHA, флагът се маха (камерата да не прозира през картината);
// PRACING_KEEP_APP_ALPHA=1 го оставя. PRACING_NO_BORDER=1 изключва рамката.
// Ръце: слоят включва XR_EXT_hand_tracking (ако runtime-ът го има) и рисува меш на ръцете от ставите им
// (hand_mesh.h), така че на тяхното място VD показва истинските ръце. PRACING_NO_HANDS=1 изключва това.
// Бележка: swapchain-ът е sRGB. VDXR чете и UNORM като линеен, тогава ключът излиза розов (проверено).
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <deque>
#include <map>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

#include "log.h"
#include "pracing/actions.h"
#include "pracing/controller_grab.h"
#include "pracing/fov_border.h"
#include "pracing/fov_crop.h"
#include "pracing/gaze.h"
#include "pracing/hand_mesh.h"
#include "pracing/helmet.h"
#include "pracing/layer_quality.h"
#include "pracing/obj_mesh.h"
#include "pracing/shm_layout.h"
#include "pracing/seat.h"
#include "pracing/space_watch.h"
#include "pracing/wheel_angle.h"
#include "pracing/wheel_pose.h"
#include "pracing/xr_math.h"
#include "renderer_d3d11.h"
#include "xr_common.h"

namespace pracing {
namespace {

constexpr const char* kLayerName = "XR_APILAYER_PRACINGLAB";
constexpr float kPlaceDistance = 0.6f;  // м напред от главата
constexpr float kPlaceDrop = 0.25f;     // м под нивото на очите
constexpr float kNear = 0.05f, kFar = 100.0f;
constexpr Vec3 kProbePoint{0.0f, 0.0f, 0.0f};  // център на волана: за пробата в лога

PFN_xrGetInstanceProcAddr g_next_gipa = nullptr;
XrInstance g_instance = XR_NULL_HANDLE;
bool g_active = false;  // приложението ползва D3D11 и всички нужни функции са намерени
std::atomic<uint64_t> g_app_hand_calls{0}, g_app_hand_active{0};
std::atomic<uint64_t> g_space_events{0};  // събития за смяна на STAGE/LOCAL (xrPollEvent)  // заявки на играта за ръцете (диагностика)
FovCrop g_crop;  // намалено поле на играта (fov_crop.h), от fov.txt при старта
DisplayFov g_display;  // полето на очите от предишното пускане (display_fov.txt), за резолюцията при прозорец
bool g_hand_ext = false;  // XR_EXT_hand_tracking е включено в инстанцията (от нас или от приложението)

struct NextFns {
  PFN_xrDestroyInstance DestroyInstance;
  PFN_xrCreateSession CreateSession;
  PFN_xrDestroySession DestroySession;
  PFN_xrEndFrame EndFrame;
  PFN_xrGetSystemProperties GetSystemProperties;
  PFN_xrCreateReferenceSpace CreateReferenceSpace;
  PFN_xrDestroySpace DestroySpace;
  PFN_xrLocateViews LocateViews;
  PFN_xrLocateSpace LocateSpace;
  PFN_xrPollEvent PollEvent;
  PFN_xrEnumerateViewConfigurationViews EnumerateViewConfigurationViews;
  PFN_xrEnumerateSwapchainFormats EnumerateSwapchainFormats;
  PFN_xrCreateSwapchain CreateSwapchain;
  PFN_xrDestroySwapchain DestroySwapchain;
  PFN_xrEnumerateSwapchainImages EnumerateSwapchainImages;
  PFN_xrAcquireSwapchainImage AcquireSwapchainImage;
  PFN_xrWaitSwapchainImage WaitSwapchainImage;
  PFN_xrReleaseSwapchainImage ReleaseSwapchainImage;
  // по избор (XR_EXT_hand_tracking)
  PFN_xrCreateHandTrackerEXT CreateHandTrackerEXT;
  PFN_xrDestroyHandTrackerEXT DestroyHandTrackerEXT;
  PFN_xrLocateHandJointsEXT LocateHandJointsEXT;
  // Емулиран поглед (gaze.h); по желание
  PFN_xrSuggestInteractionProfileBindings SuggestInteractionProfileBindings;
  PFN_xrCreateActionSpace CreateActionSpace;
  PFN_xrGetActionStatePose GetActionStatePose;
  PFN_xrPathToString PathToString;
  PFN_xrLocateSpaces LocateSpaces;     // OpenXR 1.1
  PFN_xrLocateSpaces LocateSpacesKHR;  // XR_KHR_locate_spaces (същият подпис)
};
NextFns g_next{};

template <class T>
bool LoadNext(const char* name, T* fn) {
  XrResult r = g_next_gipa(g_instance, name, reinterpret_cast<PFN_xrVoidFunction*>(fn));
  if (XR_FAILED(r) || !*fn) {
    Log("next layer has no %s (%d)", name, static_cast<int>(r));
    return false;
  }
  return true;
}

bool LoadAllNext() {
  bool ok = true;
  ok &= LoadNext("xrDestroyInstance", &g_next.DestroyInstance);
  ok &= LoadNext("xrCreateSession", &g_next.CreateSession);
  ok &= LoadNext("xrDestroySession", &g_next.DestroySession);
  ok &= LoadNext("xrEndFrame", &g_next.EndFrame);
  ok &= LoadNext("xrGetSystemProperties", &g_next.GetSystemProperties);
  ok &= LoadNext("xrCreateReferenceSpace", &g_next.CreateReferenceSpace);
  ok &= LoadNext("xrDestroySpace", &g_next.DestroySpace);
  ok &= LoadNext("xrLocateViews", &g_next.LocateViews);
  ok &= LoadNext("xrLocateSpace", &g_next.LocateSpace);
  if (!LoadNext("xrPollEvent", &g_next.PollEvent)) g_next.PollEvent = nullptr;  // по желание (само за лога)
  ok &= LoadNext("xrEnumerateViewConfigurationViews", &g_next.EnumerateViewConfigurationViews);
  ok &= LoadNext("xrEnumerateSwapchainFormats", &g_next.EnumerateSwapchainFormats);
  ok &= LoadNext("xrCreateSwapchain", &g_next.CreateSwapchain);
  ok &= LoadNext("xrDestroySwapchain", &g_next.DestroySwapchain);
  ok &= LoadNext("xrEnumerateSwapchainImages", &g_next.EnumerateSwapchainImages);
  ok &= LoadNext("xrAcquireSwapchainImage", &g_next.AcquireSwapchainImage);
  ok &= LoadNext("xrWaitSwapchainImage", &g_next.WaitSwapchainImage);
  ok &= LoadNext("xrReleaseSwapchainImage", &g_next.ReleaseSwapchainImage);
  if (ok && g_hand_ext) {
    bool hands = LoadNext("xrCreateHandTrackerEXT", &g_next.CreateHandTrackerEXT) &&
                 LoadNext("xrDestroyHandTrackerEXT", &g_next.DestroyHandTrackerEXT) &&
                 LoadNext("xrLocateHandJointsEXT", &g_next.LocateHandJointsEXT);
    if (!hands) g_hand_ext = false;
  }
  // за погледа: без тях погледът просто не се емулира (тихо: не всеки runtime ги дава през слоя)
  auto opt = [](const char* name, auto* fn) {
    if (XR_FAILED(g_next_gipa(g_instance, name, reinterpret_cast<PFN_xrVoidFunction*>(fn)))) *fn = nullptr;
  };
  opt("xrSuggestInteractionProfileBindings", &g_next.SuggestInteractionProfileBindings);
  opt("xrCreateActionSpace", &g_next.CreateActionSpace);
  opt("xrGetActionStatePose", &g_next.GetActionStatePose);
  opt("xrPathToString", &g_next.PathToString);
  opt("xrLocateSpaces", &g_next.LocateSpaces);
  opt("xrLocateSpacesKHR", &g_next.LocateSpacesKHR);
  return ok;
}

struct Eye {
  XrSwapchain swapchain = XR_NULL_HANDLE;
  int32_t width = 0, height = 0;
};

// Клавиш с автоповторение: първо натискане веднага, после след 400 мс на всеки 50 мс.
struct RepeatKey {
  bool down = false;
  ULONGLONG next = 0;
  bool Fire(bool pressed) {
    ULONGLONG now = GetTickCount64();
    if (!pressed) {
      down = false;
      return false;
    }
    if (!down) {
      down = true;
      next = now + 400;
      return true;
    }
    if (now >= next) {
      next = now + 50;
      return true;
    }
    return false;
  }
};


struct Session {
  XrSession handle = XR_NULL_HANDLE;
  XrSpace space = XR_NULL_HANDLE;
  Eye eyes[2];
  uint32_t max_layers = 16;
  D3D11Renderer renderer;
  WheelPlacement wheel;
  bool placed = false;
  bool place_requested = false;
  SeatFrame seat;                 // 10.12: главата при последното рецентриране (seat.h)
  bool seat_valid = false;
  bool recenter_requested = false;
  double recenter_at = -1;        // автоматично рецентриране след събитие от очилата (време; -1 = няма)
  bool out_of_car = false;  // Studio: позната игра, играчът не е в колата
  bool visible = true;
  bool failed = false;
  bool probe = true;  // следващият кадър чете обратно пиксел за лога
  // Действия (actions.h): клавиши от bindings.txt + бутони от Studio (ShmBlock::actions)
  Bindings bindings;
  uint64_t bindings_stamp = 0, fov_stamp = 0, helmet_stamp = 0;
  // 03.12: тест за нулирането (дали VDXR мести STAGE или LOCAL): главата в STAGE и STAGE в LOCAL всеки кадър
  XrSpace local_space = XR_NULL_HANDLE, view_space = XR_NULL_HANDLE;
  SpaceWatch head_watch, stage_watch;
  RecenterFollow recenter;        // 09.12: воланът остава на мястото си в стаята при нулиране (свалени очила)
  uint64_t space_events_seen = 0;
  bool display_checked = false;  // полето на очите е сравнено с display_fov.txt в тази сесия
  FovState fov_state{};           // последното записано във fov_state.txt
  bool fov_state_written = false;
  uint32_t display_w = 0, display_h = 0;  // препоръчаната (пълна) резолюция на око от runtime-а
  bool act_prev[kActionCount] = {};
  bool paused = false;  // Ctrl+Alt+P: слоят не пипа нищо (за сравнение „с/без PRacing“ на живо)
  // Цена на нашия слой (CPU време в xrEndFrame; GPU се мери в рендера), за реда в лога
  double cpu_sum_ms = 0, cpu_max_ms = 0;
  int cpu_frames = 0;
  // 10.12: на колко ms е ъгълът от Studio, когато слоят рисува волана (латентността, която е наша)
  double angle_age_sum_ms = 0, angle_age_max_ms = 0;
  int angle_age_n = 0;
  float wheel_radius = 0.2f;  // от модела (LoadGeometry)
  int out_of_view_frames = 0;  // кадри без нашия слой, защото воланът не е в полезрението (за лога)
  LayerQuality quality;
  // Изтичане на камерата около/през картината на играта (вж. fov_border.h и Hook_xrEndFrame)
  bool border_enabled = true;   // черна рамка, където играта не рисува
  bool keep_app_alpha = false;  // PRACING_KEEP_APP_ALPHA=1: не пипа alpha флага на слоя на играта
  bool border_drawn = false;    // за лога: рамката се появи / изчезна
  bool composite = true;        // PRACING_NO_COMPOSITE=1: при намалено поле играта отива към VD сама (опъната)
  int composite_logged = -1;    // за лога: 1 = композира, 0 = не може
  // За лога при композиране: позата, с която играта е рисувала, спрямо позата на очите за displayTime
  // (09.12: „точката на въртене е зад очите“ само с нашия слой; голяма разлика = грешно пространство/поза)
  double pose_diff_mm_sum = 0, pose_diff_mm_max = 0, pose_diff_deg_max = 0;
  int pose_diff_n = 0;
  std::string app_desc;         // последно описание на слоевете на играта в лога
  RepeatKey act_repeat[kActionCount];
  uint64_t frames = 0;
  bool submitted_once = false;
  // Ъгъл от студиото
  HANDLE shm_map = nullptr;
  const void* shm_view = nullptr;
  ULONGLONG shm_next_try = 0;
  bool studio_fresh = false;
  bool studio_alive = false;   // без студио: само намаленото поле (и рамката му); волан, ръце, каска: не
  WheelAngle angle;
  // Следене на файловете
  ULONGLONG watch_next = 0;
  uint64_t obj_stamp = 0, pose_stamp = 0, hands_stamp = 0;
  // Ръце
  XrHandTrackerEXT hand_trackers[2] = {XR_NULL_HANDLE, XR_NULL_HANDLE};  // лява, дясна
  bool hand_active[2] = {false, false};
  // Задържане (HandStyle::hold_ms): последните валидни стави и кога са били видени (с ръкавици ръката се губи често)
  JointSample last_joints[2][kHandJoints] = {};
  double joint_seen_s[2][kHandJoints] = {};
  int hand_changes[2] = {0, 0};  // колко пъти е изгубена/намерена (лог: само първите, после броят)
  // Диагностика за лога: последният резултат от xrLocateHandJointsEXT и брой стави с валидна позиция.
  int hand_result[2] = {1, 1};  // 1 = още не е питано
  int hand_valid[2] = {0, 0};
  bool hand_reported[2] = {false, false};
  bool hands_visible = true;
  HandStyle hand_style;
  std::vector<Vec3> hand_tris, hand_normals;
  // Местене с контролер
  XrSpace ctrl_space[2] = {XR_NULL_HANDLE, XR_NULL_HANDLE};
  int grab_hand = -1;  // -1 = не е хванат
  Pose grab_off{};
  WheelPlacement grab_start{};  // позата преди хващането (за отмяна)
  bool grab_refused_logged[2] = {false, false};
  uint64_t ctrl_syncs_seen = 0;
  bool ctrl_nosync_logged = false;
};

std::mutex g_mutex;
std::unique_ptr<Session> g_session;

Pose ToPose(const XrPosef& p) {
  return {{p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w},
          {p.position.x, p.position.y, p.position.z}};
}

XrPosef ToXrPose(const Pose& p) {
  XrPosef r;
  r.orientation = {p.q.x, p.q.y, p.q.z, p.q.w};
  r.position = {p.p.x, p.p.y, p.p.z};
  return r;
}

bool EnvFlag(const char* name) {
  char* v = nullptr;
  size_t len = 0;
  bool on = _dupenv_s(&v, &len, name) == 0 && v && v[0] == '1';
  std::free(v);
  return on;
}

std::string DataPath(const char* file) {
  char* base = nullptr;
  size_t len = 0;
  if (_dupenv_s(&base, &len, "LOCALAPPDATA") != 0 || !base) return file;
  std::string path = std::string(base) + "\\PRacing-MR\\" + file;
  std::free(base);
  return path;
}

bool ReadFile(const std::string& path, std::string* out) {
  std::ifstream f(path, std::ios::binary);
  if (!f) return false;
  std::ostringstream ss;
  ss << f.rdbuf();
  *out = ss.str();
  return true;
}

// Време на последна промяна + размер; 0 = няма файл.
uint64_t FileStamp(const std::string& path) {
  WIN32_FILE_ATTRIBUTE_DATA d;
  if (!GetFileAttributesExA(path.c_str(), GetFileExInfoStandard, &d)) return 0;
  uint64_t t = (static_cast<uint64_t>(d.ftLastWriteTime.dwHighDateTime) << 32) | d.ftLastWriteTime.dwLowDateTime;
  return t ^ (static_cast<uint64_t>(d.nFileSizeLow) << 1);
}

double NowSeconds() {
  static const double freq = [] {
    LARGE_INTEGER f;
    QueryPerformanceFrequency(&f);
    return static_cast<double>(f.QuadPart);
  }();
  LARGE_INTEGER c;
  QueryPerformanceCounter(&c);
  return static_cast<double>(c.QuadPart) / freq;
}

// Тестови фигури, ако няма wheel.obj: квадрат 20x20 см и пръстен 30 см.
std::vector<Vec3> TestShapes() {
  std::vector<Vec3> v;
  AppendQuad(v, -0.20f, 0.0f, 0.20f, 0.20f);
  AppendRing(v, 0.15f, 0.0f, 0.12f, 0.15f, 96);
  return v;
}

bool LoadGeometry(Session& s) {
  std::string path = DataPath("wheel.obj"), text, err;
  s.obj_stamp = FileStamp(path);
  std::vector<Vec3> tris;
  if (ReadFile(path, &text)) {
    tris = ParseObjTriangles(text, &err);
    if (tris.empty())
      Log("wheel.obj invalid (%s): using test shapes", err.c_str());
    else
      Log("wheel mesh: %s, %zu triangles", path.c_str(), tris.size() / 3);
  } else {
    Log("no %s (run pracing-mesh): using test shapes", path.c_str());
  }
  if (tris.empty()) tris = TestShapes();
  // Радиус около оста на волана (локалното начало): покрива модела при всеки ъгъл на завъртане
  s.wheel_radius = 0;
  for (const Vec3& v : tris) s.wheel_radius = (std::max)(s.wheel_radius, std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z));
  return s.renderer.SetGeometry(tris);
}

void SavePlacement(Session& s) {
  std::string path = DataPath("wheel_pose.txt");
  {
    std::ofstream f(path, std::ios::binary | std::ios::trunc);
    f << FormatPlacement(s.wheel);
  }
  s.pose_stamp = FileStamp(path);  // собствената промяна не се презарежда
}

void SaveSeat(Session& s) {
  std::ofstream f(DataPath("seat.txt"), std::ios::binary | std::ios::trunc);
  f << FormatSeat(s.seat);
}

void LoadSeat(Session& s) {
  std::string text;
  s.seat_valid = ReadFile(DataPath("seat.txt"), &text) && ParseSeat(text, &s.seat);
  if (s.seat_valid) Log("seat loaded: (%.3f, %.3f, %.3f), yaw %.1f", s.seat.p.x, s.seat.p.y, s.seat.p.z, s.seat.yaw_deg);
}

// Главата (VIEW) в нашето пространство направо от runtime-а: не зависи от това с какви пози рисува играта.
bool LocateHead(Session& s, XrTime time, Pose* out) {
  if (s.view_space == XR_NULL_HANDLE || s.space == XR_NULL_HANDLE) return false;
  XrSpaceLocation loc{XR_TYPE_SPACE_LOCATION};
  if (XR_FAILED(g_next.LocateSpace(s.view_space, s.space, time, &loc))) return false;
  const XrSpaceLocationFlags need = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
  if ((loc.locationFlags & need) != need) return false;
  *out = ToPose(loc.pose);
  return true;
}

// 10.12: рецентриране (действие Recenter или събитие от очилата): воланът отива при новата седалка на същото място
// спрямо нея, на което е бил спрямо старата; новата седалка се запомня. Без стара седалка само се запомня.
void Recenter(Session& s, const Pose& head, const char* why) {
  SeatFrame now_seat = SeatFromHead(head);
  if (s.seat_valid && s.placed) {
    s.wheel = RecenterPlacement(s.seat, now_seat, s.wheel);
    SavePlacement(s);
    Log("recenter (%s): wheel to the seat: (%.3f, %.3f, %.3f), yaw %.1f, pitch %.1f", why, s.wheel.p.x, s.wheel.p.y,
        s.wheel.p.z, s.wheel.yaw_deg, s.wheel.pitch_deg);
  } else {
    Log("recenter (%s): seat saved (no earlier seat, wheel stays)", why);
  }
  s.seat = now_seat;
  s.seat_valid = true;
  SaveSeat(s);
}

// Отваря споделената памет на студиото (опит веднъж в секунда, докато студиото не тръгне).
void ConnectStudio(Session& s) {
  if (s.shm_view || GetTickCount64() < s.shm_next_try) return;
  s.shm_next_try = GetTickCount64() + 1000;
  s.shm_map = OpenFileMappingW(FILE_MAP_READ, FALSE, ShmName().c_str());
  if (!s.shm_map) return;
  s.shm_view = MapViewOfFile(s.shm_map, FILE_MAP_READ, 0, 0, sizeof(ShmBlock));
  if (!s.shm_view) {
    CloseHandle(s.shm_map);
    s.shm_map = nullptr;
    return;
  }
  Log("connected to studio shared memory");
}

void LoadHelmet(Session& s);
void ForgetGazeSession(XrSession session);
void UpdateControllers(Session& s, XrTime time);  // по-долу
void WatchGaze();  // по-долу

void UpdateStudio(Session& s, double now) {
  ConnectStudio(s);
  ShmBlock b;
  if (s.shm_view && ReadShmStable(s.shm_view, &b)) s.angle.Update(b);
  bool fresh = s.angle.Fresh(now);
  if (fresh != s.studio_fresh) {
    s.studio_fresh = fresh;
    Log(fresh ? "studio data: live" : "studio data: none or stale, wheel straight");
  }
  bool alive = s.angle.Alive(now);
  if (alive != s.studio_alive) {
    s.studio_alive = alive;
    if (alive && !s.angle.OutOfCar(now))
      LoadHelmet(s);
    else
      s.renderer.SetHelmet(nullptr);
    Log(alive ? "studio running: wheel, hands and helmet as set in studio"
              : "studio not running: wheel, hands and helmet off (fov crop stays)");
  }
  // 10.12: извън колата (по телеметрията на играта в Studio) без каска; воланът и ръцете - ObjectVisible
  bool out = s.angle.OutOfCar(now);
  if (out != s.out_of_car) {
    s.out_of_car = out;
    if (out)
      s.renderer.SetHelmet(nullptr);
    else if (s.studio_alive)
      LoadHelmet(s);
    Log(out ? "game: not in the car (menu, loading): wheel, hands and helmet hidden" : "game: in the car (or not known): wheel, hands and helmet as set in studio");
  }
}

void LoadPlacement(Session& s) {
  std::string text, path = DataPath("wheel_pose.txt");
  s.pose_stamp = FileStamp(path);
  if (ReadFile(path, &text) && ParsePlacement(text, &s.wheel)) {
    s.placed = true;
    Log("wheel pose loaded: (%.3f, %.3f, %.3f), yaw %.1f, pitch %.1f", s.wheel.p.x, s.wheel.p.y, s.wheel.p.z,
        s.wheel.yaw_deg, s.wheel.pitch_deg);
  }
}

// Видът на ръцете към рендера + ред в лога.
void ApplyHandLook(Session& s) {
  const HandStyle& h = s.hand_style;
  s.renderer.SetHandLook(h.mode, h.color, h.opacity);
  if (h.mode == kHandPassthrough)
    Log("hands: passthrough (key color)");
  else
    Log("hands: %s, color %d %d %d, opacity %.2f", HandModeName(h.mode), h.color[0], h.color[1], h.color[2],
        h.opacity);
}

void LoadHandStyle(Session& s) {
  std::string text, path = DataPath("hands.txt");
  s.hands_stamp = FileStamp(path);
  if (ReadFile(path, &text) && ParseHandStyle(text, &s.hand_style))
    Log("hands: margin %.1f mm, hold %d ms", s.hand_style.margin_m * 1000.0f, s.hand_style.hold_ms);
  ApplyHandLook(s);
}

void SaveHandStyle(Session& s) {
  std::string path = DataPath("hands.txt");
  {
    std::ofstream f(path, std::ios::binary | std::ios::trunc);
    f << FormatHandStyle(s.hand_style);
  }
  s.hands_stamp = FileStamp(path);
}

// Студиото е сменило wheel.obj, wheel_pose.txt или hands.txt: презарежда (проверка на 0.5 s).
// Клавишите на действията (actions.h) от bindings.txt; без файл: по подразбиране (Ctrl+Alt+...).
void LoadBindings(Session& s) {
  std::string text, path = DataPath("bindings.txt");
  s.bindings_stamp = FileStamp(path);
  if (!ReadFile(path, &text)) {
    s.bindings = Bindings{};
    return;
  }
  Bindings b;
  if (ParseBindings(text, &b)) {
    s.bindings = b;
    Log("bindings loaded (%s)", path.c_str());
  } else {
    Log("bindings.txt is invalid: keeping previous keys");
  }
}

// Цветът на рамката от fov.txt: сменя се на живо (полето и резолюцията остават от старта на играта).
void LoadBorderColor(Session& s) {
  std::string text, path = DataPath("fov.txt");
  s.fov_stamp = FileStamp(path);
  FovCrop c;
  if (ReadFile(path, &text) && ParseFovCrop(text, &c)) {
    s.renderer.SetBorderColor(c.border);
    Log("border color %d %d %d", c.border[0], c.border[1], c.border[2]);
  }
}

// Каската (helmet.h) от helmet.rgba; без файл: без каска. Сменя се на живо.
void LoadHelmet(Session& s) {
  std::string data, path = DataPath("helmet.rgba");
  s.helmet_stamp = FileStamp(path);
  HelmetImage h;
  if (!ReadFile(path, &data)) {
    if (s.renderer.HasHelmet()) Log("helmet off");
    s.renderer.SetHelmet(nullptr);
    return;
  }
  if (!ParseHelmet(data, &h)) {
    Log("helmet.rgba is invalid: helmet off");
    s.renderer.SetHelmet(nullptr);
    return;
  }
  if (s.renderer.SetHelmet(&h))
    Log("helmet: %ux%u, covers +-%.2f x +-%.2f tangents", h.width, h.height, h.span_x, h.span_y);
}

void WatchFiles(Session& s) {
  if (GetTickCount64() < s.watch_next) return;
  s.watch_next = GetTickCount64() + 500;
  if (FileStamp(DataPath("wheel.obj")) != s.obj_stamp && !LoadGeometry(s)) s.failed = true;
  if (FileStamp(DataPath("wheel_pose.txt")) != s.pose_stamp) LoadPlacement(s);
  if (FileStamp(DataPath("hands.txt")) != s.hands_stamp) LoadHandStyle(s);
  if (FileStamp(DataPath("bindings.txt")) != s.bindings_stamp) LoadBindings(s);
  if (FileStamp(DataPath("fov.txt")) != s.fov_stamp) LoadBorderColor(s);
  if (s.studio_alive && !s.out_of_car && FileStamp(DataPath("helmet.rgba")) != s.helmet_stamp) LoadHelmet(s);
  WatchGaze();
}

// Проследяване на ръцете: два tracker-а, ако runtime-ът и системата го поддържат.
void InitHands(Session& s, XrSystemId system) {
  if (!g_hand_ext) {
    Log("hand tracking: not available in this runtime");
    return;
  }
  XrSystemHandTrackingPropertiesEXT ht{XR_TYPE_SYSTEM_HAND_TRACKING_PROPERTIES_EXT};
  XrSystemProperties props{XR_TYPE_SYSTEM_PROPERTIES};
  props.next = &ht;
  if (XR_FAILED(g_next.GetSystemProperties(g_instance, system, &props)) || !ht.supportsHandTracking) {
    Log("hand tracking: system does not support it");
    return;
  }
  for (int h = 0; h < 2; ++h) {
    XrHandTrackerCreateInfoEXT ci{XR_TYPE_HAND_TRACKER_CREATE_INFO_EXT};
    ci.hand = h == 0 ? XR_HAND_LEFT_EXT : XR_HAND_RIGHT_EXT;
    ci.handJointSet = XR_HAND_JOINT_SET_DEFAULT_EXT;
    XrResult r = g_next.CreateHandTrackerEXT(s.handle, &ci, &s.hand_trackers[h]);
    if (XR_FAILED(r)) {
      Log("xrCreateHandTrackerEXT %s failed (%d)", h == 0 ? "left" : "right", static_cast<int>(r));
      s.hand_trackers[h] = XR_NULL_HANDLE;
    }
  }
  LoadHandStyle(s);
  Log("hand tracking: ready (margin %.1f mm)", s.hand_style.margin_m * 1000.0f);
}

// Ставите на двете ръце за времето на кадъра -> меш в s.hand_tris (в STAGE).
void UpdateHands(Session& s, XrTime time) {
  s.hand_tris.clear();
  s.hand_normals.clear();
  for (int h = 0; h < 2; ++h) {
    if (s.hand_trackers[h] == XR_NULL_HANDLE) continue;
    XrHandJointsLocateInfoEXT li{XR_TYPE_HAND_JOINTS_LOCATE_INFO_EXT};
    li.baseSpace = s.space;
    li.time = time;
    XrHandJointLocationEXT locs[kHandJoints] = {};
    XrHandJointLocationsEXT out{XR_TYPE_HAND_JOINT_LOCATIONS_EXT};
    out.jointCount = kHandJoints;
    out.jointLocations = locs;
    XrResult r = g_next.LocateHandJointsEXT(s.hand_trackers[h], &li, &out);
    bool active = XR_SUCCEEDED(r) && out.isActive;
    JointSample joints[kHandJoints];
    int valid = 0;
    for (int i = 0; i < kHandJoints; ++i) {
      const XrHandJointLocationEXT& l = locs[i];
      joints[i].valid = active && (l.locationFlags & XR_SPACE_LOCATION_POSITION_VALID_BIT) != 0;
      joints[i].p = {l.pose.position.x, l.pose.position.y, l.pose.position.z};
      joints[i].radius = l.radius;
      if (joints[i].valid) ++valid;
    }
    s.hand_result[h] = static_cast<int>(r);
    s.hand_valid[h] = valid;
    // Задържане: изгубена ръка или отделна става остават на последното си място до hold_ms
    const double now = NowSeconds(), hold = s.hand_style.hold_ms * 1e-3;
    int shown = 0;
    for (int i = 0; i < kHandJoints; ++i) {
      if (joints[i].valid) {
        s.last_joints[h][i] = joints[i];
        s.joint_seen_s[h][i] = now;
      } else if (s.last_joints[h][i].valid && now - s.joint_seen_s[h][i] <= hold) {
        joints[i] = s.last_joints[h][i];
      }
      if (joints[i].valid) ++shown;
    }
    if (!s.hand_reported[h] || active != s.hand_active[h]) {
      s.hand_reported[h] = true;
      s.hand_active[h] = active;
      ++s.hand_changes[h];
      if (s.hand_changes[h] <= 20) {
        const XrHandJointLocationEXT& w = locs[kWrist];
        Log("%s hand %s (xrLocateHandJointsEXT %d, isActive %d, %d valid joints, wrist (%.3f, %.3f, %.3f) r %.4f)",
            h == 0 ? "left" : "right", active ? "tracked" : "not tracked", static_cast<int>(r),
            XR_SUCCEEDED(r) ? static_cast<int>(out.isActive) : -1, valid, w.pose.position.x, w.pose.position.y,
            w.pose.position.z, w.radius);
      } else if (s.hand_changes[h] == 21) {
        Log("%s hand: tracking flickers, not logging every change", h ? "right" : "left");
      }
    }
    if (shown == 0) continue;
    AppendHand(s.hand_tris, joints, s.hand_style, &s.hand_normals);  // без китка (и задържана) AppendHand не рисува
  }
  if (!s.renderer.SetHandGeometry(s.hand_tris, s.hand_normals)) s.hand_tris.clear();
}

void LogLayerCost(Session& s, const char* when);
bool FindGameImage(const XrCompositionLayerProjectionView& v, D3D11Renderer::GameImage* out);

void DestroyResources(Session& s) {
  LogLayerCost(s, "end of session");
  for (XrHandTrackerEXT& t : s.hand_trackers) {
    if (t != XR_NULL_HANDLE) g_next.DestroyHandTrackerEXT(t);
    t = XR_NULL_HANDLE;
  }
  if (s.shm_view) UnmapViewOfFile(s.shm_view);
  if (s.shm_map) CloseHandle(s.shm_map);
  s.shm_view = nullptr;
  s.shm_map = nullptr;
  for (Eye& e : s.eyes) {
    if (e.swapchain != XR_NULL_HANDLE) g_next.DestroySwapchain(e.swapchain);
    e.swapchain = XR_NULL_HANDLE;
  }
  if (s.space != XR_NULL_HANDLE) g_next.DestroySpace(s.space);
  s.space = XR_NULL_HANDLE;
  for (XrSpace* sp : {&s.local_space, &s.view_space, &s.ctrl_space[0], &s.ctrl_space[1]}) {
    if (*sp != XR_NULL_HANDLE) g_next.DestroySpace(*sp);
    *sp = XR_NULL_HANDLE;
  }
}

// sRGB формат: VDXR композира в линейно пространство и така цветът на ключа излиза точен.
int64_t PickFormat(XrSession session) {
  uint32_t count = 0;
  if (XR_FAILED(g_next.EnumerateSwapchainFormats(session, 0, &count, nullptr))) return 0;
  std::vector<int64_t> formats(count);
  if (XR_FAILED(g_next.EnumerateSwapchainFormats(session, count, &count, formats.data()))) return 0;
  for (int64_t f : formats)
    if (f == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB || f == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB) return f;
  return 0;
}

bool CreateTarget(Session& s, int target, int32_t width, int32_t height, int64_t format, Eye& e) {
  e.width = width;
  e.height = height;
  XrSwapchainCreateInfo ci{XR_TYPE_SWAPCHAIN_CREATE_INFO};
  ci.usageFlags = XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT | XR_SWAPCHAIN_USAGE_SAMPLED_BIT;
  ci.format = format;
  ci.sampleCount = 1;
  ci.width = static_cast<uint32_t>(width);
  ci.height = static_cast<uint32_t>(height);
  ci.faceCount = 1;
  ci.arraySize = 1;
  ci.mipCount = 1;
  XrResult r = g_next.CreateSwapchain(s.handle, &ci, &e.swapchain);
  if (XR_FAILED(r)) {
    Log("xrCreateSwapchain target %d failed (%d)", target, static_cast<int>(r));
    return false;
  }
  uint32_t count = 0;
  g_next.EnumerateSwapchainImages(e.swapchain, 0, &count, nullptr);
  std::vector<XrSwapchainImageD3D11KHR> images(count, {XR_TYPE_SWAPCHAIN_IMAGE_D3D11_KHR});
  if (XR_FAILED(g_next.EnumerateSwapchainImages(e.swapchain, count, &count,
                                                reinterpret_cast<XrSwapchainImageBaseHeader*>(images.data())))) {
    Log("xrEnumerateSwapchainImages target %d failed", target);
    return false;
  }
  std::vector<ID3D11Texture2D*> textures;
  for (auto& img : images) textures.push_back(img.texture);
  return s.renderer.SetTargets(target, textures, static_cast<DXGI_FORMAT>(format), width, height);
}

// Качество на нашия слой (layer_quality.h, MSAA): чете се веднъж при старта, като swapchain-а.
void LoadLayerQuality(Session& s) {
  std::string text;
  s.quality = LayerQuality{};
  if (ReadFile(DataPath("layer.txt"), &text) && !ParseLayerQuality(text, &s.quality)) s.quality = LayerQuality{};
}

// Ред в лога за цената на нашия слой; nullptr = нулира, без лог.
void LogLayerCost(Session& s, const char* when) {
  double gpu_avg = 0, gpu_max = 0;
  int gpu_n = 0;
  s.renderer.TakeGpuStats(&gpu_avg, &gpu_max, &gpu_n);
  if (when && (s.cpu_frames || s.out_of_view_frames))
    Log("our layer cost (%s): GPU %.2f ms avg / %.2f max (%d frames), CPU %.2f ms avg / %.2f max (%d frames); "
        "wheel out of view %d frames", when, gpu_avg, gpu_max, gpu_n, s.cpu_frames ? s.cpu_sum_ms / s.cpu_frames : 0.0,
        s.cpu_max_ms, s.cpu_frames, s.out_of_view_frames);
  if (when && s.angle_age_n)
    Log("wheel angle age when drawn (studio -> layer): %.1f ms avg / %.1f max (%d frames)",
        s.angle_age_sum_ms / s.angle_age_n, s.angle_age_max_ms, s.angle_age_n);
  s.angle_age_sum_ms = s.angle_age_max_ms = 0;
  s.angle_age_n = 0;
  if (when && s.pose_diff_n)
    Log("composite: game eye pose vs eye pose at display time: %.1f mm avg, %.1f mm / %.2f deg max (%d eyes)",
        s.pose_diff_mm_sum / s.pose_diff_n, s.pose_diff_mm_max, s.pose_diff_deg_max, s.pose_diff_n);
  s.pose_diff_mm_sum = s.pose_diff_mm_max = s.pose_diff_deg_max = 0;
  s.pose_diff_n = 0;
  s.out_of_view_frames = 0;
  s.cpu_sum_ms = s.cpu_max_ms = 0;
  s.cpu_frames = 0;
}

bool InitSession(Session& s, XrSystemId system, ID3D11Device* device) {
  s.border_enabled = !EnvFlag("PRACING_NO_BORDER");
  s.keep_app_alpha = EnvFlag("PRACING_KEEP_APP_ALPHA");
  s.composite = !EnvFlag("PRACING_NO_COMPOSITE");
  XrSystemProperties props{XR_TYPE_SYSTEM_PROPERTIES};
  if (XR_SUCCEEDED(g_next.GetSystemProperties(g_instance, system, &props))) {
    s.max_layers = props.graphicsProperties.maxLayerCount;
    Log("system '%s', max layers %u", props.systemName, s.max_layers);
  }

  XrReferenceSpaceCreateInfo sci{XR_TYPE_REFERENCE_SPACE_CREATE_INFO};
  sci.poseInReferenceSpace.orientation.w = 1;
  sci.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_STAGE;
  if (XR_FAILED(g_next.CreateReferenceSpace(s.handle, &sci, &s.space))) {
    sci.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_LOCAL;
    if (XR_FAILED(g_next.CreateReferenceSpace(s.handle, &sci, &s.space))) {
      Log("cannot create STAGE or LOCAL space");
      return false;
    }
  }
  Log("anchor space: %s", sci.referenceSpaceType == XR_REFERENCE_SPACE_TYPE_STAGE ? "STAGE" : "LOCAL");
  {  // за теста с нулирането: LOCAL (ако котвата е STAGE) и VIEW (главата)
    XrReferenceSpaceCreateInfo ci{XR_TYPE_REFERENCE_SPACE_CREATE_INFO};
    ci.poseInReferenceSpace.orientation.w = 1;
    if (sci.referenceSpaceType == XR_REFERENCE_SPACE_TYPE_STAGE) {
      ci.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_LOCAL;
      if (XR_FAILED(g_next.CreateReferenceSpace(s.handle, &ci, &s.local_space))) s.local_space = XR_NULL_HANDLE;
    }
    ci.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_VIEW;
    if (XR_FAILED(g_next.CreateReferenceSpace(s.handle, &ci, &s.view_space))) s.view_space = XR_NULL_HANDLE;
  }

  XrViewConfigurationView vcv[2] = {{XR_TYPE_VIEW_CONFIGURATION_VIEW}, {XR_TYPE_VIEW_CONFIGURATION_VIEW}};
  uint32_t n = 0;
  if (XR_FAILED(g_next.EnumerateViewConfigurationViews(g_instance, system, XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO,
                                                       2, &n, vcv)) ||
      n != 2) {
    Log("stereo view configuration unavailable (%u views)", n);
    return false;
  }

  int64_t format = PickFormat(s.handle);
  if (!format) {
    Log("no sRGB 8-bit RGBA swapchain format");
    return false;
  }
  if (!s.renderer.Init(device) || !LoadGeometry(s)) return false;
  LoadLayerQuality(s);
  s.renderer.SetKeyColor(s.quality.key[0], s.quality.key[1], s.quality.key[2]);
  s.renderer.SelfTest(static_cast<DXGI_FORMAT>(format));
  s.display_w = vcv[0].recommendedImageRectWidth;
  s.display_h = vcv[0].recommendedImageRectHeight;
  s.renderer.SetWantedSamples(static_cast<UINT>(s.quality.msaa));
  s.renderer.SetKeyEdge(static_cast<float>(s.quality.edge));
  Log("layer quality: msaa %d, black edge %d px, key color %d %d %d, recenter with the headset %s", s.quality.msaa,
      s.quality.edge, s.quality.key[0], s.quality.key[1], s.quality.key[2], s.quality.recenter_auto ? "on" : "off");
  for (int i = 0; i < 2; ++i) {
    if (!CreateTarget(s, i, static_cast<int32_t>(vcv[i].recommendedImageRectWidth),
                      static_cast<int32_t>(vcv[i].recommendedImageRectHeight), format, s.eyes[i]))
      return false;
  }
  LoadPlacement(s);
  LoadSeat(s);
  LoadBindings(s);
  LoadBorderColor(s);
  // каската: чак когато студиото работи (UpdateStudio)
  InitHands(s, system);
  Log("ready: DXGI format %lld, %dx%d per eye, antialiasing %ux", static_cast<long long>(format), s.eyes[0].width,
      s.eyes[0].height, s.renderer.SampleCount());
  return true;
}

bool KeyDown(int vk) { return (GetAsyncKeyState(vk) & 0x8000) != 0; }

// Натиснато ли е действието: клавишът от bindings.txt (с нужните Ctrl/Alt) или бутон, за който казва Studio.
bool ActionDown(const Session& s, int a, uint32_t studio_actions) {
  const KeyCombo& k = s.bindings.keys[a];
  bool key = k.key && KeyDown(k.key) && (!k.ctrl || KeyDown(VK_CONTROL)) && (!k.alt || KeyDown(VK_MENU));
  return key || ((studio_actions >> a) & 1u);
}

void HandleHotkeys(Session& s, double now) {
  const uint32_t studio = s.angle.Actions(now);
  const bool fine = KeyDown(VK_SHIFT);  // само от клавиатурата: по-фини стъпки
  bool down[kActionCount];
  for (int a = 0; a < kActionCount; ++a) down[a] = ActionDown(s, a, studio);
  auto pressed = [&](int a) { return down[a] && !s.act_prev[a]; };  // само при натискане, не докато е задържано

  if (pressed(kActWheelToggle)) {
    s.visible = !s.visible;
    s.probe = true;
    Log("wheel %s", s.visible ? "shown" : "hidden");
  }
  if (pressed(kActWheelPlace)) s.place_requested = true;
  if (pressed(kActRecenter)) s.recenter_requested = true;
  if (pressed(kActReload) && !LoadGeometry(s)) s.failed = true;
  if (pressed(kActHandsToggle)) {
    s.hands_visible = !s.hands_visible;
    Log("hands %s", s.hands_visible ? "shown" : "hidden");
  }
  if (pressed(kActHandsMode)) {
    // истински <-> силует
    s.hand_style.mode = s.hand_style.mode == kHandSilhouette ? kHandPassthrough : kHandSilhouette;
    SaveHandStyle(s);
    ApplyHandLook(s);
  }
  if (pressed(kActBorder)) {
    s.border_enabled = !s.border_enabled;
    Log("black border %s", s.border_enabled ? "on" : "off");
  }
  if (pressed(kActPause)) {
    s.paused = !s.paused;
    Log("layer %s", s.paused ? "PAUSED (game frame passed through untouched)" : "resumed");
  }
  const float margin_step = fine ? 0.0005f : 0.001f;
  bool less = s.act_repeat[kActHandsMarginLess].Fire(down[kActHandsMarginLess]);
  bool more = s.act_repeat[kActHandsMarginMore].Fire(down[kActHandsMarginMore]);
  if (less || more) {
    float m = s.hand_style.margin_m + (more ? margin_step : -margin_step);
    s.hand_style.margin_m = std::clamp(m, kMinHandMarginM, kMaxHandMarginM);
    SaveHandStyle(s);
    Log("hands: margin %.1f mm", s.hand_style.margin_m * 1000.0f);
  }

  const float step = fine ? 0.001f : 0.005f;
  const float deg = fine ? 0.2f : 1.0f;
  bool changed = false;
  for (int a = kActMoveLeft; a <= kActYawRight; ++a) {
    if (!s.act_repeat[a].Fire(down[a]) || !s.placed) continue;
    changed = true;
    switch (a) {
      case kActMoveLeft: MoveWheel(s.wheel, -step, 0, 0); break;
      case kActMoveRight: MoveWheel(s.wheel, step, 0, 0); break;
      case kActMoveUp: MoveWheel(s.wheel, 0, step, 0); break;
      case kActMoveDown: MoveWheel(s.wheel, 0, -step, 0); break;
      case kActMoveToward: MoveWheel(s.wheel, 0, 0, step); break;
      case kActMoveAway: MoveWheel(s.wheel, 0, 0, -step); break;
      case kActTiltUp: s.wheel.pitch_deg += deg; break;
      case kActTiltDown: s.wheel.pitch_deg -= deg; break;
      case kActYawLeft: s.wheel.yaw_deg += deg; break;
      case kActYawRight: s.wheel.yaw_deg -= deg; break;
      default: break;
    }
  }
  if (changed) {
    SavePlacement(s);
    Log("wheel pose: (%.3f, %.3f, %.3f), yaw %.1f, pitch %.1f", s.wheel.p.x, s.wheel.p.y, s.wheel.p.z,
        s.wheel.yaw_deg, s.wheel.pitch_deg);
  }
  for (int a = 0; a < kActionCount; ++a) s.act_prev[a] = down[a];
}

// Взима изображение, рисува, по желание чете пиксела в kProbePoint (в пространството на волана), пуска изображението.
bool DrawTarget(Session& s, int target, Eye& e, const Mat4* wheel_mvp, const Mat4& hands_vp, bool hands,
                Vec3 eye_pos, const std::vector<Vec3>& border, const D3D11Renderer::GameImage* game,
                const float eye_tan[4]) {
  uint32_t index = 0;
  XrSwapchainImageAcquireInfo ai{XR_TYPE_SWAPCHAIN_IMAGE_ACQUIRE_INFO};
  if (XR_FAILED(g_next.AcquireSwapchainImage(e.swapchain, &ai, &index))) return false;
  XrSwapchainImageWaitInfo wi{XR_TYPE_SWAPCHAIN_IMAGE_WAIT_INFO};
  wi.timeout = 100'000'000;  // 100 ms
  XrResult r = g_next.WaitSwapchainImage(e.swapchain, &wi);
  if (r != XR_SUCCESS) {
    // Без успешно чакане не може да се пусне изображението; спираме слоя, вместо да блокираме играта.
    Log("xrWaitSwapchainImage target %d returned %d; disabling", target, static_cast<int>(r));
    s.failed = true;
    return false;
  }
  const float transparent[4] = {0, 0, 0, 0};
  s.renderer.Render(target, index, wheel_mvp, hands ? &hands_vp : nullptr, eye_pos, border, e.width, e.height,
                    transparent, game, eye_tan);
  if (s.probe && target == 0 && wheel_mvp) {
    Vec4 c = Transform(*wheel_mvp, kProbePoint);
    int px = static_cast<int>((c.x / c.w * 0.5f + 0.5f) * e.width);
    int py = static_cast<int>((0.5f - c.y / c.w * 0.5f) * e.height);
    uint8_t rgba[4] = {};
    bool ok = s.renderer.ReadPixel(target, index, px, py, rgba);
    Log("probe: wheel center pixel (%d, %d) %s(%u, %u, %u, %u)", px, py, ok ? "" : "UNREADABLE ", rgba[0], rgba[1],
        rgba[2], rgba[3]);
  }
  XrSwapchainImageReleaseInfo ri{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
  g_next.ReleaseSwapchainImage(e.swapchain, &ri);
  return true;
}

// Рисува двете очи (волан и/или ръце) и попълва нашия projection слой. false = този кадър без нашия слой.
// app_fov: полето на projection слоя на играта за двете очи (nullptr = няма такъв); оттам черната рамка.
// games: картината на играта за двете очи (композиране при намалено поле) или nullptr.
// Полето на очите за следващото пускане (резолюцията при прозорец се избира преди runtime-ът да го каже).
void SaveDisplayFov(Session& s, const XrView views[2]) {
  s.display_checked = true;
  DisplayFov d;
  for (int i = 0; i < 2; ++i)
    d.eyes[i] = {views[i].fov.angleLeft, views[i].fov.angleRight, views[i].fov.angleUp, views[i].fov.angleDown};
  d.width = s.display_w;
  d.height = s.display_h;
  d.valid = true;
  bool same = g_display.valid && g_display.width == d.width && g_display.height == d.height;
  for (int i = 0; i < 2 && same; ++i)
    same = std::fabs(d.eyes[i].left - g_display.eyes[i].left) < 1e-4f &&
           std::fabs(d.eyes[i].right - g_display.eyes[i].right) < 1e-4f &&
           std::fabs(d.eyes[i].up - g_display.eyes[i].up) < 1e-4f &&
           std::fabs(d.eyes[i].down - g_display.eyes[i].down) < 1e-4f;
  if (same) return;
  std::ofstream f(DataPath("display_fov.txt"), std::ios::binary | std::ios::trunc);
  f << FormatDisplayFov(d);
  Log("display fov saved%s", g_crop.WindowActive() ? " (helmet window: restart the game once for the GPU saving)" : "");
}

// Кой е рязал полето (fov_state.txt за Studio): при промяна, лявото око.
void SaveFovState(Session& s, const XrFovf& runtime, const XrFovf& game) {
  FovState st;
  st.runtime = {runtime.angleLeft, runtime.angleRight, runtime.angleUp, runtime.angleDown};
  st.given = g_crop.Active() ? CropFov(st.runtime, g_crop, 0) : st.runtime;
  st.game = {game.angleLeft, game.angleRight, game.angleUp, game.angleDown};
  if (s.fov_state_written && SameFov(st.runtime, s.fov_state.runtime) && SameFov(st.given, s.fov_state.given) &&
      SameFov(st.game, s.fov_state.game))
    return;
  s.fov_state = st;
  s.fov_state_written = true;
  std::ofstream f(DataPath("fov_state.txt"), std::ios::binary | std::ios::trunc);
  f << FormatFovState(st);
}

bool RenderLayer(Session& s, XrTime time, bool wheel_on, bool hands_on, const XrFovf* app_fov,
                 D3D11Renderer::GameImage* games, const XrPosef* eye_poses, XrCompositionLayerProjection& layer,
                 XrCompositionLayerProjectionView out[2]) {
  XrViewLocateInfo li{XR_TYPE_VIEW_LOCATE_INFO};
  li.viewConfigurationType = XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO;
  li.displayTime = time;
  li.space = s.space;
  XrViewState vs{XR_TYPE_VIEW_STATE};
  XrView views[2] = {{XR_TYPE_VIEW}, {XR_TYPE_VIEW}};
  uint32_t n = 0;
  if (XR_FAILED(g_next.LocateViews(s.handle, &li, &vs, 2, &n, views)) || n != 2) return false;
  const XrViewStateFlags needed = XR_VIEW_STATE_POSITION_VALID_BIT | XR_VIEW_STATE_ORIENTATION_VALID_BIT;
  if ((vs.viewStateFlags & needed) != needed) return false;
  if (!s.display_checked) SaveDisplayFov(s, views);
  if (app_fov) SaveFovState(s, views[0].fov, app_fov[0]);
  // При композиране: очите там, откъдето играта е рисувала (иначе VD досмята картината ѝ спрямо нашата, по-късна
  // поза -> при движение на главата „сече“). Полето остава нашето (пълното).
  if (eye_poses)
    for (int i = 0; i < 2; ++i) {
      Pose a = ToPose(views[i].pose), b = ToPose(eye_poses[i]);
      Vec3 d = Sub(a.p, b.p);
      double mm = std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z) * 1000.0;
      double dot = std::fabs(a.q.x * b.q.x + a.q.y * b.q.y + a.q.z * b.q.z + a.q.w * b.q.w);
      double deg = 2.0 * std::acos((std::min)(dot, 1.0)) * 57.2957795;
      s.pose_diff_mm_sum += mm;
      s.pose_diff_mm_max = (std::max)(s.pose_diff_mm_max, mm);
      s.pose_diff_deg_max = (std::max)(s.pose_diff_deg_max, deg);
      ++s.pose_diff_n;
      views[i].pose = eye_poses[i];
    }

  Pose head = ToPose(views[0].pose);
  head.p = Scale(Add(head.p, ToPose(views[1].pose).p), 0.5f);
  // В първите кадри VDXR може да върне глава в (0,0,0); не поставяме волана по такава поза.
  bool head_valid = head.p.x != 0 || head.p.y != 0 || head.p.z != 0;
  if ((!s.placed || s.place_requested) && head_valid) {
    s.wheel = PlaceWheelInFront(head, kPlaceDistance, kPlaceDrop);
    s.placed = true;
    s.place_requested = false;
    s.probe = true;
    SavePlacement(s);
    s.seat = SeatFromHead(head);  // наместен пред главата: това е и седалката
    s.seat_valid = true;
    SaveSeat(s);
    Log("wheel placed at (%.3f, %.3f, %.3f), yaw %.1f", s.wheel.p.x, s.wheel.p.y, s.wheel.p.z, s.wheel.yaw_deg);
  }
  const bool auto_due = s.recenter_at > 0 && NowSeconds() >= s.recenter_at;
  if (auto_due || s.recenter_requested) {
    Pose now_head;
    if (LocateHead(s, time, &now_head)) {   // без валидна глава: опит в следващия кадър
      Recenter(s, now_head, s.recenter_requested ? "action" : "headset recentered");
      s.recenter_requested = false;
      s.recenter_at = -1;
    }
  }
  wheel_on = wheel_on && s.placed;
  const double angle_now = NowSeconds();
  Mat4 model = PoseToMatrix(ToPose(s.wheel, s.angle.Angle(angle_now)));
  if (wheel_on && s.angle.Fresh(angle_now)) {
    const double age = s.angle.AgeS(angle_now) * 1e3;
    s.angle_age_sum_ms += age;
    s.angle_age_max_ms = (std::max)(s.angle_age_max_ms, age);
    ++s.angle_age_n;
  }
  if (wheel_on) {
    // Воланът извън полезрението и на двете очи: не се рисува (и ако няма друго, слоят не се праща: VD не
    // смесва цял кадър с нищо в него)
    bool seen = false;
    for (int i = 0; i < 2 && !seen; ++i) {
      Fov fov{views[i].fov.angleLeft, views[i].fov.angleRight, views[i].fov.angleUp, views[i].fov.angleDown};
      Mat4 mvp = Mul(Mul(ProjectionD3D(fov, kNear, kFar), InversePoseMatrix(ToPose(views[i].pose))), model);
      seen = SphereInFrustum(mvp, {0, 0, 0}, s.wheel_radius);
    }
    if (!seen) {
      wheel_on = false;
      ++s.out_of_view_frames;
    }
  }
  if (hands_on) UpdateHands(s, time);
  hands_on = hands_on && s.renderer.HasHands();

  std::vector<Vec3> border[2];
  bool border_on = false;
  if ((s.border_enabled || games) && app_fov) {  // при композиране рамката е задължителна
    for (int i = 0; i < 2; ++i) {
      const XrFovf& v = views[i].fov;
      const XrFovf& a = app_fov[i];
      border[i] = FovBorder({v.angleLeft, v.angleRight, v.angleUp, v.angleDown},
                            {a.angleLeft, a.angleRight, a.angleUp, a.angleDown});
      border_on |= !border[i].empty();
    }
  }
  if (border_on != s.border_drawn) {
    s.border_drawn = border_on;
    const float kDeg = 57.2957795f;
    if (border_on)
      Log("black border on: game fov (%.1f %.1f %.1f %.1f) is smaller than display (%.1f %.1f %.1f %.1f), left eye",
          app_fov[0].angleLeft * kDeg, app_fov[0].angleRight * kDeg, app_fov[0].angleUp * kDeg,
          app_fov[0].angleDown * kDeg, views[0].fov.angleLeft * kDeg, views[0].fov.angleRight * kDeg,
          views[0].fov.angleUp * kDeg, views[0].fov.angleDown * kDeg);
    else
      Log("black border off");
  }
  if (!wheel_on && !hands_on && !border_on && !games && !s.renderer.HasHelmet()) return false;

  s.renderer.BeginGpuTimer();
  struct EndTimer {
    D3D11Renderer& r;
    ~EndTimer() { r.EndGpuTimer(); }
  } end_timer{s.renderer};
  for (int i = 0; i < 2; ++i) {
    Eye& e = s.eyes[i];
    Fov fov{views[i].fov.angleLeft, views[i].fov.angleRight, views[i].fov.angleUp, views[i].fov.angleDown};
    Mat4 vp = Mul(ProjectionD3D(fov, kNear, kFar), InversePoseMatrix(ToPose(views[i].pose)));
    Mat4 mvp = Mul(vp, model);
    if (games) {
      // частта на играта в NDC на нашето (пълно) поле
      const XrFovf& v = views[i].fov;
      const XrFovf& a = app_fov[i];
      float l = std::tan(v.angleLeft), r = std::tan(v.angleRight), u = std::tan(v.angleUp), d = std::tan(v.angleDown);
      games[i].ndc[0] = (2 * std::tan(a.angleLeft) - (r + l)) / (r - l);
      games[i].ndc[1] = (2 * std::tan(a.angleRight) - (r + l)) / (r - l);
      games[i].ndc[2] = (2 * std::tan(a.angleDown) - (u + d)) / (u - d);
      games[i].ndc[3] = (2 * std::tan(a.angleUp) - (u + d)) / (u - d);
    }
    const float eye_tan[4] = {std::tan(views[i].fov.angleLeft), std::tan(views[i].fov.angleRight),
                              std::tan(views[i].fov.angleUp), std::tan(views[i].fov.angleDown)};
    if (!DrawTarget(s, i, e, wheel_on ? &mvp : nullptr, vp, hands_on, ToPose(views[i].pose).p, border[i],
                    games ? &games[i] : nullptr, eye_tan))
      return false;
    out[i] = {XR_TYPE_COMPOSITION_LAYER_PROJECTION_VIEW};
    out[i].pose = views[i].pose;
    out[i].fov = views[i].fov;
    out[i].subImage.swapchain = e.swapchain;
    out[i].subImage.imageRect = {{0, 0}, {e.width, e.height}};
    out[i].subImage.imageArrayIndex = 0;
  }
  if (wheel_on) s.probe = false;
  layer = {XR_TYPE_COMPOSITION_LAYER_PROJECTION};
  layer.layerFlags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
  layer.space = s.space;
  layer.viewCount = 2;
  layer.views = out;
  return true;
}

// --- куки ---

XrResult XRAPI_CALL Hook_xrCreateSession(XrInstance instance, const XrSessionCreateInfo* info, XrSession* session) {
  XrResult r = g_next.CreateSession(instance, info, session);
  if (XR_FAILED(r)) return r;

  const XrGraphicsBindingD3D11KHR* binding = nullptr;
  for (auto* p = static_cast<const XrBaseInStructure*>(info->next); p; p = p->next)
    if (p->type == XR_TYPE_GRAPHICS_BINDING_D3D11_KHR) binding = reinterpret_cast<const XrGraphicsBindingD3D11KHR*>(p);
  if (!binding) {
    Log("session without D3D11 binding: layer stays passive");
    return r;
  }

  std::lock_guard<std::mutex> lock(g_mutex);
  auto s = std::make_unique<Session>();
  s->handle = *session;
  if (InitSession(*s, info->systemId, binding->device)) {
    g_session = std::move(s);
  } else {
    DestroyResources(*s);
    Log("session init failed: layer stays passive");
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrDestroySession(XrSession session) {
  {
    std::lock_guard<std::mutex> lock(g_mutex);
    if (g_session && g_session->handle == session) {
      DestroyResources(*g_session);
      g_session.reset();
      Log("session destroyed");
    }
  }
  ForgetGazeSession(session);
  return g_next.DestroySession(session);
}

// 09.12: пространството е нулирано (свалени и сложени очила във VD): воланът се мести със същото изместване, за
// да остане на мястото си в стаята, и се записва (следващото пускане е в новите координати).
void FollowSpaceShift(Session& s, const Pose& shift) {
  if (EnvFlag("PRACING_NO_RECENTER_FOLLOW")) return;
  float dp = 0, dr = 0;
  PoseDelta(shift, Pose{{0, 0, 0, 1}, {0, 0, 0}}, &dp, &dr);
  if (dp < 0.005f && dr < 0.5f) return;
  s.wheel = ShiftPlacement(shift, s.wheel);
  SavePlacement(s);
  if (s.seat_valid) {  // седалката е място в стаята, както воланът
    s.seat = ShiftSeat(shift, s.seat);
    SaveSeat(s);
  }
  Log("wheel follows the space reset (%.0f mm, %.1f deg): (%.3f, %.3f, %.3f), yaw %.1f, pitch %.1f", dp * 1000, dr,
      s.wheel.p.x, s.wheel.p.y, s.wheel.p.z, s.wheel.yaw_deg, s.wheel.pitch_deg);
}

// Скок на пространство (нулиране): в лога, с колко и кое (тест 03.12).
void WatchSpaces(Session& s, XrTime time) {
  double now = NowSeconds();
  uint64_t ev = g_space_events.load();
  if (ev != s.space_events_seen) {
    s.space_events_seen = ev;
    Pose shift;
    if (s.recenter.OnEvent(now, &shift)) FollowSpaceShift(s, shift);
    // 10.12: рецентрирали са очилата (или са сложени отново): воланът при седалката, след като проследяването се
    // успокои (половин секунда; следващото събитие отлага)
    if (s.quality.recenter_auto && s.seat_valid && !EnvFlag("PRACING_NO_RECENTER_FOLLOW")) s.recenter_at = now + 0.5;
  }
  auto watch = [&](XrSpace what, XrSpace base, SpaceWatch& w, const char* name) {
    if (what == XR_NULL_HANDLE || base == XR_NULL_HANDLE) return;
    XrSpaceLocation loc{XR_TYPE_SPACE_LOCATION};
    if (XR_FAILED(g_next.LocateSpace(what, base, time, &loc))) return;
    const XrSpaceLocationFlags need = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
    if ((loc.locationFlags & need) != need) return;
    float dp = 0, dr = 0;
    if (w.Update(ToPose(loc.pose), &dp, &dr)) {
      Log("space jump: %s moved %.0f mm, %.1f deg in one frame (now %.3f %.3f %.3f)", name, dp * 1000, dr,
          loc.pose.position.x, loc.pose.position.y, loc.pose.position.z);
      Pose shift;
      if (&w == &s.head_watch && s.recenter.OnJump(now, SpaceShift(w.prev, w.last), &shift)) FollowSpaceShift(s, shift);
    }
  };
  watch(s.view_space, s.space, s.head_watch, "head in anchor space");
  watch(s.space, s.local_space, s.stage_watch, "STAGE vs LOCAL");
}

// Събитията за смяна на пространство (runtime-ът казва, че нулирането мести STAGE/LOCAL и с колко).
XrResult XRAPI_CALL Hook_xrPollEvent(XrInstance instance, XrEventDataBuffer* buffer) {
  XrResult r = g_next.PollEvent(instance, buffer);
  if (r == XR_SUCCESS && buffer && buffer->type == XR_TYPE_EVENT_DATA_REFERENCE_SPACE_CHANGE_PENDING) {
    const auto* e = reinterpret_cast<const XrEventDataReferenceSpaceChangePending*>(buffer);
    ++g_space_events;
    const char* t = e->referenceSpaceType == XR_REFERENCE_SPACE_TYPE_STAGE   ? "STAGE"
                    : e->referenceSpaceType == XR_REFERENCE_SPACE_TYPE_LOCAL ? "LOCAL"
                    : e->referenceSpaceType == XR_REFERENCE_SPACE_TYPE_VIEW  ? "VIEW"
                                                                            : "other";
    const XrPosef& p = e->poseInPreviousSpace;
    Log("space change event: %s, pose valid %d, new origin in previous (%.3f %.3f %.3f), q (%.3f %.3f %.3f %.3f)", t,
        static_cast<int>(e->poseValid), p.position.x, p.position.y, p.position.z, p.orientation.x, p.orientation.y,
        p.orientation.z, p.orientation.w);
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrEndFrame(XrSession session, const XrFrameEndInfo* info) {
  std::lock_guard<std::mutex> lock(g_mutex);
  Session* s = g_session.get();
  if (!s || s->handle != session || s->failed || info->layerCount + 1 > s->max_layers)
    return g_next.EndFrame(session, info);

  double now = NowSeconds();
  WatchSpaces(*s, info->displayTime);
  HandleHotkeys(*s, now);
  UpdateControllers(*s, info->displayTime);
  if (s->paused) return g_next.EndFrame(session, info);  // пауза: кадърът на играта точно както е
  WatchFiles(*s);
  UpdateStudio(*s, now);
  if (s->frames % 900 == 0) {
    std::string types;
    for (uint32_t i = 0; i < info->layerCount; ++i) types += std::to_string(info->layers[i]->type) + " ";
    Log("frame %llu: app layers [%s], blend mode %d, wheel %s, angle %.1f, hands %s (%zu triangles; "
        "left r %d / %d joints, right r %d / %d joints; app hand queries %llu, active %llu)",
        static_cast<unsigned long long>(s->frames), types.c_str(), static_cast<int>(info->environmentBlendMode),
        s->visible && s->angle.Visible(now) ? "visible" : "hidden", s->angle.Angle(now),
        s->hands_visible && s->angle.ObjectVisible(now, kObjHands) ? "visible" : "hidden", s->hand_tris.size() / 3,
        s->hand_result[0], s->hand_valid[0], s->hand_result[1], s->hand_valid[1],
        static_cast<unsigned long long>(g_app_hand_calls.load()),
        static_cast<unsigned long long>(g_app_hand_active.load()));
    LogLayerCost(*s, s->frames ? "last 900 frames" : nullptr);
  }
  ++s->frames;

  // Слоевете на играта. Първият projection слой (картината на играта) дава полето за черната рамка; ако е с
  // BLEND_TEXTURE_SOURCE_ALPHA, правим копие без флага: иначе където alpha на играта е под 1, VD показва камерата.
  std::vector<const XrCompositionLayerBaseHeader*> layers(info->layers, info->layers + info->layerCount);
  XrCompositionLayerProjection opaque_app;
  bool app_changed = false;
  XrFovf app_fov_buf[2];
  const XrFovf* app_fov = nullptr;
  const XrCompositionLayerProjection* app_proj = nullptr;
  uint32_t app_proj_index = 0;
  std::string desc;
  for (uint32_t i = 0; i < info->layerCount; ++i) {
    const XrCompositionLayerBaseHeader* l = info->layers[i];
    XrCompositionLayerFlags flags = 0;
    if (l->type == XR_TYPE_COMPOSITION_LAYER_PROJECTION || l->type == XR_TYPE_COMPOSITION_LAYER_QUAD)
      flags = reinterpret_cast<const XrCompositionLayerProjection*>(l)->layerFlags;  // същото място в двете
    char buf[48];
    std::snprintf(buf, sizeof(buf), "%s%d/flags 0x%llx", i ? ", " : "", static_cast<int>(l->type),
                  static_cast<unsigned long long>(flags));
    desc += buf;
    // Какво играта закача към слоя и към изгледа (напр. 1000024001 = дълбочина, XR_KHR_composition_layer_depth):
    // при композиране то не стига до VD
    for (auto* n = static_cast<const XrBaseInStructure*>(l->next); n; n = n->next)
      desc += " +" + std::to_string(static_cast<int>(n->type));
    if (l->type == XR_TYPE_COMPOSITION_LAYER_PROJECTION) {
      const auto* pv = reinterpret_cast<const XrCompositionLayerProjection*>(l);
      if (pv->viewCount)
        for (auto* n = static_cast<const XrBaseInStructure*>(pv->views[0].next); n; n = n->next)
          desc += " view+" + std::to_string(static_cast<int>(n->type));
    }
    if (l->type != XR_TYPE_COMPOSITION_LAYER_PROJECTION || app_fov) continue;
    const auto* p = reinterpret_cast<const XrCompositionLayerProjection*>(l);
    if (p->viewCount < 2) continue;
    app_fov_buf[0] = p->views[0].fov;
    app_fov_buf[1] = p->views[1].fov;
    app_fov = app_fov_buf;
    app_proj = p;
    app_proj_index = i;
    if (!s->keep_app_alpha && (p->layerFlags & XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT)) {
      opaque_app = *p;
      opaque_app.layerFlags &= ~XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
      layers[i] = reinterpret_cast<const XrCompositionLayerBaseHeader*>(&opaque_app);
      app_changed = true;
    }
  }
  if (desc != s->app_desc) {
    s->app_desc = desc;
    const float kDeg = 57.2957795f;
    if (app_fov)
      Log("game layers: [%s]; game fov left eye (%.1f %.1f %.1f %.1f)%s", desc.c_str(), app_fov[0].angleLeft * kDeg,
          app_fov[0].angleRight * kDeg, app_fov[0].angleUp * kDeg, app_fov[0].angleDown * kDeg,
          app_changed ? "; source alpha removed (game made opaque)" : "");
    else
      Log("game layers: [%s]", desc.c_str());
  }

  XrCompositionLayerProjection layer;
  XrCompositionLayerProjectionView views[2];
  bool wheel_on = s->visible && s->angle.Visible(now);
  bool hands_on = s->hands_visible && s->angle.ObjectVisible(now, kObjHands) &&
                  (s->hand_trackers[0] != XR_NULL_HANDLE || s->hand_trackers[1] != XR_NULL_HANDLE);
  bool border_possible = s->border_enabled && app_fov;
  // Намалено поле: картината на играта в нашия слой (вж. AppSwapchain); ако нещо липсва, играта отива сама.
  D3D11Renderer::GameImage games_buf[2];
  D3D11Renderer::GameImage* games = nullptr;
  XrPosef game_poses[2];
  if (g_crop.Active() && s->composite && app_proj) {
    bool ok = FindGameImage(app_proj->views[0], &games_buf[0]) && FindGameImage(app_proj->views[1], &games_buf[1]);
    // Позите, с които играта е рисувала, в нашето пространство (играта може да ползва друго, напр. LOCAL)
    Pose to_ours{{0, 0, 0, 1}, {0, 0, 0}};
    if (ok && app_proj->space != s->space) {
      XrSpaceLocation loc{XR_TYPE_SPACE_LOCATION};
      const XrSpaceLocationFlags need = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
      ok = XR_SUCCEEDED(g_next.LocateSpace(app_proj->space, s->space, info->displayTime, &loc)) &&
           (loc.locationFlags & need) == need;
      if (ok) to_ours = ToPose(loc.pose);
    }
    for (int i = 0; i < 2 && ok; ++i) game_poses[i] = ToXrPose(ComposePose(to_ours, ToPose(app_proj->views[i].pose)));
    if (ok) games = games_buf;
    if (static_cast<int>(ok) != s->composite_logged) {
      s->composite_logged = ok;
      if (ok) {
        D3D11_TEXTURE2D_DESC td;
        games_buf[0].texture->GetDesc(&td);
        Log("fov crop: game image composited into our layer (%dx%d, format %d); game layer not sent to runtime",
            games_buf[0].width, games_buf[0].height, static_cast<int>(games_buf[0].format));
        Log("fov crop: game texture %ux%u, array %u, samples %u, format %d; left rect (%d,%d) slice %u, right rect "
            "(%d,%d) slice %u, same texture %d", td.Width, td.Height, td.ArraySize, td.SampleDesc.Count,
            static_cast<int>(td.Format), games_buf[0].x, games_buf[0].y, games_buf[0].slice, games_buf[1].x,
            games_buf[1].y, games_buf[1].slice, games_buf[0].texture == games_buf[1].texture);
      }
      else
        Log("fov crop: game swapchain images unknown, game layer sent as is (will look stretched)");
    }
  }
  LARGE_INTEGER t0, t1, freq;
  QueryPerformanceCounter(&t0);
  bool ours = (wheel_on || hands_on || border_possible || games || s->renderer.HasHelmet()) &&
              RenderLayer(*s, info->displayTime, wheel_on, hands_on, app_fov, games, games ? game_poses : nullptr,
                          layer, views);
  QueryPerformanceCounter(&t1);
  QueryPerformanceFrequency(&freq);
  if (ours) {
    double ms = static_cast<double>(t1.QuadPart - t0.QuadPart) * 1000.0 / static_cast<double>(freq.QuadPart);
    s->cpu_sum_ms += ms;
    s->cpu_max_ms = (std::max)(s->cpu_max_ms, ms);
    ++s->cpu_frames;
  }
  if (!ours && !app_changed) return g_next.EndFrame(session, info);

  if (ours && games)
    layers[app_proj_index] = reinterpret_cast<const XrCompositionLayerBaseHeader*>(&layer);  // вместо играта
  else if (ours)
    layers.push_back(reinterpret_cast<const XrCompositionLayerBaseHeader*>(&layer));
  XrFrameEndInfo modified = *info;
  modified.layerCount = static_cast<uint32_t>(layers.size());
  modified.layers = layers.data();

  XrResult r = g_next.EndFrame(session, &modified);
  if (XR_FAILED(r)) {
    // Ако без нашия слой минава, виновен е нашият: изключваме го до края на сесията.
    XrResult plain = g_next.EndFrame(session, info);
    if (XR_SUCCEEDED(plain)) {
      Log("xrEndFrame rejected our layer (%d); disabling", static_cast<int>(r));
      s->failed = true;
    }
    return plain;
  }
  if (ours && !s->submitted_once) {
    s->submitted_once = true;
    Log("first frame with our layer (%u layers total)", modified.layerCount);
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrDestroyInstance(XrInstance instance) {
  {
    std::lock_guard<std::mutex> lock(g_mutex);
    if (g_session) {
      DestroyResources(*g_session);
      g_session.reset();
    }
  }
  XrResult r = g_next.DestroyInstance(instance);
  if (instance == g_instance) {
    g_instance = XR_NULL_HANDLE;
    g_active = false;
  }
  Log("instance destroyed");
  CloseLog();
  return r;
}

// Диагностика: играта (напр. CSP) също пита за ставите. Броим нейните заявки и колко от тях са с активна ръка, за
// да се види в лога дали runtime-ът изобщо дава ръце на когото и да е, или само нашите tracker-и са празни.
// (броячите g_app_hand_calls / g_app_hand_active са горе, при g_hand_ext)

XrResult XRAPI_CALL Hook_xrLocateHandJointsEXT(XrHandTrackerEXT tracker, const XrHandJointsLocateInfoEXT* info,
                                               XrHandJointLocationsEXT* out) {
  XrResult r = g_next.LocateHandJointsEXT(tracker, info, out);
  ++g_app_hand_calls;
  if (XR_SUCCEEDED(r) && out && out->isActive) ++g_app_hand_active;
  return r;
}

// --- Swapchain-ите на играта (за композиране при намалено поле) ---
// VDXR не гледа полето в слоя на играта: опъва картината ѝ върху пълното си поле (при намалено поле всичко изглежда
// по-близо и главата „се върти отзад“, проверено с очилата). Затова при намалено поле слоят рисува картината на
// играта в своя слой с пълното поле (на точното ѝ място) и праща само него. Тук се помни кое изображение е кое.
struct AppSwapchain {
  int64_t format = 0;
  std::vector<ID3D11Texture2D*> images;
  uint32_t acquired = 0;
  // Взетите, но още неосвободени изображения (по ред). Играта може да вземе следващото, преди да е подала
  // текущото (рисува напред) -> тогава последното ВЗЕТО още се рисува; правилното е последното ОСВОБОДЕНО.
  std::deque<uint32_t> in_flight;
  uint32_t released = UINT32_MAX;
  bool ahead_logged = false;
};
std::mutex g_sc_mutex;
std::map<XrSwapchain, AppSwapchain> g_app_swapchains;

XrResult XRAPI_CALL Hook_xrCreateSwapchain(XrSession session, const XrSwapchainCreateInfo* info, XrSwapchain* sc) {
  XrResult r = g_next.CreateSwapchain(session, info, sc);
  if (XR_SUCCEEDED(r)) {
    std::lock_guard<std::mutex> lock(g_sc_mutex);
    g_app_swapchains[*sc].format = info->format;
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrDestroySwapchain(XrSwapchain sc) {
  {
    std::lock_guard<std::mutex> lock(g_sc_mutex);
    g_app_swapchains.erase(sc);
  }
  return g_next.DestroySwapchain(sc);
}

XrResult XRAPI_CALL Hook_xrEnumerateSwapchainImages(XrSwapchain sc, uint32_t capacity, uint32_t* count,
                                                    XrSwapchainImageBaseHeader* images) {
  XrResult r = g_next.EnumerateSwapchainImages(sc, capacity, count, images);
  if (XR_SUCCEEDED(r) && images && capacity && images->type == XR_TYPE_SWAPCHAIN_IMAGE_D3D11_KHR) {
    auto* d3d = reinterpret_cast<XrSwapchainImageD3D11KHR*>(images);
    std::lock_guard<std::mutex> lock(g_sc_mutex);
    auto& entry = g_app_swapchains[sc];
    entry.images.clear();
    for (uint32_t i = 0; i < *count && i < capacity; ++i) entry.images.push_back(d3d[i].texture);
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrAcquireSwapchainImage(XrSwapchain sc, const XrSwapchainImageAcquireInfo* info,
                                                 uint32_t* index) {
  XrResult r = g_next.AcquireSwapchainImage(sc, info, index);
  if (XR_SUCCEEDED(r)) {
    std::lock_guard<std::mutex> lock(g_sc_mutex);
    auto it = g_app_swapchains.find(sc);
    if (it != g_app_swapchains.end()) {
      it->second.acquired = *index;
      it->second.in_flight.push_back(*index);
      if (it->second.in_flight.size() > 8) it->second.in_flight.pop_front();  // не бива да расте без край
    }
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrReleaseSwapchainImage(XrSwapchain sc, const XrSwapchainImageReleaseInfo* info) {
  XrResult r = g_next.ReleaseSwapchainImage(sc, info);
  if (XR_SUCCEEDED(r)) {
    std::lock_guard<std::mutex> lock(g_sc_mutex);
    auto it = g_app_swapchains.find(sc);
    if (it != g_app_swapchains.end() && !it->second.in_flight.empty()) {
      it->second.released = it->second.in_flight.front();  // освобождава се най-старото взето
      it->second.in_flight.pop_front();
    }
  }
  return r;
}

// Изображението на играта за едно око от нейния projection view; false = не се знае (тогава без композиране).
bool FindGameImage(const XrCompositionLayerProjectionView& v, D3D11Renderer::GameImage* out) {
  std::lock_guard<std::mutex> lock(g_sc_mutex);
  auto it = g_app_swapchains.find(v.subImage.swapchain);
  if (it == g_app_swapchains.end()) return false;
  AppSwapchain& a = it->second;
  uint32_t idx = a.released != UINT32_MAX ? a.released : a.acquired;
  if (idx >= a.images.size()) return false;
  if (!a.ahead_logged && !a.in_flight.empty()) {
    a.ahead_logged = true;
    Log("game swapchain: next image already acquired before xrEndFrame (game renders ahead): using the released one");
  }
  out->texture = a.images[idx];
  out->format = static_cast<DXGI_FORMAT>(it->second.format);
  out->x = v.subImage.imageRect.offset.x;
  out->y = v.subImage.imageRect.offset.y;
  out->width = v.subImage.imageRect.extent.width;
  out->height = v.subImage.imageRect.extent.height;
  out->slice = v.subImage.imageArrayIndex;
  return out->texture != nullptr && out->width > 0 && out->height > 0;
}

// --- Намалено поле на играта (fov_crop.h) ---
// Настройката се чете веднъж при създаването на инстанцията: резолюцията се избира от играта при старта, а полето
// трябва да ѝ съответства до края. Слоят сам вика g_next (без куките), т.е. неговият слой е с пълното поле.
// (g_crop е горе, при другите глобални)

void LoadFovCrop() {
  g_crop = FovCrop{};
  std::string text;
  if (!g_active || !ReadFile(DataPath("fov.txt"), &text) || !ParseFovCrop(text, &g_crop)) g_crop = FovCrop{};
  g_display = DisplayFov{};
  if (ReadFile(DataPath("display_fov.txt"), &text)) ParseDisplayFov(text, &g_display);
  if (g_crop.Active())
    Log("fov crop: game gets %.0f%% out / %.0f%% in, %.0f%% up / %.0f%% down of the display fov tangents (border "
        "around it)",
        g_crop.outer * 100, g_crop.inner * 100, g_crop.up * 100, g_crop.down * 100);
  if (g_crop.WindowActive())
    Log("fov crop: window %.2f %.2f %.2f %.2f (tangents left right up down)%s", g_crop.window[0], g_crop.window[1],
        g_crop.window[2], g_crop.window[3], g_display.valid ? "" : "; display fov unknown until the first run");
}

XrResult XRAPI_CALL Hook_xrLocateViews(XrSession session, const XrViewLocateInfo* info, XrViewState* state,
                                       uint32_t capacity, uint32_t* count, XrView* views) {
  XrResult r = g_next.LocateViews(session, info, state, capacity, count, views);
  if (XR_SUCCEEDED(r) && views && capacity && g_crop.Active() &&
      info->viewConfigurationType == XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO) {
    for (uint32_t i = 0; i < *count && i < capacity; ++i) {
      XrFovf& f = views[i].fov;
      Fov c = CropFov({f.angleLeft, f.angleRight, f.angleUp, f.angleDown}, g_crop, i == 0 ? 0 : 1);
      f = {c.left, c.right, c.up, c.down};
    }
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrEnumerateViewConfigurationViews(XrInstance instance, XrSystemId system,
                                                           XrViewConfigurationType type, uint32_t capacity,
                                                           uint32_t* count, XrViewConfigurationView* views) {
  XrResult r = g_next.EnumerateViewConfigurationViews(instance, system, type, capacity, count, views);
  if (XR_SUCCEEDED(r) && views && capacity && g_crop.Active() && type == XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO) {
    for (uint32_t i = 0; i < *count && i < capacity; ++i) {
      XrViewConfigurationView& v = views[i];
      uint32_t w = v.recommendedImageRectWidth, h = v.recommendedImageRectHeight;
      // Без полето на очите (първото пускане): множителите, нагоре/надолу средно; прозорецът не намалява резолюцията.
      float rx = 0.5f * (g_crop.outer + g_crop.inner), ry = 0.5f * (g_crop.up + g_crop.down);
      if (g_display.valid && i < 2) {
        // точно: колко по-тясно е изрязаното поле на това око (всяка страна поотделно)
        CropRatio(g_display.eyes[i], CropFov(g_display.eyes[i], g_crop, static_cast<int>(i)), &rx, &ry);
      }
      v.recommendedImageRectWidth = CropSize(w, rx, v.maxImageRectWidth);
      v.recommendedImageRectHeight = CropSize(h, ry, v.maxImageRectHeight);
      if (i == 0)
        Log("fov crop: game resolution %ux%u instead of %ux%u per eye", v.recommendedImageRectWidth,
            v.recommendedImageRectHeight, w, h);
    }
  }
  return r;
}

// --- Емулиран поглед (gaze.h) ---
// Играта връзва действие към /user/eyes_ext/input/gaze_ext/pose, прави пространство от него и го намира с
// xrLocateSpace(s). Ние помним действията и пространствата и вместо (липсващия) поглед връщаме главата, наведена
// с наклона. Без gaze.txt (`on 1`) всичко отива към runtime-а непроменено; логът пише какво играта иска (проба).
// Сменя се на живо (Studio пише gaze.txt; WatchFiles) -> атомарни: куките се викат и от други нишки на играта.
// Включването важи от следващото пускане (играта пита за очите при старта), наклонът и изключването — веднага.
std::atomic<bool> g_gaze_on{false};
std::atomic<float> g_gaze_pitch{GazeConfig{}.pitch_deg};
uint64_t g_gaze_stamp = 0;
bool g_app_gaze_ext = false;  // приложението е включило XR_EXT_eye_gaze_interaction
std::mutex g_gaze_mutex;
std::vector<XrAction> g_gaze_actions;
struct GazeSpace {
  XrSession session;
  Pose offset;  // poseInActionSpace
};
std::map<XrSpace, GazeSpace> g_gaze_spaces;
std::map<XrSession, XrSpace> g_gaze_view;  // VIEW пространство на сесията (главата)
std::atomic<bool> g_have_gaze_spaces{false};
std::atomic<uint64_t> g_gaze_locates{0};
std::atomic<bool> g_gaze_first_logged{false};

constexpr const char* kGazeProfile = "/interaction_profiles/ext/eye_gaze_interaction";
constexpr const char* kGazePath = "/user/eyes_ext/input/gaze_ext/pose";

bool GazeOn() { return g_gaze_on.load() && g_app_gaze_ext; }

void LoadGaze() {
  GazeConfig g;
  std::string text, path = DataPath("gaze.txt");
  g_gaze_stamp = FileStamp(path);
  if (ReadFile(path, &text) && !ParseGaze(text, &g)) g = GazeConfig{};
  g_gaze_pitch = g.pitch_deg;
  g_gaze_on = g.on;
  Log("gaze: emulation %s (pitch %.1f deg), game %s %s", g.on ? "on" : "off", g.pitch_deg,
      g_app_gaze_ext ? "enabled" : "did not enable", XR_EXT_EYE_GAZE_INTERACTION_EXTENSION_NAME);
}

void WatchGaze() {
  if (g_app_gaze_ext && FileStamp(DataPath("gaze.txt")) != g_gaze_stamp) LoadGaze();
}

std::string PathString(XrInstance instance, XrPath path) {
  if (!g_next.PathToString) return {};
  char buf[XR_MAX_PATH_LENGTH];
  uint32_t n = 0;
  if (XR_FAILED(g_next.PathToString(instance, path, sizeof(buf), &n, buf))) return {};
  return buf;
}

bool IsGazeAction(XrAction a) {
  std::lock_guard<std::mutex> lock(g_gaze_mutex);
  return std::find(g_gaze_actions.begin(), g_gaze_actions.end(), a) != g_gaze_actions.end();
}

// Погледът за пространство `space` спрямо `base` в `time`; false = не е наше пространство или няма глава.
bool EmulatedGaze(XrSpace space, XrSpace base, XrTime time, XrPosef* out) {
  if (!GazeOn() || !g_have_gaze_spaces.load()) return false;
  GazeSpace gs;
  XrSpace view = XR_NULL_HANDLE;
  {
    std::lock_guard<std::mutex> lock(g_gaze_mutex);
    auto it = g_gaze_spaces.find(space);
    if (it == g_gaze_spaces.end()) return false;
    gs = it->second;
    auto v = g_gaze_view.find(gs.session);
    if (v != g_gaze_view.end()) view = v->second;
  }
  if (view == XR_NULL_HANDLE) {
    XrReferenceSpaceCreateInfo ci{XR_TYPE_REFERENCE_SPACE_CREATE_INFO};
    ci.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_VIEW;
    ci.poseInReferenceSpace.orientation.w = 1;
    if (XR_FAILED(g_next.CreateReferenceSpace(gs.session, &ci, &view))) return false;
    std::lock_guard<std::mutex> lock(g_gaze_mutex);
    g_gaze_view[gs.session] = view;
  }
  XrSpaceLocation head{XR_TYPE_SPACE_LOCATION};
  const XrSpaceLocationFlags need = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
  if (XR_FAILED(g_next.LocateSpace(view, base, time, &head)) || (head.locationFlags & need) != need) return false;
  *out = ToXrPose(GazePose(ToPose(head.pose), g_gaze_pitch.load(), gs.offset));
  ++g_gaze_locates;
  if (!g_gaze_first_logged.exchange(true)) Log("gaze: first emulated gaze given to the game");
  return true;
}

constexpr XrSpaceLocationFlags kAllLocationBits =
    XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT |
    XR_SPACE_LOCATION_POSITION_TRACKED_BIT | XR_SPACE_LOCATION_ORIENTATION_TRACKED_BIT;

XrResult XRAPI_CALL Hook_xrGetSystemProperties(XrInstance instance, XrSystemId system, XrSystemProperties* props) {
  XrResult r = g_next.GetSystemProperties(instance, system, props);
  if (XR_FAILED(r)) return r;
  for (auto* p = static_cast<XrBaseOutStructure*>(props->next); p; p = p->next)
    if (p->type == XR_TYPE_SYSTEM_EYE_GAZE_INTERACTION_PROPERTIES_EXT) {
      auto* e = reinterpret_cast<XrSystemEyeGazeInteractionPropertiesEXT*>(p);
      static std::atomic<bool> logged{false};
      if (!logged.exchange(true))
        Log("gaze: game asks if eye gaze is supported; runtime says %d%s", static_cast<int>(e->supportsEyeGazeInteraction),
            GazeOn() ? ", layer says 1" : "");
      if (GazeOn()) e->supportsEyeGazeInteraction = XR_TRUE;
    }
  return r;
}

// --- Местене на волана с контролер (controller_grab.h) ---
// Слоят има свой набор действия (поза на дръжката, grip и trigger на двете ръце). Връзките за touch контролера се
// дават при създаването на инстанцията; ако играта даде свои за същия профил, нашите се добавят към нейните (иначе
// нейните биха заместили нашите). Наборът се закача при нейното xrAttachSessionActionSets и се синхронизира с
// нейното xrSyncActions. Ако runtime-ът откаже повикване с нашия набор, то се повтаря точно както е от играта.
struct CtrlFns {
  PFN_xrStringToPath StringToPath;
  PFN_xrCreateActionSet CreateActionSet;
  PFN_xrCreateAction CreateAction;
  PFN_xrAttachSessionActionSets AttachSessionActionSets;
  PFN_xrSyncActions SyncActions;
  PFN_xrGetActionStateFloat GetActionStateFloat;
};
CtrlFns g_cf{};
struct Controllers {
  bool ready = false;
  XrActionSet set = XR_NULL_HANDLE;
  XrAction pose = XR_NULL_HANDLE, squeeze = XR_NULL_HANDLE, trigger = XR_NULL_HANDLE;
  XrPath hand[2] = {XR_NULL_PATH, XR_NULL_PATH};
  XrPath profile = XR_NULL_PATH;
  std::vector<XrActionSuggestedBinding> bindings;
};
Controllers g_ctrl;
std::atomic<XrSession> g_ctrl_attached{XR_NULL_HANDLE};
std::atomic<uint64_t> g_ctrl_syncs{0};
constexpr const char* kTouchProfile = "/interaction_profiles/oculus/touch_controller";
const char* kHandName[2] = {"left", "right"};

XrResult SuggestWithOurs(XrInstance instance, const XrInteractionProfileSuggestedBinding* s) {
  if (!g_ctrl.ready || s->interactionProfile != g_ctrl.profile) return g_next.SuggestInteractionProfileBindings(instance, s);
  std::vector<XrActionSuggestedBinding> all(s->suggestedBindings, s->suggestedBindings + s->countSuggestedBindings);
  all.insert(all.end(), g_ctrl.bindings.begin(), g_ctrl.bindings.end());
  XrInteractionProfileSuggestedBinding m = *s;
  m.countSuggestedBindings = static_cast<uint32_t>(all.size());
  m.suggestedBindings = all.data();
  XrResult r = g_next.SuggestInteractionProfileBindings(instance, &m);
  if (XR_SUCCEEDED(r)) {
    Log("controllers: our bindings added to the game's touch controller bindings");
    return r;
  }
  Log("controllers: game's touch bindings with ours refused (%d): game's only", static_cast<int>(r));
  return g_next.SuggestInteractionProfileBindings(instance, s);
}

void InitControllers() {
  g_ctrl = Controllers{};
  if (EnvFlag("PRACING_NO_CONTROLLERS")) {
    Log("controllers: off (PRACING_NO_CONTROLLERS)");
    return;
  }
  // 09.12: iRacing падна (0xC0000005 в играта, 32 s след старта) при първото пускане с нашите действия на
  // контролерите; AC с тях работи. Докато не е ясно, в iRacing не се пипа входът на играта.
  // PRACING_CONTROLLERS=1 ги включва и там (за проба).
  char exe[MAX_PATH] = {};
  GetModuleFileNameA(nullptr, exe, MAX_PATH);
  std::string lower(exe);
  for (char& c : lower) c = static_cast<char>(tolower(static_cast<unsigned char>(c)));
  if (lower.find("iracingsim") != std::string::npos && !EnvFlag("PRACING_CONTROLLERS")) {
    Log("controllers: off in iRacing (its input is left alone; PRACING_CONTROLLERS=1 to try)");
    return;
  }
  auto opt = [](const char* name, auto* fn) {
    if (XR_FAILED(g_next_gipa(g_instance, name, reinterpret_cast<PFN_xrVoidFunction*>(fn)))) *fn = nullptr;
  };
  opt("xrStringToPath", &g_cf.StringToPath);
  opt("xrCreateActionSet", &g_cf.CreateActionSet);
  opt("xrCreateAction", &g_cf.CreateAction);
  opt("xrAttachSessionActionSets", &g_cf.AttachSessionActionSets);
  opt("xrSyncActions", &g_cf.SyncActions);
  opt("xrGetActionStateFloat", &g_cf.GetActionStateFloat);
  if (!g_cf.StringToPath || !g_cf.CreateActionSet || !g_cf.CreateAction || !g_cf.AttachSessionActionSets ||
      !g_cf.SyncActions || !g_cf.GetActionStateFloat || !g_next.SuggestInteractionProfileBindings ||
      !g_next.CreateActionSpace || !g_next.PathToString) {
    Log("controllers: runtime lacks action functions: wheel placement with controllers off");
    return;
  }
  XrActionSetCreateInfo si{XR_TYPE_ACTION_SET_CREATE_INFO};
  strcpy_s(si.actionSetName, "pracing_wheel_place");
  strcpy_s(si.localizedActionSetName, "PRacing wheel placement");
  XrResult r = g_cf.CreateActionSet(g_instance, &si, &g_ctrl.set);
  if (XR_FAILED(r)) {
    Log("controllers: xrCreateActionSet failed (%d): off", static_cast<int>(r));
    return;
  }
  g_cf.StringToPath(g_instance, "/user/hand/left", &g_ctrl.hand[0]);
  g_cf.StringToPath(g_instance, "/user/hand/right", &g_ctrl.hand[1]);
  auto make = [](const char* name, const char* label, XrActionType type, XrAction* out) {
    XrActionCreateInfo ai{XR_TYPE_ACTION_CREATE_INFO};
    strcpy_s(ai.actionName, name);
    strcpy_s(ai.localizedActionName, label);
    ai.actionType = type;
    ai.countSubactionPaths = 2;
    ai.subactionPaths = g_ctrl.hand;
    return XR_SUCCEEDED(g_cf.CreateAction(g_ctrl.set, &ai, out));
  };
  if (!make("grip_pose", "Wheel placement hand", XR_ACTION_TYPE_POSE_INPUT, &g_ctrl.pose) ||
      !make("squeeze", "Wheel placement grip", XR_ACTION_TYPE_FLOAT_INPUT, &g_ctrl.squeeze) ||
      !make("trigger", "Wheel placement trigger", XR_ACTION_TYPE_FLOAT_INPUT, &g_ctrl.trigger)) {
    Log("controllers: xrCreateAction failed: off");
    return;
  }
  g_cf.StringToPath(g_instance, kTouchProfile, &g_ctrl.profile);
  for (int h = 0; h < 2; ++h) {
    struct { XrAction a; const char* input; } list[] = {
        {g_ctrl.pose, "grip/pose"}, {g_ctrl.squeeze, "squeeze/value"}, {g_ctrl.trigger, "trigger/value"}};
    for (auto& e : list) {
      std::string path = std::string("/user/hand/") + kHandName[h] + "/input/" + e.input;
      XrPath p = XR_NULL_PATH;
      g_cf.StringToPath(g_instance, path.c_str(), &p);
      g_ctrl.bindings.push_back({e.a, p});
    }
  }
  XrInteractionProfileSuggestedBinding sb{XR_TYPE_INTERACTION_PROFILE_SUGGESTED_BINDING};
  sb.interactionProfile = g_ctrl.profile;
  sb.countSuggestedBindings = static_cast<uint32_t>(g_ctrl.bindings.size());
  sb.suggestedBindings = g_ctrl.bindings.data();
  r = g_next.SuggestInteractionProfileBindings(g_instance, &sb);
  if (XR_FAILED(r)) {
    Log("controllers: touch controller bindings refused (%d): off", static_cast<int>(r));
    return;
  }
  g_ctrl.ready = true;
  Log("controllers: ready (grip + trigger on one hand moves the wheel)");
}

XrResult XRAPI_CALL Hook_xrAttachSessionActionSets(XrSession session, const XrSessionActionSetsAttachInfo* info) {
  if (!g_ctrl.ready || !info) return g_cf.AttachSessionActionSets(session, info);
  std::vector<XrActionSet> sets(info->actionSets, info->actionSets + info->countActionSets);
  sets.push_back(g_ctrl.set);
  XrSessionActionSetsAttachInfo a = *info;
  a.countActionSets = static_cast<uint32_t>(sets.size());
  a.actionSets = sets.data();
  XrResult r = g_cf.AttachSessionActionSets(session, &a);
  if (XR_SUCCEEDED(r)) {
    g_ctrl_attached = session;
    Log("controllers: our action set attached with the game's %u", info->countActionSets);
    return r;
  }
  Log("controllers: attaching with our action set refused (%d): game's sets only", static_cast<int>(r));
  return g_cf.AttachSessionActionSets(session, info);
}

XrResult XRAPI_CALL Hook_xrSyncActions(XrSession session, const XrActionsSyncInfo* info) {
  if (!info || g_ctrl_attached.load() != session) return g_cf.SyncActions(session, info);
  std::vector<XrActiveActionSet> act(info->activeActionSets, info->activeActionSets + info->countActiveActionSets);
  act.push_back({g_ctrl.set, XR_NULL_PATH});
  XrActionsSyncInfo si = *info;
  si.countActiveActionSets = static_cast<uint32_t>(act.size());
  si.activeActionSets = act.data();
  XrResult r = g_cf.SyncActions(session, &si);
  if (XR_FAILED(r)) return g_cf.SyncActions(session, info);
  ++g_ctrl_syncs;
  return r;
}

float ActionFloat(Session& s, XrAction a, int h) {
  XrActionStateGetInfo gi{XR_TYPE_ACTION_STATE_GET_INFO};
  gi.action = a;
  gi.subactionPath = g_ctrl.hand[h];
  XrActionStateFloat st{XR_TYPE_ACTION_STATE_FLOAT};
  if (XR_FAILED(g_cf.GetActionStateFloat(s.handle, &gi, &st)) || !st.isActive) return 0.0f;
  return st.currentState;
}

bool LocateController(Session& s, int h, XrTime time, Pose* out) {
  if (s.ctrl_space[h] == XR_NULL_HANDLE) {
    XrActionSpaceCreateInfo ci{XR_TYPE_ACTION_SPACE_CREATE_INFO};
    ci.action = g_ctrl.pose;
    ci.subactionPath = g_ctrl.hand[h];
    ci.poseInActionSpace.orientation.w = 1;
    if (XR_FAILED(g_next.CreateActionSpace(s.handle, &ci, &s.ctrl_space[h]))) return false;
  }
  XrSpaceLocation loc{XR_TYPE_SPACE_LOCATION};
  const XrSpaceLocationFlags need = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
  if (XR_FAILED(g_next.LocateSpace(s.ctrl_space[h], s.space, time, &loc)) || (loc.locationFlags & need) != need)
    return false;
  *out = ToPose(loc.pose);
  return true;
}

// Следи ли се ръката от камерите (XR_EXT_hand_tracking). Тогава бутоните на „контролера“ са жестове на ръката.
bool HandTracked(Session& s, int h, XrTime time) {
  if (s.hand_trackers[h] == XR_NULL_HANDLE) return false;
  XrHandJointsLocateInfoEXT li{XR_TYPE_HAND_JOINTS_LOCATE_INFO_EXT};
  li.baseSpace = s.space;
  li.time = time;
  XrHandJointLocationEXT locs[kHandJoints] = {};
  XrHandJointLocationsEXT out{XR_TYPE_HAND_JOINT_LOCATIONS_EXT};
  out.jointCount = kHandJoints;
  out.jointLocations = locs;
  return XR_SUCCEEDED(g_next.LocateHandJointsEXT(s.hand_trackers[h], &li, &out)) && out.isActive;
}

void UpdateControllers(Session& s, XrTime time) {
  if (!g_ctrl.ready || g_ctrl_attached.load() != s.handle) return;
  uint64_t syncs = g_ctrl_syncs.load();
  if (syncs == 0) {
    if (!s.ctrl_nosync_logged && s.frames > 300) {
      s.ctrl_nosync_logged = true;
      Log("controllers: game does not call xrSyncActions: wheel placement with controllers off");
    }
    return;
  }
  if (syncs == s.ctrl_syncs_seen) return;  // нищо ново от runtime-а
  s.ctrl_syncs_seen = syncs;
  for (int h = 0; h < 2; ++h) {
    if (s.grab_hand >= 0 && s.grab_hand != h) continue;
    bool before = s.grab_hand == h;
    float squeeze = ActionFloat(s, g_ctrl.squeeze, h), trigger = ActionFloat(s, g_ctrl.trigger, h);
    if (!before && !GrabHeld(false, squeeze, trigger)) {
      s.grab_refused_logged[h] = false;
      continue;
    }
    GrabStep step = NextGrabStep(before, squeeze, trigger, HandTracked(s, h, time));
    if (step == GrabStep::kNone) {
      if (!s.grab_refused_logged[h]) {
        s.grab_refused_logged[h] = true;
        Log("controllers: %s grip + trigger ignored: the hand is tracked (gesture, not a controller)", kHandName[h]);
      }
      continue;
    }
    if (step == GrabStep::kCancel) {
      s.grab_hand = -1;
      s.wheel = s.grab_start;
      Log("controllers: %s hand grab cancelled (the hand is tracked): wheel back where it was", kHandName[h]);
      continue;
    }
    Pose c;
    bool located = LocateController(s, h, time, &c);
    if (step == GrabStep::kStart) {
      if (!located || !s.placed) continue;
      s.grab_off = GrabOffset(c, s.wheel);
      s.grab_start = s.wheel;
      s.grab_hand = h;
      Log("controllers: %s hand grabbed the wheel", kHandName[h]);
    } else if (step == GrabStep::kFollow) {
      if (located) s.wheel = GrabFollow(c, s.grab_off);
    } else {
      s.grab_hand = -1;
      SavePlacement(s);
      Log("wheel pose (controller): (%.3f, %.3f, %.3f), yaw %.1f, pitch %.1f", s.wheel.p.x, s.wheel.p.y, s.wheel.p.z,
          s.wheel.yaw_deg, s.wheel.pitch_deg);
    }
  }
}

XrResult XRAPI_CALL Hook_xrSuggestInteractionProfileBindings(XrInstance instance,
                                                            const XrInteractionProfileSuggestedBinding* s) {
  std::string profile = PathString(instance, s->interactionProfile);
  bool gaze = profile == kGazeProfile;
  if (gaze) {
    std::lock_guard<std::mutex> lock(g_gaze_mutex);
    for (uint32_t i = 0; i < s->countSuggestedBindings; ++i)
      if (PathString(instance, s->suggestedBindings[i].binding) == kGazePath)
        g_gaze_actions.push_back(s->suggestedBindings[i].action);
  }
  XrResult r = SuggestWithOurs(instance, s);
  Log("game input profile %s (%u bindings): %d%s", profile.c_str(), s->countSuggestedBindings, static_cast<int>(r),
      gaze ? " (eye gaze)" : "");
  return r;
}

XrResult XRAPI_CALL Hook_xrCreateActionSpace(XrSession session, const XrActionSpaceCreateInfo* info, XrSpace* space) {
  XrResult r = g_next.CreateActionSpace(session, info, space);
  if (XR_SUCCEEDED(r) && IsGazeAction(info->action)) {
    std::lock_guard<std::mutex> lock(g_gaze_mutex);
    g_gaze_spaces[*space] = {session, ToPose(info->poseInActionSpace)};
    g_have_gaze_spaces = true;
    Log("gaze: game created its eye gaze space%s", GazeOn() ? " (emulated)" : "");
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrDestroySpace(XrSpace space) {
  if (g_have_gaze_spaces.load()) {
    std::lock_guard<std::mutex> lock(g_gaze_mutex);
    g_gaze_spaces.erase(space);
  }
  return g_next.DestroySpace(space);
}

XrResult XRAPI_CALL Hook_xrGetActionStatePose(XrSession session, const XrActionStateGetInfo* info,
                                              XrActionStatePose* state) {
  XrResult r = g_next.GetActionStatePose(session, info, state);
  if (XR_SUCCEEDED(r) && GazeOn() && IsGazeAction(info->action)) state->isActive = XR_TRUE;
  return r;
}

XrResult XRAPI_CALL Hook_xrLocateSpace(XrSpace space, XrSpace base, XrTime time, XrSpaceLocation* loc) {
  XrPosef pose;
  if (!EmulatedGaze(space, base, time, &pose)) return g_next.LocateSpace(space, base, time, loc);
  loc->pose = pose;
  loc->locationFlags = kAllLocationBits;
  for (auto* p = static_cast<XrBaseOutStructure*>(loc->next); p; p = p->next) {
    if (p->type == XR_TYPE_EYE_GAZE_SAMPLE_TIME_EXT) reinterpret_cast<XrEyeGazeSampleTimeEXT*>(p)->time = time;
    if (p->type == XR_TYPE_SPACE_VELOCITY) {
      auto* v = reinterpret_cast<XrSpaceVelocity*>(p);
      v->velocityFlags = 0;
      v->linearVelocity = {0, 0, 0};
      v->angularVelocity = {0, 0, 0};
    }
  }
  return XR_SUCCESS;
}

XrResult LocateSpacesWith(PFN_xrLocateSpaces next, XrSession session, const XrSpacesLocateInfo* info,
                          XrSpaceLocations* out) {
  XrResult r = next(session, info, out);
  if (XR_FAILED(r) || !GazeOn() || !g_have_gaze_spaces.load()) return r;
  for (uint32_t i = 0; i < info->spaceCount && i < out->locationCount; ++i) {
    XrPosef pose;
    if (EmulatedGaze(info->spaces[i], info->baseSpace, info->time, &pose)) {
      out->locations[i].pose = pose;
      out->locations[i].locationFlags = kAllLocationBits;
    }
  }
  return r;
}
XrResult XRAPI_CALL Hook_xrLocateSpaces(XrSession s, const XrSpacesLocateInfo* i, XrSpaceLocations* o) {
  return LocateSpacesWith(g_next.LocateSpaces, s, i, o);
}
XrResult XRAPI_CALL Hook_xrLocateSpacesKHR(XrSession s, const XrSpacesLocateInfo* i, XrSpaceLocations* o) {
  return LocateSpacesWith(g_next.LocateSpacesKHR, s, i, o);
}

// Сесията свършва: VIEW пространството на погледа се маха (пространствата на играта ги маха тя).
void ForgetGazeSession(XrSession session) {
  XrSpace view = XR_NULL_HANDLE;
  {
    std::lock_guard<std::mutex> lock(g_gaze_mutex);
    auto it = g_gaze_view.find(session);
    if (it != g_gaze_view.end()) {
      view = it->second;
      g_gaze_view.erase(it);
    }
    for (auto it2 = g_gaze_spaces.begin(); it2 != g_gaze_spaces.end();)
      it2 = it2->second.session == session ? g_gaze_spaces.erase(it2) : std::next(it2);
  }
  if (view != XR_NULL_HANDLE) g_next.DestroySpace(view);
  uint64_t n = g_gaze_locates.exchange(0);
  if (n) Log("gaze: %llu emulated gaze locations this session", static_cast<unsigned long long>(n));
}

XrResult XRAPI_CALL Layer_xrGetInstanceProcAddr(XrInstance instance, const char* name, PFN_xrVoidFunction* fn) {
  std::string_view n(name);
  if (n == "xrGetInstanceProcAddr") {
    *fn = reinterpret_cast<PFN_xrVoidFunction>(&Layer_xrGetInstanceProcAddr);
    return XR_SUCCESS;
  }
  if (!g_next_gipa) return XR_ERROR_HANDLE_INVALID;
  if (g_active && instance == g_instance) {
    if (n == "xrCreateSession") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrCreateSession);
    else if (n == "xrDestroySession") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrDestroySession);
    else if (n == "xrEndFrame") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrEndFrame);
    else if (n == "xrPollEvent" && g_next.PollEvent) *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrPollEvent);
    else if (n == "xrDestroyInstance") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrDestroyInstance);
    else if (n == "xrLocateViews") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrLocateViews);
    else if (n == "xrCreateSwapchain") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrCreateSwapchain);
    else if (n == "xrDestroySwapchain") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrDestroySwapchain);
    else if (n == "xrEnumerateSwapchainImages")
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrEnumerateSwapchainImages);
    else if (n == "xrAcquireSwapchainImage")
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrAcquireSwapchainImage);
    else if (n == "xrReleaseSwapchainImage")
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrReleaseSwapchainImage);
    else if (n == "xrEnumerateViewConfigurationViews")
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrEnumerateViewConfigurationViews);
    else if (n == "xrLocateHandJointsEXT" && g_next.LocateHandJointsEXT)
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrLocateHandJointsEXT);
    else if (n == "xrGetSystemProperties") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrGetSystemProperties);
    else if (n == "xrSuggestInteractionProfileBindings" && g_next.SuggestInteractionProfileBindings && g_next.PathToString)
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrSuggestInteractionProfileBindings);
    else if (n == "xrCreateActionSpace" && g_next.CreateActionSpace)
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrCreateActionSpace);
    else if (n == "xrGetActionStatePose" && g_next.GetActionStatePose)
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrGetActionStatePose);
    else if (n == "xrAttachSessionActionSets" && g_ctrl.ready)
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrAttachSessionActionSets);
    else if (n == "xrSyncActions" && g_ctrl.ready) *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrSyncActions);
    else if (n == "xrDestroySpace") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrDestroySpace);
    else if (n == "xrLocateSpace") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrLocateSpace);
    else if (n == "xrLocateSpaces" && g_next.LocateSpaces)
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrLocateSpaces);
    else if (n == "xrLocateSpacesKHR" && g_next.LocateSpacesKHR)
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrLocateSpacesKHR);
    else return g_next_gipa(instance, name, fn);
    return XR_SUCCESS;
  }
  return g_next_gipa(instance, name, fn);
}

XrResult XRAPI_CALL Layer_xrCreateApiLayerInstance(const XrInstanceCreateInfo* info, const XrApiLayerCreateInfo* layer_info,
                                                   XrInstance* instance) {
  if (!layer_info || !layer_info->nextInfo) return XR_ERROR_INITIALIZATION_FAILED;
  g_next_gipa = layer_info->nextInfo->nextGetInstanceProcAddr;
  XrApiLayerCreateInfo next_info = *layer_info;
  next_info.nextInfo = layer_info->nextInfo->next;
  auto create = layer_info->nextInfo->nextCreateApiLayerInstance;

  bool d3d11 = false, app_hands = false;
  for (uint32_t i = 0; i < info->enabledExtensionCount; ++i) {
    if (std::strcmp(info->enabledExtensionNames[i], XR_KHR_D3D11_ENABLE_EXTENSION_NAME) == 0) d3d11 = true;
    if (std::strcmp(info->enabledExtensionNames[i], XR_EXT_HAND_TRACKING_EXTENSION_NAME) == 0) app_hands = true;
  }
  g_app_gaze_ext = false;
  std::string app_exts;
  for (uint32_t i = 0; i < info->enabledExtensionCount; ++i) {
    if (std::strcmp(info->enabledExtensionNames[i], XR_EXT_EYE_GAZE_INTERACTION_EXTENSION_NAME) == 0)
      g_app_gaze_ext = true;
    app_exts += std::string(i ? " " : "") + info->enabledExtensionNames[i];
  }
  char* no_hands = nullptr;
  size_t len = 0;
  bool hands_off = _dupenv_s(&no_hands, &len, "PRACING_NO_HANDS") == 0 && no_hands && no_hands[0] == '1';
  std::free(no_hands);

  // Ръцете искат XR_EXT_hand_tracking: добавяме го към разширенията на приложението. Ако runtime-ът го няма,
  // инстанцията се създава точно както я е поискало приложението.
  XrResult r = XR_ERROR_INITIALIZATION_FAILED;
  bool created = false;
  g_hand_ext = app_hands;
  if (d3d11 && !app_hands && !hands_off) {
    std::vector<const char*> exts(info->enabledExtensionNames, info->enabledExtensionNames + info->enabledExtensionCount);
    exts.push_back(XR_EXT_HAND_TRACKING_EXTENSION_NAME);
    XrInstanceCreateInfo with_hands = *info;
    with_hands.enabledExtensionCount = static_cast<uint32_t>(exts.size());
    with_hands.enabledExtensionNames = exts.data();
    r = create(&with_hands, &next_info, instance);
    created = g_hand_ext = XR_SUCCEEDED(r);
    if (!created)
      Log("runtime refused %s (%d): no hands", XR_EXT_HAND_TRACKING_EXTENSION_NAME, static_cast<int>(r));
  }
  if (!created) r = create(info, &next_info, instance);
  if (XR_FAILED(r)) return r;

  g_instance = *instance;
  Log("instance for '%s' (engine '%s'), D3D11: %s, hand tracking: %s", info->applicationInfo.applicationName,
      info->applicationInfo.engineName, d3d11 ? "yes" : "no",
      g_hand_ext ? (app_hands ? "enabled by app" : "enabled by layer") : "off");
  g_active = d3d11 && LoadAllNext();
  if (!g_active) Log("layer passive for this instance");
  Log("game extensions: %s", app_exts.c_str());
  LoadFovCrop();
  if (g_active) LoadGaze();
  g_ctrl_attached = XR_NULL_HANDLE;
  g_ctrl_syncs = 0;
  if (g_active) InitControllers();
  return r;
}

}  // namespace
}  // namespace pracing

extern "C" __declspec(dllexport) XrResult XRAPI_CALL xrNegotiateLoaderApiLayerInterface(
    const XrNegotiateLoaderInfo* loader_info, const char* layer_name, XrNegotiateApiLayerRequest* request) {
  using namespace pracing;
  if (!loader_info || !request || loader_info->structType != XR_LOADER_INTERFACE_STRUCT_LOADER_INFO ||
      loader_info->structVersion != XR_LOADER_INFO_STRUCT_VERSION ||
      loader_info->structSize != sizeof(XrNegotiateLoaderInfo))
    return XR_ERROR_INITIALIZATION_FAILED;
  if (request->structType != XR_LOADER_INTERFACE_STRUCT_API_LAYER_REQUEST ||
      request->structVersion != XR_API_LAYER_INFO_STRUCT_VERSION ||
      request->structSize != sizeof(XrNegotiateApiLayerRequest))
    return XR_ERROR_INITIALIZATION_FAILED;
  if (loader_info->minInterfaceVersion > XR_CURRENT_LOADER_API_LAYER_VERSION ||
      loader_info->maxInterfaceVersion < XR_CURRENT_LOADER_API_LAYER_VERSION)
    return XR_ERROR_INITIALIZATION_FAILED;
  if (layer_name && std::strcmp(layer_name, kLayerName) != 0) return XR_ERROR_INITIALIZATION_FAILED;

  request->layerInterfaceVersion = XR_CURRENT_LOADER_API_LAYER_VERSION;
  request->layerApiVersion = XR_CURRENT_API_VERSION;
  request->getInstanceProcAddr = &Layer_xrGetInstanceProcAddr;
  request->createApiLayerInstance = &Layer_xrCreateApiLayerInstance;
  Log("negotiated with loader");
  return XR_SUCCESS;
}
