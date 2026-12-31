#include "renderer_d3d11.h"

#include <d3dcompiler.h>

#include <algorithm>
#include <cstring>

#include "log.h"
#include "pracing/vram.h"

namespace pracing {

namespace {
// 21.12: размерът в паметта на това, което държим (vram.h)
uint64_t TexBytes(ID3D11Texture2D* t) {
  if (!t) return 0;
  D3D11_TEXTURE2D_DESC d{};
  t->GetDesc(&d);
  return TextureBytes(d.Width, d.Height, d.ArraySize, d.SampleDesc.Count, d.MipLevels, static_cast<int>(d.Format));
}
uint64_t ViewBytes(ID3D11View* v) {
  if (!v) return 0;
  Microsoft::WRL::ComPtr<ID3D11Resource> r;
  v->GetResource(&r);
  Microsoft::WRL::ComPtr<ID3D11Texture2D> t;
  return r && SUCCEEDED(r.As(&t)) ? TexBytes(t.Get()) : 0;
}
uint64_t BufBytes(ID3D11Buffer* b) {
  if (!b) return 0;
  D3D11_BUFFER_DESC d{};
  b->GetDesc(&d);
  return d.ByteWidth;
}
}  // namespace

uint64_t D3D11Renderer::GpuBytes() const {
  uint64_t n = ViewBytes(panel_srv_.Get()) + ViewBytes(helmet_srv_.Get()) + TexBytes(depth_copy_.Get()) + BufBytes(vb_.Get()) + BufBytes(picture_vb_.Get()) +
               BufBytes(cb_.Get()) + BufBytes(hand_vb_.Get());
  for (int t = 0; t < kTargets; ++t) {
    for (const auto& tex : textures_[t]) n += TexBytes(tex.Get());
    n += TexBytes(msaa_tex_[t].Get()) + TexBytes(mask_[t].Get()) + TexBytes(mask_ms_[t].Get()) +
         ViewBytes(keymask_srv_[t].Get()) + ViewBytes(dsv_[t].Get()) + ViewBytes(msaa_dsv_[t].Get()) +
         BufBytes(border_vb_[t].Get());
  }
  return n;
}

namespace {
// VSMain/PSMain: плътен цвят на chroma key във Virtual Desktop. Мекият ръб идва от MSAA при resolve, не от шейдъра.
const char kShader[] = R"(
cbuffer C : register(b0) { row_major float4x4 mvp; float4 color; float4 eye; float4 extra; };
float4 VSMain(float3 p : POSITION) : SV_Position { return mul(mvp, float4(p, 1)); }
float4 PSMain() : SV_Target { return color; }

// 29.12: предмет, който играта може да закрие: точката се проектира в картината на играта (своя поза и поле) и се
// сравнява с нейната дълбочина. 1/z е линейно по дълбочината, затова обърната и безкрайна далечина излизат сами.
cbuffer B : register(b1) { row_major float4x4 to_game; float4 rect; float4 range; float4 more; };
Texture2DArray<float> game_depth : register(t3);
struct BO { float4 pos : SV_Position; float4 g : TEXCOORD0; };
BO VSBehind(float3 p : POSITION) {
  BO o;
  o.pos = mul(mvp, float4(p, 1));
  o.g = mul(to_game, float4(p, 1));
  return o;
}
float4 PSBehind(BO i) : SV_Target {
  if (i.g.w > 0) {
    float2 uv = float2(0.5 + 0.5 * i.g.x / i.g.w, 0.5 - 0.5 * i.g.y / i.g.w);
    if (all(uv >= 0) && all(uv < 1)) {
      float d = (game_depth.Load(int4(int2(rect.xy + uv * rect.zw), (int)more.x, 0)) - range.x) * range.y;
      float inv_z = lerp(range.z, range.w, d);
      if (inv_z * (i.g.w - more.y) > 1) discard;
    }
  }
  return color;
}

// 31.12: рисуваният волан. Навътре от extra.z (радиус в модела) е ключът, т.е. истинският волан от камерите; навън е
// моделът с цветовете му. Светлината е отгоре и от погледа: каква е в колата, не се знае. extra.w = sRGB цел.
cbuffer W : register(b2) { row_major float4x4 to_world; };
struct PO { float4 pos : SV_Position; float3 w : TEXCOORD0; float3 n : TEXCOORD1; float2 xy : TEXCOORD2; nointerpolation float4 c : COLOR0; };
PO VSPicture(float3 p : POSITION, float4 n : NORMAL, float4 c : COLOR) {
  PO o;
  o.pos = mul(mvp, float4(p, 1));
  o.w = mul(to_world, float4(p, 1)).xyz;
  o.n = mul((float3x3)to_world, n.xyz);
  o.xy = p.xy;
  o.c = c;
  return o;
}
float4 PSPicture(PO i) : SV_Target {
  if (length(i.xy) < extra.z) return float4(color.rgb, 1);
  float3 v = normalize(eye.xyz - i.w), n = normalize(i.n);
  if (dot(n, v) < 0) n = -n;
  float3 l = normalize(v * 0.6 + float3(0, 1, 0));
  float gloss = i.c.a;
  float light = 0.30 + 0.12 * n.y + 0.80 * saturate(dot(n, l));
  float spec = pow(saturate(dot(n, normalize(l + v))), 4 + 90 * gloss * gloss) * gloss * gloss * 0.45;
  float3 a = pow(abs(i.c.rgb), 2.2);
  float3 o = saturate(a * light + spec * lerp(float3(1, 1, 1), a, 0.4));
  return float4(extra.w > 0.5 ? o : pow(o, 1 / 2.2), 1);
}
struct IO { float4 pos : SV_Position; float2 xy : TEXCOORD0; };
IO VSInside(float3 p : POSITION) {
  IO o;
  o.pos = mul(mvp, float4(p, 1));
  o.xy = p.xy;
  return o;
}
float4 PSInside(IO i) : SV_Target {
  if (length(i.xy) >= extra.z) discard;
  return color;
}

// Картината на играта (намалено поле): цял „екран“ във viewport-а на нейната част; color = uv мащаб (xy) и отместване
// (zw) в текстурата, eye.x = слоят на масива. Винаги плътна (alpha 1).
Texture2DArray game : register(t1);
SamplerState linear_clamp : register(s0);
struct GO { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
GO VSGame(uint id : SV_VertexID) {
  GO o;
  float2 t = float2((id << 1) & 2, id & 2);
  o.pos = float4(t * float2(2, -2) + float2(-1, 1), 0, 1);
  o.uv = t * color.xy + color.zw;
  return o;
}
// Пиксел в пиксел, без филтриране (с билинейно и нецяло отместване картината омекваше спрямо FOV Tangent на VD):
// eye.yz = цялото начало на областта в нашия кадър, color.zw = началото на imageRect, color.xy = мащаб (~1).
float4 PSGame(GO i) : SV_Target {
  int2 p = int2(floor((i.pos.xy - eye.yz) * color.xy) + color.zw);
  return float4(game.Load(int4(p, (int)eye.x, 0)).rgb, 1);
}

// Каската: картина по ъгъла на пиксела. color = тангентите на окото (ляво, дясно, горе, долу), eye.xy = половин
// ширина/височина на картината в тангенти. Тангентът е линеен по екрана, затова се интерполира от върховете.
Texture2D helmet : register(t2);
struct HO { float4 pos : SV_Position; float2 tan : TEXCOORD0; };
HO VSHelmet(uint id : SV_VertexID) {
  HO o;
  float2 t = float2((id << 1) & 2, id & 2);
  o.pos = float4(t * float2(2, -2) + float2(-1, 1), 0, 1);
  o.tan = float2(color.x + t.x * (color.y - color.x), color.z - t.y * (color.z - color.w));
  return o;
}
float4 PSHelmet(HO i) : SV_Target {
  float2 uv = float2(0.5 + 0.5 * i.tan.x / eye.x, 0.5 - 0.5 * i.tan.y / eye.y);
  float4 c = helmet.Sample(linear_clamp, uv);
  return float4(c.rgb * c.a, c.a);
}

// 14.12: панелът на overlay-а: като каската, но с център eye.zw (тангенти) и само в своя правоъгълник.
// 15.12: полупрозрачен (extra.y = непрозрачност); центърът е за всяко око отделно (стерео: на разстояние).
float4 PSPanel(HO i) : SV_Target {
  float2 uv = float2(0.5 + 0.5 * (i.tan.x - eye.z) / eye.x, 0.5 - 0.5 * (i.tan.y - eye.w) / eye.y);
  if (any(uv < 0) || any(uv > 1)) discard;
  float4 c = helmet.Sample(linear_clamp, uv);
  float a = c.a * extra.y;
  return float4(c.rgb * a, a);
}

// Силует като ръцете на Quest: маската (1 = ръка, мек ръб от MSAA) -> вътрешност с прозрачност color.a и плътен,
// по-светъл ръб с дебелина eye.w пиксела по външния контур. Вътрешните кости не личат: маската е само силуетът.
Texture2D<float> mask : register(t0);
float4 VSFull(uint id : SV_VertexID) : SV_Position {
  float2 t = float2((id << 1) & 2, id & 2);
  return float4(t * float2(2, -2) + float2(-1, 1), 0, 1);
}
float Outside(int2 p) { return 1 - mask.Load(int3(p, 0)); }  // извън текстурата Load дава 0 -> „извън ръката“
float4 PSSil(float4 pos : SV_Position) : SV_Target {
  int2 p = int2(pos.xy);
  float m = mask.Load(int3(p, 0));
  if (m <= 0.0) discard;
  float e = 1 - m;
  [unroll] for (int k = 1; k <= 3; ++k) {
    float rr = eye.w * k / 3.0;
    float o = 0;
    [unroll] for (int i = 0; i < 8; ++i) {
      float ang = i * 0.785398;
      o = max(o, Outside(p + int2(round(float2(cos(ang), sin(ang)) * rr))));
    }
    e = max(e, o * (1.0 - (k - 1) / 3.0));
  }
  float a = m * lerp(color.a, 1.0, e);
  float3 c = color.rgb * lerp(0.85, 1.0, e) + e * 0.25;
  return float4(saturate(c) * a, a);
}

// Черна ивица точно извън ключа (10.12): маската = силуетът на нещата в цвета на ключа; пиксел извън нея, който има
// пиксел от нея на до eye.w пиксела (8 посоки, до 3 радиуса), става плътно color (цветът на рамката). Остатъкът от
// розовия ръб след компресията на VD пада върху черното и се вижда като тъмна линия.
float4 PSEdge(float4 pos : SV_Position) : SV_Target {
  int2 p = int2(pos.xy);
  if (mask.Load(int3(p, 0)) > 0.5) discard;
  int steps = (int)min(3.0, ceil(eye.w));
  for (int k = 1; k <= steps; ++k) {
    float rr = eye.w * k / steps;
    [unroll] for (int i = 0; i < 8; ++i) {
      float ang = i * 0.785398;
      if (mask.Load(int3(p + int2(round(float2(cos(ang), sin(ang)) * rr)), 0)) > 0.5) return float4(color.rgb, 1);
    }
  }
  discard;
  return 0;
}
)";


bool IsSrgb(DXGI_FORMAT f) { return f == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB || f == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB; }

struct Constants {
  Mat4 mvp;
  float color[4];
  float eye[4];
  float extra[4];  // y: непрозрачност на панела (15.12)
};
struct BehindConstants {
  Mat4 to_game;
  float rect[4], range[4], more[4];
};
constexpr float kBehindSlackM = 0.01f;  // нещо от играта, което е наравно с предмета, не трепти през него
constexpr UINT kHandStride = 2 * sizeof(Vec3);  // позиция + нормала
static_assert(sizeof(Constants) % 16 == 0, "constant buffer size must be a multiple of 16");

Microsoft::WRL::ComPtr<ID3DBlob> Compile(const char* entry, const char* target) {
  Microsoft::WRL::ComPtr<ID3DBlob> code, errors;
  HRESULT hr = D3DCompile(kShader, sizeof(kShader) - 1, "pracing", nullptr, nullptr, entry, target,
                          D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, &code, &errors);
  if (FAILED(hr)) {
    Log("D3DCompile %s failed 0x%08lx: %s", entry, static_cast<unsigned long>(hr),
        errors ? static_cast<const char*>(errors->GetBufferPointer()) : "");
    return nullptr;
  }
  return code;
}
}  // namespace

bool D3D11Renderer::Init(ID3D11Device* device, bool own_device) {
  device_ = device;
  device_->GetImmediateContext(&ctx_);
  ComPtr<ID3D11Device1> dev1;
  if (FAILED(device_.As(&dev1)) || FAILED(ctx_.As(&ctx1_))) {
    Log("D3D11.1 interfaces unavailable");
    return false;
  }

  UINT flags = (device_->GetCreationFlags() & D3D11_CREATE_DEVICE_SINGLETHREADED)
                   ? D3D11_1_CREATE_DEVICE_CONTEXT_STATE_SINGLETHREADED
                   : 0;
  D3D_FEATURE_LEVEL level = device_->GetFeatureLevel();
  HRESULT hr = dev1->CreateDeviceContextState(flags, &level, 1, D3D11_SDK_VERSION, __uuidof(ID3D11Device),
                                              nullptr, &state_);
  if (FAILED(hr)) {
    Log("CreateDeviceContextState failed 0x%08lx%s", static_cast<unsigned long>(hr),
        own_device ? " (own device: drawing without a separate state)" : "");
    if (!own_device) return false;
    state_.Reset();
  }

  auto vs = Compile("VSMain", "vs_4_0");
  auto ps = Compile("PSMain", "ps_4_0");
  if (!vs || !ps) return false;
  if (FAILED(device_->CreateVertexShader(vs->GetBufferPointer(), vs->GetBufferSize(), nullptr, &vs_)) ||
      FAILED(device_->CreatePixelShader(ps->GetBufferPointer(), ps->GetBufferSize(), nullptr, &ps_))) {
    Log("create shaders failed");
    return false;
  }
  D3D11_INPUT_ELEMENT_DESC el{"POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0};
  if (FAILED(device_->CreateInputLayout(&el, 1, vs->GetBufferPointer(), vs->GetBufferSize(), &layout_))) {
    Log("CreateInputLayout failed");
    return false;
  }
  D3D11_DEPTH_STENCIL_DESC dsd{};
  dsd.DepthEnable = TRUE;
  dsd.DepthWriteMask = D3D11_DEPTH_WRITE_MASK_ALL;
  dsd.DepthFunc = D3D11_COMPARISON_LESS;  // ProjectionD3D: близо = 0, далеч = 1
  D3D11_DEPTH_STENCIL_DESC off{};
  off.DepthEnable = FALSE;
  if (FAILED(device_->CreateDepthStencilState(&dsd, &depth_state_)) ||
      FAILED(device_->CreateDepthStencilState(&off, &no_depth_))) {
    Log("CreateDepthStencilState failed");
    return false;
  }
  auto fvs = Compile("VSFull", "vs_4_0");
  auto sps = Compile("PSSil", "ps_4_0");
  if (!fvs || !sps ||
      FAILED(device_->CreateVertexShader(fvs->GetBufferPointer(), fvs->GetBufferSize(), nullptr, &full_vs_)) ||
      FAILED(device_->CreatePixelShader(sps->GetBufferPointer(), sps->GetBufferSize(), nullptr, &sil_ps_))) {
    Log("create silhouette shaders failed");
    return false;
  }
  auto eps = Compile("PSEdge", "ps_4_0");
  if (!eps || FAILED(device_->CreatePixelShader(eps->GetBufferPointer(), eps->GetBufferSize(), nullptr, &edge_ps_))) {
    Log("create key edge shader failed: no black edge");
    edge_ps_.Reset();
  }
  auto hvs = Compile("VSHelmet", "vs_4_0");
  auto hps = Compile("PSHelmet", "ps_4_0");
  if (!hvs || !hps ||
      FAILED(device_->CreateVertexShader(hvs->GetBufferPointer(), hvs->GetBufferSize(), nullptr, &helmet_vs_)) ||
      FAILED(device_->CreatePixelShader(hps->GetBufferPointer(), hps->GetBufferSize(), nullptr, &helmet_ps_))) {
    Log("create helmet shaders failed");
    return false;
  }
  auto pps = Compile("PSPanel", "ps_4_0");
  if (!pps || FAILED(device_->CreatePixelShader(pps->GetBufferPointer(), pps->GetBufferSize(), nullptr, &panel_ps_))) {
    Log("create overlay panel shader failed: no in-game overlay");
    panel_ps_.Reset();
  }
  auto bvs = Compile("VSBehind", "vs_4_0");
  auto bps = Compile("PSBehind", "ps_4_0");
  D3D11_BUFFER_DESC bcb{};
  bcb.ByteWidth = sizeof(BehindConstants);
  bcb.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
  if (!bvs || !bps ||
      FAILED(device_->CreateVertexShader(bvs->GetBufferPointer(), bvs->GetBufferSize(), nullptr, &behind_vs_)) ||
      FAILED(device_->CreatePixelShader(bps->GetBufferPointer(), bps->GetBufferSize(), nullptr, &behind_ps_)) ||
      FAILED(device_->CreateBuffer(&bcb, nullptr, &behind_cb_))) {
    Log("create depth shaders failed: the game cannot cover the button box");
    behind_ps_.Reset();
  }
  {  // 31.12: рисуваният волан; без тези шейдъри остава само камерата
    auto pv = Compile("VSPicture", "vs_4_0"), ppx = Compile("PSPicture", "ps_4_0");
    auto iv = Compile("VSInside", "vs_4_0"), ip = Compile("PSInside", "ps_4_0");
    const D3D11_INPUT_ELEMENT_DESC pel[] = {
        {"POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0},
        {"NORMAL", 0, DXGI_FORMAT_R8G8B8A8_SNORM, 0, 12, D3D11_INPUT_PER_VERTEX_DATA, 0},
        {"COLOR", 0, DXGI_FORMAT_R8G8B8A8_UNORM, 0, 16, D3D11_INPUT_PER_VERTEX_DATA, 0}};
    D3D11_BUFFER_DESC wcb{};
    wcb.ByteWidth = sizeof(Mat4);
    wcb.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    if (!pv || !ppx || !iv || !ip ||
        FAILED(device_->CreateVertexShader(pv->GetBufferPointer(), pv->GetBufferSize(), nullptr, &picture_vs_)) ||
        FAILED(device_->CreateVertexShader(iv->GetBufferPointer(), iv->GetBufferSize(), nullptr, &inside_vs_)) ||
        FAILED(device_->CreatePixelShader(ip->GetBufferPointer(), ip->GetBufferSize(), nullptr, &inside_ps_)) ||
        FAILED(device_->CreateInputLayout(pel, 3, pv->GetBufferPointer(), pv->GetBufferSize(), &picture_layout_)) ||
        FAILED(device_->CreateBuffer(&wcb, nullptr, &picture_cb_)) ||
        FAILED(device_->CreatePixelShader(ppx->GetBufferPointer(), ppx->GetBufferSize(), nullptr, &picture_ps_))) {
      Log("create drawn wheel shaders failed: only the cameras");
      picture_ps_.Reset();
    }
  }
  auto gvs = Compile("VSGame", "vs_4_0");
  auto gps = Compile("PSGame", "ps_4_0");
  if (!gvs || !gps ||
      FAILED(device_->CreateVertexShader(gvs->GetBufferPointer(), gvs->GetBufferSize(), nullptr, &game_vs_)) ||
      FAILED(device_->CreatePixelShader(gps->GetBufferPointer(), gps->GetBufferSize(), nullptr, &game_ps_))) {
    Log("create game shaders failed");
    return false;
  }
  D3D11_BLEND_DESC ud{};
  auto& ut = ud.RenderTarget[0];
  ut.BlendEnable = TRUE;
  ut.SrcBlend = ut.SrcBlendAlpha = D3D11_BLEND_INV_DEST_ALPHA;  // играта отдолу: dst + src * (1 - dst.a)
  ut.DestBlend = ut.DestBlendAlpha = D3D11_BLEND_ONE;
  ut.BlendOp = ut.BlendOpAlpha = D3D11_BLEND_OP_ADD;
  ut.RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
  D3D11_SAMPLER_DESC sd{};
  sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
  sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
  sd.MaxLOD = D3D11_FLOAT32_MAX;
  if (FAILED(device_->CreateBlendState(&ud, &under_blend_)) || FAILED(device_->CreateSamplerState(&sd, &linear_clamp_))) {
    Log("create game blend/sampler failed");
    return false;
  }
  D3D11_BLEND_DESC bd{};
  auto& rt = bd.RenderTarget[0];
  rt.BlendEnable = TRUE;
  rt.SrcBlend = rt.SrcBlendAlpha = D3D11_BLEND_ONE;  // premultiplied
  rt.DestBlend = rt.DestBlendAlpha = D3D11_BLEND_INV_SRC_ALPHA;
  rt.BlendOp = rt.BlendOpAlpha = D3D11_BLEND_OP_ADD;
  rt.RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
  if (FAILED(device_->CreateBlendState(&bd, &premult_blend_))) {
    Log("CreateBlendState failed");
    return false;
  }

  D3D11_BUFFER_DESC cbd{};
  cbd.ByteWidth = sizeof(Constants);
  cbd.Usage = D3D11_USAGE_DEFAULT;
  cbd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
  if (FAILED(device_->CreateBuffer(&cbd, nullptr, &cb_))) {
    Log("CreateBuffer failed");
    return false;
  }

  D3D11_RASTERIZER_DESC rd{};
  rd.FillMode = D3D11_FILL_SOLID;
  rd.CullMode = D3D11_CULL_NONE;
  rd.DepthClipEnable = TRUE;
  rd.MultisampleEnable = TRUE;
  if (FAILED(device_->CreateRasterizerState(&rd, &raster_))) {
    Log("CreateRasterizerState failed");
    return false;
  }
  return true;
}

bool D3D11Renderer::MakeVertexBuffer(const std::vector<Vec3>& triangles, ComPtr<ID3D11Buffer>* out) {
  D3D11_BUFFER_DESC vbd{};
  vbd.ByteWidth = static_cast<UINT>(triangles.size() * sizeof(Vec3));
  vbd.Usage = D3D11_USAGE_IMMUTABLE;
  vbd.BindFlags = D3D11_BIND_VERTEX_BUFFER;
  D3D11_SUBRESOURCE_DATA init{triangles.data(), 0, 0};
  ComPtr<ID3D11Buffer> vb;
  if (FAILED(device_->CreateBuffer(&vbd, &init, &vb))) {
    Log("CreateBuffer (vertices) failed");
    return false;
  }
  *out = vb;
  return true;
}

bool D3D11Renderer::SetObjectGeometry(int object, const std::vector<Vec3>& triangles) {
  object_vb_[object].Reset();
  object_count_[object] = static_cast<UINT>(triangles.size());
  return triangles.empty() || MakeVertexBuffer(triangles, &object_vb_[object]);
}

bool D3D11Renderer::SetGeometry(const std::vector<Vec3>& triangles) {
  if (triangles.empty() || !MakeVertexBuffer(triangles, &vb_)) return false;
  vertex_count_ = static_cast<UINT>(triangles.size());
  return true;
}

bool D3D11Renderer::SetPictureGeometry(const std::vector<PictureVertex>& vertices) {
  picture_vb_.Reset();
  picture_count_ = 0;
  if (vertices.empty()) return true;
  D3D11_BUFFER_DESC d{};
  d.ByteWidth = static_cast<UINT>(vertices.size() * sizeof(PictureVertex));
  d.Usage = D3D11_USAGE_IMMUTABLE;
  d.BindFlags = D3D11_BIND_VERTEX_BUFFER;
  D3D11_SUBRESOURCE_DATA init{vertices.data(), 0, 0};
  if (FAILED(device_->CreateBuffer(&d, &init, &picture_vb_))) {
    Log("CreateBuffer (drawn wheel) failed");
    return false;
  }
  picture_count_ = static_cast<UINT>(vertices.size());
  return true;
}

bool D3D11Renderer::SetHandGeometry(const std::vector<Vec3>& triangles, const std::vector<Vec3>& normals) {
  hand_count_ = 0;
  if (triangles.empty()) return true;
  if (normals.size() != triangles.size()) return false;
  UINT needed = static_cast<UINT>(triangles.size());
  if (needed > hand_capacity_) {
    UINT capacity = std::max<UINT>(needed + needed / 2, 4096);
    D3D11_BUFFER_DESC d{};
    d.ByteWidth = capacity * kHandStride;
    d.Usage = D3D11_USAGE_DYNAMIC;
    d.BindFlags = D3D11_BIND_VERTEX_BUFFER;
    d.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    hand_vb_.Reset();
    hand_capacity_ = 0;
    if (FAILED(device_->CreateBuffer(&d, nullptr, &hand_vb_))) {
      Log("CreateBuffer (hands) failed");
      return false;
    }
    hand_capacity_ = capacity;
  }
  D3D11_MAPPED_SUBRESOURCE m;
  if (FAILED(ctx_->Map(hand_vb_.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &m))) return false;
  Vec3* dst = static_cast<Vec3*>(m.pData);
  for (size_t i = 0; i < triangles.size(); ++i) {
    dst[2 * i] = triangles[i];
    dst[2 * i + 1] = normals[i];
  }
  ctx_->Unmap(hand_vb_.Get(), 0);
  hand_count_ = needed;
  return true;
}

bool D3D11Renderer::SetTargets(int target, const std::vector<ID3D11Texture2D*>& images, DXGI_FORMAT format,
                               int width, int height) {
  rtvs_[target].clear();
  textures_[target].clear();
  view_format_[target] = format;
  if (!images.empty()) {
    D3D11_TEXTURE2D_DESC d;
    images[0]->GetDesc(&d);
    Log("target %d: %zu images, texture format %d, %ux%u, array %u, samples %u, bind 0x%x, misc 0x%x, usage %d",
        target, images.size(), static_cast<int>(d.Format), d.Width, d.Height, d.ArraySize, d.SampleDesc.Count,
        d.BindFlags, d.MiscFlags, static_cast<int>(d.Usage));
  }
  for (ID3D11Texture2D* tex : images) {
    textures_[target].push_back(tex);
    D3D11_RENDER_TARGET_VIEW_DESC d{};
    d.Format = format;  // изрично: изображенията на runtime-а може да са typeless
    d.ViewDimension = D3D11_RTV_DIMENSION_TEXTURE2D;
    ComPtr<ID3D11RenderTargetView> rtv;
    HRESULT hr = device_->CreateRenderTargetView(tex, &d, &rtv);
    if (FAILED(hr)) {
      Log("CreateRenderTargetView target %d failed 0x%08lx", target, static_cast<unsigned long>(hr));
      return false;
    }
    rtvs_[target].push_back(rtv);
  }
  // Без буфер за дълбочина: след махането на осветените ръце нищо не го ползва (воланът и маската на ръцете са
  // плоски, рамката е отзад), а чистенето му при 4x MSAA на пълна резолюция всеки кадър струваше GPU.
  msaa_dsv_[target].Reset();
  dsv_[target].Reset();
  CreateMask(target, 1, width, height);

  // MSAA текстура за антиалиасинг; resolve в изображението на runtime-а след рисуване.
  msaa_tex_[target].Reset();
  msaa_rtv_[target].Reset();
  const UINT wanted = wanted_samples_;
  if (wanted <= 1) {
    samples_ = 1;
    return true;
  }
  UINT quality = 0;
  if (FAILED(device_->CheckMultisampleQualityLevels(format, wanted, &quality)) || quality == 0) {
    Log("MSAA %ux not supported for format %d: antialiasing off", wanted, static_cast<int>(format));
    samples_ = 1;
    return true;
  }
  D3D11_TEXTURE2D_DESC md{};
  md.Width = static_cast<UINT>(width);
  md.Height = static_cast<UINT>(height);
  md.MipLevels = 1;
  md.ArraySize = 1;
  md.Format = format;
  md.SampleDesc.Count = wanted;
  md.BindFlags = D3D11_BIND_RENDER_TARGET;
  D3D11_RENDER_TARGET_VIEW_DESC mrd{};
  mrd.Format = format;
  mrd.ViewDimension = D3D11_RTV_DIMENSION_TEXTURE2DMS;
  if (FAILED(device_->CreateTexture2D(&md, nullptr, &msaa_tex_[target])) ||
      FAILED(device_->CreateRenderTargetView(msaa_tex_[target].Get(), &mrd, &msaa_rtv_[target]))) {
    Log("MSAA target %d creation failed: antialiasing off", target);
    msaa_tex_[target].Reset();
    msaa_rtv_[target].Reset();
    samples_ = 1;
    return true;
  }
  samples_ = wanted;
  CreateMask(target, wanted, width, height);
  return true;
}

// Маска за силуета на ръцете: samples == 1 -> mask_ (RTV + SRV); samples > 1 -> mask_ms_ (RTV), resolve в mask_.
// Без маска силуетът се рисува като осветените ръце (вж. Render).
void D3D11Renderer::CreateMask(int target, UINT samples, int width, int height) {
  D3D11_TEXTURE2D_DESC d{};
  d.Width = static_cast<UINT>(width);
  d.Height = static_cast<UINT>(height);
  d.MipLevels = 1;
  d.ArraySize = 1;
  d.Format = DXGI_FORMAT_R8_UNORM;
  d.SampleDesc.Count = samples;
  if (samples == 1) {
    // Маската на ключа за черната ивица (винаги без MSAA: трябва само кой пиксел е ключ)
    keymask_rtv_[target].Reset();
    keymask_srv_[target].Reset();
    ComPtr<ID3D11Texture2D> km;
    D3D11_TEXTURE2D_DESC kd = d;
    kd.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
    if (FAILED(device_->CreateTexture2D(&kd, nullptr, &km)) ||
        FAILED(device_->CreateRenderTargetView(km.Get(), nullptr, &keymask_rtv_[target])) ||
        FAILED(device_->CreateShaderResourceView(km.Get(), nullptr, &keymask_srv_[target]))) {
      Log("key mask target %d failed: no black edge", target);
      keymask_rtv_[target].Reset();
      keymask_srv_[target].Reset();
    }
    mask_[target].Reset();
    mask_rtv_[target].Reset();
    mask_srv_[target].Reset();
    mask_ms_[target].Reset();
    mask_ms_rtv_[target].Reset();
    d.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
    if (FAILED(device_->CreateTexture2D(&d, nullptr, &mask_[target])) ||
        FAILED(device_->CreateRenderTargetView(mask_[target].Get(), nullptr, &mask_rtv_[target])) ||
        FAILED(device_->CreateShaderResourceView(mask_[target].Get(), nullptr, &mask_srv_[target]))) {
      Log("hand mask target %d failed: silhouette drawn flat", target);
      mask_srv_[target].Reset();
    }
    return;
  }
  UINT quality = 0;
  d.BindFlags = D3D11_BIND_RENDER_TARGET;
  if (FAILED(device_->CheckMultisampleQualityLevels(d.Format, samples, &quality)) || quality == 0 ||
      FAILED(device_->CreateTexture2D(&d, nullptr, &mask_ms_[target])) ||
      FAILED(device_->CreateRenderTargetView(mask_ms_[target].Get(), nullptr, &mask_ms_rtv_[target]))) {
    Log("hand mask MSAA target %d failed: silhouette without antialiasing", target);
    mask_ms_[target].Reset();
    mask_ms_rtv_[target].Reset();
  }
}

// Без дълбочина се рисува пак (воланът сам не я иска); само виртуалните ръце ще се застъпват неправилно.
bool D3D11Renderer::CreateDepth(int target, UINT samples, int width, int height,
                                ComPtr<ID3D11DepthStencilView>* out) {
  out->Reset();
  D3D11_TEXTURE2D_DESC d{};
  d.Width = static_cast<UINT>(width);
  d.Height = static_cast<UINT>(height);
  d.MipLevels = 1;
  d.ArraySize = 1;
  d.Format = DXGI_FORMAT_D32_FLOAT;
  d.SampleDesc.Count = samples;
  d.BindFlags = D3D11_BIND_DEPTH_STENCIL;
  D3D11_DEPTH_STENCIL_VIEW_DESC vd{};
  vd.Format = d.Format;
  vd.ViewDimension = samples > 1 ? D3D11_DSV_DIMENSION_TEXTURE2DMS : D3D11_DSV_DIMENSION_TEXTURE2D;
  ComPtr<ID3D11Texture2D> tex;
  if (FAILED(device_->CreateTexture2D(&d, nullptr, &tex)) ||
      FAILED(device_->CreateDepthStencilView(tex.Get(), &vd, out->GetAddressOf()))) {
    Log("depth buffer target %d (%u samples) failed: drawing without depth", target, samples);
    out->Reset();
    return false;
  }
  return true;
}

void D3D11Renderer::Render(int target, uint32_t image, const Mat4* wheel_mvp, const Mat4* hands_vp, Vec3 eye,
                           const std::vector<Vec3>& border, int width, int height, const float clear[4],
                           const GameImage* game, const float* eye_tan) {
  if (image >= rtvs_[target].size()) return;
  std::vector<Draw> draws;
  // Рамката (и каската) е най-отгоре: воланът и ръцете изчезват, щом влязат в нея (като с каска на главата)
  Draw border_draw{nullptr, 0, Mat4{}};
  constexpr UINT kMaxBorder = 24;  // 4 правоъгълника
  if (!border.empty() && border.size() <= kMaxBorder) {
    if (!border_vb_[target]) {
      D3D11_BUFFER_DESC d{};
      d.ByteWidth = kMaxBorder * sizeof(Vec3);
      d.Usage = D3D11_USAGE_DYNAMIC;
      d.BindFlags = D3D11_BIND_VERTEX_BUFFER;
      d.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
      if (FAILED(device_->CreateBuffer(&d, nullptr, &border_vb_[target]))) Log("CreateBuffer (border) failed");
    }
    D3D11_MAPPED_SUBRESOURCE m;
    if (border_vb_[target] && SUCCEEDED(ctx_->Map(border_vb_[target].Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &m))) {
      std::memcpy(m.pData, border.data(), border.size() * sizeof(Vec3));
      ctx_->Unmap(border_vb_[target].Get(), 0);
      Mat4 identity{{{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}, {0, 0, 0, 1}}};
      Draw b{border_vb_[target].Get(), static_cast<UINT>(border.size()), identity};
      b.kind = kBlack;
      border_draw = b;
    }
  }
  const bool use_msaa = msaa_rtv_[target] != nullptr;
  const bool hands = hands_vp && hand_count_;
  const bool wheel = wheel_mvp && vb_;
  // Рисуваният волан иска буфер за дълбочина (иначе задните му части излизат отпред): има го само докато се ползва
  ComPtr<ID3D11DepthStencilView>& depth = use_msaa ? msaa_dsv_[target] : dsv_[target];
  bool picture = wheel && picture_on_ && HasPicture() && !picture_depth_failed_;
  if (picture && !depth && !CreateDepth(target, use_msaa ? samples_ : 1, width, height, &depth)) {
    picture_depth_failed_ = true;
    picture = false;
  }
  if (!picture_on_) depth.Reset();
  const bool key_wheel = wheel && (!picture || picture_.radius > 0);  // има ли къде да се вижда камерата
  Draw key_wheel_draw{wheel ? vb_.Get() : nullptr, vertex_count_, wheel ? *wheel_mvp : Mat4{}};
  if (picture) key_wheel_draw.inside = picture_.radius;
  std::vector<Draw> objects;
  for (int i = 0; i < kObjects; ++i)
    if (object_on_[i] && object_vb_[i]) {
      objects.push_back({object_vb_[i].Get(), object_count_[i], object_mvp_[i]});
      if (object_behind_[i] && depth_srv_) objects.back().behind = i;
    }
  // Черната ивица извън ключа: маска от всичко в цвета на ключа (воланът, ръцете в режим „ключ“), после цял екран
  // най-отдолу (ключът се рисува върху нея; ивицата не пише дълбочина).
  const bool key_hands = hands && hand_mode_ == 0;
  if (key_edge_px_ > 0 && edge_ps_ && keymask_rtv_[target] && (key_wheel || key_hands || !objects.empty())) {
    std::vector<Draw> km = objects;
    for (Draw& o : km) o.kind = kMaskWhite;
    if (key_wheel) {
      Draw w = key_wheel_draw;
      w.kind = kMaskWhite;
      km.push_back(w);
    }
    if (key_hands) {
      Draw h{hand_vb_.Get(), hand_count_, *hands_vp, kHandStride};
      h.kind = kMaskWhite;
      km.push_back(h);
    }
    const float zero[4] = {0, 0, 0, 0};
    DrawTo(keymask_rtv_[target].Get(), nullptr, DXGI_FORMAT_R8_UNORM, km, width, height, zero);
    Draw e{nullptr, 3, Mat4{}};
    e.kind = kKeyEdge;
    e.edge_px = key_edge_px_;
    e.mask = keymask_srv_[target].Get();
    draws.push_back(e);
  }
  // Силует: 1) ръцете в маската; 2) смесване на маската отгоре в кадъра (преди волана: върху волана остава ключът,
  // т.е. истинската ръка от камерата, без розова смес); 3) воланът.
  ID3D11RenderTargetView* mask_rtv = use_msaa && mask_ms_rtv_[target] ? mask_ms_rtv_[target].Get()
                                                                      : mask_rtv_[target].Get();
  ID3D11DepthStencilView* mask_dsv = use_msaa && mask_ms_rtv_[target] ? msaa_dsv_[target].Get() : dsv_[target].Get();
  bool silhouette = hands && hand_mode_ == 1 && mask_srv_[target] && mask_rtv;
  Draw silhouette_draw{nullptr, 0, Mat4{}};
  if (silhouette) {
    Draw m{hand_vb_.Get(), hand_count_, *hands_vp, kHandStride};
    m.kind = kMaskWhite;
    const float zero[4] = {0, 0, 0, 0};
    std::vector<Draw> md;
    if (picture) {  // рисуваният волан закрива ръката зад него; където е камерата, силует няма (както без рисуван)
      Draw w{picture_vb_.Get(), picture_count_, *wheel_mvp, sizeof(PictureVertex)};
      w.kind = kMaskBlack;
      if (picture_.hide_hands) m.mvp = picture_.hands_depth, md.push_back(w);
      else m.no_depth = true;
      md.push_back(m);
      if (key_wheel) {
        w.inside = picture_.radius;
        w.no_depth = true;
        md.push_back(w);
        w = key_wheel_draw;
        w.kind = kMaskBlack;
        w.no_depth = true;
        md.push_back(w);
      }
    } else {
      md.push_back(m);
    }
    DrawTo(mask_rtv, mask_dsv, DXGI_FORMAT_R8_UNORM, md, width, height, zero);
    if (mask_rtv == mask_ms_rtv_[target].Get())
      ctx_->ResolveSubresource(mask_[target].Get(), 0, mask_ms_[target].Get(), 0, DXGI_FORMAT_R8_UNORM);
    Draw s{nullptr, 3, Mat4{}};
    s.kind = kSilhouette;
    s.edge_px = (std::max)(2.0f, height * 0.0035f);  // ~8 px при 2436 (Quest 3 през VD)
    s.mask = mask_srv_[target].Get();
    if (picture) silhouette_draw = s;
    else draws.push_back(s);
  }
  if (key_wheel) draws.push_back(key_wheel_draw);
  if (picture) {
    Draw w{picture_vb_.Get(), picture_count_, *wheel_mvp, sizeof(PictureVertex)};
    w.kind = kPicture;
    w.eye = eye;
    draws.push_back(w);
  }
  draws.insert(draws.end(), objects.begin(), objects.end());
  if (silhouette_draw.count) draws.push_back(silhouette_draw);
  if (hands && !silhouette) {
    Draw h{hand_vb_.Get(), hand_count_, *hands_vp, kHandStride};
    h.kind = hand_mode_ == 0 ? kKey : kHandFlat;  // силует без маска -> плосък в цвета на ръцете
    h.eye = eye;
    if (picture && picture_.hide_hands) h.mvp = picture_.hands_depth;
    else h.no_depth = true;
    draws.push_back(h);
  }
  border_draw.no_depth = true;
  if (border_draw.vb) draws.push_back(border_draw);
  if (helmet_srv_ && eye_tan) {
    Draw h{nullptr, 3, Mat4{}};
    h.kind = kHelmet;
    for (int i = 0; i < 4; ++i) h.tangents[i] = eye_tan[i];
    draws.push_back(h);
  }
  if (panel_srv_ && panel_ps_ && eye_tan) {  // overlay-ът: над всичко, и над каската
    Draw p{nullptr, 3, Mat4{}};
    p.kind = kPanel;
    for (int i = 0; i < 4; ++i) p.tangents[i] = eye_tan[i];
    draws.push_back(p);
  }
  if (use_msaa) {
    DrawTo(msaa_rtv_[target].Get(), msaa_dsv_[target].Get(), view_format_[target], draws, width, height, clear);
    ctx_->ResolveSubresource(textures_[target][image].Get(), 0, msaa_tex_[target].Get(), 0, view_format_[target]);
  } else {
    DrawTo(rtvs_[target][image].Get(), dsv_[target].Get(), view_format_[target], draws, width, height, clear);
  }
  // Играта отдолу, направо в изображението за runtime-а (без MSAA: пиксел в пиксел, не се размазва)
  if (game && game->texture) DrawGameUnder(rtvs_[target][image].Get(), *game, width, height);
}

bool D3D11Renderer::SetPanel(const HelmetImage* image) {
  panel_srv_.Reset();
  if (!image || !image->Valid()) return true;
  D3D11_TEXTURE2D_DESC d{};
  d.Width = image->width;
  d.Height = image->height;
  d.MipLevels = 1;
  d.ArraySize = 1;
  d.Format = DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
  d.SampleDesc.Count = 1;
  d.Usage = D3D11_USAGE_IMMUTABLE;
  d.BindFlags = D3D11_BIND_SHADER_RESOURCE;
  D3D11_SUBRESOURCE_DATA init{image->rgba.data(), image->width * 4, 0};
  ComPtr<ID3D11Texture2D> tex;
  if (FAILED(device_->CreateTexture2D(&d, &init, &tex)) ||
      FAILED(device_->CreateShaderResourceView(tex.Get(), nullptr, &panel_srv_))) {
    Log("overlay texture %ux%u failed", image->width, image->height);
    panel_srv_.Reset();
    return false;
  }
  panel_aspect_ = image->span_x > 0 ? image->span_y / image->span_x : 1.0f;
  return true;
}

void D3D11Renderer::SetPanelPlace(float center_x, float center_y, float half_width, float opacity) {
  panel_geom_[0] = half_width;
  panel_geom_[1] = half_width * panel_aspect_;
  panel_geom_[2] = center_x;
  panel_geom_[3] = center_y;
  panel_opacity_ = opacity;
}

bool D3D11Renderer::SetHelmet(const HelmetImage* image) {
  helmet_srv_.Reset();
  if (!image || !image->Valid()) return true;
  D3D11_TEXTURE2D_DESC d{};
  d.Width = image->width;
  d.Height = image->height;
  d.MipLevels = 1;
  d.ArraySize = 1;
  d.Format = DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;  // картината е в sRGB
  d.SampleDesc.Count = 1;
  d.Usage = D3D11_USAGE_IMMUTABLE;
  d.BindFlags = D3D11_BIND_SHADER_RESOURCE;
  D3D11_SUBRESOURCE_DATA init{image->rgba.data(), image->width * 4, 0};
  ComPtr<ID3D11Texture2D> tex;
  if (FAILED(device_->CreateTexture2D(&d, &init, &tex)) ||
      FAILED(device_->CreateShaderResourceView(tex.Get(), nullptr, &helmet_srv_))) {
    Log("helmet texture %ux%u failed", image->width, image->height);
    helmet_srv_.Reset();
    return false;
  }
  helmet_span_[0] = image->span_x;
  helmet_span_[1] = image->span_y;
  return true;
}

ID3D11ShaderResourceView* D3D11Renderer::GameSrv(const GameImage& game) {
  for (const SrvEntry& e : game_srvs_)
    if (e.texture == game.texture && e.format == game.format) return e.srv.Get();
  D3D11_TEXTURE2D_DESC td;
  game.texture->GetDesc(&td);
  if (td.SampleDesc.Count != 1) {
    Log("game image is MSAA (%u samples): cannot composite", td.SampleDesc.Count);
    return nullptr;
  }
  D3D11_SHADER_RESOURCE_VIEW_DESC vd{};
  vd.Format = game.format != DXGI_FORMAT_UNKNOWN ? game.format : td.Format;
  vd.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2DARRAY;
  vd.Texture2DArray.MipLevels = 1;
  vd.Texture2DArray.ArraySize = td.ArraySize;
  ComPtr<ID3D11ShaderResourceView> srv;
  HRESULT hr = device_->CreateShaderResourceView(game.texture, &vd, &srv);
  if (FAILED(hr)) {
    Log("game image SRV failed 0x%08lx (format %d, texture format %d)", static_cast<unsigned long>(hr),
        static_cast<int>(vd.Format), static_cast<int>(td.Format));
    return nullptr;
  }
  if (game_srvs_.size() > 16) game_srvs_.erase(game_srvs_.begin());  // играта е сменила swapchain-ите си
  game_srvs_.push_back({game.texture, game.format, srv});
  return srv.Get();
}

namespace {
// Форматът за четене и общият (typeless) формат на текстура с дълбочина
bool DepthFormats(DXGI_FORMAT f, DXGI_FORMAT* read, DXGI_FORMAT* family) {
  switch (f) {
    case DXGI_FORMAT_D32_FLOAT:
    case DXGI_FORMAT_R32_FLOAT:
    case DXGI_FORMAT_R32_TYPELESS: *read = DXGI_FORMAT_R32_FLOAT, *family = DXGI_FORMAT_R32_TYPELESS; return true;
    case DXGI_FORMAT_D24_UNORM_S8_UINT:
    case DXGI_FORMAT_R24G8_TYPELESS:
      *read = DXGI_FORMAT_R24_UNORM_X8_TYPELESS, *family = DXGI_FORMAT_R24G8_TYPELESS;
      return true;
    case DXGI_FORMAT_D32_FLOAT_S8X24_UINT:
    case DXGI_FORMAT_R32G8X24_TYPELESS:
      *read = DXGI_FORMAT_R32_FLOAT_X8X24_TYPELESS, *family = DXGI_FORMAT_R32G8X24_TYPELESS;
      return true;
    case DXGI_FORMAT_D16_UNORM:
    case DXGI_FORMAT_R16_TYPELESS: *read = DXGI_FORMAT_R16_UNORM, *family = DXGI_FORMAT_R16_TYPELESS; return true;
    default: return false;
  }
}
}  // namespace

bool D3D11Renderer::SetGameDepth(const GameDepth* depth) {
  depth_srv_ = nullptr;
  if (!depth) return true;
  if (!behind_ps_ || !depth->texture || depth->max_depth == depth->min_depth || !(depth->near_z > 0) || !(depth->far_z > 0))
    return false;
  depth_ = *depth;
  for (const SrvEntry& e : depth_srvs_)
    if (e.texture == depth->texture) {
      depth_srv_ = e.srv.Get();
      return true;
    }
  D3D11_TEXTURE2D_DESC td;
  depth->texture->GetDesc(&td);
  DXGI_FORMAT read, family;
  if (td.SampleDesc.Count != 1 || !DepthFormats(td.Format, &read, &family) || td.Format == depth_failed_) {
    if (td.Format != depth_failed_)
      Log("game depth cannot be read: format %d, %u samples", static_cast<int>(td.Format), td.SampleDesc.Count);
    depth_failed_ = td.Format;
    return false;
  }
  D3D11_SHADER_RESOURCE_VIEW_DESC vd{};
  vd.Format = read;
  vd.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2DARRAY;
  vd.Texture2DArray.MipLevels = 1;
  vd.Texture2DArray.ArraySize = td.ArraySize;
  if ((td.BindFlags & D3D11_BIND_SHADER_RESOURCE) && td.Format == family) {
    ComPtr<ID3D11ShaderResourceView> srv;
    if (SUCCEEDED(device_->CreateShaderResourceView(depth->texture, &vd, &srv))) {
      if (depth_srvs_.size() > 16) depth_srvs_.erase(depth_srvs_.begin());
      depth_srvs_.push_back({depth->texture, read, srv});
      depth_srv_ = srv.Get();
      return true;
    }
  }
  // не е за четене от шейдър: копие (само частта за това око; дълбочина се копира цяла)
  D3D11_TEXTURE2D_DESC have{};
  if (depth_copy_) depth_copy_->GetDesc(&have);
  if (!depth_copy_ || have.Width != td.Width || have.Height != td.Height || have.Format != family) {
    depth_copy_.Reset();
    depth_copy_srv_.Reset();
    D3D11_TEXTURE2D_DESC cd{};
    cd.Width = td.Width, cd.Height = td.Height;
    cd.MipLevels = cd.ArraySize = cd.SampleDesc.Count = 1;
    cd.Format = family;
    // копие на дълбочина се иска и от двете страни да е дълбочина
    cd.BindFlags = D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_DEPTH_STENCIL;
    vd.Texture2DArray.ArraySize = 1;
    if (FAILED(device_->CreateTexture2D(&cd, nullptr, &depth_copy_)) ||
        FAILED(device_->CreateShaderResourceView(depth_copy_.Get(), &vd, &depth_copy_srv_))) {
      Log("game depth copy failed (%ux%u, format %d)", td.Width, td.Height, static_cast<int>(td.Format));
      depth_copy_.Reset();
      depth_failed_ = td.Format;
      return false;
    }
  }
  ctx_->CopySubresourceRegion(depth_copy_.Get(), 0, 0, 0, 0, depth->texture,
                              D3D11CalcSubresource(0, depth->slice, td.MipLevels), nullptr);
  depth_.slice = 0;
  depth_srv_ = depth_copy_srv_.Get();
  return true;
}

void D3D11Renderer::DrawGameUnder(ID3D11RenderTargetView* rtv, const GameImage& game, int width, int height) {
  ID3D11ShaderResourceView* srv = GameSrv(game);
  if (!srv) return;
  D3D11_TEXTURE2D_DESC td;
  game.texture->GetDesc(&td);
  ComPtr<ID3DDeviceContextState> previous;
  if (state_) ctx1_->SwapDeviceContextState(state_.Get(), &previous);

  // Частта на играта в нашия изглед: NDC -> пиксели (y надолу)
  float x0 = (game.ndc[0] + 1) * 0.5f * width, x1 = (game.ndc[1] + 1) * 0.5f * width;
  float y0 = (1 - game.ndc[3]) * 0.5f * height, y1 = (1 - game.ndc[2]) * 0.5f * height;
  // Точно 1:1 в собствения размер на картината, центрирана на мястото си, на цели пиксели. Играта понякога рисува с
  // пиксел-два различно от мястото (свое закръгляне): разпределянето на разликата повтаряше/прескачаше колона ->
  // „невидима линия по средата“ и отместване с пиксел при движение. Сега мястото може да се размине с < 1 пиксел.
  float wv = static_cast<float>(game.width), hv = static_cast<float>(game.height);
  float xi = std::floor(0.5f * (x0 + x1 - wv) + 0.5f), yi = std::floor(0.5f * (y0 + y1 - hv) + 0.5f);
  D3D11_VIEWPORT vp{xi, yi, wv, hv, 0, 1};
  Constants c{};
  c.color[0] = 1.0f;  // мащаб 1 и началото на imageRect в пиксели
  c.color[1] = 1.0f;
  c.color[2] = static_cast<float>(game.x);
  c.color[3] = static_cast<float>(game.y);
  c.eye[0] = static_cast<float>(game.slice);
  c.eye[1] = xi;
  c.eye[2] = yi;
  ctx_->UpdateSubresource(cb_.Get(), 0, nullptr, &c, 0, 0);
  ctx_->OMSetRenderTargets(1, &rtv, nullptr);
  ctx_->OMSetBlendState(under_blend_.Get(), nullptr, 0xffffffff);
  ctx_->OMSetDepthStencilState(no_depth_.Get(), 0);
  ctx_->RSSetViewports(1, &vp);
  ctx_->RSSetState(raster_.Get());
  ctx_->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  ctx_->IASetInputLayout(nullptr);
  ID3D11Buffer* cb = cb_.Get();
  ctx_->VSSetConstantBuffers(0, 1, &cb);
  ctx_->PSSetConstantBuffers(0, 1, &cb);
  ctx_->VSSetShader(game_vs_.Get(), nullptr, 0);
  ctx_->PSSetShader(game_ps_.Get(), nullptr, 0);
  ID3D11SamplerState* smp = linear_clamp_.Get();
  ctx_->PSSetSamplers(0, 1, &smp);
  ctx_->PSSetShaderResources(1, 1, &srv);
  ctx_->Draw(3, 0);
  ID3D11ShaderResourceView* none = nullptr;
  ctx_->PSSetShaderResources(1, 1, &none);
  ctx_->OMSetRenderTargets(0, nullptr, nullptr);
  if (state_) ctx1_->SwapDeviceContextState(previous.Get(), nullptr);
}

void D3D11Renderer::DrawTo(ID3D11RenderTargetView* rtv, ID3D11DepthStencilView* dsv, DXGI_FORMAT format,
                           const std::vector<Draw>& draws, int width, int height, const float clear[4]) {
  ComPtr<ID3DDeviceContextState> previous;
  if (state_) ctx1_->SwapDeviceContextState(state_.Get(), &previous);

  ctx_->ClearRenderTargetView(rtv, clear);
  if (dsv) ctx_->ClearDepthStencilView(dsv, D3D11_CLEAR_DEPTH, 1.0f, 0);
  const bool srgb = IsSrgb(format);

  D3D11_VIEWPORT vp{0, 0, static_cast<float>(width), static_cast<float>(height), 0, 1};
  ctx_->OMSetRenderTargets(1, &rtv, dsv);
  ctx_->OMSetBlendState(nullptr, nullptr, 0xffffffff);
  ctx_->OMSetDepthStencilState(dsv ? depth_state_.Get() : nullptr, 0);
  ctx_->RSSetViewports(1, &vp);
  ctx_->RSSetState(raster_.Get());
  ctx_->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  ID3D11Buffer* cb = cb_.Get();
  ctx_->VSSetConstantBuffers(0, 1, &cb);
  ctx_->PSSetConstantBuffers(0, 1, &cb);  // цветът се чете в пиксел шейдъра
  for (const Draw& d : draws) {
    Constants c{d.mvp,
                {ShaderValueForByte(key_[0], srgb), ShaderValueForByte(key_[1], srgb),
                 ShaderValueForByte(key_[2], srgb), 1.0f},
                {d.eye.x, d.eye.y, d.eye.z, d.edge_px},
                {0, panel_opacity_, 0, 0}};
    if (d.kind == kHandFlat || d.kind == kSilhouette) {
      for (int i = 0; i < 3; ++i) c.color[i] = ShaderValueForByte(hand_rgb_[i], srgb);
      c.color[3] = hand_opacity_;
      if (d.kind == kHandFlat)  // PSMain връща цвета както е: premultiplied тук
        for (int i = 0; i < 3; ++i) c.color[i] *= hand_opacity_;
    }
    if (d.kind == kBlack || d.kind == kKeyEdge)
      for (int i = 0; i < 3; ++i) c.color[i] = ShaderValueForByte(border_rgb_[i], srgb);
    if (d.kind == kMaskWhite) c.color[0] = c.color[1] = c.color[2] = 1.0f;
    if (d.kind == kMaskBlack) c.color[0] = c.color[1] = c.color[2] = 0.0f;
    c.extra[2] = d.kind == kPicture ? picture_.radius : d.inside;
    c.extra[3] = srgb ? 1.0f : 0.0f;
    ctx_->UpdateSubresource(cb_.Get(), 0, nullptr, &c, 0, 0);
    if (d.kind == kHelmet || d.kind == kPanel) {
      const bool panel = d.kind == kPanel;
      for (int i = 0; i < 4; ++i) c.color[i] = d.tangents[i];
      c.eye[0] = panel ? panel_geom_[0] : helmet_span_[0];
      c.eye[1] = panel ? panel_geom_[1] : helmet_span_[1];
      c.eye[2] = panel ? panel_geom_[2] : 0.0f;
      c.eye[3] = panel ? panel_geom_[3] : 0.0f;
      ctx_->UpdateSubresource(cb_.Get(), 0, nullptr, &c, 0, 0);
      ctx_->OMSetBlendState(premult_blend_.Get(), nullptr, 0xffffffff);
      ctx_->OMSetDepthStencilState(no_depth_.Get(), 0);
      ctx_->IASetInputLayout(nullptr);
      ctx_->VSSetShader(helmet_vs_.Get(), nullptr, 0);
      ctx_->PSSetShader(panel ? panel_ps_.Get() : helmet_ps_.Get(), nullptr, 0);
      ID3D11SamplerState* smp = linear_clamp_.Get();
      ctx_->PSSetSamplers(0, 1, &smp);
      ID3D11ShaderResourceView* srv = panel ? panel_srv_.Get() : helmet_srv_.Get();
      ctx_->PSSetShaderResources(2, 1, &srv);
      ctx_->Draw(3, 0);
      ID3D11ShaderResourceView* none = nullptr;
      ctx_->PSSetShaderResources(2, 1, &none);
      ctx_->OMSetBlendState(nullptr, nullptr, 0xffffffff);
      ctx_->OMSetDepthStencilState(dsv ? depth_state_.Get() : nullptr, 0);
      continue;
    }
    if (d.kind == kKeyEdge) {
      // цял екран, плътно, без смесване и без дълбочина (воланът после се рисува върху нея)
      ctx_->OMSetDepthStencilState(no_depth_.Get(), 0);
      ctx_->IASetInputLayout(nullptr);
      ctx_->VSSetShader(full_vs_.Get(), nullptr, 0);
      ctx_->PSSetShader(edge_ps_.Get(), nullptr, 0);
      ID3D11ShaderResourceView* srv = d.mask;
      ctx_->PSSetShaderResources(0, 1, &srv);
      ctx_->Draw(3, 0);
      ID3D11ShaderResourceView* none = nullptr;
      ctx_->PSSetShaderResources(0, 1, &none);
      ctx_->OMSetDepthStencilState(dsv ? depth_state_.Get() : nullptr, 0);
      continue;
    }
    if (d.kind == kSilhouette) {
      // цял екран отгоре, без дълбочина, смесване premultiplied
      ctx_->OMSetBlendState(premult_blend_.Get(), nullptr, 0xffffffff);
      ctx_->OMSetDepthStencilState(no_depth_.Get(), 0);
      ctx_->IASetInputLayout(nullptr);
      ctx_->VSSetShader(full_vs_.Get(), nullptr, 0);
      ctx_->PSSetShader(sil_ps_.Get(), nullptr, 0);
      ID3D11ShaderResourceView* srv = d.mask;
      ctx_->PSSetShaderResources(0, 1, &srv);
      ctx_->Draw(3, 0);
      ID3D11ShaderResourceView* none = nullptr;
      ctx_->PSSetShaderResources(0, 1, &none);  // маската става RTV в следващото око/кадър
      ctx_->OMSetBlendState(nullptr, nullptr, 0xffffffff);
      ctx_->OMSetDepthStencilState(dsv ? depth_state_.Get() : nullptr, 0);
      continue;
    }
    ctx_->OMSetDepthStencilState(!dsv ? nullptr : d.no_depth ? no_depth_.Get() : depth_state_.Get(), 0);
    ctx_->IASetInputLayout(layout_.Get());  // само позицията (и при ръцете, където след нея има нормала)
    if (d.behind >= 0) {
      BehindConstants b{Mul(depth_.view_proj, object_world_[d.behind]),
                        {static_cast<float>(depth_.x), static_cast<float>(depth_.y), static_cast<float>(depth_.width),
                         static_cast<float>(depth_.height)},
                        {depth_.min_depth, 1.0f / (depth_.max_depth - depth_.min_depth), 1.0f / depth_.near_z,
                         1.0f / depth_.far_z},
                        {static_cast<float>(depth_.slice), kBehindSlackM, 0, 0}};
      ctx_->UpdateSubresource(behind_cb_.Get(), 0, nullptr, &b, 0, 0);
      ID3D11Buffer* bc = behind_cb_.Get();
      ctx_->VSSetConstantBuffers(1, 1, &bc);
      ctx_->PSSetConstantBuffers(1, 1, &bc);
      ctx_->PSSetShaderResources(3, 1, &depth_srv_);
      ctx_->VSSetShader(behind_vs_.Get(), nullptr, 0);
      ctx_->PSSetShader(behind_ps_.Get(), nullptr, 0);
    } else if (d.kind == kPicture) {
      ctx_->UpdateSubresource(picture_cb_.Get(), 0, nullptr, &picture_.model, 0, 0);
      ID3D11Buffer* wc = picture_cb_.Get();
      ctx_->VSSetConstantBuffers(2, 1, &wc);
      ctx_->IASetInputLayout(picture_layout_.Get());
      ctx_->VSSetShader(picture_vs_.Get(), nullptr, 0);
      ctx_->PSSetShader(picture_ps_.Get(), nullptr, 0);
    } else if (d.inside > 0) {
      ctx_->VSSetShader(inside_vs_.Get(), nullptr, 0);
      ctx_->PSSetShader(inside_ps_.Get(), nullptr, 0);
    } else {
      ctx_->VSSetShader(vs_.Get(), nullptr, 0);
      ctx_->PSSetShader(ps_.Get(), nullptr, 0);
    }
    UINT stride = d.stride, offset = 0;
    ctx_->IASetVertexBuffers(0, 1, &d.vb, &stride, &offset);
    ctx_->Draw(d.count, 0);
    if (d.behind >= 0) {  // играта пак ще рисува в нея
      ID3D11ShaderResourceView* none = nullptr;
      ctx_->PSSetShaderResources(3, 1, &none);
    }
  }
  ctx_->OMSetRenderTargets(0, nullptr, nullptr);

  if (state_) ctx1_->SwapDeviceContextState(previous.Get(), nullptr);
}

void D3D11Renderer::BeginGpuTimer() {
  timing_ = false;
  PollGpuTimers();
  GpuTimer& t = timers_[timer_next_];
  if (t.pending) return;  // GPU-то още не е стигнало до заявката отпреди kTimers кадъра: този кадър без мерене
  if (!t.disjoint) {
    D3D11_QUERY_DESC dj{D3D11_QUERY_TIMESTAMP_DISJOINT, 0}, ts{D3D11_QUERY_TIMESTAMP, 0};
    if (FAILED(device_->CreateQuery(&dj, &t.disjoint)) || FAILED(device_->CreateQuery(&ts, &t.start)) ||
        FAILED(device_->CreateQuery(&ts, &t.end))) {
      t.disjoint.Reset();
      return;
    }
  }
  ctx_->Begin(t.disjoint.Get());
  ctx_->End(t.start.Get());
  timing_ = true;
}

void D3D11Renderer::EndGpuTimer() {
  if (!timing_) return;
  GpuTimer& t = timers_[timer_next_];
  ctx_->End(t.end.Get());
  ctx_->End(t.disjoint.Get());
  t.pending = true;
  timer_next_ = (timer_next_ + 1) % kTimers;
  timing_ = false;
}

void D3D11Renderer::PollGpuTimers() {
  for (GpuTimer& t : timers_) {
    if (!t.pending) continue;
    D3D11_QUERY_DATA_TIMESTAMP_DISJOINT dj;
    if (ctx_->GetData(t.disjoint.Get(), &dj, sizeof(dj), D3D11_ASYNC_GETDATA_DONOTFLUSH) != S_OK) continue;
    UINT64 a = 0, b = 0;
    if (ctx_->GetData(t.start.Get(), &a, sizeof(a), D3D11_ASYNC_GETDATA_DONOTFLUSH) != S_OK ||
        ctx_->GetData(t.end.Get(), &b, sizeof(b), D3D11_ASYNC_GETDATA_DONOTFLUSH) != S_OK)
      continue;
    t.pending = false;
    if (dj.Disjoint || dj.Frequency == 0 || b < a) continue;
    double ms = static_cast<double>(b - a) * 1000.0 / static_cast<double>(dj.Frequency);
    gpu_sum_ms_ += ms;
    gpu_max_ms_ = (std::max)(gpu_max_ms_, ms);
    ++gpu_frames_;
  }
}

void D3D11Renderer::TakeGpuStats(double* avg_ms, double* max_ms, int* frames) {
  PollGpuTimers();
  *frames = gpu_frames_;
  *avg_ms = gpu_frames_ ? gpu_sum_ms_ / gpu_frames_ : 0;
  *max_ms = gpu_max_ms_;
  gpu_sum_ms_ = gpu_max_ms_ = 0;
  gpu_frames_ = 0;
}

bool D3D11Renderer::ReadPixel(int target, uint32_t image, int x, int y, uint8_t rgba[4]) {
  if (image >= textures_[target].size()) return false;
  return ReadTexturePixel(textures_[target][image].Get(), x, y, rgba);
}

bool D3D11Renderer::ReadTexturePixel(ID3D11Texture2D* tex, int x, int y, uint8_t rgba[4]) {
  D3D11_TEXTURE2D_DESC d;
  tex->GetDesc(&d);
  if (x < 0 || y < 0 || x >= static_cast<int>(d.Width) || y >= static_cast<int>(d.Height)) return false;
  D3D11_TEXTURE2D_DESC sd{};
  sd.Width = 1;
  sd.Height = 1;
  sd.MipLevels = 1;
  sd.ArraySize = 1;
  sd.Format = d.Format;
  sd.SampleDesc.Count = 1;
  sd.Usage = D3D11_USAGE_STAGING;
  sd.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
  ComPtr<ID3D11Texture2D> staging;
  HRESULT hr = device_->CreateTexture2D(&sd, nullptr, &staging);
  if (FAILED(hr)) {
    Log("ReadPixel: staging texture failed 0x%08lx", static_cast<unsigned long>(hr));
    return false;
  }
  D3D11_BOX box{static_cast<UINT>(x), static_cast<UINT>(y), 0, static_cast<UINT>(x) + 1, static_cast<UINT>(y) + 1, 1};
  ctx_->CopySubresourceRegion(staging.Get(), 0, 0, 0, 0, tex, 0, &box);
  D3D11_MAPPED_SUBRESOURCE m;
  hr = ctx_->Map(staging.Get(), 0, D3D11_MAP_READ, 0, &m);
  if (FAILED(hr)) {
    Log("ReadPixel: Map failed 0x%08lx", static_cast<unsigned long>(hr));
    return false;
  }
  std::memcpy(rgba, m.pData, 4);
  ctx_->Unmap(staging.Get(), 0);
  return true;
}

void D3D11Renderer::SelfTest(DXGI_FORMAT view_format) {
  // Собствена текстура като тези на VDXR (typeless + view във формата на swapchain-а) и собствена геометрия
  // (квадрат в NDC [-0.5, 0.5], независимо от модела на волана): центърът (32, 32) е ключ, ъгълът (2, 2) е фонът.
  D3D11_TEXTURE2D_DESC td{};
  td.Width = 64;
  td.Height = 64;
  td.MipLevels = 1;
  td.ArraySize = 1;
  td.Format = DXGI_FORMAT_R8G8B8A8_TYPELESS;
  td.SampleDesc.Count = 1;
  td.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
  ComPtr<ID3D11Texture2D> tex;
  ComPtr<ID3D11RenderTargetView> rtv;
  D3D11_RENDER_TARGET_VIEW_DESC rd{};
  rd.Format = view_format == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB  ? DXGI_FORMAT_R8G8B8A8_UNORM_SRGB
              : view_format == DXGI_FORMAT_B8G8R8A8_UNORM ? DXGI_FORMAT_R8G8B8A8_UNORM
                                                          : view_format;
  rd.ViewDimension = D3D11_RTV_DIMENSION_TEXTURE2D;
  if (FAILED(device_->CreateTexture2D(&td, nullptr, &tex)) ||
      FAILED(device_->CreateRenderTargetView(tex.Get(), &rd, &rtv))) {
    Log("self-test: cannot create texture");
    return;
  }
  std::vector<Vec3> square;
  AppendQuad(square, 0, 0, 1.0f, 1.0f);
  D3D11_BUFFER_DESC vbd{};
  vbd.ByteWidth = static_cast<UINT>(square.size() * sizeof(Vec3));
  vbd.Usage = D3D11_USAGE_IMMUTABLE;
  vbd.BindFlags = D3D11_BIND_VERTEX_BUFFER;
  D3D11_SUBRESOURCE_DATA init{square.data(), 0, 0};
  ComPtr<ID3D11Buffer> vb;
  if (FAILED(device_->CreateBuffer(&vbd, &init, &vb))) {
    Log("self-test: cannot create vertex buffer");
    return;
  }
  Mat4 identity{{{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}, {0, 0, 0, 1}}};
  const float green[4] = {0, 1, 0, 1};
  DrawTo(rtv.Get(), nullptr, rd.Format, {{vb.Get(), static_cast<UINT>(square.size()), identity}}, 64, 64, green);
  uint8_t shape[4] = {}, corner[4] = {};
  bool ok1 = ReadTexturePixel(tex.Get(), 32, 32, shape);
  bool ok2 = ReadTexturePixel(tex.Get(), 2, 2, corner);
  Log("self-test (own texture): shape pixel %s(%u, %u, %u, %u), corner %s(%u, %u, %u, %u); "
      "expected key color / (0,255,0,255)",
      ok1 ? "" : "UNREADABLE ", shape[0], shape[1], shape[2], shape[3], ok2 ? "" : "UNREADABLE ", corner[0],
      corner[1], corner[2], corner[3]);
}

}  // namespace pracing
