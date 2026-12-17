// Каска: картина, закачена към главата (вътрешността на каска; отворът е прозрачен). Рисува се най-отгоре в нашия
// слой за двете очи с еднакви ъгли (като далечна рамка). Картината покрива ъглите -span_x..span_x по хоризонтала
// и -span_y..span_y по вертикала, в тангенти спрямо посоката напред (+x надясно, +y нагоре); извън тях се
// продължава ръбът на картината. Отворът на каската (helmet_window в fov.ini) казва на играта да рисува само него.
//
// Файл %LOCALAPPDATA%\PRacing-MR\helmet.rgba (пише го Studio от вградената каска или от PNG):
//   'PRHM' | u32 версия 1 | u32 w | u32 h | f32 span_x | f32 span_y | w*h*4 байта RGBA (sRGB, права alpha),
//   редовете отгоре надолу. Little-endian.
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp. Огледало: studio/pracing_mr/helmet.py.
#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

#include "pracing/xr_math.h"

namespace pracing {

constexpr uint32_t kHelmetMagic = 0x4D485250;  // 'PRHM'
constexpr uint32_t kHelmetMaxSide = 4096;

struct HelmetImage {
  uint32_t width = 0, height = 0;
  float span_x = 0, span_y = 0;  // половин ширина/височина в тангенти
  std::vector<uint8_t> rgba;     // width * height * 4
  bool Valid() const { return width && height && span_x > 0 && span_y > 0 && rgba.size() == 4ull * width * height; }
};

inline bool ParseHelmet(const std::string& data, HelmetImage* out) {
  const size_t head = 24;
  if (data.size() < head) return false;
  uint32_t u[4];
  float f[2];
  std::memcpy(u, data.data(), 16);
  std::memcpy(f, data.data() + 16, 8);
  if (u[0] != kHelmetMagic || u[1] != 1 || u[2] == 0 || u[3] == 0 || u[2] > kHelmetMaxSide || u[3] > kHelmetMaxSide)
    return false;
  if (!(f[0] > 0.05f && f[0] < 20.0f && f[1] > 0.05f && f[1] < 20.0f)) return false;
  size_t n = 4ull * u[2] * u[3];
  if (data.size() != head + n) return false;
  HelmetImage h;
  h.width = u[2];
  h.height = u[3];
  h.span_x = f[0];
  h.span_y = f[1];
  h.rgba.assign(data.begin() + head, data.end());
  *out = std::move(h);
  return true;
}

// Точка от картината (u, v в 0..1, v надолу) за посока с тангенти (tx, ty) (ty нагоре).
inline void HelmetUv(const HelmetImage& h, float tx, float ty, float* u, float* v) {
  *u = 0.5f + 0.5f * tx / h.span_x;
  *v = 0.5f - 0.5f * ty / h.span_y;
}

// Прозрачността (0..255) на картината в посока (tx, ty), най-близкият пиксел; извън картината: ръбът ѝ.
inline uint8_t HelmetAlphaAt(const HelmetImage& h, float tx, float ty) {
  float u, v;
  HelmetUv(h, tx, ty, &u, &v);
  int x = static_cast<int>(std::floor(u * h.width)), y = static_cast<int>(std::floor(v * h.height));
  x = x < 0 ? 0 : (x >= static_cast<int>(h.width) ? static_cast<int>(h.width) - 1 : x);
  y = y < 0 ? 0 : (y >= static_cast<int>(h.height) ? static_cast<int>(h.height) - 1 : y);
  return h.rgba[(static_cast<size_t>(y) * h.width + x) * 4 + 3];
}

}  // namespace pracing
