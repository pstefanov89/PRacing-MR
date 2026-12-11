// Черна рамка там, където играта не рисува. Ако играта (или инструмент като NextLevelFPS) рисува по-тясно зрително
// поле от това на дисплея, VD показва камерата в празната ивица около картината на играта; при светло в стаята това
// се вижда. Слоят запълва ивицата с плътно черно в собствения си projection слой (който е с пълното поле на очите).
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp.
#pragma once
#include <algorithm>
#include <cmath>
#include <vector>

#include "pracing/xr_math.h"

namespace pracing {

// Дълбочината на рамката в NDC: зад всичко, което слоят рисува (буферът се чисти до 1, сравнението е LESS).
constexpr float kBorderDepth = 0.99999f;

// Триъгълници в NDC на view за частта, която app не покрива. Празно, ако app покрива всичко (до ~0.1% от ширината)
// или ако полето на app е невалидно (тогава по-добре нищо, отколкото черен екран).
inline std::vector<Vec3> FovBorder(const Fov& view, const Fov& app) {
  std::vector<Vec3> out;
  float l = std::tan(view.left), r = std::tan(view.right), u = std::tan(view.up), d = std::tan(view.down);
  if (r - l < 1e-6f || u - d < 1e-6f) return out;
  auto nx = [&](float angle) { return (2 * std::tan(angle) - (r + l)) / (r - l); };
  auto ny = [&](float angle) { return (2 * std::tan(angle) - (u + d)) / (u - d); };
  float x0 = std::max(-1.0f, nx(app.left)), x1 = std::min(1.0f, nx(app.right));
  float y0 = std::max(-1.0f, ny(app.down)), y1 = std::min(1.0f, ny(app.up));
  if (!(x0 < x1 && y0 < y1)) return out;
  const float eps = 0.002f;
  auto quad = [&](float ax, float ay, float bx, float by) {
    if (bx - ax < 1e-6f || by - ay < 1e-6f) return;
    const float z = kBorderDepth;
    out.insert(out.end(), {{ax, ay, z}, {bx, ay, z}, {bx, by, z}, {ax, ay, z}, {bx, by, z}, {ax, by, z}});
  };
  if (x0 > -1 + eps) quad(-1, -1, x0, 1);
  if (x1 < 1 - eps) quad(x1, -1, 1, 1);
  if (y0 > -1 + eps) quad(x0, -1, x1, y0);
  if (y1 < 1 - eps) quad(x0, y1, x1, 1);
  return out;
}

}  // namespace pracing
