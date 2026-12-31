// PRacing MR: OpenXR API layer.
// Рисува 3D меша на волана (%LOCALAPPDATA%\PRacing-MR\wheel.obj, от `pracing-mesh`) в цвета на ключа (128, 0, 128)
// като допълнителен projection слой с alpha. Virtual Desktop (VR Passthrough + chroma key) пробива цвета до пасстру,
// т.е. на мястото на меша се вижда истинският волан. Без wheel.obj рисува тестови фигури (квадрат и пръстен).
// Позата на волана е в STAGE и се пази в %LOCALAPPDATA%\PRacing-MR\wheel_pose.ini.
// Ъгълът на волана идва от PRacing MR Studio през споделената памет (shm_layout.h) и мешът се върти около оста си
// със забавяне, равно на закъснението на камерата. Без студио мешът стои прав. wheel.obj и wheel_pose.ini се
// презареждат сами, когато студиото ги промени.
//
// Клавиши по подразбиране (работят и без фокус; Ctrl+Shift+F9/F10 са заети от nextlevelfps). Със Shift стъпката е
// по-фина. Сменят се от Studio (bindings.ini, actions.h); там се връзват и бутони от волана/бутон бокса.
//   Ctrl+Alt+M              показва/скрива волана
//   Ctrl+F12                overlay в играта (overlay_menu.h): Ctrl+стрелки избират/сменят, Ctrl+Enter натиска
//   Ctrl+Alt+H              показва/скрива ръцете
//   Ctrl+Alt+P              пауза на целия слой (кадърът на играта минава непипнат) вкл./изкл.
//   Ctrl+Alt+Space          Recenter: воланът при седалката (seat.h)
//   Ctrl+Alt+F              панелът с производителността (perf.h) вкл./изкл.
// 16.12: запасът и видът на ръцете, презареждането на модела и рамката са махнати от клавишите (overlay / сами).
// Ръцете за играта (12.12, layer.ini hide_hands, game_hands.h): играта не вижда ставите на ръцете, нито жестовете,
// които VD дава като контролер. 12.12: местенето на волана с контролер е махнато (жестът на ръката го хващаше).
// Слоят на играта: ако е с BLEND_TEXTURE_SOURCE_ALPHA, флагът се маха (камерата да не прозира през картината);
// PRACING_KEEP_APP_ALPHA=1 го оставя. PRACING_NO_BORDER=1 изключва рамката (без рязане на полето).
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
#include <unordered_map>
#include <vector>

#include "gpu_frame_timer.h"
#include "log.h"
#include "overlay_draw.h"
#include "perf_watch.h"
#include "pracing/actions.h"
#include "pracing/game_hands.h"
#include "pracing/fov_border.h"
#include "pracing/fov_crop.h"
#include "pracing/gaze.h"
#include "pracing/arms.h"
#include "pracing/glove_hold.h"
#include "pracing/hand_mesh.h"
#include "pracing/helmet.h"
#include "pracing/layer_quality.h"
#include "pracing/legacy_files.h"
#include "pracing/obj_mesh.h"
#include "pracing/overlay_menu.h"
#include "pracing/perf.h"
#include "pracing/shm_layout.h"
#include "pracing/seat.h"
#include "vram_watch.h"
#include "pracing/space_watch.h"
#include "pracing/wheel_angle.h"
#include "pracing/wheel_picture.h"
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
bool g_active = false;  // приложението ползва D3D11 или D3D12 и всички нужни функции са намерени
// 16.12: D3D12 игра (AC EVO): рисуваме със същия D3D11 рендерер през D3D11On12 върху устройството и опашката на
// играта. Изображенията на swapchain-ите (нашите и на играта) са D3D12 ресурси, обвити като D3D11 текстури;
// около всяко рисуване се взимат (AcquireWrappedResources) и се връщат, после Flush към опашката на играта.
Microsoft::WRL::ComPtr<ID3D11On12Device> g_on12;  // само при D3D12 сесия (за обвиването на картините на играта)
std::atomic<uint64_t> g_app_hand_calls{0}, g_app_hand_active{0};
std::atomic<bool> g_hide_hands{false};  // 12.12: ръцете се крият от играта (layer.ini hide_hands, game_hands.h)
std::atomic<uint64_t> g_space_events{0};  // събития за смяна на STAGE/LOCAL (xrPollEvent)  // заявки на играта за ръцете (диагностика)
FovCrop g_crop;  // намалено поле на играта (fov_crop.h), от fov.ini при старта
DisplayFov g_display;  // полето на очите от предишното пускане (display_fov.ini), за резолюцията при прозорец
bool g_hand_ext = false;  // XR_EXT_hand_tracking е включено в инстанцията (от нас или от приложението)
bool g_body_ext = false;  // XR_FB_body_tracking: само ако целите ръце са били включени при старта (arms.h)
enum ArmsState { kArmsReady = 0, kArmsNeedRestart = 1, kArmsMissing = 2 };
int g_arms_state = kArmsNeedRestart;  // за overlay-а (OverlayTarget::arms_state)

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
  // по избор (XR_FB_body_tracking)
  PFN_xrCreateBodyTrackerFB CreateBodyTrackerFB;
  PFN_xrDestroyBodyTrackerFB DestroyBodyTrackerFB;
  PFN_xrLocateBodyJointsFB LocateBodyJointsFB;
  // Производителност (perf.h); по желание
  PFN_xrGetInstanceProperties GetInstanceProperties;
  PFN_xrWaitFrame WaitFrame;
  PFN_xrBeginFrame BeginFrame;
  // Емулиран поглед (gaze.h); по желание
  PFN_xrSuggestInteractionProfileBindings SuggestInteractionProfileBindings;
  PFN_xrCreateActionSpace CreateActionSpace;
  PFN_xrGetActionStatePose GetActionStatePose;
  PFN_xrGetActionStateBoolean GetActionStateBoolean;  // ръцете за играта (game_hands.h); по желание
  PFN_xrGetActionStateFloat GetActionStateFloat;
  PFN_xrGetActionStateVector2f GetActionStateVector2f;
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
  if (ok && g_body_ext) {
    bool body = LoadNext("xrCreateBodyTrackerFB", &g_next.CreateBodyTrackerFB) &&
                LoadNext("xrDestroyBodyTrackerFB", &g_next.DestroyBodyTrackerFB) &&
                LoadNext("xrLocateBodyJointsFB", &g_next.LocateBodyJointsFB);
    if (!body) g_body_ext = false, g_arms_state = kArmsMissing;
  }
  // за погледа: без тях погледът просто не се емулира (тихо: не всеки runtime ги дава през слоя)
  auto opt = [](const char* name, auto* fn) {
    if (XR_FAILED(g_next_gipa(g_instance, name, reinterpret_cast<PFN_xrVoidFunction*>(fn)))) *fn = nullptr;
  };
  opt("xrGetInstanceProperties", &g_next.GetInstanceProperties);
  opt("xrWaitFrame", &g_next.WaitFrame);
  opt("xrBeginFrame", &g_next.BeginFrame);
  opt("xrSuggestInteractionProfileBindings", &g_next.SuggestInteractionProfileBindings);
  opt("xrCreateActionSpace", &g_next.CreateActionSpace);
  opt("xrGetActionStatePose", &g_next.GetActionStatePose);
  opt("xrGetActionStateBoolean", &g_next.GetActionStateBoolean);
  opt("xrGetActionStateFloat", &g_next.GetActionStateFloat);
  opt("xrGetActionStateVector2f", &g_next.GetActionStateVector2f);
  opt("xrPathToString", &g_next.PathToString);
  opt("xrLocateSpaces", &g_next.LocateSpaces);
  opt("xrLocateSpacesKHR", &g_next.LocateSpacesKHR);
  return ok;
}

struct Eye {
  XrSwapchain swapchain = XR_NULL_HANDLE;
  int32_t width = 0, height = 0;
  std::vector<Microsoft::WRL::ComPtr<ID3D11Texture2D>> wrapped;  // D3D12: изображенията, обвити за D3D11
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
  Microsoft::WRL::ComPtr<ID3D11On12Device> on12;  // 16.12: D3D12 сесия (иначе празно)
  Microsoft::WRL::ComPtr<ID3D11DeviceContext> on12_ctx;
  // D3D12: взетите за D3D11 изображения (наши и на играта) и нашите swapchain-и за пускане: пускат се заедно след
  // двете очи, с едно Flush към опашката на играта на кадър (FinishOn12Frame; преди беше по едно на око)
  std::vector<ID3D11Resource*> on12_held;
  std::vector<XrSwapchain> on12_release;
  D3D11Renderer renderer;
  WheelPlacement wheel;
  bool placed = false;
  bool place_requested = false;  // наново пред главата (overlay -> „Put it in front of me“)
  // 14.12: overlay-ът в играта и последно нарисуваното в панела (рисува се наново само при промяна)
  OverlayMenu overlay;
  std::vector<OverlayLine> overlay_lines;
  int overlay_tab = -1;
  std::string overlay_notice;   // мигащият надпис, както е нарисуван (и фазата му)
  bool overlay_bright = false;
  // 17.12: таб View: прегледът на полето, какво пише в fov.ini и полето на очите (за резолюцията)
  FovCrop fov_edit, fov_file;
  Fov display_fov[2] = {};
  bool display_fov_valid = false;
  PanelPlace panel;  // 15.12: мястото и видът на панела (overlay.ini)
  double overlay_key_at = 0;  // последното отваряне или клавиш в overlay-а (NowSeconds), за самозатварянето
  bool has_saved_pose = false;  // 15.12: има wheel_pose_saved.ini (Save в overlay-а)
  SeatFrame seat;                 // 10.12: главата при последното рецентриране (seat.h)
  bool seat_valid = false;
  bool recenter_requested = false;
  bool save_seat_requested = false;  // Save: чака поза на главата
  // 21.12: видео паметта (vram_watch.h): всички програми, играта, нашият слой; ред в лога на 5 min и в края
  VramWatch vram;
  double vram_layer_at = 0, vram_log_at = 0;
  bool out_of_car = false;  // Studio: позната игра, играчът не е в колата
  bool visible = true;
  bool failed = false;
  bool probe = true;  // следващият кадър чете обратно пиксел за лога
  // Действия (actions.h): клавиши от bindings.ini + бутони от Studio (ShmBlock::actions)
  Bindings bindings;
  uint64_t bindings_stamp = 0, fov_stamp = 0, helmet_stamp = 0;
  // 03.12: тест за нулирането (дали VDXR мести STAGE или LOCAL): главата в STAGE и STAGE в LOCAL всеки кадър
  XrSpace local_space = XR_NULL_HANDLE, view_space = XR_NULL_HANDLE;
  SpaceWatch head_watch, stage_watch;
  RecenterFollow recenter;        // воланът остава на мястото си в стаята при нулиране (FollowSpaceShift)
  uint64_t space_events_seen = 0;
  float turn_zero = 0;             // 29.12: посоката на седалката за Turn в overlay-а (не се мени, докато се нагласява)
  double recenter_done = -1;       // след Recenter: главата в лога още три пъти (играта може да я взема по-късно)
  int recenter_notes = 0;
  bool adjust_seat = false;        // воланът е местен от overlay-а: седалката да е откъдето е нагласен
  ResetSteps reset_steps;
  CtrlLatch ctrl;
  double recenter_at = -1;         // Recenter след нулиране от очилата (layer.ini recenter_headset); -1 = няма
  double first_image_at = -1;     // първата картина от играта (NowSeconds), вж. kSpaceSettle
  bool display_checked = false;  // полето на очите е сравнено с display_fov.ini в тази сесия
  FovState fov_state{};           // последното записано във fov_state.ini
  bool fov_state_written = false;
  uint32_t display_w = 0, display_h = 0;  // препоръчаната (пълна) резолюция на око от runtime-а
  bool buttons_live = false;  // имаше ли пресни данни от Studio в предишния кадър
  bool act_prev[kActionCount] = {};
  bool paused = false;  // Ctrl+Alt+P: слоят не пипа нищо (за сравнение „с/без PRacing“ на живо)
  // Цена на нашия слой (CPU време в xrEndFrame; GPU се мери в рендера), за реда в лога
  double cpu_sum_ms = 0, cpu_max_ms = 0;
  int cpu_frames = 0;
  // 10.12: на колко ms е ъгълът от Studio, когато слоят рисува волана (латентността, която е наша)
  double angle_age_sum_ms = 0, angle_age_max_ms = 0;
  int angle_age_n = 0;
  float wheel_radius = 0.2f;  // от модела (LoadGeometry)
  float rim_radius = 0.2f;    // само в равнината на волана (без дълбочината): къде е римът
  // 26.12: скоростният лост (shifter.h)
  ShifterSettings shifter;
  bool shifter_visible = true;  // Ctrl+Alt+G / overlay; иначе решава превключвателят в Studio
  bool shifter_on = false;      // в този кадър
  int gear = 0, last_gear = 0;
  // 27.12: бутон боксът (button_box.h)
  ButtonBoxPlace button_box;
  Vec3 button_box_size{};
  int game_depth = -1;  // 29.12: дава ли играта дълбочина (-1 още не се знае)
  bool button_box_visible = true, button_box_on = false;
  // 27.12: отворът към краката (legs.h); compare не се записва
  LegsOpening legs;
  bool legs_visible = true, legs_on = false;
  int legs_compare = 0;
  uint64_t legs_stamp = 0;
  float object_radius[D3D11Renderer::kObjects] = {};
  uint64_t shifter_stamp = 0, button_box_stamp = 0, object_stamp[D3D11Renderer::kObjects] = {};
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
  uint64_t panel_stamp = 0;
  float picture_radius = 0;       // венецът на рисувания волан (31.12)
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
  // Ръкавици (glove_hold.h): по една хватка на ръка; за лога: откога се рисува от нея, колко пъти и колко общо
  GloveHold glove[2];
  bool glove_on[2] = {false, false};
  double glove_since[2] = {0, 0}, glove_total_s[2] = {0, 0};
  int glove_n[2] = {0, 0};
  // Целите ръце (arms.h); за лога: в колко кадъра с ръка се вижда и лакътят, и какви дължини дава проследяването
  XrBodyTrackerFB body_tracker = XR_NULL_HANDLE;
  ArmHold arm[2];
  struct ArmLog {
    int hand = 0, drawn = 0, live = 0, upper = 0;
    float fore_sum = 0, fore_min = 1, fore_max = 0, upper_sum = 0, apart_max = 0;
  } arm_log[2];
  int gesture_changes[2] = {0, 0};  // ръцете за играта: колко пъти е сменяно (за лога)
  // 24.12: панелът с производителността (perf.h): свой малък quad слой, картината се сменя два пъти в секунда
  PerfConfig perf;
  uint64_t perf_stamp = 0;
  PerfWatch perf_watch;
  GpuFrameTimer perf_gpu;
  std::vector<float> perf_gpu_ms;
  LUID adapter{};               // видеокартата на играта (за датчиците)
  int64_t format = 0;           // форматът на нашите swapchain-и
  Eye perf_sc;                  // правят се при първото включване
  std::vector<ID3D11Texture2D*> perf_images;
  Microsoft::WRL::ComPtr<ID3D11DeviceContext> perf_ctx;
  int perf_w = 0, perf_h = 0;   // картината в swapchain-а; 0 = още няма
  bool perf_failed = false;     // без панел до края на сесията (играта и воланът не страдат)
  SeatFrame perf_seat;          // за закачения в кокпита: къде седи човекът
  bool perf_seat_valid = false, perf_here = false;  // here: „сложи го, където гледам“ (чака поза на главата)
  double perf_last_end = 0;
  XrTime perf_last_display = 0;
};

std::mutex g_mutex;
std::unique_ptr<Session> g_session;

// Времената от куките на кадъра (идват и от други нишки на играта: отделен mutex, никога около викане надолу)
std::mutex g_clock_mutex;
CpuFrameClock g_clock;
std::atomic<int64_t> g_period_ns{0};  // predictedDisplayPeriod: 1/херците на очилата
std::atomic<bool> g_perf_on{false};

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
  s.wheel_radius = s.rim_radius = 0;
  for (const Vec3& v : tris) {
    s.wheel_radius = (std::max)(s.wheel_radius, std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z));
    s.rim_radius = (std::max)(s.rim_radius, std::sqrt(v.x * v.x + v.y * v.y));
  }
  // 31.12: рисуваният волан: цветният модел към точно този wheel.obj, иначе самият той в сиво
  std::vector<PictureVertex> picture;
  std::string color;
  const std::string name = PictureFile(Crc32(text));
  const bool colors = ReadFile(DataPath(name.c_str()), &color) && ParsePicture(color, &picture);
  if (!colors) picture = PlainPicture(tris);
  s.picture_radius = 0;
  for (const PictureVertex& v : picture) s.picture_radius = (std::max)(s.picture_radius, std::sqrt(v.p.x * v.p.x + v.p.y * v.p.y));
  Log("drawn wheel: %s, %zu triangles", colors ? name.c_str() : color.empty() ? "no colours for this model, plain" : "colour file damaged, plain",
      picture.size() / 3);
  s.renderer.SetPictureGeometry(picture);
  return s.renderer.SetGeometry(tris);
}

const char* const kObjectFiles[D3D11Renderer::kObjects] = {"shifter.obj", "shifter_lever.obj", "button_box.obj", nullptr};
constexpr int kLegsObject = 3;  // без файл: направен от legs.ini

// Без файл или със счупен файл: частта я няма (без пробни форми, както при волана).
void LoadObjectModel(Session& s, int part) {
  const std::string path = DataPath(kObjectFiles[part]);
  s.object_stamp[part] = FileStamp(path);
  std::string text, err;
  std::vector<Vec3> tris;
  if (ReadFile(path, &text)) {
    tris = ParseObjTriangles(text, &err);
    if (tris.empty()) Log("%s invalid (%s): not shown", kObjectFiles[part], err.c_str());
    else Log("model: %s, %zu triangles", kObjectFiles[part], tris.size() / 3);
  }
  float r = 0;
  for (const Vec3& v : tris) r = (std::max)(r, std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z));
  s.object_radius[part] = r;
  if (part == 2) {  // 29.12: габаритите на бутон бокса (редовете в overlay-а)
    Vec3 lo{}, hi{};
    for (const Vec3& v : tris) {
      lo = {(std::min)(lo.x, v.x), (std::min)(lo.y, v.y), (std::min)(lo.z, v.z)};
      hi = {(std::max)(hi.x, v.x), (std::max)(hi.y, v.y), (std::max)(hi.z, v.z)};
    }
    s.button_box_size = Sub(hi, lo);
  }
  s.renderer.SetObjectGeometry(part, tris);
}

void BuildLegs(Session& s) {
  const std::vector<Vec3> tris = LegsMesh(s.legs, s.legs_compare);
  float r = 0;
  for (const Vec3& v : tris) r = (std::max)(r, std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z));
  s.object_radius[kLegsObject] = r;
  s.renderer.SetObjectGeometry(kLegsObject, tris);
}

void LogLegs(const Session& s) {
  Log("legs: dashboard edge (%.3f, %.3f, %.3f) from the wheel, width %.3f, sides %.3f, back %.3f, compare %d",
      s.legs.p.x, s.legs.p.y, s.legs.p.z, s.legs.width_m, s.legs.sides_m, s.legs.back_m, s.legs_compare);
}

void LoadLegs(Session& s) {
  const std::string path = DataPath("legs.ini");
  s.legs_stamp = FileStamp(path);
  std::string text;
  if (!ReadFile(path, &text)) s.legs = LegsOpening{};  // Reset от Studio маха файла
  else if (!ParseLegs(text, &s.legs)) Log("legs.ini is invalid: keeping the previous one");
  LogLegs(s);
  BuildLegs(s);
}

void LoadShifterSettings(Session& s) {
  const std::string path = DataPath("shifter.ini");
  s.shifter_stamp = FileStamp(path);
  std::string text;
  if (!ReadFile(path, &text)) return;
  if (ParseShifter(text, &s.shifter))
    Log("shifter: (%.3f, %.3f, %.3f) from the wheel, turn %.1f, tilt %.1f, size %.3f, reverse %s", s.shifter.p.x,
        s.shifter.p.y, s.shifter.p.z, s.shifter.yaw_deg, s.shifter.pitch_deg, s.shifter.scale,
        s.shifter.reverse_right ? "right" : "left");
  else
    Log("shifter.ini is invalid: keeping the previous place");
}

// Мястото на предмет, сменено от overlay-а
void SaveObjectPlace(const char* name, const std::string& text, uint64_t* stamp) {
  const std::string path = DataPath(name), tmp = path + ".tmp";
  bool ok = false;
  {
    std::ofstream f(tmp, std::ios::binary | std::ios::trunc);
    f << text;
    ok = static_cast<bool>(f);
  }
  if (ok && MoveFileExA(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING)) *stamp = FileStamp(path);
  else Log("%s: cannot write", name);
}

void LoadButtonBox(Session& s) {
  const std::string path = DataPath("button_box.ini");
  s.button_box_stamp = FileStamp(path);
  std::string text;
  if (!ReadFile(path, &text)) return;
  if (ParseButtonBox(text, &s.button_box))
    Log("button box: (%.3f, %.3f, %.3f) from the wheel, turn %.1f, tilt %.1f, size %.3f", s.button_box.p.x,
        s.button_box.p.y, s.button_box.p.z, s.button_box.yaw_deg, s.button_box.pitch_deg, s.button_box.scale);
  else
    Log("button_box.ini is invalid: keeping the previous place");
}

void SavePlacement(Session& s) {
  std::string path = DataPath("wheel_pose.ini");
  {
    std::ofstream f(path, std::ios::binary | std::ios::trunc);
    f << FormatPlacement(s.wheel);
  }
  s.pose_stamp = FileStamp(path);  // собствената промяна не се презарежда
}

void SaveSeat(Session& s) {
  std::ofstream f(DataPath("seat.ini"), std::ios::binary | std::ios::trunc);
  f << FormatSeat(s.seat);
}

// 28.12: седалката към записаното място (Save): с нея записаното е спрямо човека, не спрямо стаята. Само Save (и
// първото рецентриране след Save без седалка) пише този файл.
void SaveSavedSeat(const SeatFrame& seat) {
  std::ofstream f(DataPath("seat_saved.ini"), std::ios::binary | std::ios::trunc);
  f << FormatSeat(seat);
}

bool ReadSavedSeat(SeatFrame* out) {
  std::string text;
  return ReadFile(DataPath("seat_saved.ini"), &text) && ParseSeat(text, out);
}

void LoadSeat(Session& s) {
  std::string text;
  s.seat_valid = ReadFile(DataPath("seat.ini"), &text) && ParseSeat(text, &s.seat);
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
  // 30.12: воланът отива толкова встрани, колкото главата е встрани от предишната седалка: това казва защо
  Log("recenter (%s): head (%.3f, %.3f, %.3f), yaw %.1f; seat before (%.3f, %.3f, %.3f), yaw %.1f%s", why, now_seat.p.x,
      now_seat.p.y, now_seat.p.z, now_seat.yaw_deg, s.seat.p.x, s.seat.p.y, s.seat.p.z, s.seat.yaw_deg,
      s.seat_valid ? "" : " (none)");
  if (s.seat_valid && s.placed) {
    s.wheel = RecenterPlacement(s.seat, now_seat, s.wheel);
    SavePlacement(s);
    Log("recenter (%s): wheel to the seat: (%.3f, %.3f, %.3f), yaw %.1f, pitch %.1f", why, s.wheel.p.x, s.wheel.p.y,
        s.wheel.p.z, s.wheel.yaw_deg, s.wheel.pitch_deg);
  } else {
    Log("recenter (%s): seat saved (no earlier seat, wheel stays)", why);
    SeatFrame saved_seat;
    if (s.has_saved_pose && !ReadSavedSeat(&saved_seat)) SaveSavedSeat(now_seat);
  }
  s.seat = now_seat;
  s.seat_valid = true;
  SaveSeat(s);
  s.turn_zero = now_seat.yaw_deg;
  s.perf_seat = now_seat;  // и панелът с производителността, ако е в кокпита
  s.perf_seat_valid = true;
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
void UpdateGestures(Session& s, XrTime time);  // по-долу
void LogHiddenReads();                         // по-долу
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
  std::string text, path = DataPath("wheel_pose.ini");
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
  std::string text, path = DataPath("hands.ini");
  s.hands_stamp = FileStamp(path);
  if (ReadFile(path, &text) && ParseHandStyle(text, &s.hand_style))
    Log("hands: margin %.1f mm, hold %d ms, fingers %+.1f mm, gloves %s", s.hand_style.margin_m * 1000.0f,
        s.hand_style.hold_ms, s.hand_style.finger_m * 1000.0f, s.hand_style.gloves ? "on" : "off");
  if (s.hand_style.arms) Log("arms: on, margin %.1f mm", s.hand_style.arm_margin_m * 1000.0f);
  ApplyHandLook(s);
}

// 15.12: мястото на панела на overlay-а (пише се само от overlay-а)
void LoadPanelPlace(Session& s) {
  std::string text;
  s.panel_stamp = FileStamp(DataPath("overlay.ini"));
  if (ReadFile(DataPath("overlay.ini"), &text) && !ParsePanelPlace(text, &s.panel)) Log("overlay.ini unreadable: defaults");
}

// 15.12: „Save“ / „Load last saved“ в overlay-а: отделен файл, Studio и рецентрирането не го пипат
bool ReadSavedPose(WheelPlacement* out) {
  std::string text;
  return ReadFile(DataPath("wheel_pose_saved.ini"), &text) && ParsePlacement(text, out);
}

void SavePanelPlace(Session& s) {
  std::ofstream f(DataPath("overlay.ini"), std::ios::binary | std::ios::trunc);
  f << FormatPanelPlace(s.panel);
  f.close();
  s.panel_stamp = FileStamp(DataPath("overlay.ini"));
}

// 24.12: perf.ini: пишат го Studio и overlay-ът
void LoadPerf(Session& s) {
  std::string text, path = DataPath("perf.ini");
  s.perf_stamp = FileStamp(path);
  PerfConfig c;
  if (ReadFile(path, &text) && !ParsePerf(text, &c)) {
    Log("perf.ini unreadable: defaults");
    c = PerfConfig{};
  }
  if (c.on != s.perf.on) Log("performance panel %s", c.on ? "on" : "off");
  s.perf = c;
  if (s.perf_watch.Running()) s.perf_watch.SetConfig(c);
}

void SavePerf(Session& s) {
  const std::string path = DataPath("perf.ini"), tmp = path + ".tmp";
  bool ok = false;
  {
    std::ofstream f(tmp, std::ios::binary | std::ios::trunc);
    f << FormatPerf(s.perf);
    ok = static_cast<bool>(f);
  }
  if (!ok || !MoveFileExA(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING)) Log("perf.ini write FAILED");
  s.perf_stamp = FileStamp(path);
  if (s.perf_watch.Running()) s.perf_watch.SetConfig(s.perf);
}

void SaveHandStyle(Session& s) {
  std::string path = DataPath("hands.ini");
  {
    std::ofstream f(path, std::ios::binary | std::ios::trunc);
    f << FormatHandStyle(s.hand_style);
  }
  s.hands_stamp = FileStamp(path);
}

// Студиото е сменило wheel.obj, wheel_pose.ini или hands.ini: презарежда (проверка на 0.5 s).
// Клавишите на действията (actions.h) от bindings.ini; без файл: по подразбиране (Ctrl+Alt+...).
void LoadBindings(Session& s) {
  std::string text, path = DataPath("bindings.ini");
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
    Log("bindings.ini is invalid: keeping previous keys");
  }
}

// Цветът на рамката от fov.ini: сменя се на живо (полето и резолюцията остават от старта на играта).
// 17.12: и прегледът в таб View става каквото е записано (Studio или Save от overlay-а).
void LoadBorderColor(Session& s) {
  std::string text, path = DataPath("fov.ini");
  s.fov_stamp = FileStamp(path);
  FovCrop c;
  if (ReadFile(path, &text) && ParseFovCrop(text, &c)) {
    s.renderer.SetBorderColor(c.border);
    Log("border color %d %d %d", c.border[0], c.border[1], c.border[2]);
  } else {
    c = FovCrop{};
  }
  s.fov_file = c;
  s.fov_edit = c;
}

// Резолюцията на око, която играта получава при това намаление (като в Hook_xrEnumerateViewConfigurationViews,
// но от сегашното поле на очите). false = още не се знае.
bool CropResolution(const Session& s, const FovCrop& c, uint32_t out[2]) {
  if (!s.display_fov_valid || !s.display_w || !s.display_h) return false;
  float rx = 1, ry = 1;
  CropRatio(s.display_fov[0], CropFov(s.display_fov[0], c, 0), &rx, &ry);
  out[0] = CropSize(s.display_w, rx, 16384);
  out[1] = CropSize(s.display_h, ry, 16384);
  return true;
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
  if (FileStamp(DataPath("wheel_pose.ini")) != s.pose_stamp) LoadPlacement(s);
  for (int i = 0; i < kLegsObject; ++i)
    if (FileStamp(DataPath(kObjectFiles[i])) != s.object_stamp[i]) LoadObjectModel(s, i);
  if (FileStamp(DataPath("button_box.ini")) != s.button_box_stamp) LoadButtonBox(s);
  if (FileStamp(DataPath("legs.ini")) != s.legs_stamp) LoadLegs(s);
  if (FileStamp(DataPath("shifter.ini")) != s.shifter_stamp) LoadShifterSettings(s);
  if (FileStamp(DataPath("hands.ini")) != s.hands_stamp) LoadHandStyle(s);
  if (FileStamp(DataPath("bindings.ini")) != s.bindings_stamp) LoadBindings(s);
  if (FileStamp(DataPath("fov.ini")) != s.fov_stamp) LoadBorderColor(s);
  if (FileStamp(DataPath("perf.ini")) != s.perf_stamp) LoadPerf(s);
  if (FileStamp(DataPath("overlay.ini")) != s.panel_stamp) {  // 31.12: плъзгачът за рисувания волан в Studio
    LoadPanelPlace(s);
    Log("overlay.ini changed: drawn wheel %.2f", s.panel.wheel_picture);
  }
  if (s.studio_alive && !s.out_of_car && FileStamp(DataPath("helmet.rgba")) != s.helmet_stamp) LoadHelmet(s);
  WatchGaze();
}

// Проследяване на ръцете: два tracker-а, ако runtime-ът и системата го поддържат.
// 30.12: целите ръце (arms.h). Без проследяване на тялото остават само китките, както досега.
void InitArms(Session& s, XrSystemId system) {
  if (!g_body_ext) return;
  XrSystemBodyTrackingPropertiesFB bt{XR_TYPE_SYSTEM_BODY_TRACKING_PROPERTIES_FB};
  XrSystemProperties props{XR_TYPE_SYSTEM_PROPERTIES};
  props.next = &bt;
  if (XR_FAILED(g_next.GetSystemProperties(g_instance, system, &props)) || !bt.supportsBodyTracking) {
    Log("arms: no body tracking from the headset");
    return;
  }
  XrBodyTrackerCreateInfoFB ci{XR_TYPE_BODY_TRACKER_CREATE_INFO_FB};
  ci.bodyJointSet = XR_BODY_JOINT_SET_DEFAULT_FB;
  XrResult r = g_next.CreateBodyTrackerFB(s.handle, &ci, &s.body_tracker);
  if (XR_FAILED(r)) {
    Log("xrCreateBodyTrackerFB failed (%d): no arms", static_cast<int>(r));
    s.body_tracker = XR_NULL_HANDLE;
    return;
  }
  g_arms_state = kArmsReady;
  Log("arms: ready");
}

void InitHands(Session& s, XrSystemId system) {
  if (g_body_ext) g_arms_state = kArmsMissing;  // до InitArms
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
  InitArms(s, system);
  LoadPanelPlace(s);
  {
    WheelPlacement saved;
    s.has_saved_pose = ReadSavedPose(&saved);
  }
  Log("hand tracking: ready (margin %.1f mm)", s.hand_style.margin_m * 1000.0f);
}

// Ръкавици: изгубена ръка, която държи волана, се рисува от хватката (и отделните изгубени пръсти). Преди задържането
// (hold_ms): то я оставя неподвижна, а хватката я върти с волана.
void HoldGlove(Session& s, int h, double now, JointSample (&joints)[kHandJoints]) {
  const char* side = h ? "right" : "left";
  bool on = false;
  if (s.hand_style.gloves && s.hand_style.mode == kHandPassthrough && s.placed) {
    const float angle = s.angle.Angle(now);
    on = s.glove[h].Update(now, ToPose(s.wheel, angle), angle, s.angle.Fresh(now), s.rim_radius * s.wheel.scale, joints);
  } else {
    s.glove[h].Reset();
  }
  if (on == s.glove_on[h]) return;
  s.glove_on[h] = on;
  if (on) {
    s.glove_since[h] = now;
    if (++s.glove_n[h] <= 20) Log("gloves: %s hand lost on the wheel, held there (angle %.0f)", side, s.angle.Angle(now));
  } else {
    const double t = now - s.glove_since[h];
    s.glove_total_s[h] += t;
    if (s.glove_n[h] <= 20) Log("gloves: %s hand let go after %.1f s", side, t);
  }
}

// Лакътят, рамото и китката на двете ръце от проследяването на тялото; без него всичко остава невалидно.
void LocateArms(Session& s, XrTime time, ArmPoints (&arm)[2]) {
  XrBodyJointsLocateInfoFB li{XR_TYPE_BODY_JOINTS_LOCATE_INFO_FB};
  li.baseSpace = s.space;
  li.time = time;
  XrBodyJointLocationFB locs[XR_BODY_JOINT_COUNT_FB] = {};
  XrBodyJointLocationsFB out{XR_TYPE_BODY_JOINT_LOCATIONS_FB};
  out.jointCount = XR_BODY_JOINT_COUNT_FB;
  out.jointLocations = locs;
  if (XR_FAILED(g_next.LocateBodyJointsFB(s.body_tracker, &li, &out)) || !out.isActive) return;
  auto get = [&](int joint, Vec3* p) {
    // VDXR пише позата само ако и мястото, и посоката са валидни
    constexpr XrSpaceLocationFlags kBoth = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
    const XrVector3f& v = locs[joint].pose.position;
    *p = {v.x, v.y, v.z};
    return (locs[joint].locationFlags & kBoth) == kBoth;
  };
  const int wrist[2] = {XR_BODY_JOINT_LEFT_HAND_WRIST_FB, XR_BODY_JOINT_RIGHT_HAND_WRIST_FB};
  const int elbow[2] = {XR_BODY_JOINT_LEFT_ARM_LOWER_FB, XR_BODY_JOINT_RIGHT_ARM_LOWER_FB};
  const int shoulder[2] = {XR_BODY_JOINT_LEFT_ARM_UPPER_FB, XR_BODY_JOINT_RIGHT_ARM_UPPER_FB};
  for (int h = 0; h < 2; ++h) {
    arm[h].wrist_ok = get(wrist[h], &arm[h].wrist);
    arm[h].elbow_ok = get(elbow[h], &arm[h].elbow);
    arm[h].shoulder_ok = get(shoulder[h], &arm[h].shoulder);
  }
}

// Ръката от китката нататък, към нарисуваната ръка. seen: очилата виждат китката в този кадър.
void DrawArm(Session& s, int h, double now, const ArmPoints& body, bool seen, const JointSample (&joints)[kHandJoints]) {
  Session::ArmLog& l = s.arm_log[h];
  ++l.hand;
  ArmShape shape;
  if (!s.arm[h].Update(now, body, seen, joints[kWrist].p, &shape)) return;
  AppendArm(s.hand_tris, joints, shape, s.hand_style, &s.hand_normals);
  ++l.drawn;
  if (!s.arm[h].Live()) return;
  const float fore = s.arm[h].ForearmM(), upper = s.arm[h].UpperM();
  if (++l.live == 1)
    Log("arms: %s elbow found, %.1f cm from the wrist, shoulder %.1f cm further", h ? "right" : "left", fore * 100, upper * 100);
  l.fore_sum += fore;
  l.fore_min = (std::min)(l.fore_min, fore);
  l.fore_max = (std::max)(l.fore_max, fore);
  if (upper > 0) ++l.upper, l.upper_sum += upper;
  l.apart_max = (std::max)(l.apart_max, hand_detail::Length(Sub(body.wrist, joints[kWrist].p)));
}

// Краят на сесията: за настройване на праговете в arms.h след проба с очилата
void LogArms(Session& s) {
  for (int h = 0; h < 2; ++h) {
    const Session::ArmLog& l = s.arm_log[h];
    if (!l.hand) continue;
    Log("arms: %s shown in %d of %d frames with a hand (%d from the last good elbow); forearm %.1f cm (%.1f-%.1f), "
        "upper arm %.1f cm in %d; body wrist up to %.1f cm from the hand's",
        h ? "right" : "left", l.drawn, l.hand, l.drawn - l.live, l.live ? l.fore_sum / l.live * 100 : 0.0f,
        l.live ? l.fore_min * 100 : 0.0f, l.fore_max * 100, l.upper ? l.upper_sum / l.upper * 100 : 0.0f, l.upper,
        l.apart_max * 100);
  }
}

// Ставите на двете ръце за времето на кадъра -> меш в s.hand_tris (в STAGE).
void UpdateHands(Session& s, XrTime time) {
  s.hand_tris.clear();
  s.hand_normals.clear();
  const bool arms = s.hand_style.arms && s.body_tracker != XR_NULL_HANDLE;
  ArmPoints body[2];
  if (arms) LocateArms(s, time, body);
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
    const double now = NowSeconds();
    const bool seen = joints[kWrist].valid;  // преди ръкавиците и задържането
    HoldGlove(s, h, now, joints);
    // Задържане: изгубена ръка или отделна става остават на последното си място до hold_ms
    const double hold = s.hand_style.hold_ms * 1e-3;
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
    if (arms && joints[kWrist].valid) DrawArm(s, h, now, body[h], seen, joints);
  }
  if (!s.renderer.SetHandGeometry(s.hand_tris, s.hand_normals)) s.hand_tris.clear();
}

// Ръката се следи; palm (ако не е nullptr): центърът на дланта в STAGE, само ако позицията ѝ е валидна.
bool LocatePalm(Session& s, int h, XrTime time, Vec3* palm) {
  if (s.hand_trackers[h] == XR_NULL_HANDLE) return false;
  XrHandJointsLocateInfoEXT li{XR_TYPE_HAND_JOINTS_LOCATE_INFO_EXT};
  li.baseSpace = s.space;
  li.time = time;
  XrHandJointLocationEXT locs[kHandJoints] = {};
  XrHandJointLocationsEXT out{XR_TYPE_HAND_JOINT_LOCATIONS_EXT};
  out.jointCount = kHandJoints;
  out.jointLocations = locs;
  if (XR_FAILED(g_next.LocateHandJointsEXT(s.hand_trackers[h], &li, &out)) || !out.isActive) return false;
  if (!palm) return true;
  const XrHandJointLocationEXT& l = locs[kPalm];
  if (!(l.locationFlags & XR_SPACE_LOCATION_POSITION_VALID_BIT)) return false;
  *palm = {l.pose.position.x, l.pose.position.y, l.pose.position.z};
  return true;
}

void LogLayerCost(Session& s, const char* when);
bool FindGameImage(const XrCompositionLayerProjectionView& v, D3D11Renderer::GameImage* out);
bool FindGameDepth(const XrCompositionLayerProjectionView& v, const Pose& pose, D3D11Renderer::GameDepth* out);

void DestroyResources(Session& s) {
  LogLayerCost(s, "end of session");
  for (int h = 0; h < 2; ++h)
    if (s.glove_on[h]) s.glove_total_s[h] += NowSeconds() - s.glove_since[h];
  if (s.glove_n[0] || s.glove_n[1])
    Log("gloves: held on the wheel this session: left %d times, %.0f s; right %d times, %.0f s", s.glove_n[0],
        s.glove_total_s[0], s.glove_n[1], s.glove_total_s[1]);
  s.vram.Stop();
  if (s.vram.Stats().samples > 0) Log("%s", FormatVram(s.vram.Stats()).c_str());
  LogArms(s);
  if (s.body_tracker != XR_NULL_HANDLE) g_next.DestroyBodyTrackerFB(s.body_tracker);
  s.body_tracker = XR_NULL_HANDLE;
  for (XrHandTrackerEXT& t : s.hand_trackers) {
    if (t != XR_NULL_HANDLE) g_next.DestroyHandTrackerEXT(t);
    t = XR_NULL_HANDLE;
  }
  if (s.shm_view) UnmapViewOfFile(s.shm_view);
  if (s.shm_map) CloseHandle(s.shm_map);
  s.shm_view = nullptr;
  s.shm_map = nullptr;
  g_perf_on = false;
  s.perf_watch.Stop();
  s.perf_gpu.Release();
  s.perf_images.clear();
  s.renderer.ReleaseTargets();
  if (s.on12_ctx) s.on12_ctx->Flush();
  for (Eye* sc : {&s.eyes[0], &s.eyes[1], &s.perf_sc}) {
    Eye& e = *sc;
    e.wrapped.clear();  // D3D12: обвивките преди runtime-ът да унищожи ресурсите
    if (e.swapchain != XR_NULL_HANDLE) g_next.DestroySwapchain(e.swapchain);
    e.swapchain = XR_NULL_HANDLE;
  }
  if (s.space != XR_NULL_HANDLE) g_next.DestroySpace(s.space);
  s.space = XR_NULL_HANDLE;
  for (XrSpace* sp : {&s.local_space, &s.view_space}) {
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

// Swapchain на нашия слой и изображенията му като D3D11 текстури (при D3D12: обвити).
bool CreateImages(Session& s, const char* target, int32_t width, int32_t height, int64_t format, Eye& e,
                  std::vector<ID3D11Texture2D*>* out) {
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
    Log("xrCreateSwapchain %s failed (%d)", target, static_cast<int>(r));
    return false;
  }
  uint32_t count = 0;
  g_next.EnumerateSwapchainImages(e.swapchain, 0, &count, nullptr);
  if (s.on12) {
    std::vector<XrSwapchainImageD3D12KHR> images12(count, {XR_TYPE_SWAPCHAIN_IMAGE_D3D12_KHR});
    if (XR_FAILED(g_next.EnumerateSwapchainImages(e.swapchain, count, &count,
                                                  reinterpret_cast<XrSwapchainImageBaseHeader*>(images12.data())))) {
      Log("xrEnumerateSwapchainImages (D3D12) %s failed", target);
      return false;
    }
    e.wrapped.clear();
    std::vector<ID3D11Texture2D*> textures;
    for (auto& img : images12) {
      Microsoft::WRL::ComPtr<ID3D11Texture2D> tex;
      D3D11_RESOURCE_FLAGS rf{};
      rf.BindFlags = D3D11_BIND_RENDER_TARGET;
      // OpenXR: изображение на D3D12 swapchain е в RENDER_TARGET, когато го взимаме и когато го връщаме
      HRESULT hr = s.on12->CreateWrappedResource(img.texture, &rf, D3D12_RESOURCE_STATE_RENDER_TARGET,
                                                 D3D12_RESOURCE_STATE_RENDER_TARGET, IID_PPV_ARGS(&tex));
      if (FAILED(hr)) {
        Log("CreateWrappedResource %s failed 0x%08lx", target, static_cast<unsigned long>(hr));
        return false;
      }
      textures.push_back(tex.Get());
      e.wrapped.push_back(tex);
    }
    *out = textures;
    return true;
  }
  std::vector<XrSwapchainImageD3D11KHR> images(count, {XR_TYPE_SWAPCHAIN_IMAGE_D3D11_KHR});
  if (XR_FAILED(g_next.EnumerateSwapchainImages(e.swapchain, count, &count,
                                                reinterpret_cast<XrSwapchainImageBaseHeader*>(images.data())))) {
    Log("xrEnumerateSwapchainImages %s failed", target);
    return false;
  }
  std::vector<ID3D11Texture2D*> textures;
  for (auto& img : images) textures.push_back(img.texture);
  *out = textures;
  return true;
}

bool CreateTarget(Session& s, int target, int32_t width, int32_t height, int64_t format, Eye& e) {
  std::vector<ID3D11Texture2D*> textures;
  return CreateImages(s, target == 0 ? "left eye" : "right eye", width, height, format, e, &textures) &&
         s.renderer.SetTargets(target, textures, static_cast<DXGI_FORMAT>(format), width, height);
}

// Качество на нашия слой (layer_quality.h, MSAA): чете се веднъж при старта, като swapchain-а.
void LoadLayerQuality(Session& s) {
  std::string text;
  s.quality = LayerQuality{};
  if (ReadFile(DataPath("layer.ini"), &text) && !ParseLayerQuality(text, &s.quality)) s.quality = LayerQuality{};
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

bool InitSession(Session& s, XrSystemId system, ID3D11Device* device, bool own_device) {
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
  if (!s.renderer.Init(device, own_device) || !LoadGeometry(s)) return false;
  s.vram.Start(device);
  LoadLayerQuality(s);
  s.renderer.SetKeyColor(s.quality.key[0], s.quality.key[1], s.quality.key[2]);
  s.renderer.SelfTest(static_cast<DXGI_FORMAT>(format));
  s.display_w = vcv[0].recommendedImageRectWidth;
  s.display_h = vcv[0].recommendedImageRectHeight;
  s.renderer.SetWantedSamples(static_cast<UINT>(s.quality.msaa));
  s.renderer.SetKeyEdge(static_cast<float>(s.quality.edge));
  Log("layer quality: msaa %d, black edge %d px, key color %d %d %d, recenter with the headset %s", s.quality.msaa,
      s.quality.edge, s.quality.key[0], s.quality.key[1], s.quality.key[2], s.quality.recenter_headset ? "on" : "off");
  for (int i = 0; i < 2; ++i) {
    if (!CreateTarget(s, i, static_cast<int32_t>(vcv[i].recommendedImageRectWidth),
                      static_cast<int32_t>(vcv[i].recommendedImageRectHeight), format, s.eyes[i]))
      return false;
  }
  s.format = format;
  XrInstanceProperties ip{XR_TYPE_INSTANCE_PROPERTIES};
  if (g_next.GetInstanceProperties && XR_SUCCEEDED(g_next.GetInstanceProperties(g_instance, &ip))) {
    Log("runtime: %s %d.%d.%d", ip.runtimeName, XR_VERSION_MAJOR(ip.runtimeVersion), XR_VERSION_MINOR(ip.runtimeVersion),
        XR_VERSION_PATCH(ip.runtimeVersion));
  }
  device->GetImmediateContext(&s.perf_ctx);
  LoadPerf(s);
  LoadPlacement(s);
  for (int i = 0; i < kLegsObject; ++i) LoadObjectModel(s, i);
  LoadShifterSettings(s);
  LoadButtonBox(s);
  LoadLegs(s);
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

// Натиснато ли е действието: клавишът от bindings.ini (с нужните Ctrl/Alt) или бутон, за който казва Studio.
bool ActionDown(const Session& s, int a, uint32_t studio_actions) {
  const KeyCombo& k = s.bindings.keys[a];
  const bool menu = a == kActMenuUp || a == kActMenuDown || a == kActMenuLeft || a == kActMenuRight || a == kActMenuSelect;
  const bool ctrl = KeyDown(VK_CONTROL) || (menu && s.overlay.open && s.ctrl.latched);
  bool key = k.key && KeyDown(k.key) && (!k.ctrl || ctrl) && (!k.alt || KeyDown(VK_MENU));
  return key || ((studio_actions >> a) & 1u);
}

OverlayTarget OverlayTargetOf(Session& s) {
  OverlayTarget t;
  t.wheel = &s.wheel;
  t.placed = s.placed;
  t.wheel_visible = &s.visible;
  t.hands_visible = &s.hands_visible;
  t.hand_mode = &s.hand_style.mode;
  t.hand_margin_m = &s.hand_style.margin_m;
  t.min_margin_m = kMinHandMarginM;
  t.max_margin_m = kMaxHandMarginM;
  t.hand_finger_m = &s.hand_style.finger_m;
  t.min_finger_m = kMinFingerM;
  t.max_finger_m = kMaxFingerM;
  t.gloves = &s.hand_style.gloves;
  t.arms = &s.hand_style.arms;
  t.arm_margin_m = &s.hand_style.arm_margin_m;
  t.min_arm_margin_m = kMinArmMarginM;
  t.max_arm_margin_m = kMaxArmMarginM;
  t.arms_state = g_arms_state;
  if (s.overlay.has_shifter) {
    t.shifter = &s.shifter;
    t.shifter_visible = &s.shifter_visible;
  }
  if (s.overlay.has_button_box) {
    t.button_box = &s.button_box;
    t.button_box_visible = &s.button_box_visible;
    t.button_box_size = s.button_box_size;
    t.game_depth = s.game_depth;
  }
  if (s.overlay.has_legs) {
    t.legs = &s.legs;
    t.legs_visible = &s.legs_visible;
    t.legs_compare = &s.legs_compare;
  }
  t.panel = &s.panel;
  t.perf = &s.perf;
  t.has_saved = s.has_saved_pose;
  t.turn_zero_deg = s.turn_zero;
  t.fov_edit = &s.fov_edit;
  t.fov_running = &g_crop;
  t.fov_file = &s.fov_file;
  if (s.display_w && s.display_h) {
    t.res_full[0] = s.display_w;
    t.res_full[1] = s.display_h;
  }
  CropResolution(s, g_crop, t.res_now);
  CropResolution(s, s.fov_edit, t.res_edit);
  return t;
}

// Подсказката в панела: клавишите от bindings.ini („Ctrl+F12“, не „ctrl+F12“)
std::string OverlayHint(const Bindings& b) {
  auto pretty = [](const KeyCombo& c) {
    if (!c.key) return std::string("(no key)");
    return std::string(c.ctrl ? "Ctrl+" : "") + (c.alt ? "Alt+" : "") + KeyName(c.key);
  };
  return pretty(b.keys[kActMenuUp]) + " / " + KeyName(b.keys[kActMenuDown].key) + " choose   \u00B7   " +
         pretty(b.keys[kActMenuLeft]) + " / " + KeyName(b.keys[kActMenuRight].key) +
         " change (Shift: finer)   \u00B7   " + pretty(b.keys[kActMenuSelect]) + " press   \u00B7   " +
         pretty(b.keys[kActOverlay]) + " close";
}

// Панелът на overlay-а: рисува се наново само ако текстът или табът са се сменили.
void UpdateOverlayPanel(Session& s) {
  if (!s.overlay.open) {
    if (s.renderer.HasPanel()) s.renderer.SetPanel(nullptr);
    s.overlay_lines.clear();
    s.overlay_tab = -1;
    return;
  }
  OverlayTarget t = OverlayTargetOf(s);
  std::vector<OverlayLine> lines = s.overlay.Lines(t);
  const std::string notice = s.overlay.Notice(t);
  const bool bright = std::fmod(NowSeconds(), 1.0) < 0.6;  // мига: 0.6 s оранжево, 0.4 s тъмно
  bool same = s.renderer.HasPanel() && s.overlay_tab == s.overlay.tab && lines.size() == s.overlay_lines.size() &&
              notice == s.overlay_notice && (notice.empty() || bright == s.overlay_bright);
  for (size_t i = 0; same && i < lines.size(); ++i)
    same = lines[i].label == s.overlay_lines[i].label && lines[i].value == s.overlay_lines[i].value &&
           lines[i].selected == s.overlay_lines[i].selected;
  if (same) return;
  HelmetImage img;
  if (!DrawOverlayPanel(s.overlay, lines, OverlayHint(s.bindings), &img, notice, bright) ||
      !s.renderer.SetPanel(&img)) {
    Log("overlay: cannot draw the panel");
    s.overlay.Close();
    return;
  }
  s.overlay_lines = std::move(lines);
  s.overlay_tab = s.overlay.tab;
  s.overlay_notice = notice;
  s.overlay_bright = bright;
}

void HandleHotkeys(Session& s, double now) {
  const uint32_t studio = s.angle.Actions(now);
  const bool fine = KeyDown(VK_SHIFT);  // само от клавиатурата: по-фини стъпки
  s.ctrl.Update(NowSeconds(), KeyDown(VK_CONTROL));
  bool down[kActionCount];
  for (int a = 0; a < kActionCount; ++a) down[a] = ActionDown(s, a, studio);
  // 31.12 (потребителят: „само се паузира“): ключе на бутон бокса стои включено; Studio замлъкна за над секунда и при
  // връщането му задържаният бутон изглеждаше като ново натискане. Задържано при (пре)свързване не е натискане.
  const bool live = s.angle.Fresh(now);
  if (live && !s.buttons_live)
    for (int a = 0; a < kActionCount; ++a) s.act_prev[a] = s.act_prev[a] || ((studio >> a) & 1u);
  s.buttons_live = live;
  auto pressed = [&](int a) { return down[a] && !s.act_prev[a]; };  // само при натискане, не докато е задържано

  if (pressed(kActWheelToggle)) {
    s.visible = !s.visible;
    s.probe = true;
    Log("wheel %s", s.visible ? "shown" : "hidden");
  }
  if (pressed(kActOverlay)) {
    s.overlay.Toggle();
    s.turn_zero = s.seat_valid ? s.seat.yaw_deg : 0;
    s.overlay_key_at = NowSeconds();
    if (s.overlay.open) s.ctrl.Opened(NowSeconds());
    Log("overlay %s%s", s.overlay.open ? "open" : "closed", s.overlay.open && s.ctrl.latched ? " (with Ctrl held)" : "");
  }
  if (pressed(kActRecenter)) s.recenter_requested = true;
  if (pressed(kActHandsToggle)) {
    s.hands_visible = !s.hands_visible;
    Log("hands %s", s.hands_visible ? "shown" : "hidden");
  }
  if (pressed(kActShifterToggle)) {
    s.shifter_visible = !s.shifter_visible;
    Log("shifter %s", s.shifter_visible ? "shown" : "hidden");
  }
  if (pressed(kActButtonBoxToggle)) {
    s.button_box_visible = !s.button_box_visible;
    Log("button box %s", s.button_box_visible ? "shown" : "hidden");
  }
  const bool legs_here = s.angle.ObjectVisible(now, kObjLegs);
  if (pressed(kActLegsToggle)) {
    s.legs_visible = !s.legs_visible;
    Log("legs %s", s.legs_visible ? "shown" : "hidden");
  }
  if (pressed(kActLegsCompare) && legs_here) {  // като в overlay-а: половината е стаята
    s.legs_compare = s.legs_compare ? 0 : kLegsCompareCount / 2;
    if (s.legs_compare) s.legs_visible = true;
    LogLegs(s);
    BuildLegs(s);
  }
  // табовете Shifter и Button box: само когато предметът е включен в Studio и има модел
  s.overlay.SetBoxResizable(s.button_box.resizable);
  s.overlay.SetArms(s.hand_style.arms);
  s.overlay.SetPicture(s.panel.wheel_picture > 0);
  s.overlay.SetObjects(s.angle.ObjectVisible(now, kObjShifter) && s.renderer.HasObject(0),
                       s.angle.ObjectVisible(now, kObjButtonBox) && s.renderer.HasObject(2), legs_here);
  if (pressed(kActPerfToggle)) {
    s.perf.on = !s.perf.on;
    SavePerf(s);
    Log("performance panel %s", s.perf.on ? "on" : "off");
  }
  if (pressed(kActPause)) {
    s.paused = !s.paused;
    Log("layer %s", s.paused ? "PAUSED (game frame passed through untouched)" : "resumed");
  }

  if (s.overlay.open && OverlayIdleExpired(NowSeconds(), s.overlay_key_at, s.panel.timeout_s)) {
    s.overlay.Close();
    Log("overlay closed (no keys for %.0f s)", s.panel.timeout_s);
  }
  if (s.overlay.open) {
    OverlayKeys k;
    k.up = s.act_repeat[kActMenuUp].Fire(down[kActMenuUp]);
    k.down = s.act_repeat[kActMenuDown].Fire(down[kActMenuDown]);
    k.left = s.act_repeat[kActMenuLeft].Fire(down[kActMenuLeft]);
    k.right = s.act_repeat[kActMenuRight].Fire(down[kActMenuRight]);
    k.select = pressed(kActMenuSelect);  // без повторение: един бутон на натискане
    k.fine = fine;
    if (k.Any()) {
      s.overlay_key_at = NowSeconds();
      OverlayTarget t = OverlayTargetOf(s);
      const unsigned ch = s.overlay.Apply(k, t);
      if (ch & kOvPose) {
        SavePlacement(s);
        s.adjust_seat = true;
        Log("wheel pose: (%.3f, %.3f, %.3f), yaw %.1f, pitch %.1f, size %.3f", s.wheel.p.x, s.wheel.p.y,
            s.wheel.p.z, s.wheel.yaw_deg, s.wheel.pitch_deg, s.wheel.scale);
      }
      if (ch & kOvHands) {
        SaveHandStyle(s);
        ApplyHandLook(s);
        Log("hands: %s, margin %.1f mm, fingers %+.1f mm, gloves %s", HandModeName(s.hand_style.mode),
            s.hand_style.margin_m * 1000.0f, s.hand_style.finger_m * 1000.0f, s.hand_style.gloves ? "on" : "off");
      }
      if (ch & kOvShown) {
        s.probe = true;
        Log("overlay: wheel %s, hands %s", s.visible ? "shown" : "hidden", s.hands_visible ? "shown" : "hidden");
      }
      if (ch & kOvShifter) {
        SaveObjectPlace("shifter.ini", FormatShifter(s.shifter), &s.shifter_stamp);
        Log("shifter: (%.3f, %.3f, %.3f) from the wheel, turn %.1f, tilt %.1f, size %.3f, travel %.1f / %.1f mm", s.shifter.p.x,
            s.shifter.p.y, s.shifter.p.z, s.shifter.yaw_deg, s.shifter.pitch_deg, s.shifter.scale,
            s.shifter.travel_m * 1000.0f, s.shifter.gate_m * 1000.0f);
      }
      if (ch & kOvButtonBox) {
        SaveObjectPlace("button_box.ini", FormatButtonBox(s.button_box), &s.button_box_stamp);
        Log("button box: (%.3f, %.3f, %.3f) from the wheel, turn %.1f, tilt %.1f, size %.3f", s.button_box.p.x,
            s.button_box.p.y, s.button_box.p.z, s.button_box.yaw_deg, s.button_box.pitch_deg, s.button_box.scale);
      }
      if (ch & kOvLegs) {
        SaveObjectPlace("legs.ini", FormatLegs(s.legs), &s.legs_stamp);
        LogLegs(s);
        BuildLegs(s);
      }
      if (ch & kOvRecenter) s.recenter_requested = true;
      if (ch & kOvPlaceFront) s.place_requested = true;
      if (ch & kOvSave) {
        std::ofstream f(DataPath("wheel_pose_saved.ini"), std::ios::binary | std::ios::trunc);
        f << FormatPlacement(s.wheel);
        s.has_saved_pose = static_cast<bool>(f);
        s.save_seat_requested = true;  // с главата от този кадър
        Log("wheel pose saved: (%.3f, %.3f, %.3f), yaw %.1f, pitch %.1f, size %.3f", s.wheel.p.x, s.wheel.p.y,
            s.wheel.p.z, s.wheel.yaw_deg, s.wheel.pitch_deg, s.wheel.scale);
      }
      if (ch & kOvLoad) {
        WheelPlacement saved;
        // 29.12: Save отпреди 28.12, развален от скоковете при зареждане (в лога: волан на 1.1 m над главата)
        SeatFrame any_seat;
        if (ReadSavedPose(&saved) && !ReadSavedSeat(&any_seat) && s.seat_valid &&
            hand_detail::Length(Sub(saved.p, s.seat.p)) > 1.0f) {
          s.has_saved_pose = false;
          Log("wheel pose: the saved one is from an older version and out of reach, not loaded: Save again");
        } else if (ReadSavedPose(&saved)) {
          SeatFrame saved_seat;  // записаното е спрямо седалката тогава: при сегашната (след рецентриране, нулиране)
          s.wheel = s.seat_valid && ReadSavedSeat(&saved_seat) ? RecenterPlacement(saved_seat, s.seat, saved) : saved;
          if (s.seat_valid) s.turn_zero = s.seat.yaw_deg;
          s.placed = true;
          s.probe = true;
          SavePlacement(s);
          Log("wheel pose loaded from the saved one: (%.3f, %.3f, %.3f), yaw %.1f, pitch %.1f, size %.3f",
              s.wheel.p.x, s.wheel.p.y, s.wheel.p.z, s.wheel.yaw_deg, s.wheel.pitch_deg, s.wheel.scale);
        } else {
          s.has_saved_pose = false;
          Log("wheel pose: no saved one to load");
        }
      }
      if (ch & kOvFov) {
        uint32_t r[2] = {};
        CropResolution(s, s.fov_edit, r);
        Log("fov preview: outer %.3f inner %.3f up %.3f down %.3f -> %ux%u per eye", s.fov_edit.outer,
            s.fov_edit.inner, s.fov_edit.up, s.fov_edit.down, r[0], r[1]);
      }
      if (ch & kOvFovSave) {
        // fov.ini наведнъж (Studio го чете като своите настройки); цветът и прозорецът са от файла
        FovCrop c = s.fov_file;
        c.outer = s.fov_edit.outer, c.inner = s.fov_edit.inner, c.up = s.fov_edit.up, c.down = s.fov_edit.down;
        const std::string path = DataPath("fov.ini"), tmp = path + ".tmp";
        bool ok = false;
        {
          std::ofstream f(tmp, std::ios::binary | std::ios::trunc);
          f << FormatFovCrop(c);
          ok = static_cast<bool>(f);
        }
        ok = ok && MoveFileExA(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING);
        if (ok) {
          s.fov_file = c;
          s.fov_stamp = FileStamp(path);
        }
        Log("fov saved%s: outer %.3f inner %.3f up %.3f down %.3f (applies after the game restarts)",
            ok ? "" : " FAILED", c.outer, c.inner, c.up, c.down);
      }
      if (ch & kOvPerfHere) s.perf_here = true;
      if (ch & kOvPerf) SavePerf(s);
      if (ch & kOvPerfReset) {
        s.perf_watch.Reset();
        Log("performance panel: 1%% low and dropped frames from the start");
      }
      if (ch & kOvPanel) {
        SavePanelPlace(s);
        Log("overlay panel: (%.2f, %.2f) at %.1f m, half width %.2f, opacity %.2f, timeout %.0f s, wheel follows the cameras %.3f, drawn %.2f, hands behind %.3f m", s.panel.x, s.panel.y,
            s.panel.distance_m, s.panel.size, s.panel.opacity, s.panel.timeout_s, s.panel.wheel_stretch,
            s.panel.wheel_picture, s.panel.hands_behind_m);
      }
    }
  } else {
    for (int a : {kActMenuUp, kActMenuDown, kActMenuLeft, kActMenuRight}) s.act_repeat[a].Fire(false);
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
  // D3D12: нашето изображение и картината на играта се взимат за D3D11 до края на кадъра (FinishOn12Frame);
  // една и съща текстура на играта за двете очи се взима веднъж
  if (s.on12) {
    ID3D11Resource* want[2] = {index < e.wrapped.size() ? e.wrapped[index].Get() : nullptr,
                               game ? game->texture : nullptr};
    for (ID3D11Resource* res : want) {
      if (!res || std::find(s.on12_held.begin(), s.on12_held.end(), res) != s.on12_held.end()) continue;
      s.on12->AcquireWrappedResources(&res, 1);
      s.on12_held.push_back(res);
    }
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
  if (s.on12) {
    s.on12_release.push_back(e.swapchain);  // след Flush-а (FinishOn12Frame), runtime-ът чете след пускането
    return true;
  }
  XrSwapchainImageReleaseInfo ri{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
  g_next.ReleaseSwapchainImage(e.swapchain, &ri);
  return true;
}

// D3D12: пуска взетото за D3D11, праща нарисуваното към опашката на играта (едно Flush за двете очи) и чак
// тогава пуска нашите swapchain изображения (runtime-ът ги чете след пускането).
void FinishOn12Frame(Session& s) {
  if (!s.on12 || (s.on12_held.empty() && s.on12_release.empty())) return;
  if (!s.on12_held.empty())
    s.on12->ReleaseWrappedResources(s.on12_held.data(), static_cast<UINT>(s.on12_held.size()));
  s.on12_ctx->Flush();
  XrSwapchainImageReleaseInfo ri{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
  for (XrSwapchain sc : s.on12_release) g_next.ReleaseSwapchainImage(sc, &ri);
  s.on12_held.clear();
  s.on12_release.clear();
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
  std::ofstream f(DataPath("display_fov.ini"), std::ios::binary | std::ios::trunc);
  f << FormatDisplayFov(d);
  Log("display fov saved%s", g_crop.WindowActive() ? " (helmet window: restart the game once for the GPU saving)" : "");
}

// Кой е рязал полето (fov_state.ini за Studio): при промяна, лявото око.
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
  std::ofstream f(DataPath("fov_state.ini"), std::ios::binary | std::ios::trunc);
  f << FormatFovState(st);
}

bool RenderLayer(Session& s, XrTime time, bool wheel_on, bool hands_on, const XrFovf* app_fov,
                 D3D11Renderer::GameImage* games, const XrPosef* eye_poses, const D3D11Renderer::GameDepth* depths,
                 XrCompositionLayerProjection& layer,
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
  for (int i = 0; i < 2; ++i)
    s.display_fov[i] = {views[i].fov.angleLeft, views[i].fov.angleRight, views[i].fov.angleUp, views[i].fov.angleDown};
  s.display_fov_valid = true;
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
    const float scale = s.wheel.scale;  // мащабът е на модела: остава
    s.wheel = PlaceWheelInFront(head, kPlaceDistance, kPlaceDrop);
    s.wheel.scale = scale;
    s.placed = true;
    s.place_requested = false;
    s.probe = true;
    SavePlacement(s);
    s.seat = SeatFromHead(head);  // наместен от мястото за каране: това е и седалката
    s.seat_valid = true;
    s.turn_zero = s.seat.yaw_deg;
    s.perf_seat = s.seat;
    s.perf_seat_valid = true;
    SaveSeat(s);
    Log("wheel placed in front of the head at (%.3f, %.3f, %.3f), yaw %.1f", s.wheel.p.x, s.wheel.p.y, s.wheel.p.z, s.wheel.yaw_deg);
  }
  if (s.recenter_requested || (s.recenter_at >= 0 && NowSeconds() >= s.recenter_at)) {
    Pose now_head;
    if (LocateHead(s, time, &now_head)) {   // без валидна глава: опит в следващия кадър
      Recenter(s, now_head, s.recenter_requested ? "action" : "headset");
      s.recenter_requested = false;
      s.recenter_at = -1;
      s.recenter_done = NowSeconds();
      s.recenter_notes = 0;
    }
  }
  if (constexpr double kNotes[] = {0.1, 0.3, 1.0}; s.recenter_done >= 0 && NowSeconds() - s.recenter_done >= kNotes[s.recenter_notes]) {
    Pose now_head;
    if (LocateHead(s, time, &now_head)) {
      const SeatFrame h = SeatFromHead(now_head);
      Log("recenter +%.1f s: head (%.3f, %.3f, %.3f), yaw %.1f", kNotes[s.recenter_notes], h.p.x, h.p.y, h.p.z, h.yaw_deg);
    }
    if (++s.recenter_notes == 3) s.recenter_done = -1;
  }
  // 29.12: нагласен е от друго място, без Save: иначе следващият Recenter го мести с разликата до старата седалка
  if (s.adjust_seat && s.placed) {
    Pose now_head;
    if (LocateHead(s, time, &now_head)) {
      s.seat = SeatForSave(s.seat, s.seat_valid, now_head);
      s.seat_valid = true;
      SaveSeat(s);
      s.adjust_seat = false;
    }
  }
  if (s.save_seat_requested) {
    Pose now_head;
    if (LocateHead(s, time, &now_head)) {
      s.seat = SeatForSave(s.seat, s.seat_valid, now_head);
      s.seat_valid = true;
      SaveSeat(s);
      SaveSavedSeat(s.seat);
      s.save_seat_requested = false;
      Log("seat for the saved position: (%.3f, %.3f, %.3f), yaw %.1f", s.seat.p.x, s.seat.p.y, s.seat.p.z, s.seat.yaw_deg);
    }
  }
  // 21.12: видео паметта (мери се в нишката на VramWatch; тук само в колата ли е и колко държим ние)
  {
    const double t = NowSeconds();
    s.vram.SetInCar(!s.out_of_car);
    if (t - s.vram_layer_at >= 5.0) {
      s.vram_layer_at = t;
      s.vram.SetLayerBytes(s.renderer.GpuBytes());
    }
    if (s.vram_log_at == 0) s.vram_log_at = t;
    if (t - s.vram_log_at >= 300.0) {
      s.vram_log_at = t;
      const VramStats v = s.vram.Stats();
      if (v.samples > 0) Log("%s", FormatVram(v).c_str());
    }
  }
  wheel_on = wheel_on && s.placed;
  const double angle_now = NowSeconds();
  Mat4 model = PoseToMatrix(ToPose(s.wheel, s.angle.Angle(angle_now)));
  if (s.wheel.scale != 1.0f) {  // 15.12: мащаб на целия модел около началото му (центъра на лицето)
    const float k = s.wheel.scale;
    Mat4 scale{{{k, 0, 0, 0}, {0, k, 0, 0}, {0, 0, k, 0}, {0, 0, 0, 1}}};
    model = Mul(model, scale);
  }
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
      Mat4 mvp = Mul(Mul(StretchAroundView(ProjectionD3D(fov, kNear, kFar), s.panel.wheel_stretch), InversePoseMatrix(ToPose(views[i].pose))), model);
      seen = SphereInFrustum(mvp, {0, 0, 0}, s.wheel_radius * (std::max)(1.0f, s.wheel.scale));
    }
    if (!seen) {
      wheel_on = false;
      ++s.out_of_view_frames;
    }
  }
  // 26-27.12: скоростният лост и бутон боксът: мястото е спрямо волана (и когато воланът е скрит)
  Mat4 object_model[D3D11Renderer::kObjects];
  bool object_on[D3D11Renderer::kObjects] = {};
  bool any_object = false;
  auto rig_matrix = [&](const RigPlace& place) {
    const float k = place.scale;
    const Mat4 scale{{{k, 0, 0, 0}, {0, k, 0, 0}, {0, 0, k, 0}, {0, 0, 0, 1}}};
    return Mul(PoseToMatrix(RigPose(s.wheel, place)), scale);
  };
  auto see = [&](int o, float k) {  // вижда ли го поне едното око
    for (int i = 0; i < 2 && s.renderer.HasObject(o) && !object_on[o]; ++i) {
      Fov fov{views[i].fov.angleLeft, views[i].fov.angleRight, views[i].fov.angleUp, views[i].fov.angleDown};
      Mat4 vp = Mul(ProjectionD3D(fov, kNear, kFar), InversePoseMatrix(ToPose(views[i].pose)));
      object_on[o] = SphereInFrustum(Mul(vp, object_model[o]), {0, 0, 0}, s.object_radius[o] * (std::max)(1.0f, k));
    }
    any_object |= object_on[o];
  };
  if (s.shifter_on && s.placed) {
    int gear = s.angle.Gear(angle_now);
    if (gear == kGearNone) gear = s.last_gear = kGearNeutral;  // не остава наклонен към последната
    if (gear != s.gear) {
      s.gear = gear;
      if (gear) s.last_gear = gear;
    }
    object_model[0] = rig_matrix(s.shifter);
    object_model[1] = Mul(object_model[0], PoseToMatrix(LeverPose(s.gear, s.last_gear, s.shifter)));
    see(0, s.shifter.scale);
    see(1, s.shifter.scale);
  }
  if (s.button_box_on && s.placed) {
    const float* st = s.button_box.stretch;
    const Mat4 stretch{{{st[0], 0, 0, 0}, {0, st[1], 0, 0}, {0, 0, st[2], 0}, {0, 0, 0, 1}}};
    object_model[2] = Mul(rig_matrix(s.button_box), stretch);
    see(2, s.button_box.scale * (std::max)({st[0], st[1], st[2]}));
  }
  if (s.legs_on && s.placed) {
    object_model[kLegsObject] = rig_matrix(s.legs);
    see(kLegsObject, s.legs.scale);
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
  if (s.overlay.FovPreview() && s.display_fov_valid) {
    // 17.12: прегледът в таб View: черно извън новото поле (и извън това, което играта рисува сега)
    for (int i = 0; i < 2; ++i) {
      const Fov& d = s.display_fov[i];
      Fov p = CropFov(d, s.fov_edit, i);
      if (app_fov) {
        const XrFovf& a = app_fov[i];
        p = {(std::max)(p.left, a.angleLeft), (std::min)(p.right, a.angleRight), (std::min)(p.up, a.angleUp),
             (std::max)(p.down, a.angleDown)};
      }
      border[i] = FovBorder(d, p);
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
  UpdateOverlayPanel(s);
  if (!wheel_on && !hands_on && !any_object && !border_on && !games && !s.renderer.HasHelmet() && !s.renderer.HasPanel())
    return false;

  struct On12Frame {  // и при провал на второто око: първото е взето и трябва да се пусне
    Session& s;
    ~On12Frame() { FinishOn12Frame(s); }
  } on12_frame{s};
  s.renderer.BeginGpuTimer();
  struct EndTimer {
    D3D11Renderer& r;
    ~EndTimer() { r.EndGpuTimer(); }
  } end_timer{s.renderer};
  for (int i = 0; i < 2; ++i) {
    Eye& e = s.eyes[i];
    Fov fov{views[i].fov.angleLeft, views[i].fov.angleRight, views[i].fov.angleUp, views[i].fov.angleDown};
    Mat4 vp = Mul(ProjectionD3D(fov, kNear, kFar), InversePoseMatrix(ToPose(views[i].pose)));
    // 31.12: само воланът се разтяга като в камерите; ръцете, предметите и играта остават
    Mat4 mvp = Mul(Mul(StretchAroundView(ProjectionD3D(fov, kNear, kFar), s.panel.wheel_stretch), InversePoseMatrix(ToPose(views[i].pose))), model);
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
    if (s.renderer.HasPanel()) {
      // 15.12: панелът на разстояние: окото спрямо средата между очите, в рамката на главата -> център за това око
      Vec3 e_local = Rotate(QuatConj(head.q), Sub(ToPose(views[i].pose).p, head.p));
      float cx = 0, cy = 0;
      PanelEyeCenter(s.panel, e_local.x, e_local.y, e_local.z, &cx, &cy);
      s.renderer.SetPanelPlace(cx, cy, s.panel.size, s.panel.opacity);
    }
    for (int o = 0; o < D3D11Renderer::kObjects; ++o) {
      const Mat4 object_mvp = Mul(vp, object_model[o]);
      s.renderer.SetObjectMvp(o, object_on[o] ? &object_mvp : nullptr);
    }
    s.renderer.SetObjectBehind(2, depths != nullptr, object_model[2]);
    if (!s.renderer.SetGameDepth(depths && object_on[2] ? &depths[i] : nullptr)) s.game_depth = 0;
    if (wheel_on && s.panel.wheel_picture > 0) {
      D3D11Renderer::Picture pic;
      pic.radius = PictureRadius(s.panel.wheel_picture, s.picture_radius);
      pic.model = model;
      pic.hide_hands = s.panel.hands_behind_m >= 0;
      const Vec3 d = Sub(s.wheel.p, ToPose(views[i].pose).p);
      pic.hands_depth = NearerDepth(vp, kNear, kFar, s.panel.hands_behind_m, std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z));
      s.renderer.SetPicture(&pic);
    } else {
      s.renderer.SetPicture(nullptr);
    }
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
  const XrGraphicsBindingD3D12KHR* binding12 = nullptr;
  for (auto* p = static_cast<const XrBaseInStructure*>(info->next); p; p = p->next) {
    if (p->type == XR_TYPE_GRAPHICS_BINDING_D3D11_KHR) binding = reinterpret_cast<const XrGraphicsBindingD3D11KHR*>(p);
    if (p->type == XR_TYPE_GRAPHICS_BINDING_D3D12_KHR) binding12 = reinterpret_cast<const XrGraphicsBindingD3D12KHR*>(p);
  }
  if (!binding && !binding12) {
    Log("session without D3D11 or D3D12 binding: layer stays passive");
    return r;
  }

  std::lock_guard<std::mutex> lock(g_mutex);
  auto s = std::make_unique<Session>();
  s->handle = *session;
  ID3D11Device* device = binding ? binding->device : nullptr;
  Microsoft::WRL::ComPtr<ID3D11Device> dev11;
  if (!binding && binding12) {
    // 16.12: D3D12 игра: D3D11 устройство върху нейното D3D12 устройство и опашка (рисуваме в нейната опашка)
    IUnknown* queues[] = {binding12->queue};
    D3D_FEATURE_LEVEL fl = D3D_FEATURE_LEVEL_11_0;
    HRESULT hr = D3D11On12CreateDevice(binding12->device, 0, &fl, 1, queues, 1, 0, &dev11, &s->on12_ctx, nullptr);
    if (FAILED(hr) || FAILED(dev11.As(&s->on12))) {
      Log("D3D11On12CreateDevice failed 0x%08lx: layer stays passive", static_cast<unsigned long>(hr));
      return r;
    }
    device = dev11.Get();
    Log("D3D12 session: drawing through D3D11On12 on the game's queue");
  }
  if (binding12 && !binding) {
    s->adapter = binding12->device->GetAdapterLuid();
    s->perf_gpu.Init12(binding12->device, binding12->queue);
  } else {
    Microsoft::WRL::ComPtr<IDXGIDevice> dxgi;
    Microsoft::WRL::ComPtr<IDXGIAdapter> adapter;
    DXGI_ADAPTER_DESC desc{};
    if (SUCCEEDED(device->QueryInterface(IID_PPV_ARGS(&dxgi))) && SUCCEEDED(dxgi->GetAdapter(&adapter)) &&
        SUCCEEDED(adapter->GetDesc(&desc)))
      s->adapter = desc.AdapterLuid;
    s->perf_gpu.Init11(device);
  }
  if (InitSession(*s, info->systemId, device, s->on12 != nullptr)) {
    g_on12 = s->on12;
    g_session = std::move(s);
  } else {
    DestroyResources(*s);
    Log("session init failed: layer stays passive");
  }
  return r;
}

void ReleaseWrappedGameImages();  // по-долу, при swapchain-ите на играта

XrResult XRAPI_CALL Hook_xrDestroySession(XrSession session) {
  {
    std::lock_guard<std::mutex> lock(g_mutex);
    if (g_session && g_session->handle == session) {
      if (g_session->on12) {
        // D3D12: обвивките на картините на играта са от устройството на тази сесия. Пускат се сега: ако останат до
        // изхода на процеса (играта не е унищожила swapchain-ите си), D3D11On12 засяда в статичните деструктори
        // (видяно на стенда: процесът не излиза и не може да се спре).
        ReleaseWrappedGameImages();
      }
      DestroyResources(*g_session);
      g_session.reset();
      g_on12.Reset();
      Log("session destroyed");
      LogHiddenReads();
    }
  }
  ForgetGazeSession(session);
  return g_next.DestroySession(session);
}

// 09.12, отново от 15.12 (потребителят: „махаме ресета от Meta бутона“): пространството е нулирано (задържан Meta,
// свалени и сложени очила във VD). Воланът, седалката и записаната поза се местят със същото изместване, за да
// останат на местата си в стаята (върху истинския волан); кокпитът на играта отива, където VD го сложи, и се
// подравнява с бутона от волана (Recenter). 11.12-15.12 воланът оставаше в кокпита (тогава веднъж застана настрани).
// 28.12 (AC): докато играта зарежда, STAGE още не е намерено (началото е при главата) и с първата картина скача на
// истинското място (1.26 м) със същото събитие като нулиране. Записаното е в истинското STAGE: този скок не се следва.
constexpr double kSpaceSettle = 3.0;  // секунди от първата картина на играта

void FollowSpaceShift(Session& s, const Pose& shift) {
  if (EnvFlag("PRACING_NO_RECENTER_FOLLOW")) return;
  if (s.first_image_at < 0 || NowSeconds() - s.first_image_at < kSpaceSettle) {
    Log("space reset while the game starts: the wheel stays");
    return;
  }
  float dp = 0, dr = 0;
  PoseDelta(shift, Pose{{0, 0, 0, 1}, {0, 0, 0}}, &dp, &dr);
  if (dp < 0.005f && dr < 0.5f) return;
  s.wheel = ShiftPlacement(shift, s.wheel);
  SavePlacement(s);
  if (s.seat_valid) {  // седалката е място в стаята, както воланът
    s.seat = ShiftSeat(shift, s.seat);
    s.turn_zero = s.seat.yaw_deg;
    SaveSeat(s);
  }
  if (s.perf_seat_valid) s.perf_seat = ShiftSeat(shift, s.perf_seat);
  WheelPlacement saved;
  SeatFrame saved_seat;
  // със седалка записаното не се пипа (28.12); без нея (Save отпреди 28.12) е в координатите на стаята
  if (!ReadSavedSeat(&saved_seat) && ReadSavedPose(&saved)) {
    std::ofstream f(DataPath("wheel_pose_saved.ini"), std::ios::binary | std::ios::trunc);
    f << FormatPlacement(ShiftPlacement(shift, saved));
  }
  Log("wheel follows the space reset (%.0f mm, %.1f deg): (%.3f, %.3f, %.3f), yaw %.1f, pitch %.1f", dp * 1000, dr,
      s.wheel.p.x, s.wheel.p.y, s.wheel.p.z, s.wheel.yaw_deg, s.wheel.pitch_deg);
}

// Скок на пространство (нулиране): в лога, с колко и кое (тест 03.12).
void WatchSpaces(Session& s, XrTime time) {
  uint64_t ev = g_space_events.load();
  if (ev != s.space_events_seen) {
    s.space_events_seen = ev;
    Pose shift;
    Pose tiny;  // small е макрос в windows.h
    const bool stepped = s.reset_steps.OnEvent(NowSeconds(), &tiny);
    if (s.recenter.OnEvent(NowSeconds(), &shift)) FollowSpaceShift(s, shift);
    else if (stepped) FollowSpaceShift(s, tiny);
    else Log("space reset by the runtime: waiting for the head jump");
    // 28.12: и нашият Recenter, след като скоковете минат (VD праща две събития през ~0.9 s: второто отлага или
    // повтаря; от същото място повторението не мести нищо). Не при зареждането и не без запомнена седалка.
    if (s.quality.recenter_headset && s.seat_valid && s.first_image_at >= 0 &&
        NowSeconds() - s.first_image_at >= kSpaceSettle)
      s.recenter_at = NowSeconds() + 0.5;
  }
  const bool resetting = NowSeconds() <= s.recenter.until;
  auto watch = [&](XrSpace what, XrSpace base, SpaceWatch& w, const char* name) {
    if (what == XR_NULL_HANDLE || base == XR_NULL_HANDLE) return;
    XrSpaceLocation loc{XR_TYPE_SPACE_LOCATION};
    if (XR_FAILED(g_next.LocateSpace(what, base, time, &loc))) return;
    const XrSpaceLocationFlags need = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
    if ((loc.locationFlags & need) != need) return;
    float dp = 0, dr = 0;
    const bool jumped = w.Update(ToPose(loc.pose), &dp, &dr, static_cast<double>(time) * 1e-9);
    if (!jumped && &w == &s.head_watch) {
      Pose shift;
      if (w.step && s.reset_steps.OnStep(NowSeconds(), w.last, LevelShift(w.expected, w.last), &shift)) FollowSpaceShift(s, shift);
      if (w.slow && resetting && (dp > 0.02f || dr > 3.0f))
        Log("space reset during a long frame: head moved %.0f mm, %.1f deg, not followed", dp * 1000, dr);
    }
    if (jumped) {
      Log("space jump: %s moved %.0f mm, %.1f deg in one frame (now %.3f %.3f %.3f)", name, dp * 1000, dr,
          loc.pose.position.x, loc.pose.position.y, loc.pose.position.z);
      if (&w != &s.head_watch) return;
      Pose shift, jump = LevelShift(w.expected, w.last);
      if (s.recenter.OnJump(NowSeconds(), jump, &shift)) FollowSpaceShift(s, shift);
      else if (!s.recenter.Plausible(jump)) Log("space jump ignored: wrong head pose (over %.0f m)",
                                                              s.recenter.max_shift_m);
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

// --- Панелът с производителността (perf.h) ---

// Викане надолу, което може да чака: времето в него не е работа на процесора за кадъра.
template <class F>
XrResult Blocking(F call) {
  const double t = NowSeconds();
  const XrResult r = call();
  std::lock_guard<std::mutex> lock(g_clock_mutex);
  g_clock.Blocked(NowSeconds() - t, GetCurrentThreadId());
  return r;
}

XrResult XRAPI_CALL Hook_xrWaitFrame(XrSession session, const XrFrameWaitInfo* info, XrFrameState* state) {
  {
    std::lock_guard<std::mutex> lock(g_clock_mutex);
    g_clock.WaitEnter(NowSeconds());
  }
  const XrResult r = g_next.WaitFrame(session, info, state);
  if (XR_SUCCEEDED(r) && state->predictedDisplayPeriod > 0) g_period_ns = state->predictedDisplayPeriod;
  std::lock_guard<std::mutex> lock(g_clock_mutex);
  g_clock.WaitExit(NowSeconds(), GetCurrentThreadId());
  return r;
}

XrResult XRAPI_CALL Hook_xrBeginFrame(XrSession session, const XrFrameBeginInfo* info) {
  const XrResult r = Blocking([&] { return g_next.BeginFrame(session, info); });
  if (XR_SUCCEEDED(r) && g_perf_on) {
    std::lock_guard<std::mutex> lock(g_mutex);
    if (g_session && g_session->handle == session) g_session->perf_gpu.Begin();
  }
  std::lock_guard<std::mutex> lock(g_clock_mutex);
  g_clock.BeginExit(NowSeconds(), GetCurrentThreadId());
  return r;
}

XrResult XRAPI_CALL Hook_xrWaitSwapchainImage(XrSwapchain sc, const XrSwapchainImageWaitInfo* info) {
  return Blocking([&] { return g_next.WaitSwapchainImage(sc, info); });
}

// Всеки кадър, преди нашето рисуване: времената на играта към панела; пуска и спира нишката му.
void MeasureFrame(Session& s, const XrFrameEndInfo* info, double now) {
  float cpu = 0, sent = 0;
  {
    std::lock_guard<std::mutex> lock(g_clock_mutex);
    cpu = g_clock.EndEnter(now);
    sent = g_clock.SentMs();
  }
  const bool on = s.perf.on && !s.perf_failed;
  if (on != s.perf_watch.Running()) {
    if (on) {
      s.perf_watch.Start(s.adapter, s.perf);
    } else {
      s.perf_watch.Stop();
      s.perf_w = s.perf_h = 0;
    }
    g_perf_on = on;
    s.perf_last_end = 0;
  }
  s.perf_gpu.End();
  if (!on) return;
  s.perf_gpu_ms.clear();
  s.perf_gpu.Poll(&s.perf_gpu_ms);
  for (float ms : s.perf_gpu_ms) s.perf_watch.Gpu(ms);

  const int64_t period = g_period_ns;
  PerfInfo i;
  i.hz = period > 0 ? static_cast<float>(1e9 / static_cast<double>(period)) : 0;
  i.d3d12 = s.on12 != nullptr;
  for (uint32_t k = 0; k < info->layerCount; ++k) {
    if (info->layers[k]->type != XR_TYPE_COMPOSITION_LAYER_PROJECTION) continue;
    const auto* p = reinterpret_cast<const XrCompositionLayerProjection*>(info->layers[k]);
    if (!p->viewCount) continue;
    i.width = static_cast<uint32_t>(p->views[0].subImage.imageRect.extent.width);
    i.height = static_cast<uint32_t>(p->views[0].subImage.imageRect.extent.height);
    break;
  }
  if (s.perf_last_end > 0) {
    PerfFrame f;
    f.interval_ms = static_cast<float>((now - s.perf_last_end) * 1000.0);
    f.cpu_ms = cpu;
    f.sent_ms = sent;
    if (period > 0 && s.perf_last_display > 0 && info->displayTime > s.perf_last_display)
      f.periods = static_cast<int>((info->displayTime - s.perf_last_display + period / 2) / period);
    s.perf_watch.Frame(f, i);
  }
  s.perf_last_end = now;
  s.perf_last_display = info->displayTime;
}

// Новата картина в swapchain-а; false = провал (панелът се спира до края на сесията).
bool UploadPerfImage(Session& s, const PerfImage& img) {
  if (s.perf_sc.swapchain == XR_NULL_HANDLE) {
    if (!CreateImages(s, "performance panel", kPerfImageWidth, kPerfImageMaxHeight, s.format, s.perf_sc, &s.perf_images))
      return false;
    Log("performance panel: %dx%d, %zu images", kPerfImageWidth, kPerfImageMaxHeight, s.perf_images.size());
  }
  uint32_t index = 0;
  XrSwapchainImageAcquireInfo ai{XR_TYPE_SWAPCHAIN_IMAGE_ACQUIRE_INFO};
  XrSwapchainImageWaitInfo wi{XR_TYPE_SWAPCHAIN_IMAGE_WAIT_INFO};
  wi.timeout = 100'000'000;
  if (XR_FAILED(g_next.AcquireSwapchainImage(s.perf_sc.swapchain, &ai, &index)) || index >= s.perf_images.size() ||
      g_next.WaitSwapchainImage(s.perf_sc.swapchain, &wi) != XR_SUCCESS)
    return false;
  ID3D11Resource* tex = s.perf_images[index];
  const D3D11_BOX box{0, 0, 0, static_cast<UINT>(img.width), static_cast<UINT>(img.height), 1};
  std::vector<uint8_t> bgra;
  const uint8_t* data = img.rgba.data();
  if (s.format == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB) {
    bgra = img.rgba;
    for (size_t p = 0; p + 3 < bgra.size(); p += 4) std::swap(bgra[p], bgra[p + 2]);
    data = bgra.data();
  }
  if (s.on12) s.on12->AcquireWrappedResources(&tex, 1);
  s.perf_ctx->UpdateSubresource(tex, 0, &box, data, static_cast<UINT>(img.width) * 4, 0);
  if (s.on12) {
    s.on12->ReleaseWrappedResources(&tex, 1);
    s.on12_ctx->Flush();
  }
  XrSwapchainImageReleaseInfo ri{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
  if (XR_FAILED(g_next.ReleaseSwapchainImage(s.perf_sc.swapchain, &ri))) return false;
  s.perf_w = img.width;
  s.perf_h = img.height;
  return true;
}

// Къде седи човекът, за закачения в кокпита панел. Седалката от предишно пускане може да е остаряла (очилата са
// сменили пространството): ако главата е далеч от нея, за седалка се взима сегашното място на главата.
bool PerfSeat(Session& s, XrTime time) {
  if (s.perf_seat_valid) return true;
  Pose head;
  if (!LocateHead(s, time, &head) || (head.p.x == 0 && head.p.y == 0 && head.p.z == 0)) return false;
  const SeatFrame here = SeatFromHead(head);
  float dp = 0, dr = 0;
  PoseDelta(SeatPose(here), SeatPose(s.seat), &dp, &dr);
  s.perf_seat = s.seat_valid && dp < 0.6f && dr < 60.0f ? s.seat : here;
  return s.perf_seat_valid = true;
}

// Слоят на панела за този кадър; false = няма какво да се покаже.
bool PerfQuad(Session& s, XrTime time, XrCompositionLayerQuad* q) {
  if (!s.perf_watch.Running()) return false;
  PerfImage img;
  if (s.perf_watch.TakeImage(&img) && !UploadPerfImage(s, img)) {
    Log("performance panel: cannot update its image, off for this session");
    s.perf_failed = true;
    return false;
  }
  if (!s.perf_w) return false;
  if (s.perf_here) {
    Pose head;
    if (PerfSeat(s, time) && LocateHead(s, time, &head)) {
      PlacePerfWhereLooking(&s.perf, SeatPose(s.perf_seat), head);
      s.perf_here = false;
      SavePerf(s);
      Log("performance panel placed where you look (%s): %.2f m right, %.2f up, %.2f ahead", s.perf.head ? "head" : "cockpit",
          s.perf.Place().x, s.perf.Place().y, s.perf.Place().z);
    }
  }
  const bool head_fixed = s.perf.head && s.view_space != XR_NULL_HANDLE;
  if (!head_fixed && !PerfSeat(s, time)) return false;
  Pose pose = PerfLocalPose(s.perf);
  if (!head_fixed) pose = ComposePose(SeatPose(s.perf_seat), pose);
  // ширината е за пълния панел; късият е по-тесен, буквите остават същите
  const float w = s.perf.size_m * static_cast<float>(s.perf_w) / static_cast<float>(kPerfImageWidth);
  *q = {XR_TYPE_COMPOSITION_LAYER_QUAD};
  q->layerFlags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
  q->space = head_fixed ? s.view_space : s.space;
  q->eyeVisibility = XR_EYE_VISIBILITY_BOTH;
  q->subImage.swapchain = s.perf_sc.swapchain;
  q->subImage.imageRect = {{0, 0}, {s.perf_w, s.perf_h}};
  q->pose = ToXrPose(pose);
  q->size = {w, w * static_cast<float>(s.perf_h) / static_cast<float>(s.perf_w)};
  return true;
}

XrResult EndFrame(XrSession session, const XrFrameEndInfo* info, double entered) {
  std::lock_guard<std::mutex> lock(g_mutex);
  Session* s = g_session.get();
  if (!s || s->handle != session || s->failed || info->layerCount + 1 > s->max_layers)
    return g_next.EndFrame(session, info);

  double now = NowSeconds();
  MeasureFrame(*s, info, entered);
  if (s->first_image_at < 0 && info->layerCount > 0) s->first_image_at = NowSeconds();
  WatchSpaces(*s, info->displayTime);
  HandleHotkeys(*s, now);
  UpdateGestures(*s, info->displayTime);
  // 31.12: и в пауза се чете Studio: бутонът от волана я включваше, но не можеше да я махне
  if (s->paused) {
    UpdateStudio(*s, now);
    return g_next.EndFrame(session, info);  // кадърът на играта точно както е
  }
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
    if (s->perf_watch.Running() && s->frames) {
      const PerfNumbers n = s->perf_watch.Numbers();
      Log("performance: %.1f fps, 1%% low %.1f, %.0f Hz%s, CPU %.1f ms (%.1f until the frame is sent), GPU %.1f ms, slowest frame in 2 s CPU %.1f / GPU %.1f ms, dropped %d (%s), GPU load %.0f %%, encoder %.0f %%, "
          "busiest core %.0f %%, video memory %.1f of %.1f GB", n.fps, n.low, n.hz, n.half_rate ? " (half rate)" : "",
          n.cpu_ms, n.sent_ms, n.gpu_ms, n.cpu_max_ms, n.gpu_max_ms, n.dropped, PerfOverKey(n.over), n.gpu_load, n.encoder_load, n.cpu_core, n.vram_used_gb, n.vram_total_gb);
    }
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
  s->shifter_on = s->shifter_visible && s->angle.ObjectVisible(now, kObjShifter) && s->renderer.HasObject(0);
  s->button_box_on = s->button_box_visible && s->angle.ObjectVisible(now, kObjButtonBox) && s->renderer.HasObject(2);
  s->legs_on = s->legs_visible && s->angle.ObjectVisible(now, kObjLegs);
  bool border_possible = s->border_enabled && app_fov;
  // Намалено поле: картината на играта в нашия слой (вж. AppSwapchain); ако нещо липсва, играта отива сама.
  D3D11Renderer::GameImage games_buf[2];
  D3D11Renderer::GameImage* games = nullptr;
  XrPosef game_poses[2];
  // Позите, с които играта е рисувала, в нашето пространство (играта може да ползва друго, напр. LOCAL)
  Pose to_ours{{0, 0, 0, 1}, {0, 0, 0}};
  auto locate_game = [&] {
    if (app_proj->space == s->space) return true;
    XrSpaceLocation loc{XR_TYPE_SPACE_LOCATION};
    const XrSpaceLocationFlags need = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
    if (XR_FAILED(g_next.LocateSpace(app_proj->space, s->space, info->displayTime, &loc)) || (loc.locationFlags & need) != need)
      return false;
    to_ours = ToPose(loc.pose);
    return true;
  };
  // 29.12: дълбочината на играта, само ако нещо се крие зад нея
  D3D11Renderer::GameDepth depths_buf[2];
  D3D11Renderer::GameDepth* depths = nullptr;
  if (s->button_box_on && s->button_box.behind && app_proj && locate_game()) {
    bool ok = true;
    for (int i = 0; i < 2 && ok; ++i)
      ok = FindGameDepth(app_proj->views[i], ComposePose(to_ours, ToPose(app_proj->views[i].pose)), &depths_buf[i]);
    if (ok) depths = depths_buf;
    if (s->game_depth != static_cast<int>(ok)) {
      if (ok) {
        D3D11_TEXTURE2D_DESC td;
        depths_buf[0].texture->GetDesc(&td);
        Log("game depth: %ux%u, array %u, samples %u, format %d, bind 0x%x, near %g, far %g, range %g..%g; things in the game cover the "
            "button box", td.Width, td.Height, td.ArraySize, td.SampleDesc.Count, static_cast<int>(td.Format), td.BindFlags,
            depths_buf[0].near_z, depths_buf[0].far_z, depths_buf[0].min_depth, depths_buf[0].max_depth);
      } else {
        Log("game depth: not given by this game (or D3D12): nothing covers the button box");
      }
      s->game_depth = ok;
    }
  }
  if (g_crop.Active() && s->composite && app_proj) {
    bool ok = FindGameImage(app_proj->views[0], &games_buf[0]) && FindGameImage(app_proj->views[1], &games_buf[1]);
    ok = ok && locate_game();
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
  bool ours = (wheel_on || hands_on || s->shifter_on || s->button_box_on || s->legs_on || border_possible || games || s->renderer.HasHelmet() || s->overlay.open ||
               s->renderer.HasPanel()) &&
              RenderLayer(*s, info->displayTime, wheel_on, hands_on, app_fov, games, games ? game_poses : nullptr,
                          depths, layer, views);
  QueryPerformanceCounter(&t1);
  QueryPerformanceFrequency(&freq);
  if (ours) {
    double ms = static_cast<double>(t1.QuadPart - t0.QuadPart) * 1000.0 / static_cast<double>(freq.QuadPart);
    s->cpu_sum_ms += ms;
    s->cpu_max_ms = (std::max)(s->cpu_max_ms, ms);
    ++s->cpu_frames;
  }
  XrCompositionLayerQuad perf_quad;
  // играта не праща нищо (зареждане): и панелът чака; +2 = нашият слой и панелът
  const bool perf = info->layerCount > 0 && info->layerCount + 2 <= s->max_layers &&
                    PerfQuad(*s, info->displayTime, &perf_quad);
  if (!ours && !app_changed && !perf) return g_next.EndFrame(session, info);

  if (ours && games)
    layers[app_proj_index] = reinterpret_cast<const XrCompositionLayerBaseHeader*>(&layer);  // вместо играта
  else if (ours)
    layers.push_back(reinterpret_cast<const XrCompositionLayerBaseHeader*>(&layer));
  if (perf) layers.push_back(reinterpret_cast<const XrCompositionLayerBaseHeader*>(&perf_quad));  // най-отгоре
  XrFrameEndInfo modified = *info;
  modified.layerCount = static_cast<uint32_t>(layers.size());
  modified.layers = layers.data();

  XrResult r = g_next.EndFrame(session, &modified);
  if (XR_FAILED(r) && perf) {  // първо без панела: воланът да остане
    --modified.layerCount;
    const XrResult without = g_next.EndFrame(session, &modified);
    if (XR_SUCCEEDED(without)) {
      Log("xrEndFrame rejected the performance panel (%d): off for this session", static_cast<int>(r));
      s->perf_failed = true;
      return without;
    }
  }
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

// 27.12: целият xrEndFrame (и нашето рисуване) е извън времето на играта: преди цената на слоя (0.3-0.5 ms) се броеше
// към CPU времето ѝ.
XrResult XRAPI_CALL Hook_xrEndFrame(XrSession session, const XrFrameEndInfo* info) {
  const double entered = NowSeconds();
  return Blocking([&] { return EndFrame(session, info, entered); });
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
  if (XR_SUCCEEDED(r) && out && g_hide_hands) {  // 12.12: играта не вижда ръцете (нашите tracker-и не минават оттук)
    out->isActive = XR_FALSE;
    for (uint32_t i = 0; i < out->jointCount && out->jointLocations; ++i) out->jointLocations[i].locationFlags = 0;
  }
  return r;
}

// --- Swapchain-ите на играта (за композиране при намалено поле) ---
// VDXR не гледа полето в слоя на играта: опъва картината ѝ върху пълното си поле (при намалено поле всичко изглежда
// по-близо и главата „се върти отзад“, проверено с очилата). Затова при намалено поле слоят рисува картината на
// играта в своя слой с пълното поле (на точното ѝ място) и праща само него. Тук се помни кое изображение е кое.
struct AppSwapchain {
  int64_t format = 0;
  std::vector<ID3D11Texture2D*> images;
  // 16.12: D3D12 игра: ресурсите ѝ и обвивките им за D3D11 (правят се при първото композиране)
  std::vector<ID3D12Resource*> images12;
  std::vector<Microsoft::WRL::ComPtr<ID3D11Texture2D>> wrapped;
  uint32_t acquired = 0;
  // Взетите, но още неосвободени изображения (по ред). Играта може да вземе следващото, преди да е подала
  // текущото (рисува напред) -> тогава последното ВЗЕТО още се рисува; правилното е последното ОСВОБОДЕНО.
  std::deque<uint32_t> in_flight;
  uint32_t released = UINT32_MAX;
  bool ahead_logged = false;
};
std::mutex g_sc_mutex;
std::map<XrSwapchain, AppSwapchain> g_app_swapchains;

void ReleaseWrappedGameImages() {
  std::lock_guard<std::mutex> lock(g_sc_mutex);
  for (auto& kv : g_app_swapchains) {
    kv.second.wrapped.clear();
    if (!kv.second.images12.empty()) kv.second.images.clear();
  }
}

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
  } else if (XR_SUCCEEDED(r) && images && capacity && images->type == XR_TYPE_SWAPCHAIN_IMAGE_D3D12_KHR) {
    auto* d3d = reinterpret_cast<XrSwapchainImageD3D12KHR*>(images);
    std::lock_guard<std::mutex> lock(g_sc_mutex);
    auto& entry = g_app_swapchains[sc];
    entry.images12.clear();
    entry.wrapped.clear();
    for (uint32_t i = 0; i < *count && i < capacity; ++i) entry.images12.push_back(d3d[i].texture);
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
  if (!a.images12.empty()) {
    // D3D12: обвива всички изображения веднъж (за четене от шейдъра; в RENDER_TARGET, както ги оставя играта)
    if (!g_on12 || idx >= a.images12.size()) return false;
    if (a.wrapped.size() != a.images12.size()) {
      a.wrapped.clear();
      for (ID3D12Resource* res : a.images12) {
        Microsoft::WRL::ComPtr<ID3D11Texture2D> tex;
        D3D11_RESOURCE_FLAGS rf{};
        rf.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        HRESULT hr = g_on12->CreateWrappedResource(res, &rf, D3D12_RESOURCE_STATE_RENDER_TARGET,
                                                   D3D12_RESOURCE_STATE_RENDER_TARGET, IID_PPV_ARGS(&tex));
        if (FAILED(hr)) {
          Log("CreateWrappedResource (game image) failed 0x%08lx", static_cast<unsigned long>(hr));
          a.wrapped.clear();
          a.images12.clear();  // без композиране за този swapchain
          return false;
        }
        a.wrapped.push_back(tex);
      }
    }
    a.images.assign(a.wrapped.size(), nullptr);
    for (size_t i = 0; i < a.wrapped.size(); ++i) a.images[i] = a.wrapped[i].Get();
  }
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

// Дълбочината за едно око, закачена от играта към нейния view; false = няма (или играта е на D3D12: там не е обвита).
bool FindGameDepth(const XrCompositionLayerProjectionView& v, const Pose& pose, D3D11Renderer::GameDepth* out) {
  const auto* n = static_cast<const XrBaseInStructure*>(v.next);
  while (n && n->type != XR_TYPE_COMPOSITION_LAYER_DEPTH_INFO_KHR) n = n->next;
  if (!n) return false;
  const auto& d = *reinterpret_cast<const XrCompositionLayerDepthInfoKHR*>(n);
  std::lock_guard<std::mutex> lock(g_sc_mutex);
  auto it = g_app_swapchains.find(d.subImage.swapchain);
  if (it == g_app_swapchains.end() || !it->second.images12.empty()) return false;
  const AppSwapchain& a = it->second;
  const uint32_t idx = a.released != UINT32_MAX ? a.released : a.acquired;
  if (idx >= a.images.size() || !a.images[idx]) return false;
  const XrRect2Di& r = d.subImage.imageRect;
  if (r.extent.width <= 0 || r.extent.height <= 0) return false;
  out->texture = a.images[idx];
  out->x = r.offset.x, out->y = r.offset.y, out->width = r.extent.width, out->height = r.extent.height;
  out->slice = d.subImage.imageArrayIndex;
  out->min_depth = d.minDepth, out->max_depth = d.maxDepth, out->near_z = d.nearZ, out->far_z = d.farZ;
  out->view_proj = Mul(ProjectionD3D({v.fov.angleLeft, v.fov.angleRight, v.fov.angleUp, v.fov.angleDown}, kNear, kFar),
                       InversePoseMatrix(pose));
  return true;
}

// --- Намалено поле на играта (fov_crop.h) ---
// Настройката се чете веднъж при създаването на инстанцията: резолюцията се избира от играта при старта, а полето
// трябва да ѝ съответства до края. Слоят сам вика g_next (без куките), т.е. неговият слой е с пълното поле.
// (g_crop е горе, при другите глобални)

// 17.12: старите .txt -> .ini (legacy_files.h), преди първото четене. Studio прави същото при старта си; който е
// пръв. Ако .ini е по-нов от .txt, .txt просто се трие (Studio или слоят вече са писали в .ini).
template <class T>
bool CleanIni(const std::string& in, std::string* out, bool (*parse)(const std::string&, T*),
              std::string (*format)(const T&)) {
  T v{};
  if (!parse(in, &v)) return false;
  *out = format(v);
  return true;
}

void MigrateLegacyFiles() {
  for (const std::string& name : LegacyFileNames()) {
    const std::string txt = DataPath((name + ".txt").c_str()), ini = DataPath((name + ".ini").c_str());
    WIN32_FILE_ATTRIBUTE_DATA ta{}, ia{};
    if (!GetFileAttributesExA(txt.c_str(), GetFileExInfoStandard, &ta)) continue;
    if (GetFileAttributesExA(ini.c_str(), GetFileExInfoStandard, &ia) &&
        CompareFileTime(&ia.ftLastWriteTime, &ta.ftLastWriteTime) >= 0) {
      DeleteFileA(txt.c_str());
      Log("settings: %s.txt removed (%s.ini is newer)", name.c_str(), name.c_str());
      continue;
    }
    std::string text, out, clean;
    if (!ReadFile(txt, &text) || !ConvertLegacy(text, &out)) {
      Log("settings: %s.txt unreadable, left as is", name.c_str());
      continue;
    }
    bool ok = false;  // махнатите ключове отпадат; иначе (счупена стойност) се пренася както е
    if (name == "bindings") ok = CleanIni<Bindings>(out, &clean, ParseBindings, FormatBindings);
    else if (name == "display_fov") ok = CleanIni<DisplayFov>(out, &clean, ParseDisplayFov, FormatDisplayFov);
    else if (name == "fov") ok = CleanIni<FovCrop>(out, &clean, ParseFovCrop, FormatFovCrop);
    else if (name == "gaze") ok = CleanIni<GazeConfig>(out, &clean, ParseGaze, FormatGaze);
    else if (name == "hands") ok = CleanIni<HandStyle>(out, &clean, ParseHandStyle, FormatHandStyle);
    else if (name == "layer") ok = CleanIni<LayerQuality>(out, &clean, ParseLayerQuality, FormatLayerQuality);
    else if (name == "overlay") ok = CleanIni<PanelPlace>(out, &clean, ParsePanelPlace, FormatPanelPlace);
    else if (name == "seat") ok = CleanIni<SeatFrame>(out, &clean, ParseSeat, FormatSeat);
    else if (name.rfind("wheel_", 0) == 0) ok = CleanIni<WheelPlacement>(out, &clean, ParsePlacement, FormatPlacement);
    if (ok) out = clean;
    const std::string tmp = ini + ".tmp";
    bool written = false;
    {
      std::ofstream f(tmp, std::ios::binary | std::ios::trunc);
      f << out;
      written = static_cast<bool>(f);
    }
    if (written && MoveFileExA(tmp.c_str(), ini.c_str(), MOVEFILE_REPLACE_EXISTING)) {
      DeleteFileA(txt.c_str());
      Log("settings: %s.txt -> %s.ini", name.c_str(), name.c_str());
    } else {
      DeleteFileA(tmp.c_str());
      Log("settings: %s.ini write FAILED, %s.txt kept", name.c_str(), name.c_str());
    }
  }
}

void LoadFovCrop() {
  g_crop = FovCrop{};
  std::string text;
  if (!g_active || !ReadFile(DataPath("fov.ini"), &text) || !ParseFovCrop(text, &g_crop)) g_crop = FovCrop{};
  g_display = DisplayFov{};
  if (ReadFile(DataPath("display_fov.ini"), &text)) ParseDisplayFov(text, &g_display);
  if (g_crop.Active())
    Log("fov crop: game gets %.0f%% out / %.0f%% in, %.0f%% up / %.0f%% down of the display fov tangents (border "
        "around it)",
        g_crop.outer * 100, g_crop.inner * 100, g_crop.up * 100, g_crop.down * 100);
  if (g_crop.WindowActive())
    Log("fov crop: window %.2f %.2f %.2f %.2f (tangents left right up down)%s", g_crop.window[0], g_crop.window[1],
        g_crop.window[2], g_crop.window[3], g_display.valid ? "" : "; display fov unknown until the first run");
}

// 30.12 (потребителят: „слоят се мърда различно от игровия“, един бутон за двата Recenter): само за лога. Казва дали
// играта прави ново пространство при своя recenter (и с каква поза) или го смята вътре в себе си.
const char* SpaceTypeName(XrReferenceSpaceType t) {
  return t == XR_REFERENCE_SPACE_TYPE_STAGE ? "STAGE" : t == XR_REFERENCE_SPACE_TYPE_LOCAL ? "LOCAL"
         : t == XR_REFERENCE_SPACE_TYPE_VIEW ? "VIEW" : "other";
}

std::atomic<int> g_space_logs{0};   // игра, която прави пространство на всеки кадър, да не пълни лога

XrResult XRAPI_CALL Hook_xrCreateReferenceSpace(XrSession session, const XrReferenceSpaceCreateInfo* info, XrSpace* space) {
  const XrResult r = g_next.CreateReferenceSpace(session, info, space);
  if (XR_SUCCEEDED(r) && info && space && g_space_logs.fetch_add(1) < 200) {
    const Pose p = ToPose(info->poseInReferenceSpace);
    Log("game space %llx: %s, origin (%.3f, %.3f, %.3f), yaw %.1f", (unsigned long long)(uintptr_t)*space,
        SpaceTypeName(info->referenceSpaceType), p.p.x, p.p.y, p.p.z, SeatFromHead(p).yaw_deg);
  }
  return r;
}

std::atomic<uintptr_t> g_game_view_space{0};

XrResult XRAPI_CALL Hook_xrLocateViews(XrSession session, const XrViewLocateInfo* info, XrViewState* state,
                                       uint32_t capacity, uint32_t* count, XrView* views) {
  XrResult r = g_next.LocateViews(session, info, state, capacity, count, views);
  if (const uintptr_t sp = info ? (uintptr_t)info->space : 0; sp && g_game_view_space.exchange(sp) != sp && g_space_logs.fetch_add(1) < 200)
    Log("game draws in space %llx", (unsigned long long)sp);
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
// с наклона. Без gaze.ini (`on 1`) всичко отива към runtime-а непроменено; логът пише какво играта иска (проба).
// Сменя се на живо (Studio пише gaze.ini; WatchFiles) -> атомарни: куките се викат и от други нишки на играта.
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
  std::string text, path = DataPath("gaze.ini");
  g_gaze_stamp = FileStamp(path);
  if (ReadFile(path, &text) && !ParseGaze(text, &g)) g = GazeConfig{};
  g_gaze_pitch = g.pitch_deg;
  g_gaze_on = g.on;
  Log("gaze: emulation %s (pitch %.1f deg), game %s %s", g.on ? "on" : "off", g.pitch_deg,
      g_app_gaze_ext ? "enabled" : "did not enable", XR_EXT_EYE_GAZE_INTERACTION_EXTENSION_NAME);
}

void WatchGaze() {
  if (g_app_gaze_ext && FileStamp(DataPath("gaze.ini")) != g_gaze_stamp) LoadGaze();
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

// --- Ръцете за играта (game_hands.h) ---
// Кои действия на играта са на ръка (от нейните връзки) и кои нейни пространства са на такива действия; жестовете
// (ръката се следи от камерите) се обновяват всеки кадър от нашите tracker-и. Скритото: неактивно, без поза.
std::atomic<bool> g_gesture[2] = {false, false};
std::atomic<uint64_t> g_hidden_reads{0};
std::mutex g_game_hands_mutex;
std::unordered_map<XrAction, int> g_action_hands;  // действие -> маска на ръцете от връзките
struct HandSpace {
  int mask = 0;
  int sub = -1;
};
std::unordered_map<XrSpace, HandSpace> g_hand_spaces;

void LoadGameHands() {
  std::string text;
  LayerQuality q;
  if (ReadFile(DataPath("layer.ini"), &text) && !ParseLayerQuality(text, &q)) q = LayerQuality{};
  g_hide_hands = q.hide_hands;
  g_gesture[0] = g_gesture[1] = false;
  g_hidden_reads = 0;
  {
    std::lock_guard<std::mutex> lock(g_game_hands_mutex);
    g_action_hands.clear();
    g_hand_spaces.clear();
  }
  Log("game hands: %s", q.hide_hands ? "hidden from the game (hand joints, and gestures VD gives as a controller)"
                                     : "the game gets them (hide_hands 0)");
}

void RememberHandBindings(XrInstance instance, const XrInteractionProfileSuggestedBinding* s) {
  std::lock_guard<std::mutex> lock(g_game_hands_mutex);
  for (uint32_t i = 0; i < s->countSuggestedBindings; ++i) {
    int m = HandMaskOfBinding(PathString(instance, s->suggestedBindings[i].binding));
    if (m) g_action_hands[s->suggestedBindings[i].action] |= m;
  }
}

int ActionHands(XrAction a) {
  std::lock_guard<std::mutex> lock(g_game_hands_mutex);
  auto it = g_action_hands.find(a);
  return it == g_action_hands.end() ? 0 : it->second;
}

bool GestureNow(int mask, int sub) {
  const bool g[2] = {g_gesture[0].load(), g_gesture[1].load()};
  return HideFromGame(mask, sub, g);
}

bool HiddenAction(const XrActionStateGetInfo* info) {
  if (!g_hide_hands || !info) return false;
  int sub = info->subactionPath == XR_NULL_PATH ? -1 : HandOfSubaction(PathString(g_instance, info->subactionPath));
  if (!GestureNow(ActionHands(info->action), sub)) return false;
  ++g_hidden_reads;
  return true;
}

bool HiddenSpace(XrSpace space) {
  if (!g_hide_hands || !(g_gesture[0] || g_gesture[1])) return false;
  HandSpace hs;
  {
    std::lock_guard<std::mutex> lock(g_game_hands_mutex);
    auto it = g_hand_spaces.find(space);
    if (it == g_hand_spaces.end()) return false;
    hs = it->second;
  }
  return GestureNow(hs.mask, hs.sub);
}

void LogHiddenReads() {
  uint64_t n = g_hidden_reads.exchange(0);
  if (n) Log("game hands: %llu controller reads hidden from the game this session", static_cast<unsigned long long>(n));
}

// Всеки кадър: коя ръка се следи от камерите (тогава „контролерът“ ѝ е жест).
void UpdateGestures(Session& s, XrTime time) {
  if (!g_hide_hands) return;
  for (int h = 0; h < 2; ++h) {
    bool now = LocatePalm(s, h, time, nullptr);
    if (now == g_gesture[h].load()) continue;
    g_gesture[h] = now;
    if (++s.gesture_changes[h] <= 10)
      Log("game hands: %s hand %s", h ? "right" : "left",
          now ? "tracked by the cameras: hidden from the game" : "not tracked: the game gets its controller");
  }
}

XrResult XRAPI_CALL Hook_xrGetActionStateBoolean(XrSession session, const XrActionStateGetInfo* info,
                                                 XrActionStateBoolean* state) {
  XrResult r = g_next.GetActionStateBoolean(session, info, state);
  if (XR_SUCCEEDED(r) && HiddenAction(info)) {
    state->isActive = XR_FALSE;
    state->currentState = XR_FALSE;
    state->changedSinceLastSync = XR_FALSE;
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrGetActionStateFloat(XrSession session, const XrActionStateGetInfo* info,
                                               XrActionStateFloat* state) {
  XrResult r = g_next.GetActionStateFloat(session, info, state);
  if (XR_SUCCEEDED(r) && HiddenAction(info)) {
    state->isActive = XR_FALSE;
    state->currentState = 0;
    state->changedSinceLastSync = XR_FALSE;
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrGetActionStateVector2f(XrSession session, const XrActionStateGetInfo* info,
                                                  XrActionStateVector2f* state) {
  XrResult r = g_next.GetActionStateVector2f(session, info, state);
  if (XR_SUCCEEDED(r) && HiddenAction(info)) {
    state->isActive = XR_FALSE;
    state->currentState = {0, 0};
    state->changedSinceLastSync = XR_FALSE;
  }
  return r;
}

void HideLocation(XrSpaceLocation* loc) {
  loc->locationFlags = 0;
  for (auto* p = static_cast<XrBaseOutStructure*>(loc->next); p; p = p->next)
    if (p->type == XR_TYPE_SPACE_VELOCITY) reinterpret_cast<XrSpaceVelocity*>(p)->velocityFlags = 0;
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
  RememberHandBindings(instance, s);
  XrResult r = g_next.SuggestInteractionProfileBindings(instance, s);
  Log("game input profile %s (%u bindings): %d%s", profile.c_str(), s->countSuggestedBindings, static_cast<int>(r),
      gaze ? " (eye gaze)" : "");
  return r;
}

XrResult XRAPI_CALL Hook_xrCreateActionSpace(XrSession session, const XrActionSpaceCreateInfo* info, XrSpace* space) {
  XrResult r = g_next.CreateActionSpace(session, info, space);
  if (XR_SUCCEEDED(r)) {
    int mask = ActionHands(info->action);
    int sub = info->subactionPath == XR_NULL_PATH ? -1 : HandOfSubaction(PathString(g_instance, info->subactionPath));
    if (mask || sub >= 0) {
      std::lock_guard<std::mutex> lock(g_game_hands_mutex);
      g_hand_spaces[*space] = {mask, sub};
    }
  }
  if (XR_SUCCEEDED(r) && IsGazeAction(info->action)) {
    std::lock_guard<std::mutex> lock(g_gaze_mutex);
    g_gaze_spaces[*space] = {session, ToPose(info->poseInActionSpace)};
    g_have_gaze_spaces = true;
    Log("gaze: game created its eye gaze space%s", GazeOn() ? " (emulated)" : "");
  }
  return r;
}

XrResult XRAPI_CALL Hook_xrDestroySpace(XrSpace space) {
  {
    std::lock_guard<std::mutex> lock(g_game_hands_mutex);
    g_hand_spaces.erase(space);
  }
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
  if (XR_SUCCEEDED(r) && HiddenAction(info)) state->isActive = XR_FALSE;
  return r;
}

XrResult XRAPI_CALL Hook_xrLocateSpace(XrSpace space, XrSpace base, XrTime time, XrSpaceLocation* loc) {
  XrPosef pose;
  if (!EmulatedGaze(space, base, time, &pose)) {
    XrResult r = g_next.LocateSpace(space, base, time, loc);
    if (XR_SUCCEEDED(r) && HiddenSpace(space)) HideLocation(loc);
    return r;
  }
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
  if (XR_SUCCEEDED(r) && g_hide_hands)
    for (uint32_t i = 0; i < info->spaceCount && i < out->locationCount; ++i)
      if (HiddenSpace(info->spaces[i])) out->locations[i].locationFlags = 0;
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
    else if (n == "xrWaitFrame" && g_next.WaitFrame) *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrWaitFrame);
    else if (n == "xrBeginFrame" && g_next.BeginFrame) *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrBeginFrame);
    else if (n == "xrWaitSwapchainImage") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrWaitSwapchainImage);
    else if (n == "xrPollEvent" && g_next.PollEvent) *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrPollEvent);
    else if (n == "xrDestroyInstance") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrDestroyInstance);
    else if (n == "xrCreateReferenceSpace") *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrCreateReferenceSpace);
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
    else if (n == "xrGetActionStateBoolean" && g_next.GetActionStateBoolean && g_hide_hands)
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrGetActionStateBoolean);
    else if (n == "xrGetActionStateFloat" && g_next.GetActionStateFloat && g_hide_hands)
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrGetActionStateFloat);
    else if (n == "xrGetActionStateVector2f" && g_next.GetActionStateVector2f && g_hide_hands)
      *fn = reinterpret_cast<PFN_xrVoidFunction>(&Hook_xrGetActionStateVector2f);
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

// Включени ли са целите ръце (hands.ini) при старта на играта: само тогава се иска проследяване на тялото.
bool ArmsWanted() {
  std::string text;
  HandStyle style;
  return ReadFile(DataPath("hands.ini"), &text) && ParseHandStyle(text, &style) && style.arms;
}

XrResult XRAPI_CALL Layer_xrCreateApiLayerInstance(const XrInstanceCreateInfo* info, const XrApiLayerCreateInfo* layer_info,
                                                   XrInstance* instance) {
  if (!layer_info || !layer_info->nextInfo) return XR_ERROR_INITIALIZATION_FAILED;
  g_next_gipa = layer_info->nextInfo->nextGetInstanceProcAddr;
  XrApiLayerCreateInfo next_info = *layer_info;
  next_info.nextInfo = layer_info->nextInfo->next;
  auto create = layer_info->nextInfo->nextCreateApiLayerInstance;

  bool d3d11 = false, d3d12 = false, app_hands = false, app_body = false;
  for (uint32_t i = 0; i < info->enabledExtensionCount; ++i) {
    if (std::strcmp(info->enabledExtensionNames[i], XR_KHR_D3D11_ENABLE_EXTENSION_NAME) == 0) d3d11 = true;
    if (std::strcmp(info->enabledExtensionNames[i], XR_KHR_D3D12_ENABLE_EXTENSION_NAME) == 0) d3d12 = true;
    if (std::strcmp(info->enabledExtensionNames[i], XR_EXT_HAND_TRACKING_EXTENSION_NAME) == 0) app_hands = true;
    if (std::strcmp(info->enabledExtensionNames[i], XR_FB_BODY_TRACKING_EXTENSION_NAME) == 0) app_body = true;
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
  auto create_with = [&](std::vector<const char*> more) {
    more.insert(more.begin(), info->enabledExtensionNames, info->enabledExtensionNames + info->enabledExtensionCount);
    XrInstanceCreateInfo ci = *info;
    ci.enabledExtensionCount = static_cast<uint32_t>(more.size());
    ci.enabledExtensionNames = more.data();
    return create(&ci, &next_info, instance);
  };
  const bool add_hands = (d3d11 || d3d12) && !app_hands && !hands_off;
  // 30.12: целите ръце искат и XR_FB_body_tracking. Само ако са включени: при останалите нищо не се променя.
  const bool want_arms = (d3d11 || d3d12) && !hands_off && ArmsWanted();
  g_body_ext = want_arms && app_body;
  if (want_arms && !app_body) {
    std::vector<const char*> more{XR_FB_BODY_TRACKING_EXTENSION_NAME};
    if (add_hands) more.push_back(XR_EXT_HAND_TRACKING_EXTENSION_NAME);
    r = create_with(more);
    created = g_body_ext = XR_SUCCEEDED(r);
    if (created) g_hand_ext = app_hands || add_hands;
    else Log("runtime refused %s (%d): no arms", XR_FB_BODY_TRACKING_EXTENSION_NAME, static_cast<int>(r));
  }
  g_arms_state = !want_arms ? kArmsNeedRestart : g_body_ext ? kArmsReady : kArmsMissing;
  if (!created && add_hands) {
    r = create_with({XR_EXT_HAND_TRACKING_EXTENSION_NAME});
    created = g_hand_ext = XR_SUCCEEDED(r);
    if (!created)
      Log("runtime refused %s (%d): no hands", XR_EXT_HAND_TRACKING_EXTENSION_NAME, static_cast<int>(r));
  }
  if (!created) r = create(info, &next_info, instance);
  if (XR_FAILED(r)) return r;

  g_instance = *instance;
  Log("instance for '%s' (engine '%s'), graphics: %s, hand tracking: %s", info->applicationInfo.applicationName,
      info->applicationInfo.engineName, d3d11 ? "D3D11" : d3d12 ? "D3D12" : "none of ours",
      g_hand_ext ? (app_hands ? "enabled by app" : "enabled by layer") : "off");
  g_active = (d3d11 || d3d12) && LoadAllNext();
  if (!g_active) Log("layer passive for this instance");
  Log("game extensions: %s", app_exts.c_str());
  if (g_active) MigrateLegacyFiles();
  LoadFovCrop();
  if (g_active) LoadGaze();
  if (g_active) LoadGameHands();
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
