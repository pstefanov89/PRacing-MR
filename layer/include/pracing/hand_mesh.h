// Меш на ръка от 26-те стави на XR_EXT_hand_tracking, в цвета на ключа: на мястото му VD показва пасстру, т.е.
// истинската ръка. Не са кръгчета: всяка кост е пресечен конус между сферите на ставите (радиусът е този, който дава
// runtime-ът за всяка става), а дланта е плътна плоча между китката, палеца и кокалчетата. В цвета на ключа значение
// има само силуетът; сегментите (по подразбиране 16) правят ръба гладък. Силуетът като на Quest (kHandSilhouette)
// ползва същия меш като маска. AppendHand може да даде и нормали (за осветяване; осветените ръце от v0.4 са махнати).
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp. Индексите са като XrHandJointEXT.
#pragma once
#include "pracing/ini.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>
#include <vector>

#include "pracing/xr_math.h"

namespace pracing {

constexpr int kHandJoints = 26;  // XR_HAND_JOINT_COUNT_EXT
enum HandJoint {
  kPalm = 0,
  kWrist = 1,
  kThumbMetacarpal = 2,
  kThumbProximal = 3,
  kThumbDistal = 4,
  kThumbTip = 5,
  kIndexMetacarpal = 6,  // показалец 6..10, среден 11..15, безименен 16..20, кутре 21..25
  kIndexProximal = 7,
  kMiddleProximal = 12,
  kRingProximal = 17,
  kLittleMetacarpal = 21,
  kLittleProximal = 22,
};

struct JointSample {
  Vec3 p{0, 0, 0};
  float radius = 0;  // м, от runtime-а
  bool valid = false;
};

struct HandStyle {
  float margin_m = 0.004f;  // добавка към всеки радиус (kMin..kMaxHandMarginM; под 0 = по-тънки): закъснението
  int segments = 16;        // по обиколката на костите; повече = по-гладък ръб
  // kHandPassthrough: цветът на ключа (VD показва истинските ръце от камерата);
  // kHandSilhouette: силует като ръцете на Quest: прозрачна вътрешност (opacity) и плътен светъл външен ръб.
  int mode = 0;
  int color[3] = {210, 214, 222};
  float opacity = 0.3f;  // kMinHandOpacity..kMaxHandOpacity, във вътрешността на ръката; ръбът е плътен
  // Колко време ръката остава на последното си място, след като очилата я изгубят (с ръкавици се губи често за
  // 40-300 ms и иначе мига). 0 = изчезва веднага.
  int hold_ms = 300;
  // 16.12: дължина на пръстите (м): върхът на всеки пръст се мести по последната кост (<0 = по-къси). Изрезката
  // стърчеше пред истинските пръсти (сферата на върха + запасът; потребителят: „прекалено дълги“).
  float finger_m = 0.0f;
  // 24.12: ръкавици (експериментално): изгубена ръка, която държи волана, остава на него и завива с него
  // (glove_hold.h). Само при истинските ръце.
  bool gloves = false;
  // 30.12: целите ръце до раменете (експериментално, arms.h). Включва се при старта на играта.
  bool arms = false;
  float arm_margin_m = 0.005f;  // добавка към полуширината на ръката: ръкав; под 0 = по-тънка
};
constexpr float kMinArmMarginM = -0.015f, kMaxArmMarginM = 0.040f;
constexpr float kMinFingerM = -0.020f, kMaxFingerM = 0.010f;
constexpr float kMinFingerBoneM = 0.002f;  // последната кост не става по-къса от това
constexpr int kMaxHandHoldMs = 2000;
enum HandMode { kHandPassthrough = 0, kHandSilhouette = 1 };
// Вътрешността на силуета: над 0.7 ръката става просто бяла (така излезе в очилата при 1.0), ръбът не личи.
constexpr float kMinHandOpacity = 0.1f, kMaxHandOpacity = 0.7f;
// 04.12: запасът може и в минус (потребителят: „да свия, ако е нужно“); костта не става по-тънка от kMinHandRadiusM
constexpr float kMinHandMarginM = -0.010f, kMaxHandMarginM = 0.030f, kMinHandRadiusM = 0.002f;
inline const char* HandModeName(int m) { return m == kHandSilhouette ? "silhouette" : "passthrough"; }

// Файл %LOCALAPPDATA%\PRacing-MR\hands.ini (пише го Studio или overlay-ът в играта):
//   [hands]
//   margin_mm = 4.0
//   mode = passthrough        (или silhouette)
//   color = 210 214 222
//   opacity = 0.30
//   hold_ms = 300
//   finger_mm = -4.0
//   gloves = 0
//   arms = 0
//   arm_margin_mm = 5.0
inline std::string FormatHandStyle(const HandStyle& s) {
  char buf[300];
  std::snprintf(buf, sizeof(buf),
                "margin_mm %.1f\nmode %s\ncolor %d %d %d\nopacity %.2f\nhold_ms %d\nfinger_mm %.1f\n"
                "gloves %d\narms %d\narm_margin_mm %.1f\n",
                s.margin_m * 1000.0f, HandModeName(s.mode), s.color[0], s.color[1], s.color[2], s.opacity,
                s.hold_ms, s.finger_m * 1000.0f + 0.0f, s.gloves ? 1 : 0, s.arms ? 1 : 0,
                s.arm_margin_m * 1000.0f + 0.0f);
  return IniText("hands", buf);
}

// Непознатите ключове се пропускат; липсваща или счупена стойност = целият файл е невалиден (out не се пипа).
inline bool ParseHandStyle(const std::string& text, HandStyle* out) {
  std::string lines, line;
  if (!IniLines(text, "hands", &lines)) return false;
  std::istringstream in(lines);
  HandStyle s = *out;
  while (std::getline(in, line)) {
    std::istringstream l(line);
    std::string key;
    if (!(l >> key)) continue;
    if (key == "mode") {
      std::string m;
      if (!(l >> m)) return false;
      if (m == "passthrough") s.mode = kHandPassthrough;
      else if (m == "silhouette") s.mode = kHandSilhouette;
      else return false;
    } else if (key == "color") {
      int c[3];
      if (!(l >> c[0] >> c[1] >> c[2])) return false;
      for (int i = 0; i < 3; ++i) s.color[i] = std::clamp(c[i], 0, 255);
    } else {
      float v = 0;
      if (!(l >> v)) return false;
      if (key == "margin_mm") s.margin_m = std::clamp(v / 1000.0f, kMinHandMarginM, kMaxHandMarginM);
      if (key == "opacity") s.opacity = std::clamp(v, kMinHandOpacity, kMaxHandOpacity);
      if (key == "finger_mm") s.finger_m = std::clamp(v / 1000.0f, kMinFingerM, kMaxFingerM);
      if (key == "gloves") s.gloves = v != 0;
      if (key == "arms") s.arms = v != 0;
      if (key == "arm_margin_mm") s.arm_margin_m = std::clamp(v / 1000.0f, kMinArmMarginM, kMaxArmMarginM);
      if (key == "hold_ms") s.hold_ms = std::clamp(static_cast<int>(std::lround(v)), 0, kMaxHandHoldMs);
    }
  }
  *out = s;
  return true;
}

namespace hand_detail {

inline float Dot(Vec3 a, Vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline float Length(Vec3 v) { return std::sqrt(Dot(v, v)); }
inline Vec3 Normalize(Vec3 v) {
  float l = Length(v);
  return l > 1e-9f ? Scale(v, 1.0f / l) : Vec3{0, 0, 1};
}
// Две единични оси, перпендикулярни на d.
inline void Basis(Vec3 d, Vec3* u, Vec3* v) {
  Vec3 helper = std::fabs(d.y) < 0.9f ? Vec3{0, 1, 0} : Vec3{1, 0, 0};
  *u = Normalize(Cross(d, helper));
  *v = Cross(d, *u);
}

// Триъгълници и (по избор) нормала за всеки връх, за осветените виртуални ръце.
struct Out {
  std::vector<Vec3>& t;
  std::vector<Vec3>* n;
  void Tri(Vec3 a, Vec3 b, Vec3 c, Vec3 na, Vec3 nb, Vec3 nc) {
    t.insert(t.end(), {a, b, c});
    if (n) n->insert(n->end(), {na, nb, nc});
  }
};

inline void Sphere(Out& o, Vec3 c, float r, int segments) {
  const float kPi = 3.14159265358979f;
  int stacks = std::max(4, segments / 2);
  for (int i = 0; i < stacks; ++i) {
    float t0 = kPi * i / stacks, t1 = kPi * (i + 1) / stacks;
    for (int j = 0; j < segments; ++j) {
      float p0 = 2 * kPi * j / segments, p1 = 2 * kPi * (j + 1) / segments;
      auto dir = [&](float th, float ph) {
        return Vec3{std::sin(th) * std::cos(ph), std::cos(th), std::sin(th) * std::sin(ph)};
      };
      Vec3 na = dir(t0, p0), nb = dir(t0, p1), nd = dir(t1, p0), ne = dir(t1, p1);
      Vec3 a = Add(c, Scale(na, r)), b = Add(c, Scale(nb, r)), d = Add(c, Scale(nd, r)), e = Add(c, Scale(ne, r));
      if (i > 0) o.Tri(a, b, e, na, nb, ne);
      if (i < stacks - 1) o.Tri(a, e, d, na, ne, nd);
    }
  }
}

// Пресечен конус между две сфери (страничната повърхност; краищата се покриват от сферите).
inline void Frustum(Out& o, Vec3 a, float ra, Vec3 b, float rb, int segments) {
  Vec3 d = Sub(b, a);
  float len = Length(d);
  if (len < 1e-5f) return;
  Vec3 axis = Scale(d, 1.0f / len);
  Vec3 u, v;
  Basis(axis, &u, &v);
  const float kTwoPi = 6.28318530718f;
  const float slope = (ra - rb) / len;  // нормалата на конуса е наклонена към по-тънкия край
  for (int j = 0; j < segments; ++j) {
    float p0 = kTwoPi * j / segments, p1 = kTwoPi * (j + 1) / segments;
    Vec3 o0 = Add(Scale(u, std::cos(p0)), Scale(v, std::sin(p0)));
    Vec3 o1 = Add(Scale(u, std::cos(p1)), Scale(v, std::sin(p1)));
    Vec3 n0 = Normalize(Add(o0, Scale(axis, slope))), n1 = Normalize(Add(o1, Scale(axis, slope)));
    Vec3 a0 = Add(a, Scale(o0, ra)), a1 = Add(a, Scale(o1, ra));
    Vec3 b0 = Add(b, Scale(o0, rb)), b1 = Add(b, Scale(o1, rb));
    o.Tri(a0, a1, b1, n0, n1, n1);
    o.Tri(a0, b1, b0, n0, n1, n0);
  }
}

}  // namespace hand_detail

// Добавя триъгълниците на една ръка (в пространството на ставите, обикновено STAGE). Без валидна китка: нищо.
// normals (по избор) получава нормала за всеки връх, успоредно на tris. Връща броя добавени триъгълника.
inline size_t AppendHand(std::vector<Vec3>& tris, const JointSample (&in)[kHandJoints], const HandStyle& style,
                         std::vector<Vec3>* normals = nullptr) {
  using namespace hand_detail;
  if (!in[kWrist].valid) return 0;
  JointSample j[kHandJoints];
  std::copy(in, in + kHandJoints, j);
  if (style.finger_m != 0.0f) {  // дължина на пръстите: върхът по посоката на последната кост
    const int tips[] = {kThumbTip, kThumbTip + 5, kThumbTip + 10, kThumbTip + 15, kThumbTip + 20};
    for (int tip : tips) {
      if (!j[tip].valid || !j[tip - 1].valid) continue;
      Vec3 d = Sub(j[tip].p, j[tip - 1].p);
      float len = Length(d);
      if (len < 1e-6f) continue;
      float want = std::max(len + style.finger_m, kMinFingerBoneM);
      j[tip].p = Add(j[tip - 1].p, Scale(d, want / len));
    }
  }
  const size_t start = tris.size();
  Out out{tris, normals};
  const int seg = std::max(6, style.segments);
  auto r = [&](int i) { return std::max(std::max(j[i].radius, 0.002f) + style.margin_m, kMinHandRadiusM); };

  // Кости: от китката до основата на всеки пръст и по пръстите до върха
  auto bone = [&](int a, int b) {
    if (j[a].valid && j[b].valid) Frustum(out, j[a].p, r(a), j[b].p, r(b), seg);
  };
  bone(kWrist, kThumbMetacarpal);
  for (int i = kThumbMetacarpal; i < kThumbTip; ++i) bone(i, i + 1);
  for (int base = kIndexMetacarpal; base < kHandJoints; base += 5) {
    bone(kWrist, base);
    for (int i = base; i < base + 4; ++i) bone(i, i + 1);
  }
  // Ръбът на дланта: кокалчетата едно до друго и палецът към показалеца (кожата между тях)
  bone(kIndexProximal, kMiddleProximal);
  bone(kMiddleProximal, kRingProximal);
  bone(kRingProximal, kLittleProximal);
  bone(kThumbProximal, kIndexProximal);
  for (int i = kWrist; i < kHandJoints; ++i)
    if (j[i].valid) Sphere(out, j[i].p, r(i), seg);

  // Дланта: плоча по контура китка -> палец -> кокалчета -> кутре, дебела колкото по-тънката част на ръба
  const int outline[] = {kWrist,          kThumbMetacarpal, kThumbProximal,  kIndexProximal,
                         kMiddleProximal, kRingProximal,    kLittleProximal, kLittleMetacarpal};
  constexpr int kN = sizeof(outline) / sizeof(outline[0]);
  bool palm_ok = true;
  Vec3 center{0, 0, 0};
  float min_r = 1.0f;
  for (int i : outline) {
    palm_ok &= j[i].valid;
    center = Add(center, j[i].p);
    min_r = std::min(min_r, r(i));
  }
  if (palm_ok) {
    center = Scale(center, 1.0f / kN);
    Vec3 n = Normalize(Cross(Sub(j[kIndexProximal].p, j[kWrist].p), Sub(j[kLittleProximal].p, j[kWrist].p)));
    Vec3 up = Scale(n, min_r * 0.9f);  // под радиуса на ръба, за да не стърчи
    Vec3 down = Scale(n, -1.0f);
    for (int k = 0; k < kN; ++k) {
      Vec3 a = j[outline[k]].p, b = j[outline[(k + 1) % kN]].p;
      Vec3 at = Add(a, up), ab = Sub(a, up), bt = Add(b, up), bb = Sub(b, up);
      // страната гледа навън от центъра (контурът може да е в двете посоки според ръката)
      Vec3 side = Normalize(Cross(Sub(b, a), n));
      if (Dot(side, Sub(a, center)) < 0) side = Scale(side, -1.0f);
      out.Tri(Add(center, up), at, bt, n, n, n);
      out.Tri(Sub(center, up), bb, ab, down, down, down);
      out.Tri(at, ab, bb, side, side, side);
      out.Tri(at, bb, bt, side, side, side);
    }
  }
  return (tris.size() - start) / 3;
}

// Разперена ръка в равнината XY с пръсти нагоре (+Y), центърът на дланта в c. За тестове и тестовия стенд.
// Размерите са като на средна ръка; между пръстите на нивото на последната става има ~3 см между осите.
inline void MakeTestHand(Vec3 c, bool right, JointSample (&j)[kHandJoints]) {
  const float sx = right ? 1.0f : -1.0f;
  auto set = [&](int i, float x, float y, float radius) { j[i] = {{c.x + sx * x, c.y + y, c.z}, radius, true}; };
  set(kPalm, 0, 0, 0.020f);
  set(kWrist, 0, -0.045f, 0.015f);
  set(kThumbMetacarpal, -0.025f, -0.035f, 0.011f);
  set(kThumbProximal, -0.045f, -0.010f, 0.010f);
  set(kThumbDistal, -0.062f, 0.012f, 0.009f);
  set(kThumbTip, -0.075f, 0.030f, 0.007f);
  const float base_x[4] = {-0.024f, -0.008f, 0.008f, 0.024f};
  const float angle_deg[4] = {-20, -6, 8, 22};
  const float lengths[3] = {0.040f, 0.025f, 0.022f};
  const float radii[5] = {0.010f, 0.009f, 0.008f, 0.007f, 0.006f};
  for (int f = 0; f < 4; ++f) {
    int base = kIndexMetacarpal + 5 * f;
    float s = std::sin(angle_deg[f] * 0.0174532925f), co = std::cos(angle_deg[f] * 0.0174532925f);
    set(base, base_x[f] * 0.6f, -0.030f, radii[0]);
    float x = base_x[f], y = 0.040f;
    set(base + 1, x, y, radii[1]);
    for (int k = 0; k < 3; ++k) {
      x += s * lengths[k];
      y += co * lengths[k];
      set(base + 2 + k, x, y, radii[2 + k]);
    }
  }
}

}  // namespace pracing
