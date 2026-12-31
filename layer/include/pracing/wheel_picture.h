// Рисуваният волан (31.12, потребителят: „да виждам виртуален волан вместо камерите или да избирам колко процента“).
// VD решава за всеки пиксел камера или картина (смес излиза розова, docs/STUDIO.md), затова процентът е каква част от
// волана е рисувана: от венеца навътре. Цветният модел е wheel_color\<crc32 на wheel.obj>.bin от Studio (от файла,
// от който е внесен моделът); без него се рисува самият wheel.obj в тъмносиво.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <unordered_map>
#include <vector>

#include "pracing/xr_math.h"

namespace pracing {

struct PictureVertex {
  Vec3 p;
  int8_t n[4];      // нормалата * 127
  uint8_t rgba[4];  // sRGB; a = блясък
};
static_assert(sizeof(PictureVertex) == 20, "wheel picture vertex layout");

constexpr char kPictureMagic[8] = {'P', 'R', 'W', 'C', 'O', 'L', '1', '\n'};
constexpr uint32_t kMaxPictureVertices = 3 * 400000;

inline uint32_t Crc32(const std::string& data) {
  static const std::vector<uint32_t> table = [] {
    std::vector<uint32_t> t(256);
    for (uint32_t i = 0; i < 256; ++i) {
      uint32_t c = i;
      for (int k = 0; k < 8; ++k) c = c & 1 ? 0xEDB88320u ^ (c >> 1) : c >> 1;
      t[i] = c;
    }
    return t;
  }();
  uint32_t c = 0xFFFFFFFFu;
  for (unsigned char b : data) c = table[(c ^ b) & 0xFF] ^ (c >> 8);
  return c ^ 0xFFFFFFFFu;
}

inline std::string PictureFile(uint32_t crc) {
  char b[40];
  std::snprintf(b, sizeof(b), "wheel_color\\%08x.bin", crc);
  return b;
}

// Гладко по заобленото, остро по ръбовете: нормалата на ъгъла е от триъгълниците на същата точка до 40 градуса.
inline void PictureNormals(std::vector<PictureVertex>* v) {
  const size_t faces = v->size() / 3;
  std::vector<Vec3> area(faces), unit(faces);
  std::unordered_map<uint64_t, std::vector<uint32_t>> at;
  at.reserve(faces);
  auto key = [](Vec3 p) {  // 0.05 мм
    auto q = [](float x) { return static_cast<uint64_t>(std::llround(x * 20000.0) + (1 << 20)) & 0x1FFFFF; };
    return q(p.x) << 42 | q(p.y) << 21 | q(p.z);
  };
  for (size_t f = 0; f < faces; ++f) {
    const Vec3 a = (*v)[3 * f].p, n = Cross(Sub((*v)[3 * f + 1].p, a), Sub((*v)[3 * f + 2].p, a));
    const float len = std::sqrt(n.x * n.x + n.y * n.y + n.z * n.z);
    area[f] = n;
    unit[f] = len > 0 ? Scale(n, 1 / len) : Vec3{0, 0, 0};
    for (int k = 0; k < 3; ++k) at[key((*v)[3 * f + k].p)].push_back(static_cast<uint32_t>(f));
  }
  for (size_t i = 0; i < 3 * faces; ++i) {
    const Vec3 u = unit[i / 3];
    Vec3 sum{0, 0, 0};
    for (uint32_t g : at[key((*v)[i].p)])
      if (u.x * unit[g].x + u.y * unit[g].y + u.z * unit[g].z > 0.766f) sum = Add(sum, area[g]);
    const float len = std::sqrt(sum.x * sum.x + sum.y * sum.y + sum.z * sum.z);
    sum = len > 0 ? Scale(sum, 1 / len) : u;
    (*v)[i].n[0] = static_cast<int8_t>(std::lround(sum.x * 127));
    (*v)[i].n[1] = static_cast<int8_t>(std::lround(sum.y * 127));
    (*v)[i].n[2] = static_cast<int8_t>(std::lround(sum.z * 127));
    (*v)[i].n[3] = 0;
  }
}

// Файлът: kPictureMagic, uint32 брой върхове, после по 16 байта: x, y, z (float, метри), r, g, b, блясък.
// false = повреден.
inline bool ParsePicture(const std::string& data, std::vector<PictureVertex>* out) {
  uint32_t n = 0;
  if (data.size() < 12 || std::memcmp(data.data(), kPictureMagic, 8) != 0) return false;
  std::memcpy(&n, data.data() + 8, 4);
  if (n == 0 || n % 3 || n > kMaxPictureVertices || data.size() != 12 + static_cast<size_t>(n) * 16) return false;
  std::vector<PictureVertex> v(n);
  for (uint32_t i = 0; i < n; ++i) {
    const char* s = data.data() + 12 + static_cast<size_t>(i) * 16;
    std::memcpy(&v[i].p, s, 12);
    std::memcpy(v[i].rgba, s + 12, 4);
    if (!(std::fabs(v[i].p.x) < 1 && std::fabs(v[i].p.y) < 1 && std::fabs(v[i].p.z) < 1)) return false;  // и NaN
  }
  PictureNormals(&v);
  *out = std::move(v);
  return true;
}

inline std::vector<PictureVertex> PlainPicture(const std::vector<Vec3>& tris) {
  std::vector<PictureVertex> v(tris.size());
  for (size_t i = 0; i < v.size(); ++i) v[i] = {tris[i], {0, 0, 0, 0}, {42, 42, 44, 90}};
  PictureNormals(&v);
  return v;
}

// Радиусът, от който навън воланът е рисуван (0 = целият).
inline float PictureRadius(float amount, float rim_radius) {
  return rim_radius * (1.0f - std::clamp(amount, 0.0f, 1.0f));
}

// view-projection за ръцете, все едно са с tolerance_m по-близо до окото (само дълбочината): проследяването греши с
// няколко мм и пръстите, които държат венеца, иначе трептят през него. distance_m: от окото до волана.
inline Mat4 NearerDepth(Mat4 vp, float n, float f, float tolerance_m, float distance_m) {
  const float e = std::clamp(tolerance_m / (std::max)(distance_m, 0.1f), 0.0f, 0.5f);
  vp.m[2][3] += n * f / (n - f) * (1.0f / (1.0f - e) - 1.0f);  // z/w = A + B / разстоянието
  return vp;
}

}  // namespace pracing
