// Тестов стенд за слоя: фалшив OpenXR runtime под истинския XR_APILAYER_PRACINGLAB.dll.
// Зарежда DLL-а като loader-а (negotiate + xrCreateApiLayerInstance), създава истинско D3D11 устройство (GPU или
// WARP) и swapchain текстури като VDXR (R8G8B8A8_TYPELESS), връща фиксирани пози на очите и хваща слоевете от
// xrEndFrame. Управлява се по stdin от studio/tests/test_layer_harness.py:
//   frame [x y z]...  -> един кадър; печата "layers=<n> ours=<0|1> colors=r,g,b,a;..." (цветът на всяка точка от
//                        STAGE в лявото око на нашия слой)
//   sleep <ms>        -> пауза (слоят проверява файловете на 0.5 s и споделената памет на 1 s)
//   hand <left|right> <x y z | off>  -> синтетична разперена ръка (MakeTestHand) с център на дланта в точката
//   joint <left|right> <i>           -> печата "x y z radius" на става i от тази ръка
//   arm <left|right> <x y z [x y z] | off> -> лакът (и рамо) от проследяването на тялото; китката му е тази на ръката
//   dump <файл.ppm>   -> лявото око на последния кадър като картинка (за преглед с очи)
//   app <scale> <alpha 0|1>  -> слоят на играта: 2 изгледа с поле tan * scale (1 = като дисплея) и по желание
//                        BLEND_TEXTURE_SOURCE_ALPHA; frame печата и "appflags=" (какво е стигнало до runtime-а)
//   appviews          -> като игра: xrEnumerateViewConfigurationViews + xrLocateViews през слоя; печата
//                        "size=WxH fov=l,r,u,d" (лявото око) и подава слоя на играта с това поле
//   appimage r g b [r2 g2 b2] -> като игра: swapchain през слоя (след appviews), изображението запълнено с цвета
//                        (0-1; с втори цвят долната половина е в него), подадено в слоя на играта за двете очи
// XR_EXT_hand_tracking: поддържа се; с HARNESS_NO_HAND_EXT=1 runtime-ът го отказва (като runtime без ръце).
// XR_FB_body_tracking (arms.h): същото, с HARNESS_NO_BODY_EXT=1 го отказва.
//   gaze              -> като игра с проследяване на очите (HARNESS_GAZE_EXT=1): печата
//                        "gaze sys=.. suggest=.. active=.. flags=.. time=.. pos=x,y,z dir=x,y,z" (вж. gaze.h)
//   controller <left|right> <x y z yaw_deg squeeze trigger | off> -> контролер (поза в STAGE, бутони 0-1)
//   appinput [touch]  -> като игра с действия: свой набор (по желание с връзка за touch контролера), закача го през
//                        слоя и после всеки frame вика xrSyncActions през слоя; печата
//                        "appinput attach=.. sets=.. touch_bindings=.." (какво е стигнало до runtime-а)
//   frames <n> <cpu_ms> <period_ms> [skip] [gpu] -> n кадъра като игра: xrWaitFrame (до следващия „vsync“), xrBeginFrame,
//                        cpu_ms работа, xrEndFrame; skip = през колко опреснявания (2 = половин честота),
//                        gpu = копия на текстура 4096x4096 (работа за картата). Печата
//                        "quad=<none|view|room> pos=x,y,z normal=x,y,z size=w,h image=WxH" (панелът, perf.h)
//   dumpquad <файл.ppm> -> картината на панела; "quadpixel x y" -> цветът ѝ в точка
//   quit              -> затваря сесията и инстанцията, печата "bye"
// HARNESS_D3D12=1 (16.12): играта е D3D12 (като AC EVO): XR_KHR_D3D12_enable, D3D12 устройство и опашка в сесията,
// swapchain-ите са D3D12 ресурси. Стендът сам ги чете/пише през свой D3D11On12 (същите команди и проверки).
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <d3d12.h>
#include <d3d11on12.h>
#include <dxgi1_4.h>
#include <wrl/client.h>

#define XR_USE_PLATFORM_WIN32
#define XR_USE_GRAPHICS_API_D3D11
#define XR_USE_GRAPHICS_API_D3D12
#include <openxr/openxr.h>
#include <openxr/openxr_loader_negotiation.h>
#include <openxr/openxr_platform.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

#include "pracing/hand_mesh.h"
#include "pracing/xr_math.h"

using Microsoft::WRL::ComPtr;
using namespace pracing;

namespace {

constexpr int kEyeSize = 512;
constexpr float kFov = 0.785398f;  // 45 градуса във всяка посока
// HARNESS_FOV=l,r,u,d (радиани, лявото око; дясното е огледално): несиметрично поле като на Quest 3 (05.12)
XrFovf g_eye_fov[2] = {{-kFov, kFov, kFov, -kFov}, {-kFov, kFov, kFov, -kFov}};
void LoadEyeFov() {
  char* env = nullptr;
  size_t len = 0;
  float l, r, u, d;
  if (_dupenv_s(&env, &len, "HARNESS_FOV") == 0 && env && std::sscanf(env, "%f,%f,%f,%f", &l, &r, &u, &d) == 4) {
    g_eye_fov[0] = {l, r, u, d};
    g_eye_fov[1] = {-r, -l, u, d};
  }
  std::free(env);
}
const XrInstance kInstance = reinterpret_cast<XrInstance>(0x1000);
const XrSession kSession = reinterpret_cast<XrSession>(0x2000);

ComPtr<ID3D11Device> g_device;
ComPtr<ID3D11DeviceContext> g_ctx;
bool g_d3d12 = false;                 // HARNESS_D3D12=1
ComPtr<ID3D12Device> g_d12;
ComPtr<ID3D12CommandQueue> g_queue;
ComPtr<ID3D11On12Device> g_on12;      // g_device е D3D11On12 върху g_d12/g_queue

// D3D12: обвитата текстура е на D3D11 само докато този обект живее (после Flush към опашката)
struct Hold {
  ID3D11Resource* r = nullptr;
  explicit Hold(ID3D11Texture2D* t) : r(t) {
    if (g_d3d12 && r) g_on12->AcquireWrappedResources(&r, 1);
  }
  ~Hold() {
    if (g_d3d12 && r) {
      g_on12->ReleaseWrappedResources(&r, 1);
      g_ctx->Flush();
    }
  }
};

struct FakeSwapchain {
  std::vector<ComPtr<ID3D11Texture2D>> images;  // D3D12: обвивките на res12
  std::vector<ComPtr<ID3D12Resource>> res12;
  int width = 0, height = 0;  // както ги е поискал слоят (layer.txt scale)
  uint32_t acquired = 0, released = 0;
};
std::map<uint64_t, FakeSwapchain> g_swapchains;
uint64_t g_next_handle = 0x10000;

struct Captured {
  uint32_t layer_count = 0;
  bool ours = false;
  XrSwapchain swapchain = XR_NULL_HANDLE;
  XrPosef pose{};
  XrFovf fov{};
  bool quad = false;  // панелът с производителността, над нашия слой
  bool quad_view = false;
  XrCompositionLayerQuad quad_layer{};
  unsigned long long app_flags = 0;  // флаговете на първия слой (на играта), както ги вижда runtime-ът
} g_last;

struct FakeHand {
  bool active = false;
  JointSample joints[kHandJoints];
} g_hands[2];  // лява, дясна
bool g_hand_ext_enabled = false;
struct FakeArm {
  bool active = false, has_shoulder = false;
  Vec3 elbow{0, 0, 0}, shoulder{0, 0, 0};
} g_arms[2];
bool g_body_ext_enabled = false;
int g_live_trackers = 0;

XrPosef EyePose(int eye) {
  XrPosef p{};
  p.orientation.w = 1;
  p.position = {eye == 0 ? -0.032f : 0.032f, 1.2f, 0.0f};
  return p;
}

// --- фалшив runtime (това, което слоят вижда като "следващия" в веригата) ---

XrResult XRAPI_CALL Rt_DestroyInstance(XrInstance) { return XR_SUCCESS; }
XrResult XRAPI_CALL Rt_CreateSession(XrInstance, const XrSessionCreateInfo*, XrSession* s) {
  *s = kSession;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_DestroySession(XrSession) { return XR_SUCCESS; }
XrResult XRAPI_CALL Rt_GetSystemProperties(XrInstance, XrSystemId, XrSystemProperties* p) {
  for (auto* n = static_cast<XrBaseOutStructure*>(p->next); n; n = n->next) {
    if (n->type == XR_TYPE_SYSTEM_HAND_TRACKING_PROPERTIES_EXT)
      reinterpret_cast<XrSystemHandTrackingPropertiesEXT*>(n)->supportsHandTracking = g_hand_ext_enabled;
    if (n->type == XR_TYPE_SYSTEM_BODY_TRACKING_PROPERTIES_FB)
      reinterpret_cast<XrSystemBodyTrackingPropertiesFB*>(n)->supportsBodyTracking = g_body_ext_enabled;
  }
  std::strcpy(p->systemName, "PRacing fake runtime");
  p->graphicsProperties.maxLayerCount = 16;
  return XR_SUCCESS;
}
// Емулираният поглед (gaze.h): главата (VIEW) е в (0, 1.2, 0), завъртяна наляво с 30°; пространството на
// погледа от runtime-а е невалидно (като VDXR на Quest 3: разширението го има, очи няма).
std::vector<uint64_t> g_view_spaces, g_action_spaces;
std::vector<std::string> g_paths{""};
XrPosef HeadPose() {
  const float a = 30.0f * 3.14159265f / 180 / 2;
  return {{0, std::sin(a), 0, std::cos(a)}, {0, 1.2f, 0}};
}
XrResult XRAPI_CALL Rt_CreateReferenceSpace(XrSession, const XrReferenceSpaceCreateInfo* ci, XrSpace* s) {
  uint64_t h = g_next_handle++;
  if (ci->referenceSpaceType == XR_REFERENCE_SPACE_TYPE_VIEW) g_view_spaces.push_back(h);
  *s = reinterpret_cast<XrSpace>(h);
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_StringToPath(XrInstance, const char* str, XrPath* path) {
  for (size_t i = 1; i < g_paths.size(); ++i)
    if (g_paths[i] == str) return *path = i, XR_SUCCESS;
  g_paths.push_back(str);
  *path = g_paths.size() - 1;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_PathToString(XrInstance, XrPath path, uint32_t cap, uint32_t* n, char* buf) {
  if (path == 0 || path >= g_paths.size()) return XR_ERROR_PATH_INVALID;
  *n = static_cast<uint32_t>(g_paths[path].size() + 1);
  if (cap == 0) return XR_SUCCESS;
  if (cap < *n) return XR_ERROR_SIZE_INSUFFICIENT;
  std::memcpy(buf, g_paths[path].c_str(), *n);
  return XR_SUCCESS;
}
// Действия (09.12, местене с контролер): наборите и действията са дръжки с име; контролерите са фиксирани пози
struct FakeController {
  bool on = false;
  XrPosef pose{{0, 0, 0, 1}, {0, 0, 0}};
  float squeeze = 0, trigger = 0;
} g_ctrl[2];
std::map<uint64_t, std::string> g_action_names;   // действие -> име
std::map<uint64_t, uint64_t> g_action_set_of;     // действие -> набор
std::map<uint64_t, int> g_ctrl_spaces;            // пространство -> ръка (на действие grip_pose)
std::vector<uint64_t> g_attached, g_synced;       // закачените / последно синхронизираните набори
std::map<std::string, uint32_t> g_suggested;      // профил -> брой връзки в последното предложение
int HandOf(XrPath p) {
  if (p == 0 || p >= g_paths.size()) return -1;
  return g_paths[p] == "/user/hand/left" ? 0 : g_paths[p] == "/user/hand/right" ? 1 : -1;
}
XrResult XRAPI_CALL Rt_SuggestInteractionProfileBindings(XrInstance, const XrInteractionProfileSuggestedBinding* s) {
  if (s->interactionProfile < g_paths.size()) g_suggested[g_paths[s->interactionProfile]] = s->countSuggestedBindings;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_CreateActionSet(XrInstance, const XrActionSetCreateInfo*, XrActionSet* set) {
  *set = reinterpret_cast<XrActionSet>(g_next_handle++);
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_CreateAction(XrActionSet set, const XrActionCreateInfo* ci, XrAction* a) {
  uint64_t h = g_next_handle++;
  g_action_names[h] = ci->actionName;
  g_action_set_of[h] = reinterpret_cast<uint64_t>(set);
  *a = reinterpret_cast<XrAction>(h);
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_AttachSessionActionSets(XrSession, const XrSessionActionSetsAttachInfo* info) {
  if (!g_attached.empty()) return XR_ERROR_ACTIONSETS_ALREADY_ATTACHED;
  for (uint32_t i = 0; i < info->countActionSets; ++i) g_attached.push_back(reinterpret_cast<uint64_t>(info->actionSets[i]));
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_SyncActions(XrSession, const XrActionsSyncInfo* info) {
  g_synced.clear();
  for (uint32_t i = 0; i < info->countActiveActionSets; ++i) {
    uint64_t set = reinterpret_cast<uint64_t>(info->activeActionSets[i].actionSet);
    if (std::find(g_attached.begin(), g_attached.end(), set) == g_attached.end()) return XR_ERROR_ACTIONSET_NOT_ATTACHED;
    g_synced.push_back(set);
  }
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_GetActionStateFloat(XrSession, const XrActionStateGetInfo* gi, XrActionStateFloat* st) {
  uint64_t a = reinterpret_cast<uint64_t>(gi->action);
  st->isActive = XR_FALSE;
  st->currentState = 0;
  int h = HandOf(gi->subactionPath);
  if (g_action_names.count(a) && g_action_names[a] == "menu_select" && h < 0) h = 1;  // играта: дясното trigger
  if (!g_action_names.count(a) || h < 0 || !g_ctrl[h].on) return XR_SUCCESS;
  if (std::find(g_synced.begin(), g_synced.end(), g_action_set_of[a]) == g_synced.end()) return XR_SUCCESS;
  const std::string& n = g_action_names[a];
  st->isActive = XR_TRUE;
  st->currentState = n == "squeeze" ? g_ctrl[h].squeeze : n == "trigger" || n == "menu_select" ? g_ctrl[h].trigger : 0.0f;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_CreateActionSpace(XrSession, const XrActionSpaceCreateInfo* ci, XrSpace* s) {
  uint64_t h = g_next_handle++;
  uint64_t a = reinterpret_cast<uint64_t>(ci->action);
  if (g_action_names.count(a) && g_action_names[a] == "grip_pose" && HandOf(ci->subactionPath) >= 0)
    g_ctrl_spaces[h] = HandOf(ci->subactionPath);
  else if (g_action_names.count(a) && g_action_names[a] == "aim")
    g_ctrl_spaces[h] = 1;  // играта: дясната ръка
  else
    g_action_spaces.push_back(h);
  *s = reinterpret_cast<XrSpace>(h);
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_GetActionStatePose(XrSession, const XrActionStateGetInfo*, XrActionStatePose* st) {
  st->isActive = XR_FALSE;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_DestroySpace(XrSpace) { return XR_SUCCESS; }
// 09.12: нулиране (свалени очила във VD): пространствата се местят, главата в тях скача (recenter); събитията за
// смяна идват през xrPollEvent (spaceevent), без поза (както VDXR: poseValid 0)
Pose g_space_shift{{0, 0, 0, 1}, {0, 0, 0}};
int g_pending_space_events = 0;
XrResult XRAPI_CALL Rt_PollEvent(XrInstance, XrEventDataBuffer* b) {
  if (g_pending_space_events == 0) return XR_EVENT_UNAVAILABLE;
  --g_pending_space_events;
  auto* e = reinterpret_cast<XrEventDataReferenceSpaceChangePending*>(b);
  *e = {XR_TYPE_EVENT_DATA_REFERENCE_SPACE_CHANGE_PENDING};
  e->referenceSpaceType = XR_REFERENCE_SPACE_TYPE_STAGE;
  e->poseValid = XR_FALSE;
  e->poseInPreviousSpace = {{0, 0, 0, 1}, {0, 0, 0}};
  return XR_SUCCESS;
}
// Всички пространства съвпадат (играта на стенда е в същото пространство като слоя)
XrResult XRAPI_CALL Rt_LocateSpace(XrSpace space, XrSpace, XrTime, XrSpaceLocation* loc) {
  uint64_t h = reinterpret_cast<uint64_t>(space);
  if (g_ctrl_spaces.count(h)) {
    const FakeController& c = g_ctrl[g_ctrl_spaces[h]];
    loc->locationFlags = c.on ? XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT : 0;
    loc->pose = c.pose;
    return XR_SUCCESS;
  }
  if (std::find(g_action_spaces.begin(), g_action_spaces.end(), h) != g_action_spaces.end()) {
    loc->locationFlags = 0;  // няма очи
    loc->pose = {{0, 0, 0, 1}, {0, 0, 0}};
    return XR_SUCCESS;
  }
  loc->locationFlags = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
  bool view = std::find(g_view_spaces.begin(), g_view_spaces.end(), h) != g_view_spaces.end();
  if (view) {
    XrPosef h = HeadPose();
    Pose hp = ComposePose(g_space_shift, Pose{{h.orientation.x, h.orientation.y, h.orientation.z, h.orientation.w},
                                              {h.position.x, h.position.y, h.position.z}});
    loc->pose = {{hp.q.x, hp.q.y, hp.q.z, hp.q.w}, {hp.p.x, hp.p.y, hp.p.z}};
  } else {
    loc->pose = XrPosef{{0, 0, 0, 1}, {0, 0, 0}};
  }
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_LocateViews(XrSession, const XrViewLocateInfo*, XrViewState* state, uint32_t cap, uint32_t* n,
                                    XrView* views) {
  *n = 2;
  if (cap < 2) return cap == 0 ? XR_SUCCESS : XR_ERROR_SIZE_INSUFFICIENT;
  state->viewStateFlags = XR_VIEW_STATE_POSITION_VALID_BIT | XR_VIEW_STATE_ORIENTATION_VALID_BIT;
  for (int i = 0; i < 2; ++i) {
    views[i].pose = EyePose(i);
    views[i].fov = g_eye_fov[i];
  }
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_EnumerateViewConfigurationViews(XrInstance, XrSystemId, XrViewConfigurationType, uint32_t cap,
                                                       uint32_t* n, XrViewConfigurationView* v) {
  *n = 2;
  for (uint32_t i = 0; i < cap && i < 2; ++i) {
    v[i].recommendedImageRectWidth = v[i].maxImageRectWidth = kEyeSize;
    v[i].recommendedImageRectHeight = v[i].maxImageRectHeight = kEyeSize;
    v[i].recommendedSwapchainSampleCount = v[i].maxSwapchainSampleCount = 1;
  }
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_EnumerateSwapchainFormats(XrSession, uint32_t cap, uint32_t* n, int64_t* formats) {
  const int64_t list[] = {DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, DXGI_FORMAT_R8G8B8A8_UNORM};  // като VDXR
  *n = 2;
  for (uint32_t i = 0; i < cap && i < 2; ++i) formats[i] = list[i];
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_CreateSwapchain(XrSession, const XrSwapchainCreateInfo* ci, XrSwapchain* sc) {
  FakeSwapchain f;
  f.width = static_cast<int>(ci->width);
  f.height = static_cast<int>(ci->height);
  for (int i = 0; i < 3; ++i) {
    D3D11_TEXTURE2D_DESC d{};
    d.Width = ci->width;
    d.Height = ci->height;
    d.MipLevels = 1;
    d.ArraySize = 1;
    d.Format = DXGI_FORMAT_R8G8B8A8_TYPELESS;
    d.SampleDesc.Count = 1;
    d.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
    if (ci->format == DXGI_FORMAT_D32_FLOAT) {  // дълбочина (appdepth): за четене само ако играта го е поискала
      d.Format = DXGI_FORMAT_R32_TYPELESS;
      d.BindFlags = D3D11_BIND_DEPTH_STENCIL |
                    (ci->usageFlags & XR_SWAPCHAIN_USAGE_SAMPLED_BIT ? D3D11_BIND_SHADER_RESOURCE : 0);
    }
    ComPtr<ID3D11Texture2D> t;
    if (g_d3d12) {
      // като runtime с D3D12: ресурс в RENDER_TARGET (така го взима и връща приложението)
      D3D12_HEAP_PROPERTIES hp{D3D12_HEAP_TYPE_DEFAULT};
      D3D12_RESOURCE_DESC rd{};
      rd.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D;
      rd.Width = ci->width;
      rd.Height = ci->height;
      rd.DepthOrArraySize = 1;
      rd.MipLevels = 1;
      rd.Format = DXGI_FORMAT_R8G8B8A8_TYPELESS;
      rd.SampleDesc.Count = 1;
      rd.Flags = D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET;
      ComPtr<ID3D12Resource> res;
      if (FAILED(g_d12->CreateCommittedResource(&hp, D3D12_HEAP_FLAG_NONE, &rd, D3D12_RESOURCE_STATE_RENDER_TARGET,
                                                nullptr, IID_PPV_ARGS(&res))))
        return XR_ERROR_RUNTIME_FAILURE;
      D3D11_RESOURCE_FLAGS rf{};
      rf.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
      if (FAILED(g_on12->CreateWrappedResource(res.Get(), &rf, D3D12_RESOURCE_STATE_RENDER_TARGET,
                                               D3D12_RESOURCE_STATE_RENDER_TARGET, IID_PPV_ARGS(&t))))
        return XR_ERROR_RUNTIME_FAILURE;
      f.res12.push_back(res);
    } else if (FAILED(g_device->CreateTexture2D(&d, nullptr, &t))) {
      return XR_ERROR_RUNTIME_FAILURE;
    }
    f.images.push_back(t);
  }
  uint64_t h = g_next_handle++;
  g_swapchains[h] = f;
  *sc = reinterpret_cast<XrSwapchain>(h);
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_DestroySwapchain(XrSwapchain sc) {
  g_swapchains.erase(reinterpret_cast<uint64_t>(sc));
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_EnumerateSwapchainImages(XrSwapchain sc, uint32_t cap, uint32_t* n,
                                                XrSwapchainImageBaseHeader* images) {
  FakeSwapchain& f = g_swapchains.at(reinterpret_cast<uint64_t>(sc));
  *n = static_cast<uint32_t>(f.images.size());
  if (!images || !cap) return XR_SUCCESS;
  // типът на структурата трябва да е за графиката на сесията (иначе слой/игра грешат)
  const XrStructureType want = g_d3d12 ? XR_TYPE_SWAPCHAIN_IMAGE_D3D12_KHR : XR_TYPE_SWAPCHAIN_IMAGE_D3D11_KHR;
  if (images->type != want) return XR_ERROR_VALIDATION_FAILURE;
  if (g_d3d12) {
    auto* d3d = reinterpret_cast<XrSwapchainImageD3D12KHR*>(images);
    for (uint32_t i = 0; i < cap && i < *n; ++i) d3d[i].texture = f.res12[i].Get();
    return XR_SUCCESS;
  }
  auto* d3d = reinterpret_cast<XrSwapchainImageD3D11KHR*>(images);
  for (uint32_t i = 0; i < cap && i < *n; ++i) d3d[i].texture = f.images[i].Get();
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_AcquireSwapchainImage(XrSwapchain sc, const XrSwapchainImageAcquireInfo*, uint32_t* index) {
  FakeSwapchain& f = g_swapchains.at(reinterpret_cast<uint64_t>(sc));
  f.acquired = (f.acquired + 1) % f.images.size();
  *index = f.acquired;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_WaitSwapchainImage(XrSwapchain, const XrSwapchainImageWaitInfo*) { return XR_SUCCESS; }
XrResult XRAPI_CALL Rt_ReleaseSwapchainImage(XrSwapchain sc, const XrSwapchainImageReleaseInfo*) {
  FakeSwapchain& f = g_swapchains.at(reinterpret_cast<uint64_t>(sc));
  f.released = f.acquired;
  return XR_SUCCESS;
}
bool g_reject_quad = false;  // HARNESS_NO_QUAD=1: runtime, който не приема quad слоеве
double g_period_s = 1.0 / 90;
int g_skip = 1;
double NowS() {
  LARGE_INTEGER f, c;
  QueryPerformanceFrequency(&f);
  QueryPerformanceCounter(&c);
  return static_cast<double>(c.QuadPart) / static_cast<double>(f.QuadPart);
}
// Като runtime: връща се на следващия „vsync“ (точно: Sleep закъснява с до 15 ms), с очакваното време на показване
XrResult XRAPI_CALL Rt_WaitFrame(XrSession, const XrFrameWaitInfo*, XrFrameState* st) {
  static double last = 0;
  const double step = g_period_s * g_skip, now = NowS();
  double next = last + step;
  if (last <= 0) next = now + step;
  while (next < now) next += step;
  while (NowS() < next) YieldProcessor();
  last = next;
  st->predictedDisplayPeriod = static_cast<XrDuration>(g_period_s * 1e9);
  st->predictedDisplayTime = static_cast<XrTime>(next * 1e9);
  st->shouldRender = XR_TRUE;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_BeginFrame(XrSession, const XrFrameBeginInfo*) { return XR_SUCCESS; }
XrResult XRAPI_CALL Rt_EndFrame(XrSession, const XrFrameEndInfo* info) {
  g_last = Captured{};
  g_last.layer_count = info->layerCount;
  if (info->layerCount == 0) return XR_SUCCESS;
  if (info->layers[0]->type == XR_TYPE_COMPOSITION_LAYER_PROJECTION)
    g_last.app_flags = reinterpret_cast<const XrCompositionLayerProjection*>(info->layers[0])->layerFlags;
  const auto* last = info->layers[info->layerCount - 1];
  if (last->type == XR_TYPE_COMPOSITION_LAYER_QUAD) {
    g_last.quad_layer = *reinterpret_cast<const XrCompositionLayerQuad*>(last);
    const auto it = g_swapchains.find(reinterpret_cast<uint64_t>(g_last.quad_layer.subImage.swapchain));
    const XrRect2Di& rc = g_last.quad_layer.subImage.imageRect;
    if (g_reject_quad || it == g_swapchains.end() || rc.extent.width > it->second.width ||
        rc.extent.height > it->second.height)
      return XR_ERROR_LAYER_INVALID;
    g_last.quad = true;
    g_last.quad_view = std::find(g_view_spaces.begin(), g_view_spaces.end(),
                                 reinterpret_cast<uint64_t>(g_last.quad_layer.space)) != g_view_spaces.end();
    if (info->layerCount == 1) return XR_SUCCESS;
    last = info->layers[info->layerCount - 2];
  }
  if (last->type == XR_TYPE_COMPOSITION_LAYER_PROJECTION) {
    const auto* proj = reinterpret_cast<const XrCompositionLayerProjection*>(last);
    if (proj->viewCount == 2 && g_swapchains.count(reinterpret_cast<uint64_t>(proj->views[0].subImage.swapchain))) {
      if (!(proj->layerFlags & XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT)) return XR_ERROR_VALIDATION_FAILURE;
      g_last.ours = true;
      g_last.swapchain = proj->views[0].subImage.swapchain;
      g_last.pose = proj->views[0].pose;
      g_last.fov = proj->views[0].fov;
    }
  }
  return XR_SUCCESS;
}

XrResult XRAPI_CALL Rt_CreateHandTrackerEXT(XrSession, const XrHandTrackerCreateInfoEXT* ci, XrHandTrackerEXT* t) {
  if (!g_hand_ext_enabled) return XR_ERROR_FUNCTION_UNSUPPORTED;
  if (ci->handJointSet != XR_HAND_JOINT_SET_DEFAULT_EXT) return XR_ERROR_VALIDATION_FAILURE;
  *t = reinterpret_cast<XrHandTrackerEXT>(static_cast<uint64_t>(ci->hand == XR_HAND_LEFT_EXT ? 0x5000 : 0x5001));
  ++g_live_trackers;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_DestroyHandTrackerEXT(XrHandTrackerEXT) {
  --g_live_trackers;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_LocateHandJointsEXT(XrHandTrackerEXT t, const XrHandJointsLocateInfoEXT* li,
                                          XrHandJointLocationsEXT* out) {
  if (!li->baseSpace || out->jointCount != kHandJoints) return XR_ERROR_VALIDATION_FAILURE;
  const FakeHand& h = g_hands[reinterpret_cast<uint64_t>(t) == 0x5000 ? 0 : 1];
  out->isActive = h.active;
  for (int i = 0; i < kHandJoints; ++i) {
    XrHandJointLocationEXT& l = out->jointLocations[i];
    l = {};
    l.pose.orientation.w = 1;
    if (!h.active || !h.joints[i].valid) continue;
    l.locationFlags = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT |
                      XR_SPACE_LOCATION_POSITION_TRACKED_BIT;
    l.pose.position = {h.joints[i].p.x, h.joints[i].p.y, h.joints[i].p.z};
    l.radius = h.joints[i].radius;
  }
  return XR_SUCCESS;
}

XrResult XRAPI_CALL Rt_CreateBodyTrackerFB(XrSession, const XrBodyTrackerCreateInfoFB* ci, XrBodyTrackerFB* t) {
  if (!g_body_ext_enabled) return XR_ERROR_FUNCTION_UNSUPPORTED;
  if (ci->bodyJointSet != XR_BODY_JOINT_SET_DEFAULT_FB) return XR_ERROR_VALIDATION_FAILURE;
  *t = reinterpret_cast<XrBodyTrackerFB>(static_cast<uint64_t>(0x5002));
  ++g_live_trackers;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_DestroyBodyTrackerFB(XrBodyTrackerFB) {
  --g_live_trackers;
  return XR_SUCCESS;
}
XrResult XRAPI_CALL Rt_LocateBodyJointsFB(XrBodyTrackerFB, const XrBodyJointsLocateInfoFB* li, XrBodyJointLocationsFB* out) {
  if (!li->baseSpace || out->jointCount != XR_BODY_JOINT_COUNT_FB) return XR_ERROR_VALIDATION_FAILURE;
  out->isActive = g_arms[0].active || g_arms[1].active;
  out->confidence = out->isActive ? 1.0f : 0.0f;
  for (uint32_t i = 0; i < out->jointCount; ++i) {
    out->jointLocations[i] = {};
    out->jointLocations[i].pose.orientation.w = 1;
  }
  auto set = [&](int joint, Vec3 p) {
    XrBodyJointLocationFB& l = out->jointLocations[joint];
    l.locationFlags = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
    l.pose.position = {p.x, p.y, p.z};
  };
  for (int h = 0; h < 2; ++h) {
    if (!g_arms[h].active) continue;
    set(h ? XR_BODY_JOINT_RIGHT_HAND_WRIST_FB : XR_BODY_JOINT_LEFT_HAND_WRIST_FB, g_hands[h].joints[kWrist].p);
    set(h ? XR_BODY_JOINT_RIGHT_ARM_LOWER_FB : XR_BODY_JOINT_LEFT_ARM_LOWER_FB, g_arms[h].elbow);
    if (g_arms[h].has_shoulder) set(h ? XR_BODY_JOINT_RIGHT_ARM_UPPER_FB : XR_BODY_JOINT_LEFT_ARM_UPPER_FB, g_arms[h].shoulder);
  }
  return XR_SUCCESS;
}

XrResult XRAPI_CALL Rt_GetInstanceProcAddr(XrInstance, const char* name, PFN_xrVoidFunction* fn) {
  static const std::map<std::string, PFN_xrVoidFunction> table = {
#define FN(n) {"xr" #n, reinterpret_cast<PFN_xrVoidFunction>(&Rt_##n)}
      FN(DestroyInstance),        FN(CreateSession),           FN(DestroySession),
      FN(GetSystemProperties),    FN(CreateReferenceSpace),    FN(DestroySpace),            FN(LocateSpace),
      FN(LocateViews),            FN(EnumerateViewConfigurationViews), FN(EnumerateSwapchainFormats),
      FN(CreateSwapchain),        FN(DestroySwapchain),        FN(EnumerateSwapchainImages),
      FN(AcquireSwapchainImage),  FN(WaitSwapchainImage),      FN(ReleaseSwapchainImage),
      FN(WaitFrame),              FN(BeginFrame),
      FN(EndFrame),               FN(GetInstanceProcAddr),     FN(CreateHandTrackerEXT),
      FN(DestroyHandTrackerEXT),  FN(LocateHandJointsEXT),     FN(StringToPath),
      FN(CreateBodyTrackerFB),    FN(DestroyBodyTrackerFB),    FN(LocateBodyJointsFB),
      FN(PathToString),           FN(SuggestInteractionProfileBindings), FN(CreateActionSpace),
      FN(GetActionStatePose),     FN(CreateActionSet),         FN(CreateAction),
      FN(AttachSessionActionSets), FN(SyncActions),            FN(GetActionStateFloat),     FN(PollEvent),
#undef FN
  };
  auto it = table.find(name);
  if (it == table.end()) {
    *fn = nullptr;
    return XR_ERROR_FUNCTION_UNSUPPORTED;
  }
  *fn = it->second;
  return XR_SUCCESS;
}

XrResult XRAPI_CALL Rt_CreateApiLayerInstance(const XrInstanceCreateInfo* info, const XrApiLayerCreateInfo*,
                                              XrInstance* i) {
  char* env = nullptr;
  size_t len = 0;
  bool refuse = _dupenv_s(&env, &len, "HARNESS_NO_HAND_EXT") == 0 && env && env[0] == '1';
  std::free(env);
  env = nullptr;
  bool refuse_body = _dupenv_s(&env, &len, "HARNESS_NO_BODY_EXT") == 0 && env && env[0] == '1';
  std::free(env);
  g_hand_ext_enabled = g_body_ext_enabled = false;
  for (uint32_t k = 0; k < info->enabledExtensionCount; ++k) {
    if (std::strcmp(info->enabledExtensionNames[k], XR_FB_BODY_TRACKING_EXTENSION_NAME) == 0) {
      if (refuse_body) return XR_ERROR_EXTENSION_NOT_PRESENT;
      g_body_ext_enabled = true;
    }
    if (std::strcmp(info->enabledExtensionNames[k], XR_EXT_HAND_TRACKING_EXTENSION_NAME) != 0) continue;
    if (refuse) return XR_ERROR_EXTENSION_NOT_PRESENT;
    g_hand_ext_enabled = true;
  }
  *i = kInstance;
  return XR_SUCCESS;
}

bool ReadPixel(XrSwapchain sc, int x, int y, uint8_t rgba[4]) {
  auto it = g_swapchains.find(reinterpret_cast<uint64_t>(sc));
  if (it == g_swapchains.end() || x < 0 || y < 0 || x >= it->second.width || y >= it->second.height) return false;
  ID3D11Texture2D* tex = it->second.images[it->second.released].Get();
  D3D11_TEXTURE2D_DESC d{};
  d.Width = d.Height = 1;
  d.MipLevels = d.ArraySize = 1;
  d.Format = DXGI_FORMAT_R8G8B8A8_TYPELESS;
  d.SampleDesc.Count = 1;
  d.Usage = D3D11_USAGE_STAGING;
  d.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
  ComPtr<ID3D11Texture2D> staging;
  if (FAILED(g_device->CreateTexture2D(&d, nullptr, &staging))) return false;
  D3D11_BOX box{static_cast<UINT>(x), static_cast<UINT>(y), 0, static_cast<UINT>(x) + 1, static_cast<UINT>(y) + 1, 1};
  {
    Hold hold(tex);
    g_ctx->CopySubresourceRegion(staging.Get(), 0, 0, 0, 0, tex, 0, &box);
  }
  D3D11_MAPPED_SUBRESOURCE m;
  if (FAILED(g_ctx->Map(staging.Get(), 0, D3D11_MAP_READ, 0, &m))) return false;
  std::memcpy(rgba, m.pData, 4);
  g_ctx->Unmap(staging.Get(), 0);
  return true;
}

// Цялото ляво око на нашия слой като PPM (RGB; прозрачното е черно), за да се види мешът с очи.
bool DumpEye(XrSwapchain sc, const std::string& path) {
  auto it = g_swapchains.find(reinterpret_cast<uint64_t>(sc));
  if (it == g_swapchains.end()) return false;
  D3D11_TEXTURE2D_DESC d{};
  const int w = it->second.width, h = it->second.height;
  d.Width = static_cast<UINT>(w);
  d.Height = static_cast<UINT>(h);
  d.MipLevels = d.ArraySize = 1;
  d.Format = DXGI_FORMAT_R8G8B8A8_TYPELESS;
  d.SampleDesc.Count = 1;
  d.Usage = D3D11_USAGE_STAGING;
  d.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
  ComPtr<ID3D11Texture2D> staging;
  if (FAILED(g_device->CreateTexture2D(&d, nullptr, &staging))) return false;
  {
    Hold hold(it->second.images[it->second.released].Get());
    g_ctx->CopyResource(staging.Get(), hold.r);
  }
  D3D11_MAPPED_SUBRESOURCE m;
  if (FAILED(g_ctx->Map(staging.Get(), 0, D3D11_MAP_READ, 0, &m))) return false;
  FILE* f = nullptr;
  if (fopen_s(&f, path.c_str(), "wb") != 0 || !f) {
    g_ctx->Unmap(staging.Get(), 0);
    return false;
  }
  std::fprintf(f, "P6 %d %d 255\n", w, h);
  for (int y = 0; y < h; ++y) {
    const uint8_t* row = static_cast<const uint8_t*>(m.pData) + y * m.RowPitch;
    for (int x = 0; x < w; ++x) std::fwrite(row + x * 4, 1, 3, f);
  }
  std::fclose(f);
  g_ctx->Unmap(staging.Get(), 0);
  return true;
}

// Като игра: изображенията на swapchain-а през слоя (D3D11 или D3D12 структури според сесията); стендът рисува в
// тях през своите D3D11 текстури (при D3D12: обвивките на същите ресурси).
std::vector<ID3D11Texture2D*> AppImages(PFN_xrEnumerateSwapchainImages enum_images, XrSwapchain sc) {
  std::vector<ID3D11Texture2D*> out;
  uint32_t n = 0;
  if (XR_FAILED(enum_images(sc, 0, &n, nullptr)) || n == 0) return out;
  const FakeSwapchain& f = g_swapchains.at(reinterpret_cast<uint64_t>(sc));
  if (g_d3d12) {
    std::vector<XrSwapchainImageD3D12KHR> imgs(n, {XR_TYPE_SWAPCHAIN_IMAGE_D3D12_KHR});
    if (XR_FAILED(enum_images(sc, n, &n, reinterpret_cast<XrSwapchainImageBaseHeader*>(imgs.data())))) return out;
    for (uint32_t i = 0; i < n; ++i)
      for (size_t k = 0; k < f.res12.size(); ++k)
        if (f.res12[k].Get() == imgs[i].texture) out.push_back(f.images[k].Get());
    return out;
  }
  std::vector<XrSwapchainImageD3D11KHR> imgs(n, {XR_TYPE_SWAPCHAIN_IMAGE_D3D11_KHR});
  if (XR_FAILED(enum_images(sc, n, &n, reinterpret_cast<XrSwapchainImageBaseHeader*>(imgs.data())))) return out;
  for (auto& i : imgs) out.push_back(i.texture);
  return out;
}

int Fail(const char* what) {
  std::printf("error %s\n", what);
  std::fflush(stdout);
  return 1;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc < 2) return Fail("usage: layer_harness <XR_APILAYER_PRACINGLAB.dll>");
  LoadEyeFov();
  {
    char* env = nullptr;
    size_t len = 0;
    g_reject_quad = _dupenv_s(&env, &len, "HARNESS_NO_QUAD") == 0 && env && env[0] == '1';
    std::free(env);
  }

  D3D_FEATURE_LEVEL fl = D3D_FEATURE_LEVEL_11_0;
  {
    char* env = nullptr;
    size_t len = 0;
    g_d3d12 = _dupenv_s(&env, &len, "HARNESS_D3D12") == 0 && env && env[0] == '1';
    std::free(env);
  }
  HRESULT hr = E_FAIL;
  if (g_d3d12) {
    hr = D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&g_d12));
    if (FAILED(hr)) {  // без GPU: WARP
      ComPtr<IDXGIFactory4> factory;
      ComPtr<IDXGIAdapter> warp;
      if (SUCCEEDED(CreateDXGIFactory1(IID_PPV_ARGS(&factory))) && SUCCEEDED(factory->EnumWarpAdapter(IID_PPV_ARGS(&warp))))
        hr = D3D12CreateDevice(warp.Get(), D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&g_d12));
    }
    if (FAILED(hr)) return Fail("d3d12");
    D3D12_COMMAND_QUEUE_DESC qd{D3D12_COMMAND_LIST_TYPE_DIRECT};
    if (FAILED(g_d12->CreateCommandQueue(&qd, IID_PPV_ARGS(&g_queue)))) return Fail("d3d12-queue");
    IUnknown* queues[] = {g_queue.Get()};
    hr = D3D11On12CreateDevice(g_d12.Get(), 0, &fl, 1, queues, 1, 0, &g_device, &g_ctx, nullptr);
    if (FAILED(hr) || FAILED(g_device.As(&g_on12))) return Fail("d3d11on12");
  } else {
    hr = D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0, &fl, 1, D3D11_SDK_VERSION, &g_device,
                           nullptr, &g_ctx);
    if (FAILED(hr))
      hr = D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, &fl, 1, D3D11_SDK_VERSION, &g_device, nullptr,
                             &g_ctx);
  }
  if (FAILED(hr)) return Fail("d3d11");

  HMODULE dll = LoadLibraryA(argv[1]);
  if (!dll) return Fail("load-dll");
  auto negotiate = reinterpret_cast<PFN_xrNegotiateLoaderApiLayerInterface>(
      GetProcAddress(dll, "xrNegotiateLoaderApiLayerInterface"));
  if (!negotiate) return Fail("no-negotiate-export");

  XrNegotiateLoaderInfo li{XR_LOADER_INTERFACE_STRUCT_LOADER_INFO, XR_LOADER_INFO_STRUCT_VERSION,
                           sizeof(XrNegotiateLoaderInfo), 1, 1, XR_MAKE_VERSION(1, 0, 0), XR_CURRENT_API_VERSION};
  XrNegotiateApiLayerRequest req{XR_LOADER_INTERFACE_STRUCT_API_LAYER_REQUEST, XR_API_LAYER_INFO_STRUCT_VERSION,
                                 sizeof(XrNegotiateApiLayerRequest)};
  if (XR_FAILED(negotiate(&li, "XR_APILAYER_PRACINGLAB", &req))) return Fail("negotiate");
  if (XR_SUCCEEDED(negotiate(&li, "XR_APILAYER_SOMEONE_else", &req))) return Fail("negotiate-accepts-wrong-name");

  XrApiLayerNextInfo next{XR_LOADER_INTERFACE_STRUCT_API_LAYER_NEXT_INFO, XR_API_LAYER_NEXT_INFO_STRUCT_VERSION,
                          sizeof(XrApiLayerNextInfo)};
  std::strcpy(next.layerName, "fake-runtime");
  next.nextGetInstanceProcAddr = &Rt_GetInstanceProcAddr;
  next.nextCreateApiLayerInstance = &Rt_CreateApiLayerInstance;
  XrApiLayerCreateInfo lci{XR_LOADER_INTERFACE_STRUCT_API_LAYER_CREATE_INFO, XR_API_LAYER_CREATE_INFO_STRUCT_VERSION,
                           sizeof(XrApiLayerCreateInfo)};
  lci.nextInfo = &next;
  const char* exts[] = {g_d3d12 ? XR_KHR_D3D12_ENABLE_EXTENSION_NAME : XR_KHR_D3D11_ENABLE_EXTENSION_NAME,
                        XR_EXT_EYE_GAZE_INTERACTION_EXTENSION_NAME};
  XrInstanceCreateInfo ici{XR_TYPE_INSTANCE_CREATE_INFO};
  std::strcpy(ici.applicationInfo.applicationName, "PRacing harness");
  std::strcpy(ici.applicationInfo.engineName, "harness");
  // HARNESS_GAZE_EXT=1: играта иска и XR_EXT_eye_gaze_interaction (като iRacing с проследяване на очите)
  char* gaze_env = nullptr;
  size_t gaze_len = 0;
  bool gaze_ext = _dupenv_s(&gaze_env, &gaze_len, "HARNESS_GAZE_EXT") == 0 && gaze_env && gaze_env[0] == '1';
  std::free(gaze_env);
  ici.enabledExtensionCount = gaze_ext ? 2 : 1;
  ici.enabledExtensionNames = exts;
  XrInstance instance;
  if (XR_FAILED(req.createApiLayerInstance(&ici, &lci, &instance))) return Fail("create-instance");

  auto get = [&](const char* name) {
    PFN_xrVoidFunction fn = nullptr;
    req.getInstanceProcAddr(instance, name, &fn);
    return fn;
  };
  auto create_session = reinterpret_cast<PFN_xrCreateSession>(get("xrCreateSession"));
  auto end_frame = reinterpret_cast<PFN_xrEndFrame>(get("xrEndFrame"));
  auto poll_event = reinterpret_cast<PFN_xrPollEvent>(get("xrPollEvent"));     // през слоя, като игра
  auto destroy_session = reinterpret_cast<PFN_xrDestroySession>(get("xrDestroySession"));
  auto destroy_instance = reinterpret_cast<PFN_xrDestroyInstance>(get("xrDestroyInstance"));
  auto locate_views = reinterpret_cast<PFN_xrLocateViews>(get("xrLocateViews"));
  auto enum_views = reinterpret_cast<PFN_xrEnumerateViewConfigurationViews>(get("xrEnumerateViewConfigurationViews"));
  auto create_swapchain = reinterpret_cast<PFN_xrCreateSwapchain>(get("xrCreateSwapchain"));
  auto enum_images = reinterpret_cast<PFN_xrEnumerateSwapchainImages>(get("xrEnumerateSwapchainImages"));
  auto acquire_image = reinterpret_cast<PFN_xrAcquireSwapchainImage>(get("xrAcquireSwapchainImage"));
  auto release_image = reinterpret_cast<PFN_xrReleaseSwapchainImage>(get("xrReleaseSwapchainImage"));
  uint32_t app_w = 0, app_h = 0;  // от appviews
  XrSwapchain app_sc = XR_NULL_HANDLE;
  std::vector<ID3D11Texture2D*> app_images;
  // Куките трябва да са на слоя, не на runtime-а
  if (reinterpret_cast<PFN_xrVoidFunction>(end_frame) == reinterpret_cast<PFN_xrVoidFunction>(&Rt_EndFrame))
    return Fail("end-frame-not-hooked");

  XrGraphicsBindingD3D11KHR binding{XR_TYPE_GRAPHICS_BINDING_D3D11_KHR};
  binding.device = g_device.Get();
  XrGraphicsBindingD3D12KHR binding12{XR_TYPE_GRAPHICS_BINDING_D3D12_KHR};
  binding12.device = g_d12.Get();
  binding12.queue = g_queue.Get();
  XrSessionCreateInfo sci{XR_TYPE_SESSION_CREATE_INFO};
  sci.next = g_d3d12 ? static_cast<const void*>(&binding12) : static_cast<const void*>(&binding);
  sci.systemId = 1;
  XrSession session;
  if (XR_FAILED(create_session(instance, &sci, &session))) return Fail("create-session");
  std::puts("ready");
  std::fflush(stdout);

  // Приложението праща един свой projection слой; нашият трябва да е последен
  XrCompositionLayerProjection app{XR_TYPE_COMPOSITION_LAYER_PROJECTION};
  XrCompositionLayerProjectionView app_views[2] = {{XR_TYPE_COMPOSITION_LAYER_PROJECTION_VIEW},
                                                   {XR_TYPE_COMPOSITION_LAYER_PROJECTION_VIEW}};
  const XrCompositionLayerBaseHeader* app_layers[] = {reinterpret_cast<XrCompositionLayerBaseHeader*>(&app)};
  XrTime time = 1'000'000'000;
  XrActionSet app_set = XR_NULL_HANDLE;  // appinput: наборът на играта, синхронизира се всеки кадър
  XrAction app_act = XR_NULL_HANDLE;     // appinput: бутонът на играта (дясното trigger)
  XrSpace app_aim = XR_NULL_HANDLE;      // appinput: позата на дясната ръка за играта
  auto sync_actions = reinterpret_cast<PFN_xrSyncActions>(get("xrSyncActions"));

  std::string line;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    std::string cmd;
    in >> cmd;
    if (cmd == "quit") break;
    if (cmd == "gaze") {
      // Като игра с проследяване на очите (XR_EXT_eye_gaze_interaction), всичко през слоя:
      // свойства -> връзка на действието -> пространство -> активно ли е -> къде гледа (в пространство в началото)
      auto get_props = reinterpret_cast<PFN_xrGetSystemProperties>(get("xrGetSystemProperties"));
      auto to_path = reinterpret_cast<PFN_xrStringToPath>(get("xrStringToPath"));
      auto suggest = reinterpret_cast<PFN_xrSuggestInteractionProfileBindings>(get("xrSuggestInteractionProfileBindings"));
      auto make_space = reinterpret_cast<PFN_xrCreateActionSpace>(get("xrCreateActionSpace"));
      auto pose_state = reinterpret_cast<PFN_xrGetActionStatePose>(get("xrGetActionStatePose"));
      auto locate = reinterpret_cast<PFN_xrLocateSpace>(get("xrLocateSpace"));
      auto destroy_space = reinterpret_cast<PFN_xrDestroySpace>(get("xrDestroySpace"));
      XrSystemEyeGazeInteractionPropertiesEXT eg{XR_TYPE_SYSTEM_EYE_GAZE_INTERACTION_PROPERTIES_EXT};
      XrSystemProperties sp{XR_TYPE_SYSTEM_PROPERTIES};
      sp.next = &eg;
      get_props(instance, 1, &sp);
      XrAction action = reinterpret_cast<XrAction>(static_cast<uint64_t>(0xA11CE));  // само дръжка
      XrPath profile = 0, binding = 0;
      to_path(instance, "/interaction_profiles/ext/eye_gaze_interaction", &profile);
      to_path(instance, "/user/eyes_ext/input/gaze_ext/pose", &binding);
      XrActionSuggestedBinding b{action, binding};
      XrInteractionProfileSuggestedBinding sb{XR_TYPE_INTERACTION_PROFILE_SUGGESTED_BINDING};
      sb.interactionProfile = profile;
      sb.countSuggestedBindings = 1;
      sb.suggestedBindings = &b;
      XrResult rs = suggest(instance, &sb);
      XrActionSpaceCreateInfo asi{XR_TYPE_ACTION_SPACE_CREATE_INFO};
      asi.action = action;
      asi.poseInActionSpace.orientation.w = 1;
      XrSpace gs = XR_NULL_HANDLE, base = XR_NULL_HANDLE;
      make_space(session, &asi, &gs);
      XrActionStateGetInfo gi{XR_TYPE_ACTION_STATE_GET_INFO};
      gi.action = action;
      XrActionStatePose ps{XR_TYPE_ACTION_STATE_POSE};
      pose_state(session, &gi, &ps);
      XrEyeGazeSampleTimeEXT st{XR_TYPE_EYE_GAZE_SAMPLE_TIME_EXT};
      XrSpaceLocation loc{XR_TYPE_SPACE_LOCATION};
      loc.next = &st;
      locate(gs, base, time, &loc);
      const XrQuaternionf& q = loc.pose.orientation;
      // посоката -z на погледа
      float dx = -(2 * (q.x * q.z + q.w * q.y)), dy = -(2 * (q.y * q.z - q.w * q.x)),
            dz = -(1 - 2 * (q.x * q.x + q.y * q.y));
      std::printf("gaze sys=%d suggest=%d active=%d flags=%llx time=%lld pos=%.4f,%.4f,%.4f dir=%.4f,%.4f,%.4f\n",
                  static_cast<int>(eg.supportsEyeGazeInteraction), static_cast<int>(rs), static_cast<int>(ps.isActive),
                  static_cast<unsigned long long>(loc.locationFlags), static_cast<long long>(st.time),
                  loc.pose.position.x, loc.pose.position.y, loc.pose.position.z, dx, dy, dz);
      destroy_space(gs);
      std::fflush(stdout);
      continue;
    }
    if (cmd == "sleep") {
      int ms = 0;
      in >> ms;
      Sleep(ms);
      std::puts("ok");
    } else if (cmd == "app") {
      float scale = 1;
      int alpha = 0;
      in >> scale >> alpha;
      float a = std::atan(std::tan(kFov) * scale);
      for (auto& v : app_views) v.fov = {-a, a, a, -a};
      app.viewCount = 2;
      app.views = app_views;
      app.layerFlags = alpha ? XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT : 0;
      std::puts("ok");
    } else if (cmd == "appviews") {
      // Като игра: пита (през слоя) за резолюцията и полето и подава слоя си с това поле
      XrViewConfigurationView cv[2] = {{XR_TYPE_VIEW_CONFIGURATION_VIEW}, {XR_TYPE_VIEW_CONFIGURATION_VIEW}};
      uint32_t n = 0;
      XrViewLocateInfo li{XR_TYPE_VIEW_LOCATE_INFO};
      li.viewConfigurationType = XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO;
      li.displayTime = time;
      XrViewState vs{XR_TYPE_VIEW_STATE};
      XrView v[2] = {{XR_TYPE_VIEW}, {XR_TYPE_VIEW}};
      if (XR_FAILED(enum_views(instance, 1, XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO, 2, &n, cv)) ||
          XR_FAILED(locate_views(session, &li, &vs, 2, &n, v))) {
        std::puts("error appviews");
      } else {
        for (int i = 0; i < 2; ++i) app_views[i].fov = v[i].fov, app_views[i].pose = v[i].pose;  // като игра
        app.viewCount = 2;
        app.views = app_views;
        app.layerFlags = 0;
        app_w = cv[0].recommendedImageRectWidth;
        app_h = cv[0].recommendedImageRectHeight;
        std::printf("size=%ux%u fov=%.6f,%.6f,%.6f,%.6f\n", cv[0].recommendedImageRectWidth,
                    cv[0].recommendedImageRectHeight, v[0].fov.angleLeft, v[0].fov.angleRight, v[0].fov.angleUp,
                    v[0].fov.angleDown);
      }
    } else if (cmd == "appsbs") {
      // Като iRacing: една широка текстура с двете очи едно до друго (лявата половина зелена, дясната червена);
      // лявото око взима ДЯСНАТА половина (imageRect x = w), дясното — лявата: проверка, че се спазва imageRect
      bool ok = app_w > 0;
      XrSwapchain sbs = XR_NULL_HANDLE;
      std::vector<ID3D11Texture2D*> imgs;
      if (ok) {
        XrSwapchainCreateInfo ci{XR_TYPE_SWAPCHAIN_CREATE_INFO};
        ci.usageFlags = XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT;
        ci.format = DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
        ci.sampleCount = 1;
        ci.width = app_w * 2;
        ci.height = app_h;
        ci.faceCount = ci.arraySize = ci.mipCount = 1;
        ok = XR_SUCCEEDED(create_swapchain(session, &ci, &sbs));
        if (ok) imgs = AppImages(enum_images, sbs);
        ok = ok && !imgs.empty();
      }
      uint32_t idx = 0;
      if (ok) ok = XR_SUCCEEDED(acquire_image(sbs, nullptr, &idx));
      if (ok) {
        std::vector<uint8_t> px(static_cast<size_t>(app_w) * 2 * app_h * 4);
        for (uint32_t y = 0; y < app_h; ++y)
          for (uint32_t x = 0; x < app_w * 2; ++x) {
            uint8_t* p = &px[(static_cast<size_t>(y) * app_w * 2 + x) * 4];
            p[0] = x >= app_w ? 255 : 0;
            p[1] = x < app_w ? 255 : 0;
            p[2] = 0;
            p[3] = 255;
          }
        {
          Hold hold(imgs[idx]);
          g_ctx->UpdateSubresource(imgs[idx], 0, nullptr, px.data(), app_w * 2 * 4, 0);
        }
        XrSwapchainImageReleaseInfo ri{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
        release_image(sbs, &ri);
        for (int e = 0; e < 2; ++e) {
          app_views[e].subImage.swapchain = sbs;
          app_views[e].subImage.imageRect = {{e == 0 ? static_cast<int32_t>(app_w) : 0, 0},
                                             {static_cast<int32_t>(app_w), static_cast<int32_t>(app_h)}};
          app_views[e].subImage.imageArrayIndex = 0;
        }
      }
      std::puts(ok ? "ok" : "error appsbs");
    } else if (cmd == "appdepth") {
      // Като игра с XR_KHR_composition_layer_depth: appdepth <ляво м> <дясно м> <near> <far> <sampled>: лявата и дясната
      // половина на картината са на толкова метра; near/far 0 = безкрайност (обърната дълбочина: near > far)
      float left = 1, right = 1, zn = 0.1f, zf = 100;
      int sampled = 0;
      in >> left >> right >> zn >> zf >> sampled;
      static XrCompositionLayerDepthInfoKHR info[2];
      XrSwapchainCreateInfo ci{XR_TYPE_SWAPCHAIN_CREATE_INFO};
      ci.usageFlags = XR_SWAPCHAIN_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT | (sampled ? XR_SWAPCHAIN_USAGE_SAMPLED_BIT : 0);
      ci.format = DXGI_FORMAT_D32_FLOAT;
      ci.sampleCount = 1;
      ci.width = app_w;
      ci.height = app_h;
      ci.faceCount = ci.arraySize = ci.mipCount = 1;
      XrSwapchain sc = XR_NULL_HANDLE;
      bool ok = app_w > 0 && XR_SUCCEEDED(create_swapchain(session, &ci, &sc));
      std::vector<ID3D11Texture2D*> imgs;
      if (ok) imgs = AppImages(enum_images, sc);
      uint32_t idx = 0;
      ok = ok && !imgs.empty() && XR_SUCCEEDED(acquire_image(sc, nullptr, &idx));
      if (ok) {
        const float in_n = zn > 0 ? 1 / zn : 0, in_f = zf > 0 ? 1 / zf : 0;
        std::vector<float> px(static_cast<size_t>(app_w) * app_h);
        for (uint32_t y = 0; y < app_h; ++y)
          for (uint32_t x = 0; x < app_w; ++x) px[y * app_w + x] = (1 / (x < app_w / 2 ? left : right) - in_n) / (in_f - in_n);
        D3D11_TEXTURE2D_DESC d;
        imgs[idx]->GetDesc(&d);
        D3D11_SUBRESOURCE_DATA data{px.data(), app_w * 4, 0};
        ComPtr<ID3D11Texture2D> src;
        ok = SUCCEEDED(g_device->CreateTexture2D(&d, &data, &src));
        if (ok) g_ctx->CopyResource(imgs[idx], src.Get());
        XrSwapchainImageReleaseInfo ri{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
        release_image(sc, &ri);
        for (int e = 0; e < 2; ++e) {
          info[e] = {XR_TYPE_COMPOSITION_LAYER_DEPTH_INFO_KHR};
          info[e].subImage.swapchain = sc;
          info[e].subImage.imageRect = {{0, 0}, {static_cast<int32_t>(app_w), static_cast<int32_t>(app_h)}};
          info[e].minDepth = 0, info[e].maxDepth = 1;
          info[e].nearZ = zn > 0 ? zn : INFINITY, info[e].farZ = zf > 0 ? zf : INFINITY;
          app_views[e].next = &info[e];
        }
      }
      std::puts(ok ? "ok" : "error appdepth");
    } else if (cmd == "appsize") {
      // Играта избира малко по-друга резолюция от препоръчаната (свое закръгляне/мащаб): +dw, +dh пиксела
      int dw = 0, dh = 0;
      in >> dw >> dh;
      app_w = static_cast<uint32_t>(static_cast<int>(app_w) + dw);
      app_h = static_cast<uint32_t>(static_cast<int>(app_h) + dh);
      std::puts("ok");
    } else if (cmd == "appturn") {
      // Играта е рисувала с друга поза на главата (напр. по-стара): завърта позите в слоя ѝ около вертикалата
      float deg = 0;
      in >> deg;
      float h = deg * 0.0174532925f * 0.5f;
      for (auto& v : app_views) {
        XrQuaternionf q = v.pose.orientation;
        float c = std::cos(h), sn = std::sin(h);  // (0, sn, 0, c) * q
        v.pose.orientation = {c * q.x + sn * q.z, c * q.y + sn * q.w, c * q.z - sn * q.x, c * q.w - sn * q.y};
      }
      std::puts("ok");
    } else if (cmd == "apprelease") {
      // Като игра: освобождава изображението, взето с appahead
      XrSwapchainImageReleaseInfo ri{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
      std::puts(app_sc != XR_NULL_HANDLE && XR_SUCCEEDED(release_image(app_sc, &ri)) ? "ok" : "error apprelease");
    } else if (cmd == "appimage" || cmd == "appahead") {
      // Като игра: swapchain през слоя (размерът от appviews), изображение запълнено с цвят, в слоя на играта.
      // appahead: взема и рисува следващото, без да го освобождава (играта рисува напред, преди xrEndFrame)
      float rgb[4] = {0, 0, 0, 1};
      in >> rgb[0] >> rgb[1] >> rgb[2];
      bool ok = app_w > 0;
      if (ok && app_sc == XR_NULL_HANDLE) {
        XrSwapchainCreateInfo ci{XR_TYPE_SWAPCHAIN_CREATE_INFO};
        ci.usageFlags = XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT;
        ci.format = DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
        ci.sampleCount = 1;
        ci.width = app_w;
        ci.height = app_h;
        ci.faceCount = ci.arraySize = ci.mipCount = 1;
        ok = XR_SUCCEEDED(create_swapchain(session, &ci, &app_sc));
        if (ok) app_images = AppImages(enum_images, app_sc);
        ok = ok && !app_images.empty();
      }
      uint32_t idx = 0;
      if (ok) ok = XR_SUCCEEDED(acquire_image(app_sc, nullptr, &idx));
      Hold hold(ok && idx < app_images.size() ? app_images[idx] : nullptr);
      if (ok) {
        D3D11_RENDER_TARGET_VIEW_DESC rd{};
        rd.Format = DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
        rd.ViewDimension = D3D11_RTV_DIMENSION_TEXTURE2D;
        ComPtr<ID3D11RenderTargetView> rtv;
        ok = SUCCEEDED(g_device->CreateRenderTargetView(app_images[idx], &rd, &rtv));
        if (ok) g_ctx->ClearRenderTargetView(rtv.Get(), rgb);
        float low[3];
        if (ok && rgb[0] < 0) {
          // appimage -1 ... : шахматна дъска от единични пиксели (черно/бяло) -> проба за острота (1:1, без смесване)
          std::vector<uint8_t> px(static_cast<size_t>(app_w) * app_h * 4);
          for (uint32_t y = 0; y < app_h; ++y)
            for (uint32_t x = 0; x < app_w; ++x) {
              uint8_t v = ((x + y) & 1) ? 255 : 0;
              uint8_t* p = &px[(static_cast<size_t>(y) * app_w + x) * 4];
              p[0] = p[1] = p[2] = v;
              p[3] = 255;
            }
          g_ctx->UpdateSubresource(app_images[idx], 0, nullptr, px.data(), app_w * 4, 0);
        } else if (ok && (in >> low[0] >> low[1] >> low[2])) {
          // долната половина в друг цвят (байтове 0/255: еднакви в sRGB и линейно): проверка, че не е обърната;
          // с "cols" след цвета: дясната половина (средата по x)
          std::string split;
          in >> split;
          bool cols = split == "cols";
          uint32_t x0 = cols ? app_w / 2 : 0, y0 = cols ? 0 : app_h / 2;
          std::vector<uint8_t> px(static_cast<size_t>(app_w - x0) * (app_h - y0) * 4);
          for (size_t i = 0; i < px.size(); i += 4) {
            for (int k = 0; k < 3; ++k) px[i + k] = low[k] > 0.5f ? 255 : 0;
            px[i + 3] = 255;
          }
          D3D11_BOX box{x0, y0, 0, app_w, app_h, 1};
          g_ctx->UpdateSubresource(app_images[idx], 0, &box, px.data(), (app_w - x0) * 4, 0);
        }
        XrSwapchainImageReleaseInfo ri{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
        if (cmd == "appimage") release_image(app_sc, &ri);  // през слоя, както истинска игра
        for (auto& v : app_views) {
          v.subImage.swapchain = app_sc;
          v.subImage.imageRect = {{0, 0}, {static_cast<int32_t>(app_w), static_cast<int32_t>(app_h)}};
          v.subImage.imageArrayIndex = 0;
        }
      }
      std::puts(ok ? "ok" : "error appimage");
    } else if (cmd == "dump") {
      std::string path;
      in >> path;
      std::puts(g_last.ours && DumpEye(g_last.swapchain, path) ? "ok" : "error dump");
    } else if (cmd == "dumpquad") {
      std::string path;
      in >> path;
      std::puts(g_last.quad && DumpEye(g_last.quad_layer.subImage.swapchain, path) ? "ok" : "error dumpquad");
    } else if (cmd == "quadpixel") {
      int x = 0, y = 0;
      uint8_t c[4] = {};
      in >> x >> y;
      if (g_last.quad && ReadPixel(g_last.quad_layer.subImage.swapchain, x, y, c))
        std::printf("%u,%u,%u,%u\n", c[0], c[1], c[2], c[3]);
      else
        std::puts("error quadpixel");
    } else if (cmd == "frames") {
      int n = 0;
      double cpu_ms = 0, period_ms = 11.1;
      g_skip = 1;
      in >> n >> cpu_ms >> period_ms;
      if (!(in >> g_skip)) g_skip = 1;
      int gpu = 0;
      if (!(in >> gpu)) gpu = 0;
      ComPtr<ID3D11Texture2D> big[2];
      if (gpu) {
        D3D11_TEXTURE2D_DESC td{4096, 4096, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT,
                                D3D11_BIND_RENDER_TARGET, 0, 0};
        for (auto& b : big) g_device->CreateTexture2D(&td, nullptr, &b);
      }
      g_period_s = period_ms / 1000;
      auto wait_frame = reinterpret_cast<PFN_xrWaitFrame>(get("xrWaitFrame"));
      auto begin_frame = reinterpret_cast<PFN_xrBeginFrame>(get("xrBeginFrame"));
      XrResult r = XR_SUCCESS;
      for (int i = 0; i < n && XR_SUCCEEDED(r); ++i) {
        XrFrameState st{XR_TYPE_FRAME_STATE};
        r = wait_frame(session, nullptr, &st);
        if (XR_SUCCEEDED(r)) r = begin_frame(session, nullptr);
        const double until = NowS() + cpu_ms / 1000;
        for (int k = 0; k < gpu; ++k) g_ctx->CopyResource(big[k & 1].Get(), big[1 - (k & 1)].Get());
        g_ctx->Flush();
        while (NowS() < until) YieldProcessor();
        XrFrameEndInfo fei{XR_TYPE_FRAME_END_INFO};
        fei.displayTime = time = st.predictedDisplayTime;
        fei.environmentBlendMode = XR_ENVIRONMENT_BLEND_MODE_OPAQUE;
        fei.layerCount = 1;
        fei.layers = app_layers;
        if (XR_SUCCEEDED(r)) r = end_frame(session, &fei);
      }
      if (XR_FAILED(r)) {
        std::printf("error frames %d\n", static_cast<int>(r));
      } else if (!g_last.quad) {
        std::printf("quad=none ours=%d\n", g_last.ours ? 1 : 0);
      } else {
        const XrCompositionLayerQuad& q = g_last.quad_layer;
        const Vec3 nrm = Rotate({q.pose.orientation.x, q.pose.orientation.y, q.pose.orientation.z, q.pose.orientation.w},
                                {0, 0, 1});
        std::printf("quad=%s ours=%d pos=%.4f,%.4f,%.4f normal=%.4f,%.4f,%.4f size=%.4f,%.4f image=%dx%d\n",
                    g_last.quad_view ? "view" : "room", g_last.ours ? 1 : 0, q.pose.position.x, q.pose.position.y,
                    q.pose.position.z, nrm.x, nrm.y, nrm.z, q.size.width, q.size.height,
                    q.subImage.imageRect.extent.width, q.subImage.imageRect.extent.height);
      }
    } else if (cmd == "hand" || cmd == "joint") {
      std::string side;
      in >> side;
      if (side != "left" && side != "right") {
        std::puts("error bad-hand");
      } else if (cmd == "joint") {
        int idx = -1;
        in >> idx;
        if (idx < 0 || idx >= kHandJoints) {
          std::puts("error bad-joint");
        } else {
          const JointSample& j = g_hands[side == "left" ? 0 : 1].joints[idx];
          std::printf("%.6f %.6f %.6f %.6f\n", j.p.x, j.p.y, j.p.z, j.radius);
        }
      } else {
        FakeHand& h = g_hands[side == "left" ? 0 : 1];
        Vec3 c;
        if (in >> c.x >> c.y >> c.z) {
          MakeTestHand(c, side == "right", h.joints);
          h.active = true;
        } else {
          h.active = false;
        }
        std::puts("ok");
      }
    } else if (cmd == "arm") {
      std::string side;
      in >> side;
      FakeArm& a = g_arms[side == "left" ? 0 : 1];
      a.active = static_cast<bool>(in >> a.elbow.x >> a.elbow.y >> a.elbow.z);
      a.has_shoulder = a.active && (in >> a.shoulder.x >> a.shoulder.y >> a.shoulder.z);
      std::puts("ok");
    } else if (cmd == "controller") {
      std::string side, a;
      in >> side;
      FakeController& c = g_ctrl[side == "left" ? 0 : 1];
      float x, y, z, yaw;
      if (in >> x >> y >> z >> yaw >> c.squeeze >> c.trigger) {
        c.on = true;
        float r = yaw * 3.14159265f / 180 / 2;
        c.pose = {{0, std::sin(r), 0, std::cos(r)}, {x, y, z}};
      } else {
        c.on = false;
      }
      std::puts("ok");
    } else if (cmd == "appinput") {
      std::string opt;
      in >> opt;
      auto make_set = reinterpret_cast<PFN_xrCreateActionSet>(get("xrCreateActionSet"));
      auto make_action = reinterpret_cast<PFN_xrCreateAction>(get("xrCreateAction"));
      auto to_path = reinterpret_cast<PFN_xrStringToPath>(get("xrStringToPath"));
      auto suggest = reinterpret_cast<PFN_xrSuggestInteractionProfileBindings>(get("xrSuggestInteractionProfileBindings"));
      auto attach = reinterpret_cast<PFN_xrAttachSessionActionSets>(get("xrAttachSessionActionSets"));
      XrActionSetCreateInfo si{XR_TYPE_ACTION_SET_CREATE_INFO};
      std::strcpy(si.actionSetName, "game");
      std::strcpy(si.localizedActionSetName, "Game");
      make_set(instance, &si, &app_set);
      XrActionCreateInfo ai{XR_TYPE_ACTION_CREATE_INFO};
      std::strcpy(ai.actionName, "menu_select");
      std::strcpy(ai.localizedActionName, "Menu select");
      ai.actionType = XR_ACTION_TYPE_FLOAT_INPUT;
      make_action(app_set, &ai, &app_act);
      std::strcpy(ai.actionName, "aim");
      std::strcpy(ai.localizedActionName, "Aim");
      ai.actionType = XR_ACTION_TYPE_POSE_INPUT;
      XrAction aim;
      make_action(app_set, &ai, &aim);
      if (opt == "touch") {
        XrPath profile = 0, b = 0, b2 = 0;
        to_path(instance, "/interaction_profiles/oculus/touch_controller", &profile);
        to_path(instance, "/user/hand/right/input/trigger/value", &b);
        to_path(instance, "/user/hand/right/input/aim/pose", &b2);
        XrActionSuggestedBinding sbind[2] = {{app_act, b}, {aim, b2}};
        XrInteractionProfileSuggestedBinding sb{XR_TYPE_INTERACTION_PROFILE_SUGGESTED_BINDING};
        sb.interactionProfile = profile;
        sb.countSuggestedBindings = 2;
        sb.suggestedBindings = sbind;
        suggest(instance, &sb);
      }
      XrSessionActionSetsAttachInfo at{XR_TYPE_SESSION_ACTION_SETS_ATTACH_INFO};
      at.countActionSets = 1;
      at.actionSets = &app_set;
      XrResult r = attach(session, &at);
      XrActionSpaceCreateInfo asi{XR_TYPE_ACTION_SPACE_CREATE_INFO};
      asi.action = aim;
      asi.poseInActionSpace.orientation.w = 1;
      reinterpret_cast<PFN_xrCreateActionSpace>(get("xrCreateActionSpace"))(session, &asi, &app_aim);
      std::printf("appinput attach=%d sets=%zu touch_bindings=%u\n", static_cast<int>(r), g_attached.size(),
                  g_suggested["/interaction_profiles/oculus/touch_controller"]);
    } else if (cmd == "appread") {
      // Като игра, през слоя: дясното trigger, позата на дясната ръка, ставите на дясната ръка
      XrActionStateGetInfo gi{XR_TYPE_ACTION_STATE_GET_INFO};
      gi.action = app_act;
      XrActionStateFloat st{XR_TYPE_ACTION_STATE_FLOAT};
      reinterpret_cast<PFN_xrGetActionStateFloat>(get("xrGetActionStateFloat"))(session, &gi, &st);
      XrSpaceLocation loc{XR_TYPE_SPACE_LOCATION};
      reinterpret_cast<PFN_xrLocateSpace>(get("xrLocateSpace"))(app_aim, app_aim, time, &loc);
      XrHandJointsLocateInfoEXT li{XR_TYPE_HAND_JOINTS_LOCATE_INFO_EXT};
      li.baseSpace = app_aim;
      li.time = time;
      XrHandJointLocationEXT joints[kHandJoints] = {};
      XrHandJointLocationsEXT hj{XR_TYPE_HAND_JOINT_LOCATIONS_EXT};
      hj.jointCount = kHandJoints;
      hj.jointLocations = joints;
      auto locate_joints = reinterpret_cast<PFN_xrLocateHandJointsEXT>(get("xrLocateHandJointsEXT"));
      XrHandTrackerEXT right = reinterpret_cast<XrHandTrackerEXT>(static_cast<uint64_t>(0x5001));
      if (locate_joints) locate_joints(right, &li, &hj);
      std::printf("appread trigger=%d,%.2f aim=%d hand=%d\n", static_cast<int>(st.isActive), st.currentState,
                  loc.locationFlags ? 1 : 0, static_cast<int>(hj.isActive));
    } else if (cmd == "recenter") {
      // recenter dx dy dz yaw_deg [event]: пространството се мести (старо -> ново); event 1 = и събитие веднага
      float dx = 0, dy = 0, dz = 0, yaw = 0;
      int ev = 0;
      in >> dx >> dy >> dz >> yaw >> ev;
      Pose step{QuatAxisAngle({0, 1, 0}, yaw * 3.14159265f / 180), {dx, dy, dz}};
      g_space_shift = ComposePose(step, g_space_shift);
      g_pending_space_events += ev;
      std::printf("ok\n");
    } else if (cmd == "spaceevent") {
      ++g_pending_space_events;
      std::printf("ok\n");
    } else if (cmd == "frame") {
      if (poll_event) {
        XrEventDataBuffer eb{XR_TYPE_EVENT_DATA_BUFFER};
        while (poll_event(instance, &eb) == XR_SUCCESS) eb = {XR_TYPE_EVENT_DATA_BUFFER};
      }
      if (app_set != XR_NULL_HANDLE) {
        XrActiveActionSet as{app_set, XR_NULL_PATH};
        XrActionsSyncInfo sy{XR_TYPE_ACTIONS_SYNC_INFO};
        sy.countActiveActionSets = 1;
        sy.activeActionSets = &as;
        if (XR_FAILED(sync_actions(session, &sy))) return Fail("sync-actions");
      }
      XrFrameEndInfo fei{XR_TYPE_FRAME_END_INFO};
      fei.displayTime = time += 11'000'000;
      fei.environmentBlendMode = XR_ENVIRONMENT_BLEND_MODE_OPAQUE;
      fei.layerCount = 1;
      fei.layers = app_layers;
      XrResult r = end_frame(session, &fei);
      std::string colors;
      Vec3 p;
      while (in >> p.x >> p.y >> p.z) {
        Pose eye{{g_last.pose.orientation.x, g_last.pose.orientation.y, g_last.pose.orientation.z,
                  g_last.pose.orientation.w},
                 {g_last.pose.position.x, g_last.pose.position.y, g_last.pose.position.z}};
        Fov fov{g_last.fov.angleLeft, g_last.fov.angleRight, g_last.fov.angleUp, g_last.fov.angleDown};
        Vec4 c = Transform(Mul(ProjectionD3D(fov, 0.05f, 100.0f), InversePoseMatrix(eye)), p);
        int ew = kEyeSize, eh = kEyeSize;  // размерът на нашия swapchain (по-малък при layer.txt scale < 1)
        auto sc_it = g_swapchains.find(reinterpret_cast<uint64_t>(g_last.swapchain));
        if (sc_it != g_swapchains.end()) ew = sc_it->second.width, eh = sc_it->second.height;
        int x = static_cast<int>((c.x / c.w * 0.5f + 0.5f) * ew);
        int y = static_cast<int>((0.5f - c.y / c.w * 0.5f) * eh);
        uint8_t rgba[4] = {};
        if (g_last.ours && !ReadPixel(g_last.swapchain, x, y, rgba)) return Fail("read-pixel");
        char buf[32];
        std::snprintf(buf, sizeof(buf), "%s%u,%u,%u,%u", colors.empty() ? "" : ";", rgba[0], rgba[1], rgba[2], rgba[3]);
        colors += buf;
      }
      std::printf("result=%d layers=%u ours=%d appflags=%llu oy=%.5f colors=%s\n", static_cast<int>(r),
                  g_last.layer_count, g_last.ours ? 1 : 0, g_last.app_flags, g_last.pose.orientation.y,
                  colors.c_str());
    } else {
      std::printf("error unknown-command %s\n", cmd.c_str());
    }
    std::fflush(stdout);
  }
  destroy_session(session);
  destroy_instance(instance);
  std::printf("bye live_trackers=%d\n", g_live_trackers);
  std::fflush(stdout);
  // 16.12: D3D12 ресурсите (и обвивките им) изрично, преди устройствата; иначе статичните деструктори при изхода
  // ги рушат в произволен ред и процесът виси (видяно с HARNESS_D3D12=1 след swapchain на играта).
  app_images.clear();
  g_swapchains.clear();
  if (g_ctx) {
    g_ctx->ClearState();
    g_ctx->Flush();
  }
  g_on12.Reset();
  g_ctx.Reset();
  g_device.Reset();
  g_queue.Reset();
  g_d12.Reset();
  return 0;
}
