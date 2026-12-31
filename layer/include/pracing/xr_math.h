// Математика за слоя без зависимост от OpenXR/D3D (тества се и на Linux).
// Конвенции като в OpenXR: дясна координатна система, +Y нагоре, гледа се към -Z.
// Mat4 е row-major с колонни вектори: v' = M * v (в HLSL: row_major + mul(M, v)).
#pragma once
#include <cmath>
#include <vector>

namespace pracing {

struct Vec3 {
  float x, y, z;
};
struct Vec4 {
  float x, y, z, w;
};
struct Quat {
  float x, y, z, w;
};
struct Pose {
  Quat q;
  Vec3 p;
};
// Ъгли в радиани, както XrFovf (left и down са отрицателни при нормален изглед).
struct Fov {
  float left, right, up, down;
};
struct Mat4 {
  float m[4][4];
};

inline Vec3 Add(Vec3 a, Vec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline Vec3 Sub(Vec3 a, Vec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline Vec3 Scale(Vec3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
inline Vec3 Cross(Vec3 a, Vec3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }

inline Quat QuatMul(Quat a, Quat b) {
  return {a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y, a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x,
          a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w, a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z};
}

inline Quat QuatAxisAngle(Vec3 axis, float rad) {
  float s = std::sin(rad * 0.5f);
  return {axis.x * s, axis.y * s, axis.z * s, std::cos(rad * 0.5f)};
}

inline Vec3 Rotate(Quat q, Vec3 v) {
  Vec3 u{q.x, q.y, q.z};
  Vec3 t = Scale(Cross(u, v), 2.0f);
  return Add(Add(v, Scale(t, q.w)), Cross(u, t));
}

inline Mat4 Mul(const Mat4& a, const Mat4& b) {
  Mat4 r{};
  for (int i = 0; i < 4; ++i)
    for (int j = 0; j < 4; ++j)
      for (int k = 0; k < 4; ++k) r.m[i][j] += a.m[i][k] * b.m[k][j];
  return r;
}

inline Vec4 Transform(const Mat4& m, Vec3 v) {
  float in[4] = {v.x, v.y, v.z, 1.0f};
  float out[4] = {};
  for (int i = 0; i < 4; ++i)
    for (int k = 0; k < 4; ++k) out[i] += m.m[i][k] * in[k];
  return {out[0], out[1], out[2], out[3]};
}

// Поза на child, дадена спрямо parent, в пространството на parent (parent * child).
inline Pose ComposePose(const Pose& parent, const Pose& child) {
  return {QuatMul(parent.q, child.q), Add(parent.p, Rotate(parent.q, child.p))};
}

// Сфера (център и радиус в координатите преди m) поне отчасти в зрителната пирамида на m (= projection * view *
// model, D3D: 0 <= z <= w). Плановете се взимат от редовете на матрицата (Gribb-Hartmann).
inline bool SphereInFrustum(const Mat4& m, Vec3 c, float r) {
  const float* row[4] = {m.m[0], m.m[1], m.m[2], m.m[3]};
  float planes[6][4];
  for (int k = 0; k < 4; ++k) {
    planes[0][k] = row[3][k] + row[0][k];  // ляво
    planes[1][k] = row[3][k] - row[0][k];  // дясно
    planes[2][k] = row[3][k] + row[1][k];  // долу
    planes[3][k] = row[3][k] - row[1][k];  // горе
    planes[4][k] = row[2][k];              // близо (z >= 0)
    planes[5][k] = row[3][k] - row[2][k];  // далеч
  }
  for (auto& p : planes) {
    float len = std::sqrt(p[0] * p[0] + p[1] * p[1] + p[2] * p[2]);
    if (len < 1e-12f) continue;
    if ((p[0] * c.x + p[1] * c.y + p[2] * c.z + p[3]) / len < -r) return false;
  }
  return true;
}

inline Mat4 PoseToMatrix(const Pose& pose) {
  const Quat& q = pose.q;
  float xx = q.x * q.x, yy = q.y * q.y, zz = q.z * q.z;
  float xy = q.x * q.y, xz = q.x * q.z, yz = q.y * q.z;
  float wx = q.w * q.x, wy = q.w * q.y, wz = q.w * q.z;
  return {{{1 - 2 * (yy + zz), 2 * (xy - wz), 2 * (xz + wy), pose.p.x},
           {2 * (xy + wz), 1 - 2 * (xx + zz), 2 * (yz - wx), pose.p.y},
           {2 * (xz - wy), 2 * (yz + wx), 1 - 2 * (xx + yy), pose.p.z},
           {0, 0, 0, 1}}};
}

// Обратна на твърда трансформация: [R^T | -R^T p]. Това е view матрицата на око с поза pose.
inline Mat4 InversePoseMatrix(const Pose& pose) {
  Mat4 m = PoseToMatrix(pose);
  Mat4 r{};
  for (int i = 0; i < 3; ++i)
    for (int j = 0; j < 3; ++j) r.m[i][j] = m.m[j][i];
  for (int i = 0; i < 3; ++i) r.m[i][3] = -(r.m[i][0] * pose.p.x + r.m[i][1] * pose.p.y + r.m[i][2] * pose.p.z);
  r.m[3][3] = 1;
  return r;
}

// Асиметрична проекция от OpenXR fov за D3D (дълбочина 0..1: near -> 0, far -> 1).
inline Mat4 ProjectionD3D(const Fov& fov, float n, float f) {
  float l = std::tan(fov.left), r = std::tan(fov.right);
  float u = std::tan(fov.up), d = std::tan(fov.down);
  float w = r - l, h = u - d;
  return {{{2 / w, 0, (r + l) / w, 0},
           {0, 2 / h, (u + d) / h, 0},
           {0, 0, f / (n - f), n * f / (n - f)},
           {0, 0, -1, 0}}};
}

// Разтяга картината k пъти около посоката напред на окото (тангентите по k), при всякакво, и асиметрично, поле.
inline Mat4 StretchAroundView(const Mat4& projection, float k) {
  return Mul(projection, {{{k, 0, 0, 0}, {0, k, 0, 0}, {0, 0, 1, 0}, {0, 0, 0, 1}}});
}

// Поза на фигурите: dist метра напред по хоризонтала от главата, drop метра надолу,
// завъртяна само по yaw, с лице (+Z) към човека.
inline Pose PlaceInFront(const Pose& head, float dist, float drop) {
  Vec3 fwd = Rotate(head.q, {0, 0, -1});
  float len = std::sqrt(fwd.x * fwd.x + fwd.z * fwd.z);
  float fx = 0, fz = -1;
  if (len > 1e-4f) {
    fx = fwd.x / len;
    fz = fwd.z / len;
  }
  float yaw = std::atan2(-fx, -fz);
  Pose out;
  out.q = QuatAxisAngle({0, 1, 0}, yaw);
  out.p = {head.p.x + fx * dist, head.p.y - drop, head.p.z + fz * dist};
  return out;
}

// Цвят на ключа: какво да пише шейдърът, за да се запише точно `byte` (0..255) в 8-битов swapchain.
// При sRGB формат хардуерът кодира при запис, затова подаваме линейната стойност.
inline float LinearToSrgb(float c) { return c <= 0.0031308f ? c * 12.92f : 1.055f * std::pow(c, 1 / 2.4f) - 0.055f; }
inline float ShaderValueForByte(int byte, bool srgb_target) {
  float c = byte / 255.0f;
  if (!srgb_target) return c;
  return c <= 0.04045f ? c / 12.92f : std::pow((c + 0.055f) / 1.055f, 2.4f);
}

// Триъгълници в равнината XY (z = 0), списък по 3 върха.
inline void AppendQuad(std::vector<Vec3>& v, float cx, float cy, float w, float h) {
  float x0 = cx - w / 2, x1 = cx + w / 2, y0 = cy - h / 2, y1 = cy + h / 2;
  v.insert(v.end(), {{x0, y0, 0}, {x1, y0, 0}, {x1, y1, 0}, {x0, y0, 0}, {x1, y1, 0}, {x0, y1, 0}});
}

inline void AppendRing(std::vector<Vec3>& v, float cx, float cy, float r_in, float r_out, int segments) {
  const float kTwoPi = 6.28318530718f;
  for (int i = 0; i < segments; ++i) {
    float a0 = kTwoPi * i / segments, a1 = kTwoPi * (i + 1) / segments;
    Vec3 i0{cx + r_in * std::cos(a0), cy + r_in * std::sin(a0), 0};
    Vec3 o0{cx + r_out * std::cos(a0), cy + r_out * std::sin(a0), 0};
    Vec3 i1{cx + r_in * std::cos(a1), cy + r_in * std::sin(a1), 0};
    Vec3 o1{cx + r_out * std::cos(a1), cy + r_out * std::sin(a1), 0};
    v.insert(v.end(), {i0, o0, o1, i0, o1, i1});
  }
}

}  // namespace pracing
