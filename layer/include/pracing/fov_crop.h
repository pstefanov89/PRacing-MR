// Намалено поле на играта, направено от слоя (вместо FOV Tangent във Virtual Desktop).
// Слоят казва на играта, че полето е по-малко и че резолюцията е по-малка в същата пропорция (същата плътност на
// пикселите). Играта рендира по-малко -> пести GPU. Картината на играта се рисува в нашия слой с пълното поле
// (VDXR не спазва полето в слоя на играта), около нея е рамка в избран цвят или каската (helmet.h).
// Два начина, могат и заедно:
//   - множители на тангентите по хоризонтала и вертикала (horizontal / vertical);
//   - прозорец (window): тангенти наляво/надясно/нагоре/надолу спрямо напред, напр. отворът на каската; всяка
//     страна поотделно (полето на Quest е несиметрично: към носа е по-тясно).
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp. Огледало на настройките: studio/pracing_mr/fov.py.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <sstream>
#include <string>

#include "pracing/xr_math.h"

namespace pracing {

constexpr float kMinFovCrop = 0.2f;  // до 20% от тангента (по желание на потребителя: и под 50%)

struct FovCrop {
  // 27.11: хоризонталът е на две, като вертикала: навън (към ухото) и навътре (към носа; там очите се застъпват)
  float outer = 1.0f;       // множител на тангента навън; 1 = без промяна
  float inner = 1.0f;       // множител на тангента навътре
  float up = 1.0f;          // множител на тангентите нагоре
  float down = 1.0f;        // множител на тангентите надолу (отделно от up: несиметрично, като каската)
  int border[3] = {0, 0, 0};  // цвят на рамката около картината на играта (сменя се на живо)
  // Прозорец: тангенти наляво, надясно, нагоре, надолу (положителни, спрямо напред); всички > 0 = включен.
  float window[4] = {0, 0, 0, 0};
  bool WindowActive() const { return window[0] > 0 && window[1] > 0 && window[2] > 0 && window[3] > 0; }
  bool Active() const { return outer < 0.999f || inner < 0.999f || up < 0.999f || down < 0.999f || WindowActive(); }
};

// Ъгъл с тангент, умножен по k (ъглите в OpenXR са със знак: ляво и долу са отрицателни).
inline float ScaleTangent(float angle, float k) { return std::atan(std::tan(angle) * k); }

// eye: 0 = лявото око (навън е вляво), 1 = дясното (навън е вдясно).
inline Fov CropFov(const Fov& f, const FovCrop& c, int eye = 0) {
  float kl = eye == 0 ? c.outer : c.inner, kr = eye == 0 ? c.inner : c.outer;
  Fov r{ScaleTangent(f.left, kl), ScaleTangent(f.right, kr), ScaleTangent(f.up, c.up), ScaleTangent(f.down, c.down)};
  if (c.WindowActive()) {
    Fov w{std::max(r.left, -std::atan(c.window[0])), std::min(r.right, std::atan(c.window[1])),
          std::min(r.up, std::atan(c.window[2])), std::max(r.down, -std::atan(c.window[3]))};
    if (w.left < w.right && w.down < w.up) r = w;  // прозорецът не се пресича с окото: без него
  }
  return r;
}

// Колко пъти по-тясно (в тангенти, т.е. и в пиксели при същата плътност) е изрязаното поле по x и по y.
inline void CropRatio(const Fov& display, const Fov& cropped, float* rx, float* ry) {
  auto span = [](float a, float b) { return std::tan(b) - std::tan(a); };
  float wx = span(display.left, display.right), wy = span(display.down, display.up);
  *rx = wx > 1e-6f ? span(cropped.left, cropped.right) / wx : 1.0f;
  *ry = wy > 1e-6f ? span(cropped.down, cropped.up) / wy : 1.0f;
}

// Препоръчаната резолюция за намаленото поле: широчината на образа в тангенти пада точно k пъти, значи и пикселите
// (същата плътност). Поне 16 и не повече от max (ограничението на runtime-а).
inline uint32_t CropSize(uint32_t size, float k, uint32_t max_size) {
  long v = std::lround(static_cast<double>(size) * k);
  v = std::max(16L, v);
  return static_cast<uint32_t>(std::min<long>(v, static_cast<long>(max_size)));
}

// Файл %LOCALAPPDATA%\PRacing-MR\fov.txt (пише го Studio; полето се чете при старта на играта, цветът на живо):
//   pracing-fov 1
//   outer 0.75                         (навън; старото „horizontal“ = навън и навътре)
//   inner 0.90                         (навътре)
//   up 0.70
//   down 0.55
//   border 0 0 0                       (цвят на рамката, R G B)
//   window 0.000 0.000 0.000 0.000     (прозорец в тангенти: ляво, дясно, горе, долу; 0 = без)
inline std::string FormatFovCrop(const FovCrop& c) {
  char buf[220];
  std::snprintf(buf, sizeof(buf),
                "pracing-fov 1\nouter %.3f\ninner %.3f\nup %.3f\ndown %.3f\nborder %d %d %d\nwindow %.3f %.3f %.3f "
                "%.3f\n",
                c.outer, c.inner, c.up, c.down, c.border[0], c.border[1], c.border[2], c.window[0], c.window[1],
                c.window[2], c.window[3]);
  return buf;
}

// Ред по ред (border и window имат по няколко стойности). Непознатите ключове се пропускат; счупена стойност =
// невалиден файл (out не се пипа).
inline bool ParseFovCrop(const std::string& text, FovCrop* out) {
  std::istringstream in(text);
  std::string line, magic;
  int version = 0;
  if (!std::getline(in, line)) return false;
  std::istringstream head(line);
  if (!(head >> magic >> version) || magic != "pracing-fov" || version != 1) return false;
  FovCrop c = *out;
  while (std::getline(in, line)) {
    std::istringstream l(line);
    std::string key;
    if (!(l >> key)) continue;
    if (key == "border") {
      int rgb[3];
      if (!(l >> rgb[0] >> rgb[1] >> rgb[2])) return false;
      for (int k = 0; k < 3; ++k) c.border[k] = std::clamp(rgb[k], 0, 255);
      continue;
    }
    if (key == "window") {
      float w[4];
      if (!(l >> w[0] >> w[1] >> w[2] >> w[3])) return false;
      for (int k = 0; k < 4; ++k) c.window[k] = std::clamp(w[k], 0.0f, 20.0f);
      continue;
    }
    float v = 0;
    if (!(l >> v)) return false;
    v = std::clamp(v, kMinFovCrop, 1.0f);
    if (key == "horizontal") c.outer = c.inner = v;  // стар файл (до 27.11): еднакво навън и навътре
    if (key == "outer") c.outer = v;
    if (key == "inner") c.inner = v;
    if (key == "vertical") c.up = c.down = v;  // стар файл (до v0.9.2): еднакво нагоре и надолу
    if (key == "up") c.up = v;
    if (key == "down") c.down = v;
  }
  *out = c;
  return true;
}

// Полето на очите от предишното пускане: резолюцията се избира, преди runtime-ът да каже полето.
// Файл %LOCALAPPDATA%\PRacing-MR\display_fov.txt, пише го слоят; ъглите са в радиани (като XrFovf), плюс
// пълната резолюция на око (Studio показва от нея колко пиксела ще рисува играта).
struct DisplayFov {
  Fov eyes[2] = {};
  uint32_t width = 0, height = 0;  // препоръчаната (пълна) резолюция на око; 0 = не се знае (файл до v0.9.4)
  bool valid = false;
};

inline std::string FormatDisplayFov(const DisplayFov& d) {
  char buf[260];
  std::snprintf(buf, sizeof(buf),
                "pracing-display 1\nleft %.6f %.6f %.6f %.6f\nright %.6f %.6f %.6f %.6f\nsize %u %u\n",
                d.eyes[0].left, d.eyes[0].right, d.eyes[0].up, d.eyes[0].down, d.eyes[1].left, d.eyes[1].right,
                d.eyes[1].up, d.eyes[1].down, d.width, d.height);
  return buf;
}

inline bool ParseDisplayFov(const std::string& text, DisplayFov* out) {
  std::istringstream in(text);
  std::string magic, eye, key;
  int version = 0;
  if (!(in >> magic >> version) || magic != "pracing-display" || version != 1) return false;
  DisplayFov d;
  for (int i = 0; i < 2; ++i) {
    Fov& f = d.eyes[i];
    if (!(in >> eye >> f.left >> f.right >> f.up >> f.down) || eye != (i == 0 ? "left" : "right")) return false;
    if (!(f.left < f.right && f.down < f.up)) return false;
  }
  if (in >> key) {  // по желание (по-стар файл няма)
    if (key != "size" || !(in >> d.width >> d.height)) return false;
  }
  d.valid = true;
  *out = d;
  return true;
}

// Кой е рязал полето (за Studio): лявото око, три пъти. runtime = какво дава runtime-ът (Virtual Desktop реже тук,
// FOV Tangent); given = какво дадохме ние на играта (нашето рязане); game = какво реално рисува играта (слой над нас
// или самата игра режат тук). Файл fov_state.txt, пише го слоят при промяна; чете го Studio (fov_check.py).
struct FovState {
  Fov runtime, given, game;
};

inline bool SameFov(const Fov& a, const Fov& b, float eps = 1e-4f) {
  return std::fabs(a.left - b.left) < eps && std::fabs(a.right - b.right) < eps && std::fabs(a.up - b.up) < eps &&
         std::fabs(a.down - b.down) < eps;
}

inline std::string FormatFovState(const FovState& s) {
  char buf[300];
  std::snprintf(buf, sizeof(buf),
                "pracing-fovstate 1\nruntime %.6f %.6f %.6f %.6f\ngiven %.6f %.6f %.6f %.6f\ngame %.6f %.6f %.6f "
                "%.6f\n",
                s.runtime.left, s.runtime.right, s.runtime.up, s.runtime.down, s.given.left, s.given.right,
                s.given.up, s.given.down, s.game.left, s.game.right, s.game.up, s.game.down);
  return buf;
}

}  // namespace pracing
