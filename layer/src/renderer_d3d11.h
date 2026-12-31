// Рисува плътна геометрия в цвета на ключа върху прозрачен фон в swapchain изображенията на слоя.
// С антиалиасинг (MSAA + resolve): мекият ръб маха розовата линия след chroma key на VD (проверено и в стария
// Python овърлей). Ползва собствено ID3DDeviceContextState, за да не пипа състоянието на играта.
#pragma once
#include <wrl/client.h>

#include <cstdint>
#include <vector>

#include "pracing/helmet.h"
#include "pracing/wheel_picture.h"
#include "pracing/xr_math.h"
#include "xr_common.h"

namespace pracing {

class D3D11Renderer {
 public:
  // own_device: устройството е само наше (16.12: D3D11On12 върху D3D12 устройството на играта); тогава няма
  // състояние на играта за пазене и context state-ът е по желание.
  bool Init(ID3D11Device* device, bool own_device = false);
  // Пуска изображенията на целите (преди runtime-ът да унищожи swapchain-ите им).
  void ReleaseTargets() {
    for (int t = 0; t < kTargets; ++t) {
      rtvs_[t].clear();
      textures_[t].clear();
    }
  }
  bool SetGeometry(const std::vector<Vec3>& triangles);
  // 31.12: рисуваният волан (wheel_picture.h). Моделът се качва веднъж; SetPicture е за следващия Render.
  bool SetPictureGeometry(const std::vector<PictureVertex>& vertices);
  struct Picture {
    float radius = 0;            // от този радиус (м, в модела) навън е рисуван, навътре е ключ
    Mat4 model{};                // волан -> STAGE (за светлината)
    bool hide_hands = false;     // ръката зад волана не се вижда
    Mat4 hands_depth{};          // hands_vp с толеранса (NearerDepth)
  };
  void SetPicture(const Picture* picture) {
    picture_on_ = picture != nullptr;
    if (picture) picture_ = *picture;
  }
  bool HasPicture() const { return picture_vb_ && picture_ps_; }
  // 26.12: други твърди предмети в цвета на ключа (скоростният лост: 0 кутията, 1 лостът; 2 бутон боксът). Празен списък = няма го.
  static constexpr int kObjects = 4;  // 3 = отворът към краката (legs.h)
  bool SetObjectGeometry(int object, const std::vector<Vec3>& triangles);
  bool HasObject(int object) const { return object_vb_[object] != nullptr; }
  // За следващия Render (по едно око); nullptr = без него.
  void SetObjectMvp(int object, const Mat4* mvp) {
    object_on_[object] = mvp != nullptr;
    if (mvp) object_mvp_[object] = *mvp;
  }
  // 29.12 (потребителят: „ако има нещо в играта пред бутон бокса, да го закрива“): дълбочината на играта за окото,
  // което следва (XR_KHR_composition_layer_depth). Действа само за предметите с SetObjectBehind.
  struct GameDepth {
    ID3D11Texture2D* texture = nullptr;
    int x = 0, y = 0, width = 0, height = 0;  // imageRect
    UINT slice = 0;
    float min_depth = 0, max_depth = 1, near_z = 0, far_z = 0;  // от играта: може и обърнати, и безкрайност
    Mat4 view_proj{};                         // STAGE -> картината на играта (ProjectionD3D: w = метри напред)
  };
  // nullptr = няма; false = тази текстура не може да се чете (тогава нищо не се закрива)
  bool SetGameDepth(const GameDepth* depth);
  void SetObjectBehind(int object, bool on, const Mat4& model) {
    object_behind_[object] = on;
    object_world_[object] = model;
  }
  // Ръцете се сменят всеки кадър (в STAGE); празен списък = без ръце. normals: по една на връх (същия размер).
  bool SetHandGeometry(const std::vector<Vec3>& triangles, const std::vector<Vec3>& normals);
  bool HasHands() const { return hand_count_ > 0; }
  // Вид на ръцете (HandMode от hand_mesh.h): 0 в цвета на ключа, 1 силует; rgb и opacity за силуета.
  void SetHandLook(int mode, const int rgb[3], float opacity) {
    hand_mode_ = mode;
    for (int i = 0; i < 3; ++i) hand_rgb_[i] = rgb[i];
    hand_opacity_ = opacity;
  }
  // target: 0/1 = очите (projection слой).
  static constexpr int kTargets = 2;
  bool SetTargets(int target, const std::vector<ID3D11Texture2D*>& images, DXGI_FORMAT format, int width,
                  int height);
  // wheel_mvp: моделът на волана (nullptr = без волан); hands_vp: view-projection за ръцете (nullptr = без ръце);
  // eye: позицията на окото в STAGE (за осветлението на виртуалните ръце).
  // border: черни триъгълници в NDC (fov_border.h), рисуват се първи; празно = без рамка.
  // game: картината на играта (намалено поле, fov_crop.h), рисува се ПОД всичко наше в своята част от полето;
  // тогава нашият слой е плътен и заменя слоя на играта (VDXR опъва слоя на играта върху пълното поле).
  struct GameImage {
    ID3D11Texture2D* texture = nullptr;  // изображението от swapchain-а на играта (за този кадър)
    DXGI_FORMAT format = DXGI_FORMAT_UNKNOWN;  // форматът, който играта е поискала
    int x = 0, y = 0, width = 0, height = 0;   // imageRect
    UINT slice = 0;                            // imageArrayIndex
    float ndc[4] = {-1, 1, -1, 1};             // x0, x1, y0, y1 в NDC на нашия изглед
  };
  // eye_tan: тангентите на окото (ляво, дясно, горе, долу) за каската.
  void Render(int target, uint32_t image, const Mat4* wheel_mvp, const Mat4* hands_vp, Vec3 eye,
              const std::vector<Vec3>& border, int width, int height, const float clear[4],
              const GameImage* game = nullptr, const float* eye_tan = nullptr);
  // Диагностика: чете един пиксел от изображението (блокира, само за еднократни проверки).
  bool ReadPixel(int target, uint32_t image, int x, int y, uint8_t rgba[4]);
  // Рисува в собствена текстура и пише в лога дали конвейерът работи (независимо от runtime-а).
  void SelfTest(DXGI_FORMAT view_format);
  // Цвят на ключа в байтове; за всеки target се преобразува според формата му (sRGB или не).
  void SetKeyColor(int r, int g, int b) {
    key_[0] = r;
    key_[1] = g;
    key_[2] = b;
  }
  // Каската (helmet.h): картина, закачена към главата, най-отгоре; nullptr = без каска.
  bool SetHelmet(const HelmetImage* image);
  bool HasHelmet() const { return helmet_srv_ != nullptr; }
  // 14.12: панелът на overlay-а (overlay_draw.h): картина, закачена към главата, над всичко. nullptr = без панел.
  bool SetPanel(const HelmetImage* image);
  // 15.12: мястото на панела за окото, което следва да се рисува: център и половин ширина в тангенти (височината
  // по пропорцията на картината), непрозрачност 0..1. Викa се преди Render на всяко око (стерео).
  void SetPanelPlace(float center_x, float center_y, float half_width, float opacity);
  bool HasPanel() const { return panel_srv_ != nullptr && panel_ps_ != nullptr; }
  // Цвят на рамката около картината на играта (fov.ini border); по подразбиране черно.
  void SetBorderColor(const int rgb[3]) {
    for (int i = 0; i < 3; ++i) border_rgb_[i] = rgb[i];
  }
  // Черна ивица (в цвета на рамката) от толкова пиксела точно извън ключа; 0 = без (layer.ini edge).
  void SetKeyEdge(float px) { key_edge_px_ = px; }
  // MSAA (1, 2 или 4): преди SetTargets. 1 = без антиалиасинг.
  void SetWantedSamples(UINT samples) { wanted_samples_ = samples; }
  UINT SampleCount() const { return samples_; }
  // GPU време на нашето рисуване за кадър (D3D11 timestamp заявки, четат се без чакане няколко кадъра по-късно).
  void BeginGpuTimer();
  void EndGpuTimer();
  // Средно и максимум (ms) и брой измерени кадри от последното извикване; нулира.
  void TakeGpuStats(double* avg_ms, double* max_ms, int* frames);
  // 21.12: колко видео памет държим (целите на очите от runtime-а, MSAA, маски, дълбочина, панел, каска, буфери)
  uint64_t GpuBytes() const;

 private:
  template <class T>
  using ComPtr = Microsoft::WRL::ComPtr<T>;

  enum Kind {
    kKey,         // плосък в цвета на ключа
    kHandFlat,    // плосък в цвета на ръцете с тяхната прозрачност (силует без маска)
    kBlack,       // плосък плътен в цвета на рамката (border_rgb_, по подразбиране черно)
    kMaskWhite,   // плосък бял: силуетът на ръцете в маската
    kSilhouette,  // цял екран: маската -> прозрачна вътрешност + плътен ръб, смесва се отгоре (premultiplied)
    kHelmet,      // цял екран: картината на каската по ъгъла на пиксела, отгоре (premultiplied)
    kKeyEdge,     // цял екран: плътна ивица в цвета на рамката около маската на ключа, най-отдолу
    kPanel,       // панелът на overlay-а: като каската, в своя правоъгълник, най-отгоре
    kPicture,     // цветният волан със светлина; навътре от radius е ключ
    kMaskBlack,   // плосък черен: воланът в маската на ръцете (закрива ги)
  };
  struct Draw {
    ID3D11Buffer* vb;
    UINT count;
    Mat4 mvp;
    UINT stride = sizeof(Vec3);
    Kind kind = kKey;
    Vec3 eye{0, 0, 0};
    float edge_px = 0;  // kSilhouette: дебелина на ръба в пиксели
    ID3D11ShaderResourceView* mask = nullptr;  // kSilhouette: маската
    float tangents[4] = {0, 0, 0, 0};          // kHelmet: тангентите на окото (ляво, дясно, горе, долу)
    int behind = -1;                           // номерът на предмета, който играта може да закрие
    bool no_depth = false;                     // отгоре, и когато има буфер за дълбочина
    float inside = 0;                          // > 0: само точките на модела до този радиус (не за kPicture)
  };
  void DrawTo(ID3D11RenderTargetView* rtv, ID3D11DepthStencilView* dsv, DXGI_FORMAT format,
              const std::vector<Draw>& draws, int width, int height, const float clear[4]);
  bool CreateDepth(int target, UINT samples, int width, int height, ComPtr<ID3D11DepthStencilView>* out);
  void CreateMask(int target, UINT samples, int width, int height);
  // Картината на играта под вече нарисуваното в rtv (смесване „отдолу“: dst + src * (1 - dst.a)).
  void DrawGameUnder(ID3D11RenderTargetView* rtv, const GameImage& game, int width, int height);
  ID3D11ShaderResourceView* GameSrv(const GameImage& game);
  ComPtr<ID3D11VertexShader> helmet_vs_;
  ComPtr<ID3D11PixelShader> helmet_ps_;
  ComPtr<ID3D11ShaderResourceView> helmet_srv_;
  float helmet_span_[2] = {1, 1};
  ComPtr<ID3D11PixelShader> panel_ps_;
  ComPtr<ID3D11ShaderResourceView> panel_srv_;
  float panel_geom_[4] = {1, 1, 0, 0};  // половин ширина, половин височина, център x, y (тангенти)
  float panel_aspect_ = 1.0f;           // височина / ширина на картината
  float panel_opacity_ = 1.0f;
  ComPtr<ID3D11VertexShader> game_vs_;
  ComPtr<ID3D11PixelShader> game_ps_;
  ComPtr<ID3D11BlendState> under_blend_;
  ComPtr<ID3D11SamplerState> linear_clamp_;
  struct SrvEntry {
    ID3D11Texture2D* texture;
    DXGI_FORMAT format;
    ComPtr<ID3D11ShaderResourceView> srv;
  };
  std::vector<SrvEntry> game_srvs_;  // изображенията на играта се въртят в кръг: SRV-тата се пазят
  bool ReadTexturePixel(ID3D11Texture2D* tex, int x, int y, uint8_t rgba[4]);

  int key_[3] = {255, 0, 255};
  UINT wanted_samples_ = 4;
  UINT samples_ = 1;  // 1 = без MSAA (настройка или форматът не го поддържа)
  struct GpuTimer {
    ComPtr<ID3D11Query> disjoint, start, end;
    bool pending = false;
  };
  static constexpr int kTimers = 4;
  GpuTimer timers_[kTimers];
  int timer_next_ = 0;
  bool timing_ = false;
  double gpu_sum_ms_ = 0, gpu_max_ms_ = 0;
  int gpu_frames_ = 0;
  void PollGpuTimers();

  ComPtr<ID3D11Device> device_;
  ComPtr<ID3D11DeviceContext> ctx_;
  ComPtr<ID3D11DeviceContext1> ctx1_;
  ComPtr<ID3DDeviceContextState> state_;
  ComPtr<ID3D11VertexShader> vs_;
  ComPtr<ID3D11PixelShader> ps_;
  ComPtr<ID3D11InputLayout> layout_;
  bool MakeVertexBuffer(const std::vector<Vec3>& triangles, ComPtr<ID3D11Buffer>* out);
  ComPtr<ID3D11Buffer> vb_;
  ComPtr<ID3D11Buffer> picture_vb_;
  UINT picture_count_ = 0;
  bool picture_on_ = false, picture_depth_failed_ = false;
  Picture picture_;
  ComPtr<ID3D11VertexShader> picture_vs_, inside_vs_;
  ComPtr<ID3D11PixelShader> picture_ps_, inside_ps_;
  ComPtr<ID3D11InputLayout> picture_layout_;
  ComPtr<ID3D11Buffer> picture_cb_;
  ComPtr<ID3D11Buffer> object_vb_[kObjects];
  UINT object_count_[kObjects] = {};
  Mat4 object_mvp_[kObjects] = {};
  bool object_on_[kObjects] = {};
  bool object_behind_[kObjects] = {};
  Mat4 object_world_[kObjects] = {};
  ComPtr<ID3D11VertexShader> behind_vs_;
  ComPtr<ID3D11PixelShader> behind_ps_;
  ComPtr<ID3D11Buffer> behind_cb_;
  GameDepth depth_;
  ID3D11ShaderResourceView* depth_srv_ = nullptr;  // за този Render; държи го depth_srvs_ или depth_copy_srv_
  std::vector<SrvEntry> depth_srvs_;
  ComPtr<ID3D11Texture2D> depth_copy_;             // когато текстурата на играта не е за четене от шейдър
  ComPtr<ID3D11ShaderResourceView> depth_copy_srv_;
  DXGI_FORMAT depth_failed_ = DXGI_FORMAT_UNKNOWN;
  ComPtr<ID3D11Buffer> cb_;
  ComPtr<ID3D11RasterizerState> raster_;
  UINT vertex_count_ = 0;
  ComPtr<ID3D11DepthStencilState> depth_state_;
  ComPtr<ID3D11Buffer> hand_vb_;  // динамичен, расте при нужда; позиция + нормала на връх
  UINT hand_capacity_ = 0, hand_count_ = 0;
  ComPtr<ID3D11Buffer> border_vb_[kTargets];  // динамичен, по 24 върха най-много
  int border_rgb_[3] = {0, 0, 0};
  int hand_mode_ = 0;
  int hand_rgb_[3] = {210, 214, 222};
  float hand_opacity_ = 0.3f;
  // Силует: маска на ръцете (R8) за всяко око; при MSAA се рисува в mask_ms_ и се resolve-ва в mask_.
  ComPtr<ID3D11VertexShader> full_vs_;
  ComPtr<ID3D11PixelShader> sil_ps_;
  ComPtr<ID3D11BlendState> premult_blend_;
  ComPtr<ID3D11DepthStencilState> no_depth_;
  ComPtr<ID3D11Texture2D> mask_[kTargets], mask_ms_[kTargets];
  ComPtr<ID3D11RenderTargetView> mask_rtv_[kTargets], mask_ms_rtv_[kTargets];
  ComPtr<ID3D11ShaderResourceView> mask_srv_[kTargets];
  // Черната ивица извън ключа: маска на ключа (R8, без MSAA) за всяко око
  float key_edge_px_ = 0;
  ComPtr<ID3D11PixelShader> edge_ps_;
  ComPtr<ID3D11RenderTargetView> keymask_rtv_[kTargets];
  ComPtr<ID3D11ShaderResourceView> keymask_srv_[kTargets];
  // Дълбочина: ръцете се застъпват сами със себе си и с волана (във виртуален режим се вижда кое е отпред).
  ComPtr<ID3D11DepthStencilView> dsv_[kTargets], msaa_dsv_[kTargets];
  DXGI_FORMAT view_format_[kTargets] = {};
  std::vector<ComPtr<ID3D11RenderTargetView>> rtvs_[kTargets];
  std::vector<ComPtr<ID3D11Texture2D>> textures_[kTargets];
  ComPtr<ID3D11Texture2D> msaa_tex_[kTargets];
  ComPtr<ID3D11RenderTargetView> msaa_rtv_[kTargets];
};

}  // namespace pracing
