#include <cstring>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <string>
#include <tuple>
#include <vector>

#include "pracing/actions.h"
#include "pracing/arms.h"
#include "pracing/game_hands.h"
#include "pracing/fov_border.h"
#include "pracing/fov_crop.h"
#include "pracing/gaze.h"
#include "pracing/glove_hold.h"
#include "pracing/hand_mesh.h"
#include "pracing/helmet.h"
#include "pracing/layer_quality.h"
#include "pracing/obj_mesh.h"
#include "pracing/overlay_menu.h"
#include "pracing/perf.h"
#include "pracing/seat.h"
#include "pracing/shm_layout.h"
#include "pracing/vram.h"
#include "pracing/legacy_files.h"
#include "pracing/space_watch.h"
#include "pracing/wheel_angle.h"
#include "pracing/wheel_picture.h"
#include "pracing/wheel_pose.h"
#include "pracing/xr_math.h"

static int failures = 0;
#define CHECK(cond)                                                      \
  do {                                                                   \
    if (!(cond)) {                                                       \
      std::fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
      ++failures;                                                        \
    }                                                                    \
  } while (0)
#define NEAR(a, b, eps) CHECK(std::fabs((a) - (b)) <= (eps))

int main(int argc, char** argv) {
  using namespace pracing;

  // Golden файл, записан от Python енкодера
  std::string path = argc > 1 ? argv[1] : "tests_golden/shm_v2.bin";
  std::ifstream f(path, std::ios::binary);
  std::vector<char> buf((std::istreambuf_iterator<char>(f)), {});
  CHECK(buf.size() == 48);  // v2
  ShmBlock b{};
  CHECK(ParseShm(buf.data(), buf.size(), &b));
  CHECK(b.seq == 4);
  CHECK(b.flags == kFlagInCar);
  CHECK(b.timestamp_us == 1234567890123ull);
  NEAR(b.angle_deg, -123.5f, 1e-6);
  NEAR(b.delay_ms, 42.5f, 1e-6);
  CHECK(IsVisible(b, 0) && !IsVisible(b, 1) && IsVisible(b, 2) && !IsVisible(b, 64));
  CHECK(b.actions == 0b1000000001u);

  // Отхвърляне на лоши данни
  std::vector<char> bad = buf;
  bad[0] ^= 0x55;
  CHECK(!ParseShm(bad.data(), bad.size(), &b));
  CHECK(!ParseShm(buf.data(), 10, &b));
  std::vector<char> odd = buf;
  odd[8] = 5;  // seq нечетно
  CHECK(!ParseShm(odd.data(), odd.size(), &b));

  // xr_math: въртене на 90 градуса около +Y обръща погледа (-Z) към -X
  const float kHalfPi = 1.57079632679f;
  Quat yaw90 = QuatAxisAngle({0, 1, 0}, kHalfPi);
  Vec3 fw = Rotate(yaw90, {0, 0, -1});
  NEAR(fw.x, -1.0f, 1e-6);
  NEAR(fw.y, 0.0f, 1e-6);
  NEAR(fw.z, 0.0f, 1e-6);

  // Поза * обратната = единична
  Pose pose{QuatMul(yaw90, QuatAxisAngle({1, 0, 0}, 0.3f)), {0.1f, 1.2f, -0.4f}};
  Mat4 id = Mul(PoseToMatrix(pose), InversePoseMatrix(pose));
  for (int i = 0; i < 4; ++i)
    for (int j = 0; j < 4; ++j) NEAR(id.m[i][j], i == j ? 1.0f : 0.0f, 1e-5);

  // Проекция: ръбовете на асиметричния fov отиват в NDC -1/+1, near -> 0, far -> 1
  Fov fov{-0.9f, 0.7f, 0.8f, -0.6f};
  Mat4 proj = ProjectionD3D(fov, 0.05f, 100.0f);
  auto ndc = [&](Vec3 p) {
    Vec4 c = Transform(proj, p);
    return Vec3{c.x / c.w, c.y / c.w, c.z / c.w};
  };
  NEAR(ndc({std::tan(-0.9f) * 3, 0, -3}).x, -1.0f, 1e-5);
  NEAR(ndc({std::tan(0.7f) * 3, 0, -3}).x, 1.0f, 1e-5);
  NEAR(ndc({0, std::tan(0.8f) * 2, -2}).y, 1.0f, 1e-5);
  NEAR(ndc({0, std::tan(-0.6f) * 2, -2}).y, -1.0f, 1e-5);
  NEAR(ndc({0, 0, -0.05f}).z, 0.0f, 1e-5);
  NEAR(ndc({0, 0, -100.0f}).z, 1.0f, 1e-5);

  // PlaceInFront: глава гледа към -X и надолу 30 градуса; фигурите са на 0.6 м по хоризонтала, 0.25 м по-ниско,
  // с лице (+Z) към човека (+X)
  Pose head{QuatMul(yaw90, QuatAxisAngle({1, 0, 0}, -0.5236f)), {0.5f, 1.2f, 0.3f}};
  Pose placed = PlaceInFront(head, 0.6f, 0.25f);
  NEAR(placed.p.x, 0.5f - 0.6f, 1e-5);
  NEAR(placed.p.y, 1.2f - 0.25f, 1e-5);
  NEAR(placed.p.z, 0.3f, 1e-5);
  Vec3 normal = Rotate(placed.q, {0, 0, 1});
  NEAR(normal.x, 1.0f, 1e-5);
  NEAR(normal.y, 0.0f, 1e-5);

  // Геометрия: брой върхове и радиуси на пръстена
  std::vector<Vec3> tri;
  AppendQuad(tri, 0, 0, 0.2f, 0.2f);
  CHECK(tri.size() == 6);
  tri.clear();
  AppendRing(tri, 0.15f, 0, 0.12f, 0.15f, 32);
  CHECK(tri.size() == 32 * 6);
  bool radii_ok = true;
  for (const Vec3& v : tri) {
    float r = std::hypot(v.x - 0.15f, v.y);
    if (std::fabs(r - 0.12f) > 1e-5f && std::fabs(r - 0.15f) > 1e-5f) radii_ok = false;
  }
  CHECK(radii_ok);

  // Цвят на ключа: след sRGB кодиране (както прави хардуерът при запис) и закръгляне се получава точно байтът
  for (int byte : {0, 128, 255}) {
    CHECK(std::lround(ShaderValueForByte(byte, false) * 255.0f) == byte);
    CHECK(std::lround(LinearToSrgb(ShaderValueForByte(byte, true)) * 255.0f) == byte);
  }
  NEAR(ShaderValueForByte(128, true), 0.2158f, 1e-4);  // 128 в sRGB е ~21.6% линейно

  // OBJ: квадрат като четириъгълник (ветрило -> 2 триъгълника) + триъгълник с отрицателни индекси и "a/b/c"
  std::string err;
  std::vector<Vec3> obj = ParseObjTriangles(
      "# test\nv 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\nf -4/1/1 -3//2 -1\n", &err);
  CHECK(obj.size() == 9);
  NEAR(obj[5].x, 0.0f, 1e-6);  // втори триъгълник: 1, 3, 4 -> последният е (0, 1, 0)
  NEAR(obj[5].y, 1.0f, 1e-6);
  NEAR(obj[8].y, 1.0f, 1e-6);  // -1 = четвъртият връх
  CHECK(ParseObjTriangles("v 0 0 0\nf 1 2 3\n", &err).empty());
  CHECK(err.find("bad face index") != std::string::npos);
  CHECK(ParseObjTriangles("v 0 0 0\n", &err).empty());

  // Поза на волана: пред главата (глава гледа към -X), местене в рамката на волана, файлов формат
  WheelPlacement wp = PlaceWheelInFront(head, 0.6f, 0.25f);
  NEAR(wp.yaw_deg, 90.0f, 1e-3);
  NEAR(wp.p.x, -0.1f, 1e-5);
  Vec3 wn = Rotate(ToPose(wp).q, {0, 0, 1});
  NEAR(wn.x, 1.0f, 1e-5);  // лицето гледа към човека (+X)
  MoveWheel(wp, 0.01f, 0.02f, 0.03f);  // надясно за пилота = -Z, към пилота = +X
  NEAR(wp.p.x, -0.1f + 0.03f, 1e-5);
  NEAR(wp.p.y, 0.95f + 0.02f, 1e-5);
  NEAR(wp.p.z, 0.3f - 0.01f, 1e-5);
  wp.pitch_deg = 20;
  Vec3 top = Rotate(ToPose(wp).q, {0, 1, 0});
  CHECK(top.x > 0.3f);  // + наклон: горният край към пилота
  WheelPlacement back;
  CHECK(ParsePlacement(FormatPlacement(wp), &back));
  NEAR(back.p.x, wp.p.x, 1e-4);
  NEAR(back.p.z, wp.p.z, 1e-4);
  NEAR(back.yaw_deg, wp.yaw_deg, 1e-3);
  NEAR(back.pitch_deg, 20.0f, 1e-3);
  CHECK(!ParsePlacement("garbage", &back));

  // Golden файл на позата: същият текст се чете и пише от Python (studio/pracing_mr/placement.py)
  std::string pose_path = path.substr(0, path.find_last_of("/\\") + 1) + "wheel_pose.ini";
  std::ifstream pf(pose_path, std::ios::binary);
  std::string pose_text((std::istreambuf_iterator<char>(pf)), {});
  WheelPlacement golden;
  CHECK(ParsePlacement(pose_text, &golden));
  NEAR(golden.p.x, 0.125f, 1e-6);
  NEAR(golden.p.z, -0.4f, 1e-6);
  NEAR(golden.yaw_deg, 12.5f, 1e-6);
  NEAR(golden.pitch_deg, -3.0f, 1e-6);
  CHECK(FormatPlacement(golden) == pose_text);

  // Въртене с волана: +90 градуса = надясно, т.е. горният край отива вдясно за пилота (+X при yaw 0)
  WheelPlacement straight;
  Vec3 top90 = Rotate(ToPose(straight, 90.0f).q, {0, 1, 0});
  NEAR(top90.x, 1.0f, 1e-5);
  NEAR(top90.y, 0.0f, 1e-5);
  Vec3 top0 = Rotate(ToPose(straight, 0.0f).q, {0, 1, 0});
  NEAR(top0.y, 1.0f, 1e-6);
  // с наклон оста на въртене е наклонената ос на волана: лицето (+Z) не се мести от въртенето
  straight.pitch_deg = 20;
  Vec3 n0 = Rotate(ToPose(straight, 0.0f).q, {0, 0, 1});
  Vec3 n1 = Rotate(ToPose(straight, 135.0f).q, {0, 0, 1});
  NEAR(n0.y, n1.y, 1e-5);
  NEAR(n0.z, n1.z, 1e-5);

  // WheelAngle: забавяне, остаряване, видимост
  auto block = [](uint64_t t_us, float angle, float delay_ms, uint64_t mask) {
    ShmBlock b{};
    b.magic = kMagic;
    b.version = kVersion;
    b.timestamp_us = t_us;
    b.angle_deg = angle;
    b.delay_ms = delay_ms;
    b.visible_mask = mask;
    return b;
  };
  WheelAngle wa;
  // 04.12: без студио нищо не е видимо (досега беше видимо)
  CHECK(!wa.Fresh(10.0) && !wa.Alive(10.0) && !wa.Visible(10.0) && !wa.ObjectVisible(10.0, kObjHands));
  NEAR(wa.Angle(10.0), 0.0f, 1e-9);
  for (int i = 0; i <= 10; ++i) wa.Update(block(10'000'000 + i * 10'000, i * 10.0f, 40.0f, 1));  // 10..10.1 s
  CHECK(wa.Fresh(10.1));
  // 10.12: винаги последният ъгъл (до 10.12: отпреди delay_ms, тук 40 ms -> 60°; забавянето е махнато)
  NEAR(wa.Angle(10.1), 100.0f, 1e-6);
  NEAR(wa.Angle(10.075), 100.0f, 1e-6);
  NEAR(wa.AgeS(10.103), 0.003, 1e-6);
  wa.Update(block(10'100'000, 999.0f, 40.0f, 1));  // повторен timestamp: не влиза
  NEAR(wa.Angle(10.1), 100.0f, 1e-6);
  CHECK(!wa.Fresh(11.5));  // 1.4 s без данни: ъгълът е 0, но студиото още се брои за живо (кратко забавяне)
  NEAR(wa.Angle(11.5), 0.0f, 1e-9);
  CHECK(wa.Alive(11.5) && wa.Visible(11.5));
  CHECK(!wa.Alive(13.2) && !wa.Visible(13.2));  // над 3 s: студиото е спряно -> воланът не се вижда
  wa.Update(block(10'110'000, 100.0f, 40.0f, 0));  // студиото скрива волана
  CHECK(!wa.Visible(10.11));
  CHECK(!wa.Visible(14.0));  // 04.12: без студио: скрит (досега: видим)
  CHECK(!ParsePlacement("[other]\nposition = 0 0 0\nyaw = 0\npitch = 0\n", &back));  // 17.12: чужда секция
  wa.Update(block(10'120'000, 0.0f, 40.0f, 1u << kObjHands));  // само ръцете
  CHECK(!wa.Visible(10.12) && wa.ObjectVisible(10.12, kObjHands));
  // 10.12: позната игра, играчът не е в колата -> нищо; в колата -> пак по visible_mask
  ShmBlock menu = block(10'130'000, 0.0f, 40.0f, 3);
  menu.flags = kFlagGameKnown;
  wa.Update(menu);
  CHECK(wa.OutOfCar(10.13) && !wa.Visible(10.13) && !wa.ObjectVisible(10.13, kObjHands));
  CHECK(!wa.OutOfCar(14.0));  // студиото е спряно: не се брои
  menu.timestamp_us = 10'140'000;
  menu.flags = kFlagGameKnown | kFlagInCar;
  wa.Update(menu);
  CHECK(!wa.OutOfCar(10.14) && wa.Visible(10.14) && wa.ObjectVisible(10.14, kObjHands));
  menu.timestamp_us = 10'150'000;
  menu.flags = 0;  // без позната игра: както преди
  wa.Update(menu);
  CHECK(!wa.OutOfCar(10.15) && wa.Visible(10.15));

  // Ръце: силуетът на синтетичната ръка (в равнината XY) покрива дланта и пръстите, а между пръстите е празно
  auto covered = [](const std::vector<Vec3>& t, float x, float y) {
    for (size_t i = 0; i + 2 < t.size(); i += 3) {
      const Vec3 &a = t[i], &b = t[i + 1], &c = t[i + 2];
      float d1 = (x - b.x) * (a.y - b.y) - (a.x - b.x) * (y - b.y);
      float d2 = (x - c.x) * (b.y - c.y) - (b.x - c.x) * (y - c.y);
      float d3 = (x - a.x) * (c.y - a.y) - (c.x - a.x) * (y - a.y);
      bool neg = d1 < 0 || d2 < 0 || d3 < 0, pos = d1 > 0 || d2 > 0 || d3 > 0;
      if (!(neg && pos)) return true;
    }
    return false;
  };
  JointSample hand[kHandJoints];
  MakeTestHand({0, 0, 0}, true, hand);
  HandStyle style;  // 4 мм запас
  std::vector<Vec3> ht;
  size_t n_tris = AppendHand(ht, hand, style);
  CHECK(n_tris > 2000 && n_tris == ht.size() / 3);
  const int kIdxDistal = 9, kMidDistal = 14;
  Vec3 idx = hand[kIdxDistal].p, mid = hand[kMidDistal].p;
  CHECK(covered(ht, 0, 0));                                   // дланта
  CHECK(covered(ht, idx.x, idx.y));                           // става на показалеца
  CHECK(covered(ht, hand[kThumbTip].p.x, hand[kThumbTip].p.y));
  CHECK(!covered(ht, (idx.x + mid.x) / 2, (idx.y + mid.y) / 2));  // между показалеца и средния
  CHECK(!covered(ht, 0.2f, 0.0f));
  // ръбът е точно на радиус + запас: 1 мм вътре е покрито, 1 мм вън не (по хоризонтала от ставата на показалеца)
  float edge = hand[kIdxDistal].radius + style.margin_m;
  CHECK(covered(ht, idx.x - edge + 0.001f, idx.y));
  CHECK(!covered(ht, idx.x - edge - 0.002f, idx.y));
  // По-голям запас затваря пролуката
  HandStyle wide;
  wide.margin_m = 0.015f;
  std::vector<Vec3> wt;
  AppendHand(wt, hand, wide);
  CHECK(covered(wt, (idx.x + mid.x) / 2, (idx.y + mid.y) / 2));
  // Запас в минус (04.12): ръбът е навътре (радиус - 3 мм); при много минус костта остава с kMinHandRadiusM
  HandStyle thin;
  thin.margin_m = -0.003f;
  std::vector<Vec3> thin_t;
  AppendHand(thin_t, hand, thin);
  float tedge = hand[kIdxDistal].radius - 0.003f;
  CHECK(covered(thin_t, idx.x - tedge + 0.001f, idx.y));
  CHECK(!covered(thin_t, idx.x - tedge - 0.001f, idx.y));
  thin.margin_m = -0.5f;
  thin_t.clear();
  CHECK(AppendHand(thin_t, hand, thin) > 0);
  CHECK(covered(thin_t, idx.x - kMinHandRadiusM + 0.0005f, idx.y));
  // 16.12: дължина на пръстите: върхът се мести по последната кост. Показалецът при MakeTestHand: върхът (10) е
  // 22 мм от ставата (9) под ъгъл -20°; краят на изрезката е върхът + радиус 6 мм + запас 4 мм.
  {
    Vec3 tip = hand[10].p, dist = hand[9].p;
    Vec3 dir = Scale(Sub(tip, dist), 1.0f / 0.022f);
    auto along = [&](float m) { return Add(tip, Scale(dir, m)); };
    const float reach = hand[10].radius + style.margin_m;  // 10 мм отвъд върха
    CHECK(covered(ht, along(reach - 0.001f).x, along(reach - 0.001f).y));
    CHECK(!covered(ht, along(reach + 0.001f).x, along(reach + 0.001f).y));
    HandStyle shorter = style;
    shorter.finger_m = -0.006f;
    std::vector<Vec3> st;
    AppendHand(st, hand, shorter);
    CHECK(covered(st, along(reach - 0.007f).x, along(reach - 0.007f).y));
    CHECK(!covered(st, along(reach - 0.005f).x, along(reach - 0.005f).y));  // 6 мм по-къс
    CHECK(covered(st, hand[0].p.x, hand[0].p.y));                         // дланта си е там
    // ставите отвъд дланта не мърдат: страната на показалеца при ставата 9 е същата
    CHECK(covered(st, idx.x - edge + 0.001f, idx.y) && !covered(st, idx.x - edge - 0.002f, idx.y));
    HandStyle longer = style;
    longer.finger_m = 0.005f;
    std::vector<Vec3> lt;
    AppendHand(lt, hand, longer);
    CHECK(covered(lt, along(reach + 0.004f).x, along(reach + 0.004f).y));
    // много по-къс от костта: последната кост остава kMinFingerBoneM, без NaN
    HandStyle stub = style;
    stub.finger_m = -0.5f;
    std::vector<Vec3> ut;
    CHECK(AppendHand(ut, hand, stub) > 0);
    bool fin = true;
    for (const Vec3& v : ut) fin &= std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z);
    CHECK(fin && !covered(ut, along(-0.010f + reach + 0.001f).x, along(-0.010f + reach + 0.001f).y));
  }
  // Лява ръка: огледална
  JointSample left[kHandJoints];
  MakeTestHand({0, 0, 0}, false, left);
  NEAR(left[kThumbTip].p.x, -hand[kThumbTip].p.x, 1e-6);
  // Невалидни стави: без китка нищо; без връх на пръста само липсва върхът
  JointSample partial[kHandJoints];
  MakeTestHand({0, 0, 0}, true, partial);
  partial[kWrist].valid = false;
  std::vector<Vec3> none;
  CHECK(AppendHand(none, partial, style) == 0 && none.empty());
  MakeTestHand({0, 0, 0}, true, partial);
  partial[10].valid = false;  // върхът на показалеца
  std::vector<Vec3> pt;
  size_t n_partial = AppendHand(pt, partial, style);
  CHECK(n_partial > 0 && n_partial < n_tris);
  CHECK(!covered(pt, hand[10].p.x, hand[10].p.y + 0.004f));
  // Всички върхове са близо до ставите (няма NaN или избягали точки)
  bool finite = true;
  for (const Vec3& v : ht) finite &= std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z) &&
                                     std::fabs(v.x) < 0.2f && std::fabs(v.y) < 0.2f && std::fabs(v.z) < 0.05f;
  CHECK(finite);

  // Нормали за виртуалните ръце: по една на връх, единични, сочат навън. Навън = от най-близката точка по костите
  // (отсечките между ставите, които AppendHand свързва) към върха. Върхове, заровени в друга кост (по-близо до оста
  // ѝ от радиуса - 0.5 мм), не се виждат и се пропускат: при първия опит без това излязоха 96.9% (19584 върха),
  // разликата е от сферите на основите на пръстите, които влизат една в друга.
  std::vector<Vec3> nt, nn;
  CHECK(AppendHand(nt, hand, style, &nn) == n_tris && nn.size() == nt.size() &&
        std::memcmp(nt.data(), ht.data(), ht.size() * sizeof(Vec3)) == 0);  // нормалите не сменят геометрията
  std::vector<std::pair<int, int>> bones = {{kWrist, kThumbMetacarpal}, {kIndexProximal, kMiddleProximal},
                                            {kMiddleProximal, kRingProximal}, {kRingProximal, kLittleProximal},
                                            {kThumbProximal, kIndexProximal}};
  for (int i = kThumbMetacarpal; i < kThumbTip; ++i) bones.push_back({i, i + 1});
  for (int base = kIndexMetacarpal; base < kHandJoints; base += 5) {
    bones.push_back({kWrist, base});
    for (int i = base; i < base + 4; ++i) bones.push_back({i, i + 1});
  }
  auto dot = [](Vec3 a, Vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; };
  size_t unit = 0, outward = 0, visible = 0;
  for (size_t i = 0; i < nt.size(); ++i) {
    if (std::fabs(dot(nn[i], nn[i]) - 1.0f) < 1e-3f) ++unit;
    float best = 1e9f;
    Vec3 q{};
    bool buried = false;
    for (auto [ja, jb] : bones) {
      Vec3 pa = hand[ja].p, ab = Sub(hand[jb].p, pa);
      float tt = std::clamp(dot(Sub(nt[i], pa), ab) / dot(ab, ab), 0.0f, 1.0f);
      Vec3 c = Add(pa, Scale(ab, tt));
      float dist = std::sqrt(dot(Sub(nt[i], c), Sub(nt[i], c)));
      float rad = hand[ja].radius + (hand[jb].radius - hand[ja].radius) * tt + style.margin_m;
      buried |= dist < rad - 0.0005f;
      if (dist < best) best = dist, q = c;
    }
    if (buried) continue;
    ++visible;
    if (dot(nn[i], Sub(nt[i], q)) >= 0) ++outward;
  }
  CHECK(unit == nt.size());
  // Измерено: 5746 от 19584 върха са видими (половината от всяка сфера е в костта до нея) и всичките сочат навън.
  CHECK(visible > nt.size() / 5 && outward >= visible * 99 / 100);
  if (outward < visible * 99 / 100 || visible <= nt.size() / 5) std::printf("normals: %zu of %zu visible outward\n", outward, visible);

  // hands.ini: същият текст пише и Python (studio/pracing_mr/hands.py)
  std::string hands_path = path.substr(0, path.find_last_of("/\\") + 1) + "hands.ini";
  std::ifstream hf(hands_path, std::ios::binary);
  std::string hands_text((std::istreambuf_iterator<char>(hf)), {});
  HandStyle hs;
  CHECK(ParseHandStyle(hands_text, &hs));
  NEAR(hs.margin_m, 0.0065f, 1e-6);
  // v0.4: golden-ът получи mode/color/opacity; стойностите са различни от подразбиращите се, за да се види, че и
  // двата езика ги четат и пишат. v0.5.1: осветените ръце (mode virtual) са махнати -> silhouette, а плътността
  // е до 0.7 (при 1.0 силуетът в очилата беше просто бял) -> 0.55 вместо 0.85.
  CHECK(hs.mode == kHandSilhouette && hs.color[0] == 40 && hs.color[1] == 42 && hs.color[2] == 48);
  NEAR(hs.opacity, 0.55f, 1e-6);
  // v0.9.8: + hold_ms (задържане при изгубена ръка: с ръкавици мигаше); golden 450, по подразбиране 300
  CHECK(hs.hold_ms == 450 && HandStyle{}.hold_ms == 300);
  // 16.12: + finger_mm (дължина на пръстите); golden -4.5, по подразбиране 0, граници -20..+10 мм
  NEAR(hs.finger_m, -0.0045f, 1e-6);
  CHECK(HandStyle{}.finger_m == 0.0f);
  HandStyle finger_style;
  CHECK(ParseHandStyle("[hands]\nfinger_mm = -99\n", &finger_style) && finger_style.finger_m == kMinFingerM);
  CHECK(ParseHandStyle("[hands]\nfinger_mm = 99\n", &finger_style) && finger_style.finger_m == kMaxFingerM);
  CHECK(FormatHandStyle(HandStyle{}).find("finger_mm = 0.0\n") != std::string::npos);
  HandStyle hold_style;
  CHECK(ParseHandStyle("[hands]\nhold_ms = 99999\n", &hold_style) && hold_style.hold_ms == kMaxHandHoldMs);
  CHECK(ParseHandStyle("[hands]\nhold_ms = -5\n", &hold_style) && hold_style.hold_ms == 0);
  CHECK(FormatHandStyle(hs) == hands_text);
  // 24.12: + gloves (ръкавици, експериментално); golden 1, по подразбиране изключено, стар файл = изключено
  CHECK(hs.gloves && !HandStyle{}.gloves);
  HandStyle no_gloves;
  CHECK(ParseHandStyle("[hands]\nmargin_mm = 5.0\n", &no_gloves) && !no_gloves.gloves);
  // 30.12: + arms, arm_margin_mm (целите ръце, експериментално); стар файл = изключено, 5 мм
  CHECK(hs.arms && !HandStyle{}.arms && !no_gloves.arms);
  NEAR(hs.arm_margin_m, 0.0125f, 1e-6);
  NEAR(no_gloves.arm_margin_m, 0.005f, 1e-6);
  HandStyle arm_style;
  CHECK(ParseHandStyle("[hands]\narm_margin_mm = 99\n", &arm_style) && arm_style.arm_margin_m == kMaxArmMarginM);
  CHECK(ParseHandStyle("[hands]\narm_margin_mm = -99\n", &arm_style) && arm_style.arm_margin_m == kMinArmMarginM);
  HandStyle legacy;  // 17.12: старото mode virtual (v0.4) вече не се чете: .ini файловете са само от v0.14
  CHECK(!ParseHandStyle("[hands]\nmode = virtual\n", &legacy));
  CHECK(ParseHandStyle("[hands]\nopacity = 1.00\n", &legacy));
  NEAR(legacy.opacity, kMaxHandOpacity, 1e-6);
  HandStyle old_file;  // файл от v0.3 (само запас): режимът остава пасстру
  CHECK(ParseHandStyle("[hands]\nmargin_mm = 5.0\n", &old_file) && old_file.mode == kHandPassthrough);
  HandStyle bad_style;
  CHECK(!ParseHandStyle("[hands]\nmode = glove\n", &bad_style) && bad_style.mode == kHandPassthrough);
  HandStyle sil;
  CHECK(ParseHandStyle("[hands]\nmode = silhouette\n", &sil) && sil.mode == kHandSilhouette);
  CHECK(FormatHandStyle(sil).find("mode = silhouette\n") != std::string::npos);
  CHECK(!ParseHandStyle("[hands]\ncolor = 1 2\n", &bad_style));
  CHECK(ParseHandStyle("[hands]\ncolor = 300 -5 7\nopacity = 0\n", &bad_style));
  CHECK(bad_style.color[0] == 255 && bad_style.color[1] == 0 && bad_style.color[2] == 7);
  NEAR(bad_style.opacity, 0.1f, 1e-6);  // поне 0.1: напълно прозрачните ръце са безсмислени
  HandStyle keep;
  CHECK(!ParseHandStyle("[other]\nmargin_mm = 1\n", &keep) && keep.margin_m == HandStyle{}.margin_m);
  CHECK(ParseHandStyle("[hands]\nmargin_mm = 99\nfuture_key = 3\n", &keep));
  NEAR(keep.margin_m, 0.030f, 1e-6);  // ограничено до 30 мм, непознатите ключове се пропускат
  CHECK(ParseHandStyle("[hands]\nmargin_mm = -4\n", &keep));
  NEAR(keep.margin_m, -0.004f, 1e-6);  // 04.12: в минус = по-тънки ръце
  CHECK(ParseHandStyle("[hands]\nmargin_mm = -99\n", &keep));
  NEAR(keep.margin_m, kMinHandMarginM, 1e-6);

  // Черна рамка (fov_border.h): играта рисува 75% от тангенса на полето -> рамка само извън нейната част
  {
    const float a = 0.785398f;  // 45 градуса
    Fov view{-a, a, a, -a};
    auto scaled = [&](float k) {
      float b = std::atan(std::tan(a) * k);
      return Fov{-b, b, b, -b};
    };
    CHECK(FovBorder(view, view).empty());
    CHECK(FovBorder(view, scaled(0.9995f)).empty());  // под ~0.1%: шум, без рамка
    CHECK(FovBorder(view, scaled(1.2f)).empty());     // играта рисува повече: нищо за покриване
    CHECK(FovBorder(view, Fov{0.1f, -0.1f, 0.1f, -0.1f}).empty());  // невалидно поле: никога черен екран
    std::vector<Vec3> frame = FovBorder(view, scaled(0.75f));
    CHECK(frame.size() == 24);  // 4 правоъгълника
    auto inside = [&](float x, float y) {
      for (size_t i = 0; i + 2 < frame.size(); i += 3) {
        Vec3 p = frame[i], q = frame[i + 1], r = frame[i + 2];
        float d1 = (x - q.x) * (p.y - q.y) - (p.x - q.x) * (y - q.y);
        float d2 = (x - r.x) * (q.y - r.y) - (q.x - r.x) * (y - r.y);
        float d3 = (x - p.x) * (r.y - p.y) - (r.x - p.x) * (y - p.y);
        bool neg = d1 < 0 || d2 < 0 || d3 < 0, pos = d1 > 0 || d2 > 0 || d3 > 0;
        if (!(neg && pos)) return true;
      }
      return false;
    };
    CHECK(!inside(0, 0) && !inside(0.74f, 0.74f) && !inside(-0.74f, 0));      // картината на играта
    CHECK(inside(0.76f, 0) && inside(0, -0.76f) && inside(-0.99f, 0.99f));    // ивицата около нея
    for (const Vec3& v : frame) CHECK(v.z == kBorderDepth && v.z < 1.0f);         // зад всичко, но минава LESS с 1
    // Асиметрично поле (като на Quest): играта е по-тясна само вляво
    Fov asym{-0.9f, 0.7f, 0.8f, -0.85f};
    Fov game = asym;
    game.left = -0.8f;
    std::vector<Vec3> one = FovBorder(asym, game);
    CHECK(one.size() == 6);
    NEAR(one[0].x, -1.0f, 1e-6);
  }

  // Намалено поле на играта (fov_crop.h)
  {
    Fov quest{-0.9f, 0.75f, 0.8f, -0.85f};  // асиметрично, като едно око на Quest 3 (радиани)
    FovCrop crop{0.75f, 0.75f, 0.70f, 0.70f};  // навън, навътре, нагоре, надолу (27.11: беше едно хоризонтално)
    Fov c = CropFov(quest, crop);
    NEAR(std::tan(c.left), std::tan(quest.left) * 0.75f, 1e-5);
    NEAR(std::tan(c.right), std::tan(quest.right) * 0.75f, 1e-5);
    NEAR(std::tan(c.up), std::tan(quest.up) * 0.70f, 1e-5);
    NEAR(std::tan(c.down), std::tan(quest.down) * 0.70f, 1e-5);
    CHECK(c.left < 0 && c.down < 0);  // знаците остават
    Fov same = CropFov(quest, FovCrop{});
    NEAR(same.left, quest.left, 1e-6);
    CHECK(!FovCrop{}.Active() && crop.Active());
    // Резолюция: същата плътност на пикселите, в границите на runtime-а
    CHECK(CropSize(2304, 0.75f, 4096) == 1728 && CropSize(2436, 0.70f, 4096) == 1705);
    CHECK(CropSize(100, 0.01f, 4096) == 16 && CropSize(3000, 1.0f, 2048) == 2048);
    // Рамката покрива точно изрязаното: в NDC на пълното поле границата на играта е там, където тангентът е k пъти
    std::vector<Vec3> frame = FovBorder(quest, c);
    CHECK(frame.size() == 24);
    float l = std::tan(quest.left), r = std::tan(quest.right);
    float edge_x = (2 * std::tan(c.right) - (r + l)) / (r - l);  // NDC x на десния край на играта
    bool has_edge = false;
    for (const Vec3& v : frame) has_edge |= std::fabs(v.x - edge_x) < 1e-5f;
    CHECK(has_edge);
    // fov.ini: същият текст пише Python (studio/pracing_mr/fov.py)
    std::string fov_path = path.substr(0, path.find_last_of("/\\") + 1) + "fov.ini";
    std::ifstream ff(fov_path, std::ios::binary);
    std::string fov_text((std::istreambuf_iterator<char>(ff)), {});
    FovCrop fc;
    CHECK(ParseFovCrop(fov_text, &fc));
    NEAR(fc.outer, 0.75f, 1e-6);  // 27.11: golden-ът е с навън/навътре поотделно (беше horizontal 0.75)
    NEAR(fc.inner, 0.90f, 1e-6);
    // навън е вляво за лявото око и вдясно за дясното
    FovCrop oi;
    oi.outer = 0.5f;
    Fov l_eye = CropFov(quest, oi, 0), r_eye = CropFov(quest, oi, 1);
    NEAR(std::tan(l_eye.left), std::tan(quest.left) * 0.5f, 1e-5);
    NEAR(l_eye.right, quest.right, 1e-6);
    NEAR(std::tan(r_eye.right), std::tan(quest.right) * 0.5f, 1e-5);
    NEAR(r_eye.left, quest.left, 1e-6);
    // v0.9.2: вертикално несиметрично (up/down вместо vertical); golden-ът е с различни стойности
    NEAR(fc.up, 0.70f, 1e-6);
    NEAR(fc.down, 0.55f, 1e-6);
    CHECK(FormatFovCrop(fc) == fov_text);
    // несиметрично: нагоре и надолу се режат поотделно, резолюцията по y следва точно
    Fov asym_eye{-0.9f, 0.7f, 0.8f, -0.9f};
    FovCrop ud;
    ud.up = 0.5f;
    ud.down = 0.8f;
    Fov cut = CropFov(asym_eye, ud);
    NEAR(std::tan(cut.up), std::tan(0.8f) * 0.5f, 1e-5);
    NEAR(std::tan(cut.down), std::tan(-0.9f) * 0.8f, 1e-5);
    float ux = 0, uy = 0;
    CropRatio(asym_eye, cut, &ux, &uy);
    NEAR(ux, 1.0f, 1e-6);
    NEAR(uy, (std::tan(0.8f) * 0.5f + std::tan(0.9f) * 0.8f) / (std::tan(0.8f) + std::tan(0.9f)), 1e-5);
    // v0.8.2: golden-ът получи border (цвят на рамката) 40 90 200; стар файл без него остава черен
    CHECK(fc.border[0] == 40 && fc.border[1] == 90 && fc.border[2] == 200);
    FovCrop old_fov;
    CHECK(ParseFovCrop("[fov]\nouter = 0.8\n", &old_fov) && old_fov.border[0] == 0 && old_fov.border[2] == 0);
    CHECK(!ParseFovCrop("[fov]\nborder = 1 2\n", &old_fov));
    FovCrop fov_keep;
    CHECK(!ParseFovCrop("[other]\nouter = 0.6\n", &fov_keep) && !fov_keep.Active());
    CHECK(!ParseFovCrop("[fov]\nouter = x\n", &fov_keep) && !fov_keep.Active());
    // 17.12: старите horizontal/vertical (до v0.9.2) вече не се четат: пропускат се като непознати
    CHECK(ParseFovCrop("[fov]\nouter = 0.1\nup = 7\nhorizontal = 0.5\nfuture = 1\n", &fov_keep));
    NEAR(fov_keep.outer, kMinFovCrop, 1e-6);  // под минимума се ограничава
    NEAR(fov_keep.inner, 1.0f, 1e-6);
    NEAR(fov_keep.up, 1.0f, 1e-6);
    // INI: коментари, празни редове, интервали около = и чужди секции
    FovCrop ini_c;
    CHECK(ParseFovCrop("; comment\n\n[other]\nouter = 0.3\n[fov]\n  outer=0.8  \n# x\ninner =\n", &ini_c));
    NEAR(ini_c.outer, 0.8f, 1e-6);
    NEAR(ini_c.inner, 1.0f, 1e-6);  // `inner =` без стойност = липсва
    CHECK(!ParseFovCrop("[fov]\nouter 0.8\n", &ini_c));  // ред без = : счупен файл
    CHECK(!ParseFovCrop("outer = 0.8\n", &ini_c));        // без секция
  }

  // Качество на слоя (layer_quality.h): golden общ с Python
  {
    std::string q_path = path.substr(0, path.find_last_of("/\\") + 1) + "layer.ini";
    std::ifstream qf(q_path, std::ios::binary);
    std::string q_text((std::istreambuf_iterator<char>(qf)), {});
    LayerQuality q;
    // 10.12: golden с edge (не по подразбиране, за да личи, че се чете); 12.12: и hide_hands 0
    // 17.12: recenter_auto е махнат (не се ползваше от 11.12)
    CHECK(ParseLayerQuality(q_text, &q) && q.msaa == 2 && q.edge == 3 && !q.hide_hands && q.recenter_headset);
    LayerQuality q_def;
    CHECK(q_def.hide_hands);
    CHECK(ParseLayerQuality("[layer]\nmsaa = 2\nrecenter_auto = 1\n", &q_def) && q_def.hide_hands && !q_def.recenter_headset);
    CHECK(FormatLayerQuality(q) == q_text);
    LayerQuality q_odd;
    CHECK(ParseLayerQuality("[layer]\nmsaa = 3\n", &q_odd) && q_odd.msaa == 2);
    CHECK(!ParseLayerQuality("[layer]\nmsaa = x\n", &q_odd));
    CHECK(ParseLayerQuality("[layer]\nedge = 20\n", &q_odd) && q_odd.edge == kMaxEdge);
    CHECK(q.key[0] == 128 && q.key[1] == 0 && q.key[2] == 128);  // 10.12: цветът на ключа от golden
    CHECK(ParseLayerQuality("[layer]\nkey = 0 300 -5\nmsaa = 1\n", &q_odd) && q_odd.key[0] == 0 &&
          q_odd.key[1] == 255 && q_odd.key[2] == 0 && q_odd.msaa == 1);
    CHECK(!ParseLayerQuality("[layer]\nkey = 1 2\n", &q_odd));
  }

  // Емулиран поглед (gaze.h): файлът и посоката
  {
    GazeConfig gc;
    CHECK(!gc.on);  // без файл: изключено
    CHECK(ParseGaze("[gaze]\non = 1\npitch = -15\n", &gc) && gc.on && gc.pitch_deg == -15.0f);
    GazeConfig g_back;
    CHECK(ParseGaze(FormatGaze(gc), &g_back) && g_back.on && g_back.pitch_deg == -15.0f);
    GazeConfig g_clamp;
    CHECK(ParseGaze("[gaze]\non = 1\npitch = -90\n", &g_clamp) && g_clamp.pitch_deg == kMinGazePitchDeg);
    CHECK(!ParseGaze("[gaze]\npitch = x\n", &g_clamp) && g_clamp.pitch_deg == kMinGazePitchDeg);
    CHECK(!ParseGaze("[fov]\non = 1\n", &g_clamp));

    const Pose g_none{{0, 0, 0, 1}, {0, 0, 0}};
    // глава права в (0, 1.2, 0): погледът тръгва от главата и сочи напред (-z) и надолу с 15°
    Pose g_head{{0, 0, 0, 1}, {0, 1.2f, 0}};
    Pose g_gz = GazePose(g_head, -15.0f, g_none);
    Vec3 g_fwd = Rotate(g_gz.q, {0, 0, -1});
    NEAR(g_gz.p.y, 1.2f, 1e-6f);
    NEAR(g_fwd.y, -std::sin(15.0f * 3.14159265f / 180), 1e-5f);
    NEAR(g_fwd.z, -std::cos(15.0f * 3.14159265f / 180), 1e-5f);
    NEAR(g_fwd.x, 0.0f, 1e-6f);
    // глава завъртяна наляво с 90° (гледа към -x): надолу остава надолу, напред е -x
    Pose g_left{QuatAxisAngle({0, 1, 0}, 3.14159265f / 2), {0, 1.2f, 0}};
    Vec3 g_f2 = Rotate(GazePose(g_left, -15.0f, g_none).q, {0, 0, -1});
    NEAR(g_f2.x, -std::cos(15.0f * 3.14159265f / 180), 1e-5f);
    NEAR(g_f2.y, -std::sin(15.0f * 3.14159265f / 180), 1e-5f);
    NEAR(g_f2.z, 0.0f, 1e-5f);
    // наклонена глава (гледа нагоре с 20°): наклонът е спрямо главата -> -15 + 20 = 5° нагоре
    Pose g_up{QuatAxisAngle({1, 0, 0}, 20.0f * 3.14159265f / 180), {0, 1.2f, 0}};
    Vec3 g_f3 = Rotate(GazePose(g_up, -15.0f, g_none).q, {0, 0, -1});
    NEAR(g_f3.y, std::sin(5.0f * 3.14159265f / 180), 1e-5f);
  }

  // Действия и клавиши (actions.h): golden общ с Python
  {
    std::string b_path = path.substr(0, path.find_last_of("/\\") + 1) + "bindings.ini";
    std::ifstream bf(b_path, std::ios::binary);
    std::string b_text((std::istreambuf_iterator<char>(bf)), {});
    Bindings bb;
    CHECK(ParseBindings(b_text, &bb));
    CHECK(bb.keys[kActWheelToggle].key == vk::kF1 + 4 && !bb.keys[kActWheelToggle].ctrl);
    // 16.12: hands_mode/border/запасът са махнати; пренаредените клавиши в golden са на hands_toggle и recenter
    CHECK(bb.keys[kActHandsToggle].ctrl && !bb.keys[kActHandsToggle].alt && bb.keys[kActHandsToggle].key == 'V');
    CHECK(bb.keys[kActPause].key == 0);  // none
    CHECK(bb.keys[kActPerfToggle].key == vk::kF1 + 5);  // 24.12: ново действие, добавено и в golden файла
    CHECK(bb.keys[kActRecenter].alt && !bb.keys[kActRecenter].ctrl && bb.keys[kActRecenter].key == vk::kSpace);
    CHECK(FormatBindings(bb) == b_text);
    // по подразбиране: точно сегашните Ctrl+Alt клавиши (без махнатите A и O)
    Bindings def;
    CHECK(def.keys[kActRecenter].key == vk::kSpace && def.keys[kActRecenter].ctrl && def.keys[kActRecenter].alt);
    // 14.12: overlay Ctrl+F12, стрелките му с Ctrl (без Alt); в golden файла menu_down е пренаредено на Alt+Down
    CHECK(def.keys[kActOverlay].key == vk::kF1 + 11 && def.keys[kActOverlay].ctrl && !def.keys[kActOverlay].alt);
    CHECK(def.keys[kActMenuLeft].key == vk::kLeft && def.keys[kActMenuLeft].ctrl && !def.keys[kActMenuLeft].alt);
    CHECK(def.keys[kActMenuSelect].key == vk::kReturn && def.keys[kActMenuSelect].ctrl &&
          FormatCombo(def.keys[kActMenuSelect]) == "ctrl+Enter");  // 15.12
    CHECK(bb.keys[kActMenuDown].alt && !bb.keys[kActMenuDown].ctrl && bb.keys[kActMenuDown].key == vk::kDown);
    CHECK(FormatBindings(def).find("wheel_toggle = ctrl+alt+M\n") != std::string::npos);
    // всяко име на клавиш се чете обратно в същия клавиш
    int named = 0;
    for (int key = 1; key < 256; ++key) {
      std::string n = KeyName(key);
      if (n.empty()) continue;
      ++named;
      CHECK(KeyFromName(n) == key);
    }
    // букви, цифри, F1-F12, стрелки и др., интервал, препинателни; 15.12: + Enter (Ctrl+Enter в overlay-а)
    CHECK(named == 26 + 10 + 12 + 10 + 1 + 10 + 1);
    CHECK(KeyFromName("m") == 'M' && KeyFromName("F13") == 0 && KeyFromName("Foo") == 0);
    Bindings keep_b;
    CHECK(!ParseBindings("[bindings]\nwheel_toggle = ctrl+alt+Nope\n", &keep_b));
    CHECK(!ParseBindings("[other]\n", &keep_b));
    // 16.12: махнатите действия (reload, border) в стар файл се пропускат като непознати
    CHECK(ParseBindings("[bindings]\nfuture_action = ctrl+Q\nreload = none\nborder = alt+B\npause = none\n", &keep_b));
    CHECK(keep_b.keys[kActPause].key == 0 && keep_b.keys[kActWheelToggle].key == 'M');  // липсващите: подразб.
    // новите действия се добавят в края, старите битове остават: 24.12 perf_toggle, 26.12 shifter_toggle, 27.12
    // buttonbox_toggle и legs_toggle, legs_compare (29.12: след сливането са в реда, в който излизат)
    CHECK(kActPerfToggle == 10 && FormatCombo(def.keys[kActPerfToggle]) == "ctrl+alt+F");
    CHECK(kActRecenter == 9 && std::string(ActionTable()[kActRecenter].name) == "recenter");
    CHECK(kActButtonBoxToggle == 12 && std::string(ActionTable()[kActButtonBoxToggle].name) == "buttonbox_toggle" && def.keys[kActButtonBoxToggle].key == 'B' && def.keys[kActShifterToggle].key == 'G');
    CHECK(std::string(ActionTable()[kActionCount - 1].name) == "legs_compare");
    CHECK(def.keys[kActRecenter].key == vk::kSpace && def.keys[kActRecenter].ctrl && def.keys[kActRecenter].alt);
  }

  // 10.12: рецентриране спрямо седалката (seat.h)
  {
    Pose look{{0, 0, 0, 1}, {0.0f, 1.2f, 0.0f}};                         // гледа към -Z
    NEAR(SeatFromHead(look).yaw_deg, 0.0f, 1e-3);
    Pose turned{QuatAxisAngle({0, 1, 0}, 90.0f * kDegToRad), {0, 1.2f, 0}};  // завъртяна наляво: гледа към -X
    NEAR(SeatFromHead(turned).yaw_deg, 90.0f, 1e-3);
    // гледа надолу към волана (наклон 35°) и леко наклонена встрани: седалката е само по хоризонтала
    Pose down{QuatMul(QuatAxisAngle({0, 1, 0}, 20.0f * kDegToRad),
                      QuatMul(QuatAxisAngle({1, 0, 0}, -35.0f * kDegToRad), QuatAxisAngle({0, 0, 1}, 8.0f * kDegToRad))),
              {0.1f, 1.1f, 0.2f}};
    NEAR(SeatFromHead(down).yaw_deg, 20.0f, 0.5f);

    SeatFrame sa;
    sa.p = {0.0f, 1.2f, 0.0f};
    WheelPlacement w;
    w.p = {0.05f, 0.9f, -0.45f};
    w.yaw_deg = 3;
    w.pitch_deg = -12;
    // същото място: нищо не мърда
    WheelPlacement same = RecenterPlacement(sa, sa, w);
    NEAR(same.p.x, w.p.x, 1e-5);
    NEAR(same.p.z, w.p.z, 1e-5);
    NEAR(same.yaw_deg, w.yaw_deg, 1e-3);
    // пространството се е разместило (свалени очила): същата глава е на (0.3, 1.25, 0.2), завъртяна с 40°
    SeatFrame sb;
    sb.p = {0.3f, 1.25f, 0.2f};
    sb.yaw_deg = 40;
    WheelPlacement moved = RecenterPlacement(sa, sb, w);
    Vec3 rel = Rotate(QuatAxisAngle({0, 1, 0}, 40.0f * kDegToRad), Sub(w.p, sa.p));
    NEAR(moved.p.x, sb.p.x + rel.x, 1e-4);
    NEAR(moved.p.y, sb.p.y + rel.y, 1e-4);
    NEAR(moved.p.z, sb.p.z + rel.z, 1e-4);
    NEAR(moved.yaw_deg, 43.0f, 0.05f);
    NEAR(moved.pitch_deg, -12.0f, 0.05f);                              // наклонът на волана остава
    // и обратно: пак при старата седалка -> старото място
    WheelPlacement back_w = RecenterPlacement(sb, sa, moved);
    NEAR(back_w.p.x, w.p.x, 1e-4);
    NEAR(back_w.p.z, w.p.z, 1e-4);
    NEAR(back_w.yaw_deg, w.yaw_deg, 0.05f);
    // седалката следва изместването на пространството като волана
    Pose sh{QuatAxisAngle({0, 1, 0}, 30.0f * kDegToRad), {0.1f, -0.2f, 0.05f}};
    SeatFrame a2 = ShiftSeat(sh, sa);
    NEAR(a2.yaw_deg, 30.0f, 1e-3);
    NEAR(a2.p.y, 1.0f, 1e-4);
    // файлът
    SeatFrame rs;
    CHECK(ParseSeat(FormatSeat(sb), &rs) && std::fabs(rs.p.z - 0.2f) < 1e-5 && std::fabs(rs.yaw_deg - 40) < 1e-3);
    CHECK(!ParseSeat("[other]\nposition = 0 0 0\nyaw = 0\n", &rs) && !ParseSeat("garbage", &rs));
    CHECK(!ParseSeat("[seat]\nposition = 0 0 0\n", &rs));  // без yaw
    CHECK(FormatSeat(sb).find("[seat]\nposition = ") == 0);
  }

  // Видим ли е воланът (SphereInFrustum): око в 0, гледа към -Z, 45 градуса във всяка посока
  {
    Mat4 vp = ProjectionD3D(Fov{-0.785398f, 0.785398f, 0.785398f, -0.785398f}, 0.05f, 100.0f);
    CHECK(SphereInFrustum(vp, {0, 0, -0.5f}, 0.15f));       // точно отпред
    CHECK(!SphereInFrustum(vp, {0, 0, 0.5f}, 0.15f));       // зад главата
    CHECK(!SphereInFrustum(vp, {2.0f, 0, -0.5f}, 0.15f));   // далеч вдясно
    CHECK(SphereInFrustum(vp, {0.6f, 0, -0.5f}, 0.15f));    // центърът е извън (x > z), но ръбът влиза
    CHECK(!SphereInFrustum(vp, {0.8f, 0, -0.5f}, 0.15f));   // целият е извън
    CHECK(SphereInFrustum(vp, {0, -0.6f, -0.5f}, 0.15f) && !SphereInFrustum(vp, {0, -0.8f, -0.5f}, 0.15f));
    CHECK(!SphereInFrustum(vp, {0, 0, -200.0f}, 0.15f));    // отвъд далечната равнина
  }

  // Каска (helmet.h): golden от Python, 4x2 пиксела, span 1.5 x 0.75; alpha горе 255 0 0 255, долу 255 0 128 255
  {
    std::string h_path = path.substr(0, path.find_last_of("/\\") + 1) + "helmet_v1.bin";
    std::ifstream hf2(h_path, std::ios::binary);
    std::string h_data((std::istreambuf_iterator<char>(hf2)), {});
    HelmetImage hi;
    CHECK(ParseHelmet(h_data, &hi) && hi.width == 4 && hi.height == 2 && hi.Valid());
    NEAR(hi.span_x, 1.5f, 1e-6);
    NEAR(hi.span_y, 0.75f, 1e-6);
    CHECK(HelmetAlphaAt(hi, -1.0f, 0.3f) == 255 && HelmetAlphaAt(hi, -0.3f, 0.3f) == 0);
    CHECK(HelmetAlphaAt(hi, 0.3f, -0.3f) == 128 && HelmetAlphaAt(hi, 1.0f, -0.3f) == 255);
    CHECK(HelmetAlphaAt(hi, 5.0f, 5.0f) == 255);  // извън картината: ръбът ѝ
    CHECK(hi.rgba[0] == 10 && hi.rgba[1] == 20 && hi.rgba[2] == 30);
    HelmetImage bad_h;
    CHECK(!ParseHelmet(h_data.substr(0, h_data.size() - 1), &bad_h));  // скъсан файл
    std::string wrong = h_data;
    wrong[0] = 'X';
    CHECK(!ParseHelmet(wrong, &bad_h));
  }

  // Прозорец (отворът на каската) върху несиметричното поле на Quest и запомненото поле на очите
  {
    Fov eye{-0.94f, 0.70f, 0.77f, -0.96f};  // ~ лявото око на Quest 3 (радиани): навън по-широко, към носа по-тясно
    FovCrop w;
    w.window[0] = 0.9f, w.window[1] = 0.9f, w.window[2] = 0.6f, w.window[3] = 0.7f;
    CHECK(w.Active() && w.WindowActive());
    Fov c = CropFov(eye, w);
    NEAR(std::tan(c.left), -0.9f, 1e-5);    // навън: режe се до прозореца
    NEAR(c.right, 0.70f, 1e-6);             // към носа окото е по-тясно от прозореца: остава
    NEAR(std::tan(c.up), 0.6f, 1e-5);
    NEAR(std::tan(c.down), -0.7f, 1e-5);
    float rx = 0, ry = 0;
    CropRatio(eye, c, &rx, &ry);
    NEAR(rx, (0.9f + std::tan(0.70f)) / (std::tan(0.94f) + std::tan(0.70f)), 1e-5);
    NEAR(ry, 1.3f / (std::tan(0.77f) + std::tan(0.96f)), 1e-5);
    // прозорец, който не се пресича с окото: без рязане
    FovCrop far;
    far.window[0] = 0.1f, far.window[1] = 0.1f, far.window[2] = 0.1f, far.window[3] = 0.1f;
    Fov odd_eye{0.2f, 0.9f, 0.5f, -0.5f};
    NEAR(CropFov(odd_eye, far).left, 0.2f, 1e-6);
    // запомненото поле
    DisplayFov dfov;
    dfov.eyes[0] = eye;
    dfov.eyes[1] = Fov{-0.70f, 0.94f, 0.77f, -0.96f};
    dfov.width = 3072;
    dfov.height = 3264;
    DisplayFov d_back;
    CHECK(ParseDisplayFov(FormatDisplayFov(dfov), &d_back) && d_back.valid);
    NEAR(d_back.eyes[1].right, 0.94f, 1e-5);
    CHECK(d_back.width == 3072 && d_back.height == 3264);
    // файл до v0.9.4 (без size): чете се, резолюцията не се знае
    CHECK(ParseDisplayFov("[display]\nleft = -1 1 1 -1\nright = -1 1 1 -1\n", &d_back) && d_back.width == 0);
    CHECK(!ParseDisplayFov("[display]\nleft = 1 0 1 0\nright = 0 1 1 0\n", &d_back));
    // 03.12: скок на пространство (нулиране): бавното движение не е скок, 10 см или 30° за кадър е
    {
      SpaceWatch sw;
      float dp = 0, dr = 0;
      Pose pa{{0, 0, 0, 1}, {0, 1.2f, 0}};
      CHECK(!sw.Update(pa, &dp, &dr));                       // първата поза: само се запомня
      Pose pb = pa;
      pb.p.x += 0.01f;                                      // 1 см: глава
      CHECK(!sw.Update(pb, &dp, &dr) && dp < 0.011f);
      Pose pc = pb;
      pc.p.z += 0.10f;                                      // 10 см наведнъж: нулиране
      CHECK(sw.Update(pc, &dp, &dr));
      NEAR(dp, 0.10f, 1e-4);
      Pose pd = pc;
      pd.q = {0, std::sin(0.2618f), 0, std::cos(0.2618f)};  // 30° около вертикалата
      CHECK(sw.Update(pd, &dp, &dr));
      NEAR(dr, 30.0f, 0.05f);
      // 18.12: с времето на кадрите: 10 см за 11 ms е скок, 19 см за 290 ms (зареждане в AC EVO) не е
      SpaceWatch st;
      Pose h0{{0, 0, 0, 1}, {0.10f, 1.20f, -0.11f}}, h1 = h0, h2;
      CHECK(!st.Update(h0, &dp, &dr, 100.000));
      h1.p.z += 0.10f;
      CHECK(st.Update(h1, &dp, &dr, 100.011));
      h2 = h1;
      h2.p.z += 0.19f;
      CHECK(!st.Update(h2, &dp, &dr, 100.301) && dp > 0.18f);
      CHECK(!st.Update(h2, &dp, &dr, 100.312));                // следващият кадър: наравно с последната поза
      // 29.12 (iRacing): нулиране с 3 см и 10° (под границите за скок) по време на завъртане на главата с 60°/s:
      // малък скок, и изместването е точно неговото, без движението на главата. Самото движение не е скок.
      SpaceWatch sm;
      auto turned = [](float deg) { return Pose{QuatAxisAngle({0, 1, 0}, deg * kDegToRad), {0.0f, 1.1f, 0.0f}}; };
      for (int i = 0; i < 20; ++i) CHECK(!sm.Update(turned(i * 0.66f), &dp, &dr, 5 + i * 0.011) && !sm.step);
      const Pose reset{QuatAxisAngle({0, 1, 0}, 10 * kDegToRad), {0.03f, 0, 0}};
      CHECK(!sm.Update(ComposePose(reset, turned(20 * 0.66f)), &dp, &dr, 5 + 20 * 0.011) && sm.step);
      const Pose moved = LevelShift(sm.expected, sm.last);
      NEAR(SeatFromHead(moved).yaw_deg, 10.0f, 0.05f);
      NEAR(moved.p.x, 0.03f, 1e-3);
      CHECK(!sm.Update(ComposePose(reset, turned(21 * 0.66f)), &dp, &dr, 5 + 21 * 0.011) && !sm.step);
      // рязко тръгване на главата: най-много един кадър, после е движение (иначе воланът щеше да върви с нея)
      SpaceWatch go;
      int steps = 0;
      for (int i = 0; i < 30; ++i) steps += (go.Update(turned(i < 10 ? 0 : (i - 10) * 4.0f), &dp, &dr, 5 + i * 0.011), go.step);
      CHECK(steps == 1);
      // малък скок е нулиране само до събитието, веднъж, и ако след него главата е в началото
      ResetSteps rs;
      Pose ap, o{{0, 0, 0, 1}, {0.004f, 1.2f, 0.006f}}, away{{0, 0, 0, 1}, {0.06f, 1.2f, 0}};
      const Pose sh{QuatAxisAngle({0, 1, 0}, 8 * kDegToRad), {0.03f, 0, 0}};
      CHECK(!rs.OnStep(10.00, o, sh, &ap) && rs.OnEvent(10.036, &ap) && std::fabs(ap.p.x - 0.03f) < 1e-6);
      CHECK(!rs.OnStep(10.06, o, sh, &ap) && !rs.OnStep(10.09, o, sh, &ap));   // движението на главата след него: не
      CHECK(!rs.OnEvent(12.0, &ap) && !rs.OnStep(12.01, away, sh, &ap) && rs.OnStep(12.02, o, sh, &ap));
      CHECK(!rs.OnEvent(14.0, &ap) && !rs.OnStep(14.3, o, sh, &ap));           // далеч от събитието
      // Ctrl+F9 и Windows казва, че Ctrl е пуснат: брои се за натиснат до следващото му натискане
      CtrlLatch cl;
      cl.Update(1.0, true), cl.Update(1.1, false), cl.Opened(1.2);
      CHECK(cl.latched);
      cl.Update(2.0, false);
      CHECK(cl.latched);
      cl.Update(2.1, true);
      CHECK(!cl.latched);
      cl.Update(2.2, false), cl.Opened(5.0);
      CHECK(!cl.latched);                                      // отворен само с F9
    }
    // 09.12 (AC: свалени/сложени очила): STAGE се мести; воланът се мести със същото изместване, за да остане на
    // мястото си в стаята. Изместването е скокът на главата (истинската глава за кадър не мърда).
    {
      Pose shift{QuatAxisAngle({0, 1, 0}, 30.0f * kDegToRad), {0.1f, -0.238f, 0.05f}};   // старо -> ново
      Pose rhead{QuatAxisAngle({0, 1, 0}, 0.2f), {0.02f, 1.25f, 0.01f}};
      Pose rhead2 = ComposePose(shift, rhead);
      Pose got = SpaceShift(rhead, rhead2);
      Vec3 ra = Rotate(got.q, {1, 2, 3}), rb = Rotate(shift.q, {1, 2, 3});
      NEAR(ra.x, rb.x, 1e-4);
      NEAR(ra.z, rb.z, 1e-4);
      NEAR(got.p.y, -0.238f, 1e-4);
      WheelPlacement rw;
      rw.p = {0.0f, 0.85f, -0.4f};
      rw.yaw_deg = 5;
      rw.pitch_deg = -15;
      WheelPlacement w2 = ShiftPlacement(got, rw);
      Vec3 expect = Add(Rotate(shift.q, rw.p), shift.p);                 // точката в новите координати
      NEAR(w2.p.x, expect.x, 1e-4);
      NEAR(w2.p.y, expect.y, 1e-4);
      NEAR(w2.p.z, expect.z, 1e-4);
      NEAR(w2.yaw_deg, 35.0f, 0.05f);                                  // + завъртането на пространството
      NEAR(w2.pitch_deg, -15.0f, 0.05f);
      // скок без събитие не мести; със събитие до 1 s след него: да
      RecenterFollow rf;
      Pose ap;
      CHECK(!rf.OnJump(10.0, got, &ap));
      CHECK(!rf.OnEvent(12.0, &ap));                                   // скокът е 2 s преди събитието: не
      CHECK(rf.OnJump(12.5, got, &ap) && std::fabs(ap.p.y + 0.238f) < 1e-4);
      CHECK(!rf.OnJump(14.0, got, &ap));                               // прозорецът е минал
      // скок натам и обратно (в лога: 747 мм / 152°, после 744 мм / 147°), после истинското: сборът е истинското
      RecenterFollow rf2;
      Pose t1{QuatAxisAngle({0, 1, 0}, 2.6f), {0.4f, 0.06f, -0.6f}};
      Pose t1back = InversePose(t1);
      CHECK(!rf2.OnJump(20.00, t1, &ap) && !rf2.OnJump(20.10, t1back, &ap) && !rf2.OnJump(20.30, shift, &ap));
      CHECK(rf2.OnEvent(20.35, &ap));
      NEAR(ap.p.x, 0.1f, 1e-4);
      NEAR(ap.p.y, -0.238f, 1e-4);
      NEAR(ap.p.z, 0.05f, 1e-4);
      // 18.12 (лог от AC EVO + OFXR): главата на (5.78, 16.54, -10.99) и обратно (19.6 м), второто 0.85 s преди
      // събитието; тогава се взимаше само връщането и воланът отиваше на 20 м. Сега и двете се отказват.
      RecenterFollow rf3;
      Pose real{{0, 0, 0, 1}, {0.0f, 1.1f, -0.3f}}, bogus{QuatAxisAngle({0, 1, 0}, 2.2f), {5.78f, 16.54f, -10.99f}};
      CHECK(!rf3.OnJump(32.225, SpaceShift(real, bogus), &ap));
      CHECK(!rf3.OnJump(33.057, SpaceShift(bogus, real), &ap));
      CHECK(!rf3.OnEvent(33.908, &ap));                                // нищо за прилагане
      CHECK(!rf3.OnJump(33.910, SpaceShift(real, bogus), &ap));        // и в прозореца след събитието: не
      CHECK(rf3.OnJump(33.950, shift, &ap) && std::fabs(ap.p.y + 0.238f) < 1e-4);   // истинското: да
    }
    // кой е рязал полето: формата, който чете Studio (fov_check.py, тест test_fov_check.py със същия текст)
    FovState fs{Fov{-0.9f, 0.7f, 0.75f, -0.95f}, Fov{-0.8f, 0.6f, 0.7f, -0.9f}, Fov{-0.8f, 0.6f, 0.7f, -0.9f}};
    CHECK(FormatFovState(fs) ==
          "[fov_state]\nruntime = -0.900000 0.700000 0.750000 -0.950000\ngiven = -0.800000 0.600000 0.700000 "
          "-0.900000\ngame = -0.800000 0.600000 0.700000 -0.900000\n");
    CHECK(SameFov(fs.given, fs.game) && !SameFov(fs.runtime, fs.given));
  }

  // ComposePose: поза в пространството на играта -> в нашето (STAGE)
  {
    Pose parent{QuatAxisAngle({0, 1, 0}, 1.5707963f), {1, 0, 0}};  // завъртяно на 90 градуса около Y, изместено
    Pose child{{0, 0, 0, 1}, {0, 0, -1}};                            // 1 м напред в пространството на parent
    Pose c = ComposePose(parent, child);
    NEAR(c.p.x, 0.0f, 1e-5);  // напред (-Z) завъртяно на +90 около Y е -X; плюс отместването +1 по X
    NEAR(c.p.z, 0.0f, 1e-5);
    Pose ident = ComposePose(Pose{{0, 0, 0, 1}, {0, 0, 0}}, child);
    NEAR(ident.p.z, -1.0f, 1e-6);
    Quat q2 = ComposePose(parent, parent).q;  // 180 градуса около Y
    NEAR(std::fabs(q2.y), 1.0f, 1e-5);
  }

  // Поза -> позиция на волана (12.12: от махнатото местене с контролер; ползва се при рецентриране)
  {
    WheelPlacement w0;
    w0.p = {0.1f, 0.9f, -0.5f};
    w0.yaw_deg = 10;
    w0.pitch_deg = -12;
    WheelPlacement same = PlacementFromPose(ToPose(w0));
    NEAR(same.p.x, 0.1f, 1e-5);
    NEAR(same.p.z, -0.5f, 1e-5);
    NEAR(same.yaw_deg, 10.0f, 1e-3);
    NEAR(same.pitch_deg, -12.0f, 1e-3);
    // завъртане около оста на волана (кормуване): yaw и наклон остават
    WheelPlacement r = PlacementFromPose(ToPose(w0, 30.0f));
    NEAR(r.yaw_deg, 10.0f, 1e-3);
    NEAR(r.pitch_deg, -12.0f, 1e-3);
    Pose inv = ComposePose(InversePose(ToPose(w0)), ToPose(w0));
    NEAR(inv.p.x, 0.0f, 1e-5);
    NEAR(std::fabs(inv.q.w), 1.0f, 1e-5);
  }

  // 12.12: ръцете за играта (game_hands.h)
  {
    CHECK(HandMaskOfBinding("/user/hand/left/input/trigger/value") == 1);
    CHECK(HandMaskOfBinding("/user/hand/right/input/aim/pose") == 2);
    CHECK(HandMaskOfBinding("/user/eyes_ext/input/gaze_ext/pose") == 0);
    CHECK(HandMaskOfBinding("/user/hand/leftover/x") == 0);
    CHECK(HandOfSubaction("/user/hand/left") == 0 && HandOfSubaction("/user/hand/right") == 1);
    CHECK(HandOfSubaction("/user/head") == -1);
    const bool idle[2] = {false, false}, right[2] = {false, true}, both[2] = {true, true};
    CHECK(!HideFromGame(2, -1, idle));  // истински контролер: играта го получава
    CHECK(HideFromGame(2, -1, right));  // дясна ръка с жест: действието на дясната се крие
    CHECK(!HideFromGame(1, -1, right));  // лявата е контролер
    CHECK(!HideFromGame(3, -1, right));  // действие на двете ръце без subaction: лявата още е контролер
    CHECK(HideFromGame(3, -1, both));
    CHECK(HideFromGame(3, 1, right) && !HideFromGame(3, 0, right));  // със subaction: само тази ръка
    CHECK(!HideFromGame(0, -1, both));  // не е на ръка (погледът)
  }

  {
    // 15.12: мащабът на модела във wheel_pose.ini (беше височина, 14.12): пише се само ако не е 1
    WheelPlacement w;
    w.p = {0.1f, 0.9f, -0.5f};
    CHECK(FormatPlacement(w).find("scale") == std::string::npos);
    w.scale = 0.95f;
    WheelPlacement hb;
    CHECK(ParsePlacement(FormatPlacement(w), &hb));
    NEAR(hb.scale, 0.95f, 1e-5);
    const std::string pose_head = "[wheel_pose]\nposition = 0 1 2\nyaw = 3\npitch = 4\n";
    CHECK(ParsePlacement(pose_head, &hb));
    NEAR(hb.scale, 1.0f, 0);
    CHECK(!ParsePlacement(pose_head + "scale = x\n", &hb));
    CHECK(!ParsePlacement(pose_head + "scale = 9\n", &hb));        // извън 0.5..2
    CHECK(!ParsePlacement("[wheel_pose]\nposition = 0 1 2\nyaw = 3\n", &hb));  // без pitch
    CHECK(!ParsePlacement("[wheel_pose]\nposition = 0 1\nyaw = 3\npitch = 4\n", &hb));  // две числа
    // рецентриране и разместване на пространството: мащабът остава
    SeatFrame sa1, sb1;
    sb1.p = {0.2f, 0, 0};
    sb1.yaw_deg = 20;
    NEAR(RecenterPlacement(sa1, sb1, w).scale, 0.95f, 0);
  }

  {
    // 14.12: overlay-ът. Табове Wheel/Hands/Panel (15.12); Ctrl+стрелки: нагоре/надолу ред, наляво/надясно стойност
    WheelPlacement w;
    w.p = {0, 1, -0.5f};
    bool wheel_vis = true, hands_vis = true;
    int mode = 0;
    float margin = 0.004f, finger = 0.0f;
    OverlayTarget t;
    t.wheel = &w;
    t.placed = true;
    t.wheel_visible = &wheel_vis;
    t.hands_visible = &hands_vis;
    t.hand_mode = &mode;
    t.hand_margin_m = &margin;
    t.hand_finger_m = &finger;
    bool gloves = false;
    t.gloves = &gloves;
    bool arms = false;
    float arm_margin = 0.005f;
    t.arms = &arms, t.arm_margin_m = &arm_margin;
    PanelPlace panel;
    t.panel = &panel;
    OverlayMenu m;
    OverlayKeys k_up, k_down, k_left, k_right, fine_right;
    k_up.up = k_down.down = k_left.left = k_right.right = true;
    fine_right.right = fine_right.fine = true;
    CHECK(m.Apply(k_right, t) == kOvNone);  // затворен: нищо
    m.Open();
    CHECK(m.Current() == OvRow::kShowWheel);
    CHECK(m.Apply(k_right, t) == kOvShown && !wheel_vis);
    std::vector<OverlayLine> lines = m.Lines(t);
    CHECK(lines.size() == 14 && lines[0].label == "Wheel" && lines[1].value == "Off" && lines[1].selected);
    OverlayKeys k_enter;
    k_enter.select = true;
    CHECK(m.Apply(k_enter, t) == kOvShown && wheel_vis);  // 15.12: Enter превключва също
    m.Apply(k_down, t);  // Left / right
    CHECK(m.Apply(k_right, t) == kOvPose);
    NEAR(w.p.x, 0.005f, 1e-6);
    m.Apply(fine_right, t);
    NEAR(w.p.x, 0.006f, 1e-6);
    CHECK(m.Lines(t)[2].value == "+6 mm");
    m.Apply(k_down, t);  // Down / up
    m.Apply(k_left, t);
    NEAR(w.p.y, 0.995f, 1e-6);
    m.Apply(k_down, t);  // 29.12: Farther / closer, надясно = по-близо (+Z при yaw 0); беше обратно
    m.Apply(k_right, t);
    NEAR(w.p.z, -0.495f, 1e-6);
    m.Apply(k_down, t);  // Tilt
    m.Apply(k_right, t);
    NEAR(w.pitch_deg, -1.0f, 1e-6);  // 29.12: надясно = горният край назад, числото расте
    CHECK(m.Lines(t)[5].value == "1.0\xC2\xB0");
    m.Apply(k_down, t);  // Turn: надясно -> yaw намалява (като „Turn right“), показва се +1.0°
    m.Apply(k_right, t);
    NEAR(w.yaw_deg, -1.0f, 1e-6);
    CHECK(m.Lines(t)[6].value == "1.0\xC2\xB0");
    m.Apply(k_down, t);  // Model size (15.12, вместо височината), до границата
    for (int i = 0; i < 50; ++i) m.Apply(k_left, t);
    NEAR(w.scale, kMinWheelScale, 1e-6);
    CHECK(m.Lines(t)[7].value == "80.0 %");
    CHECK(m.Apply(k_enter, t) == kOvNone);  // Enter не мени числа
    m.Apply(k_down, t);  // 31.12: Follow the cameras: 1..1.25, не мести волана
    CHECK(m.Lines(t)[8].value == "Off" && m.Apply(k_right, t) == kOvPanel && m.Lines(t)[8].value == "101.0 %");
    for (int i = 0; i < 50; ++i) m.Apply(k_right, t);
    NEAR(t.panel->wheel_stretch, kMaxWheelStretch, 1e-6);
    for (int i = 0; i < 50; ++i) m.Apply(k_left, t);
    CHECK(t.panel->wheel_stretch == 1.0f && m.Lines(t)[8].value == "Off");
    m.Apply(k_down, t);  // 31.12: рисуваният волан: 0..100 %; редът за ръцете го има само с него и не мести избрания
    CHECK(m.Lines(t)[9].value == "Off (cameras)" && m.Apply(k_right, t) == kOvPanel && m.Lines(t)[9].value == "5 %, rim first");
    for (int i = 0; i < 50; ++i) m.Apply(k_right, t);
    CHECK(t.panel->wheel_picture == 1.0f && m.Lines(t)[9].value == "All of it");
    m.SetPicture(true);
    CHECK(m.Current() == OvRow::kWheelPicture && m.Lines(t)[10].value == "From 15 mm");
    m.Apply(k_down, t);
    for (int i = 0; i < 9; ++i) m.Apply(k_left, t);
    CHECK(t.panel->hands_behind_m < 0 && m.Lines(t)[10].value == "Off");
    m.Apply(k_down, t);
    m.open = true;
    m.SetPicture(false);
    CHECK(m.Current() == OvRow::kSave);
    m.SetPicture(true);
    CHECK(m.Current() == OvRow::kSave);
    m.SetPicture(false);
    CHECK(m.Lines(t)[11].value == "Nothing saved" && !m.Lines(t)[11].button);
    CHECK(m.Apply(k_enter, t) == kOvSave);
    t.has_saved = true;
    m.Apply(k_down, t);
    CHECK(m.Lines(t)[11].value == "Load" && m.Lines(t)[11].button && m.Apply(k_right, t) == kOvLoad);
    t.has_saved = false;
    CHECK(m.Apply(k_enter, t) == kOvNone);
    m.Apply(k_down, t);
    CHECK(m.Apply(k_left, t) == kOvRecenter && m.Lines(t)[12].button);
    m.Apply(k_down, t);
    CHECK(m.Apply(k_enter, t) == kOvPlaceFront);
    m.Apply(k_down, t);  // от последния ред -> табовете
    CHECK(m.Current() == OvRow::kTabs);
    m.Apply(k_up, t);
    CHECK(m.Current() == OvRow::kPlaceFront);
    m.Apply(k_down, t);
    m.Apply(k_right, t);  // таб Hands
    // 16.12: 5 реда (+ Finger length); 24.12: 6 (+ Gloves); 30.12: 7 (+ Show my arms)
    CHECK(m.tab == OverlayMenu::kTabHands && m.Rows().size() == 7 && m.Lines(t)[0].label == "Hands");
    m.Apply(k_down, t);
    m.Apply(k_down, t);  // Look
    CHECK(m.Apply(k_right, t) == kOvHands && mode == 1 && m.Lines(t)[2].value == "Silhouette");
    m.Apply(k_down, t);
    m.Apply(k_left, t);
    NEAR(margin, 0.003f, 1e-6);
    for (int i = 0; i < 100; ++i) m.Apply(k_left, t);
    NEAR(margin, t.min_margin_m, 1e-6);
    m.Apply(k_down, t);  // Finger length: от 0, по 1 мм (Shift 0.5), до границите
    CHECK(m.Lines(t)[4].label == "Finger length" && m.Lines(t)[4].value == "0.0 mm");
    CHECK(m.Apply(k_left, t) == kOvHands);
    NEAR(finger, -0.001f, 1e-6);
    CHECK(m.Lines(t)[4].value == "-1.0 mm");
    for (int i = 0; i < 100; ++i) m.Apply(k_left, t);
    NEAR(finger, t.min_finger_m, 1e-6);
    for (int i = 0; i < 100; ++i) m.Apply(k_right, t);
    NEAR(finger, t.max_finger_m, 1e-6);
    // 24.12: Gloves (experimental): вкл./изкл.; при силует казва, че не важи (Look по-горе е сменен на силует)
    m.Apply(k_down, t);
    CHECK(m.Lines(t)[5].label == "Gloves (experimental)" && m.Lines(t)[5].value == "Off");
    CHECK(m.Apply(k_right, t) == kOvHands && gloves && m.Lines(t)[5].value == "On (real hands only)");
    mode = 0;
    CHECK(m.Lines(t)[5].value == "On");
    mode = 1;
    CHECK(m.Apply(k_right, t) == kOvHands && !gloves);
    // 30.12: Show my arms (experimental): вкл./изкл.; дебелината е отделен ред, само докато са включени
    m.Apply(k_down, t);
    CHECK(m.Lines(t)[6].label == "Show my arms (experimental)" && m.Lines(t)[6].value == "Off");
    OverlayKeys k_select;
    k_select.select = true;
    CHECK(m.Apply(k_select, t) == kOvHands && arms && m.Lines(t)[6].value == "On" && m.Rows().size() == 8);
    t.arms_state = 1;
    CHECK(m.Lines(t)[6].value == "After a game restart");
    t.arms_state = 2;
    CHECK(m.Lines(t)[6].value == "Not available");
    t.arms_state = 0;
    m.Apply(k_down, t);
    CHECK(m.Apply(k_right, t) == kOvHands && m.Lines(t)[7].label == "Margin around the arms" && m.Lines(t)[7].value == "6.0 mm");
    for (int i = 0; i < 100; ++i) m.Apply(k_left, t);
    NEAR(arm_margin, t.min_arm_margin_m, 1e-6);
    for (int i = 0; i < 100; ++i) m.Apply(k_right, t);
    NEAR(arm_margin, t.max_arm_margin_m, 1e-6);
    m.SetArms(false);  // Studio ги е изключило, докато този ред е избран
    CHECK(m.Current() == OvRow::kArms && m.Rows().size() == 7);
    m.SetArms(true);
    CHECK(m.Apply(k_left, t) == kOvHands && !arms && m.Current() == OvRow::kArms);
    m.Apply(k_down, t);  // табовете; надясно: View (17.12)
    m.Apply(k_right, t);
    {
      // Без цел за полето (стар слой/тест): нищо не се мени, без надпис
      CHECK(m.tab == OverlayMenu::kTabView && m.Rows().size() == 8 && m.Lines(t)[0].label == "View");
      CHECK(m.FovPreview() && m.Notice(t).empty());
      FovCrop running;  // играта е тръгнала с 40 % горе (0.8)
      running.up = 0.8f;
      FovCrop file = running, edit = running;
      t.fov_edit = &edit;
      t.fov_running = &running;
      t.fov_file = &file;
      t.res_full[0] = 2000, t.res_full[1] = 2000;
      t.res_now[0] = 2000, t.res_now[1] = 1800;
      t.res_edit[0] = 2000, t.res_edit[1] = 1700;
      CHECK(m.Notice(t).empty());
      m.Apply(k_down, t);
      m.Apply(k_down, t);
      m.Apply(k_down, t);  // Top
      CHECK(m.Lines(t)[3].label == "Top" && m.Lines(t)[3].value == "40.0 %");
      CHECK(m.Apply(k_left, t) == kOvFov);  // 1 % по-малко = 0.02 от тангента
      NEAR(edit.up, 0.78f, 1e-5);
      CHECK(m.Lines(t)[3].value == "39.0 %");
      OverlayKeys fine_left = k_left;
      fine_left.fine = true;
      m.Apply(fine_left, t);
      NEAR(edit.up, 0.77f, 1e-5);
      // мига само в този таб: преглед, без запис; с текущата резолюция
      CHECK(m.Notice(t) == "PREVIEW \u00B7 Save, then restart the game to apply (now 2000 \u00D7 1800)");
      for (int i = 0; i < 200; ++i) m.Apply(k_left, t);
      NEAR(edit.up, kMinFovCrop, 1e-6);
      CHECK(m.Apply(k_left, t) == kOvNone);  // на границата: без промяна
      for (int i = 0; i < 200; ++i) m.Apply(k_right, t);
      NEAR(edit.up, 1.0f, 1e-6);
      CHECK(m.Lines(t)[3].value == "50.0 %");
      m.Apply(k_down, t);
      m.Apply(k_down, t);  // резолюцията: информация, стрелките не правят нищо
      CHECK(m.Lines(t)[5].value == "2000 \u00D7 1700 \u00B7 85 %" && m.Apply(k_right, t) == kOvNone);
      m.Apply(k_down, t);  // Save: Enter го натиска; слоят пише fov.ini (тук: file = edit)
      CHECK(m.Lines(t)[6].button && m.Apply(k_enter, t) == kOvFovSave);
      file = edit;
      CHECK(m.Notice(t) == "Saved \u00B7 restart the game to apply (now 2000 \u00D7 1800)");
      m.Apply(k_down, t);  // Undo: обратно към това, с което играта е тръгнала
      CHECK(m.Lines(t)[7].value == "Undo" && m.Apply(k_enter, t) == kOvFov);
      NEAR(edit.up, 0.8f, 1e-6);
      CHECK(m.Lines(t)[7].value == "Same" && !m.Lines(t)[7].button && m.Apply(k_enter, t) == kOvNone);
      CHECK(m.Notice(t).find("Another cut is saved") == 0);
      file = edit;
      CHECK(m.Notice(t).empty());
      t.fov_edit = nullptr;
      m.Apply(k_down, t);  // табовете; надясно: Panel; извън View: без преглед и надпис
      m.Apply(k_right, t);
      CHECK(!m.FovPreview() && m.Notice(t).empty());
    }
    // 15.12: 7 реда (+ Close after, самозатварянето)
    CHECK(m.tab == OverlayMenu::kTabPanel && m.Rows().size() == 7 && m.Lines(t)[0].label == "Panel");
    m.Apply(k_down, t);
    m.Apply(k_down, t);
    m.Apply(k_down, t);  // Distance
    CHECK(m.Apply(k_right, t) == kOvPanel);
    NEAR(panel.distance_m, 1.3f, 1e-5);
    CHECK(m.Lines(t)[3].value == "1.3 m");
    m.Apply(k_down, t);
    m.Apply(k_down, t);  // Opacity: до границата
    for (int i = 0; i < 30; ++i) m.Apply(k_left, t);
    NEAR(panel.opacity, kMinPanelOpacity, 1e-6);
    CHECK(m.Lines(t)[5].value == "30 %");
    m.Apply(k_down, t);  // Close after: 15 s, по 5 s, под 5 s = Off, нагоре от Off = 5 s, до 60 s
    CHECK(m.Lines(t)[6].label == "Close after" && m.Lines(t)[6].value == "15 s");
    m.Apply(k_left, t);
    m.Apply(k_left, t);
    CHECK(m.Apply(k_left, t) == kOvPanel && panel.timeout_s == 0 && m.Lines(t)[6].value == "Off (never)");
    m.Apply(k_left, t);
    NEAR(panel.timeout_s, 0, 0);
    OverlayKeys k_right_fine = k_right;
    k_right_fine.fine = true;  // Shift не прави стъпката по-малка (иначе от Off нямаше да мръдне)
    m.Apply(k_right_fine, t);
    NEAR(panel.timeout_s, 5, 0);
    for (int i = 0; i < 20; ++i) m.Apply(k_right, t);
    NEAR(panel.timeout_s, kMaxOverlayTimeoutS, 0);
    CHECK(!OverlayIdleExpired(10.0, 0.0, 15.0f) && OverlayIdleExpired(15.0, 0.0, 15.0f) &&
          !OverlayIdleExpired(1e6, 0.0, 0.0f));
    m.Apply(k_down, t);  // табовете; надясно: Stats, Stats list и чак тогава обратно на Wheel (24.12: два нови таба)
    m.Apply(k_right, t);
    PerfConfig perf;
    CHECK(m.tab == OverlayMenu::kTabStats && m.Rows().size() == 15);
    m.Apply(k_down, t);
    CHECK(m.Apply(k_right, t) == kOvNone);  // слоят не е дал настройките: нищо
    t.perf = &perf;
    CHECK(m.Lines(t)[1].label == "Show performance" && m.Lines(t)[1].value == "Off");
    CHECK(m.Apply(k_enter, t) == kOvPerf && perf.on);
    m.Apply(k_down, t);
    CHECK(m.Lines(t)[2].value == "Medium");
    CHECK(m.Apply(k_right, t) == kOvPerf && perf.show == kPerfFull);
    CHECK(m.Apply(k_right, t) == kOvPerf && perf.show == kPerfSmall);
    m.Apply(k_down, t);  // Stays in: двете места са отделни
    m.Apply(k_down, t);
    m.Apply(k_right, t);
    NEAR(perf.cockpit.x, 0.44f, 1e-5);
    m.Apply(k_up, t);
    CHECK(m.Apply(k_enter, t) == kOvPerf && perf.head && m.Lines(t)[3].value == "My view (turns with me)");
    m.Apply(k_down, t);
    m.Apply(k_left, t);
    NEAR(perf.front.x, 0.17f, 1e-5);
    NEAR(perf.cockpit.x, 0.44f, 1e-5);
    // 27.12: наклон и завъртане; 29.12: въртене, а наклонът надясно е назад
    for (auto [at, v, by] : {std::tuple{8, &perf.front.tilt_deg, -1.0f}, {9, &perf.front.turn_deg, 1.0f}, {10, &perf.front.roll_deg, 1.0f}}) {
      const int was_row = m.row;
      m.row = at;
      CHECK(m.Apply(k_right, t) == kOvPerf && *v == by && perf.cockpit.tilt_deg == 0);
      m.row = was_row;
    }
    m.Apply(k_down, t);
    m.Apply(k_down, t);
    CHECK(m.Lines(t)[6].button && m.Apply(k_enter, t) == kOvPerfHere);
    m.row = 13;  // 27.12: за колко време; после отначало (при изключен панел няма какво)
    CHECK(m.Lines(t)[13].value == "Last 30 s" && m.Apply(k_enter, t) == kOvPerf && m.Lines(t)[13].value == "Last 5 min");
    CHECK(m.Apply(k_right, t) == kOvPerf && perf.over == kPerfOverSession && m.Apply(k_right, t) == kOvPerf && perf.over == kPerfOver30s);
    m.row = 14;
    CHECK(m.Lines(t)[14].button && m.Apply(k_enter, t) == kOvPerfReset);
    perf.on = false;
    CHECK(m.Apply(k_enter, t) == kOvNone);
    perf.on = true;
    m.row = 6;
    for (int i = 0; i < 6; ++i) m.Apply(k_up, t);  // табовете
    m.Apply(k_right, t);
    CHECK(m.tab == OverlayMenu::kTabStatsList && m.Rows().size() == kPerfItemCount + 1u);
    m.Apply(k_up, t);  // последният ред: графиката
    CHECK(m.Lines(t)[kPerfItemCount].label == "Frame time graph" && m.Lines(t)[kPerfItemCount].value == "Off");
    CHECK(m.Apply(k_enter, t) == kOvPerf && perf.show == (kPerfSmall | PerfBit(kPerfGraph)));
    CHECK(std::string(PerfViewName(perf.show)) == "Custom");
    m.Apply(k_down, t);
    m.Apply(k_right, t);
    CHECK(m.tab == OverlayMenu::kTabWheel);
    // без поставен волан местенето не прави нищо; при ново отваряне показаните мм са от нула
    t.placed = false;
    m.row = 2;
    CHECK(m.Apply(k_right, t) == kOvNone);
    m.Close();
    m.Open();
    CHECK(m.Lines(t)[2].value == "+0 mm");
  }

  {
    // 15.12: overlay.ini и стереото на панела
    PanelPlace p;
    p.x = 0.1f;
    p.distance_m = 2.0f;
    p.opacity = 0.6f;
    p.wheel_stretch = 1.12f;
    p.wheel_picture = 0.35f;
    p.hands_behind_m = -kHandsBehindStepM;
    PanelPlace pb;
    CHECK(ParsePanelPlace(FormatPanelPlace(p), &pb));
    NEAR(pb.x, 0.1f, 1e-3);
    NEAR(pb.distance_m, 2.0f, 1e-3);
    NEAR(pb.opacity, 0.6f, 1e-3);
    NEAR(pb.timeout_s, 15.0f, 0);
    NEAR(pb.wheel_stretch, 1.12f, 1e-3);
    NEAR(pb.wheel_picture, 0.35f, 1e-3);
    CHECK(pb.hands_behind_m < 0);
    CHECK(ParsePanelPlace("[overlay]\nx = 0\n", &pb) && pb.wheel_stretch == 1.0f);  // стар файл: изключено
    CHECK(ParsePanelPlace("[overlay]\ntimeout = 3\n", &pb) && pb.timeout_s == 0);  // под 5 s = Off
    CHECK(ParsePanelPlace("[overlay]\ndistance = 9\nnew_key = 1\n", &pb));  // стеснено; непознат ключ: пропуснат
    NEAR(pb.distance_m, kMaxPanelDistM, 0);
    NEAR(pb.y, PanelPlace{}.y, 0);
    CHECK(!ParsePanelPlace("[other]\n", &pb) && !ParsePanelPlace("[overlay]\nx = abc\n", &pb));
    // лявото око (x = -32 мм) вижда панела на 1 м с 0.032 тангента вдясно, дясното - вляво: стерео, не безкрайност
    PanelPlace c;
    c.x = 0.0f;
    c.y = 0.1f;
    c.distance_m = 1.0f;
    float lx = 0, ly = 0, rx = 0, ry = 0;
    PanelEyeCenter(c, -0.032f, 0, 0, &lx, &ly);
    PanelEyeCenter(c, 0.032f, 0, 0, &rx, &ry);
    NEAR(lx, 0.032f, 1e-6);
    NEAR(rx, -0.032f, 1e-6);
    NEAR(ly, 0.1f, 1e-6);
    NEAR(ry, 0.1f, 1e-6);
  }

  {
    // 17.12: старите .txt -> .ini (legacy_files.h); същите текстове и резултати като studio/tests/test_migrate.py
    std::string ini;
    CHECK(ConvertLegacy("pracing-layer 1\nmsaa 1\nedge 1\nkey 0 0 180\nrecenter_auto 1\nhide_hands 1\nsoft 5\n", &ini));
    LayerQuality lq;
    CHECK(ParseLayerQuality(ini, &lq) &&
          FormatLayerQuality(lq) == "[layer]\nmsaa = 1\nedge = 1\nkey = 0 0 180\nhide_hands = 1\nrecenter_headset = 0\n");
    CHECK(ConvertLegacy("pracing-seat 1\n0.07760 1.31953 -0.03228 4.050\n", &ini) &&
          ini == "[seat]\nposition = 0.07760 1.31953 -0.03228\nyaw = 4.050\n");
    CHECK(ConvertLegacy("pracing-wheel-pose 1\n0.05836 1.39159 -0.46987 4.917 -6.179 0.9700\n", &ini));
    WheelPlacement lp;
    CHECK(ParsePlacement(ini, &lp) && std::fabs(lp.scale - 0.97f) < 1e-6f && std::fabs(lp.pitch_deg + 6.179f) < 1e-4f);
    CHECK(ConvertLegacy("pracing-wheel-pose 1\n0.05 1.17 -0.50 4.918 -6.179\n", &ini) && ParsePlacement(ini, &lp) &&
          lp.scale == 1.0f);
    CHECK(ConvertLegacy("pracing-fov 1\nhorizontal 0.740\nup 0.760\n", &ini));
    FovCrop lf;
    CHECK(ParseFovCrop(ini, &lf) && lf.outer == 0.74f && lf.inner == 0.74f && lf.up == 0.76f && lf.down == 1.0f);
    CHECK(ConvertLegacy("pracing-hands 1\nmode virtual\nfinger_mm -8.0\n", &ini));
    HandStyle lh;
    CHECK(ParseHandStyle(ini, &lh) && lh.mode == kHandSilhouette);
    CHECK(ConvertLegacy("pracing-bindings 1\noverlay ctrl+F8\nreload ctrl+alt+R\n", &ini));
    Bindings lb;
    CHECK(ParseBindings(ini, &lb) && FormatCombo(lb.keys[kActOverlay]) == "ctrl+F8" &&
          FormatBindings(lb).find("reload") == std::string::npos);
    CHECK(ConvertLegacy("pracing-fovstate 1\nruntime 1 2 3 4\n", &ini) && ini == "[fov_state]\nruntime = 1 2 3 4\n");
    CHECK(!ConvertLegacy("garbage\n", &ini) && !ConvertLegacy("pracing-layer 2\nmsaa 1\n", &ini) &&
          !ConvertLegacy("", &ini) && !ConvertLegacy("pracing-seat 1\n1 2 3\n", &ini));
    CHECK(!ConvertLegacy("[layer]\nmsaa = 1\n", &ini));  // вече .ini
  }

  // Ръкавици (glove_hold.h): волан на (0, 1, -0.5), наклонен и завъртян, рим 0.15 м; 72 кадъра/с
  {
    WheelPlacement w;
    w.p = {0, 1, -0.5f};
    w.yaw_deg = 10, w.pitch_deg = -20;
    const double dt = 1.0 / 72;
    double now = 100;
    GloveHold g;
    JointSample j[kHandJoints];
    // Ръка с длан в точката local на волана, завъртян на deg (т.е. ръката го държи)
    auto glove_hand = [&](Vec3 local, float deg) {
      Pose p = ToPose(w, deg);
      MakeTestHand({0, 0, 0}, false, j);
      for (JointSample& s : j) s.p = Add(Rotate(p.q, Add(s.p, local)), p.p);
    };
    auto lost = [&]() {
      for (JointSample& s : j) s = JointSample{};
    };
    auto step = [&](float deg, bool fresh = true) {
      now += dt;
      return g.Update(now, ToPose(w, deg), deg, fresh, 0.15f, j);
    };
    const Vec3 grip{-0.15f, 0, 0};
    auto drive = [&](Vec3 local, int frames, float from = 0, float to = 0) {
      for (int i = 0; i < frames; ++i) {
        const float deg = from + (to - from) * i / frames;
        glove_hand(local, deg);
        CHECK(!step(deg));  // виждана ръка никога не се заменя
      }
    };
    auto palm_error = [&](Vec3 local, float deg) {
      Pose p = ToPose(w, deg);
      Vec3 d = Sub(j[kPalm].p, Add(Rotate(p.q, local), p.p));
      return std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z);
    };

    // Държи волана и докато завива (рамката е на въртящия се волан) -> хватка; изгубена: остава и завива с него
    drive(grip, 40, 0, 60);
    CHECK(g.HasGrip() && !g.Holding());
    lost();
    CHECK(step(60) && g.Holding() && palm_error(grip, 60) < 0.002f && j[kThumbTip].valid && j[kThumbTip].radius > 0);
    for (int i = 0; i < 72 * 20; ++i) {  // 20 s без проследяване, воланът се върти
      lost();
      CHECK(step(-90.0f * i / 1440));
    }
    CHECK(palm_error(grip, -90.0f * 1439 / 1440) < 0.002f);
    // Моделът е преместен (Recenter, overlay-ът): хватката отива с него
    w.p.x += 0.1f;
    lost();
    CHECK(step(-90) && palm_error(grip, -90) < 0.002f);
    w.p.x -= 0.1f;

    // Голямо завъртане (изгубена при ~59°, граница +200): ръцете се прехвърлят; при връщане пак е там
    lost();
    CHECK(step(250));
    lost();
    CHECK(!step(270) && !j[kPalm].valid);
    lost();
    CHECK(step(100) && palm_error(grip, 100) < 0.002f);

    // Къс грешен проблясък (3 кадъра другаде) не разваля хватката, но показва каквото казват очилата
    drive({-0.5f, 0.2f, 0}, 3);
    lost();
    CHECK(step(0) && palm_error(grip, 0) < 0.002f);
    // Проследена на волана, но само с един изгубен пръст: той идва от хватката
    glove_hand(grip, 0);
    const Vec3 tip = j[kThumbTip].p;
    j[kThumbTip] = JointSample{};
    CHECK(!step(0) && j[kThumbTip].valid && std::fabs(j[kThumbTip].p.x - tip.x) < 0.002f);

    // Точно преди загубата очилата я пращат 6 см накриво за 5 кадъра: рисува се истинската хватка, не кривата
    drive(grip, 40);
    drive({-0.15f, 0.06f, 0}, 5);
    lost();
    CHECK(step(0) && palm_error(grip, 0) < 0.002f);

    // Пусната: проследена другаде над release_s -> загубена там не се връща на волана
    drive({-0.4f, -0.3f, 0.2f}, 20);
    lost();
    CHECK(!g.HasGrip() && !step(0) && !j[kPalm].valid);

    // Не е хватка: извън рима (на скутa), върху главината, минаваща покрай рима, без ъгъл от Studio, без пръст
    auto no_grip = [&](auto&& f) {
      g.Reset();
      f();
      const bool learned = g.HasGrip();
      lost();
      return !learned && !step(0);
    };
    CHECK(no_grip([&] { drive({-0.3f, -0.3f, 0.2f}, 60); }));
    CHECK(no_grip([&] { drive({0, 0.02f, 0}, 60); }));
    CHECK(no_grip([&] { drive({-0.15f, 0, 0.2f}, 60); }));
    CHECK(no_grip([&] {
      for (int i = 0; i < 60; ++i) {  // обикаля рима с ~0.6 м/с, воланът стои
        const float a = 4.0f * i / 72;
        drive({-0.15f * std::cos(a), 0.15f * std::sin(a), 0}, 1);
      }
    }));
    CHECK(no_grip([&] {
      for (int i = 0; i < 60; ++i) glove_hand(grip, 0), step(0, false);
    }));
    CHECK(no_grip([&] {
      for (int i = 0; i < 60; ++i) glove_hand(grip, 0), j[kThumbTip].valid = false, step(0);
    }));
    CHECK(no_grip([&] { drive(grip, 10); }));  // 0.14 s: още не се знае, че държи

    // Свалени очила (2 s без кадри): старата хватка не важи
    drive(grip, 40);
    now += 2;
    lost();
    CHECK(!step(0));
  }

  // 30.12: целите ръце (arms.h)
  {
    using hand_detail::Length;
    double now = 50;
    ArmHold hold;
    ArmShape shape;
    const Vec3 wrist{-0.2f, 1.0f, -0.4f}, fore{-0.05f, -0.2f, 0.15f}, upper{0.02f, 0.2f, 0.2f};  // 25 и 28 см
    const Vec3 shift{0.3f, -1.1f, 0.2f};  // тялото в друго пространство (LOCAL): важи само спрямо китката му
    auto body = [&](Vec3 at) {
      ArmPoints p;
      p.wrist = Add(at, shift), p.elbow = Add(p.wrist, fore), p.shoulder = Add(p.elbow, upper);
      p.wrist_ok = p.elbow_ok = p.shoulder_ok = true;
      return p;
    };
    auto dist = [](Vec3 a, Vec3 b) { return hand_detail::Length(Sub(a, b)); };
    auto step = [&](const ArmPoints& p, bool seen, Vec3 at) {
      now += 1.0 / 90;
      return hold.Update(now, p, seen, at, &shape);
    };
    const Vec3 elbow = Add(wrist, fore), shoulder = Add(elbow, upper);
    CHECK(!step(ArmPoints{}, true, wrist) && !step(ArmPoints{}, false, wrist));  // няма тяло: само ръката
    CHECK(step(body(wrist), true, wrist) && hold.Live() && shape.has_shoulder);
    CHECK(dist(shape.elbow, elbow) < 1e-4f && dist(shape.shoulder, shoulder) < 1e-4f);
    NEAR(hold.ForearmM(), Length(fore), 1e-4);

    // Изгубена ръка, която се държи за волана, а той я мести: тялото праща лакътя на 54 см, важи последният добър
    ArmPoints lost = body(wrist);
    lost.elbow = Add(lost.wrist, {0, -0.5f, 0.2f});
    const Vec3 moved = Add(wrist, {0.1f, 0.05f, 0});
    bool all = true;
    for (int i = 0; i < 90 * 5; ++i) all &= step(lost, false, moved) && !hold.Live();
    CHECK(all && dist(shape.shoulder, shoulder) < 1e-4f);
    NEAR(dist(shape.elbow, moved), Length(fore), 1e-4);  // толкова дълга, колкото беше, и сочи към стария лакът
    NEAR(dist(shape.elbow, elbow), std::fabs(dist(moved, elbow) - Length(fore)), 1e-4);

    // Ръката пак се вижда, а лакътят още е грешен: стои 0.5 s, после остава само ръката; добър лакът: веднага
    int shown = 0;
    for (int i = 0; i < 90; ++i) shown += step(lost, true, moved);
    CHECK(shown >= 44 && shown <= 46);
    CHECK(!step(lost, false, moved));
    CHECK(step(body(moved), true, moved) && hold.Live());

    // Рамо, което не се вижда или е невъзможно далеч: само до лакътя. Невалидна китка или лакът: не се учи
    ArmPoints p = body(wrist);
    p.shoulder = Add(p.elbow, {0, 0.6f, 0});
    CHECK(step(p, true, wrist) && !shape.has_shoulder && hold.UpperM() == 0);
    p = body(wrist), p.shoulder_ok = false;
    CHECK(step(p, true, wrist) && !shape.has_shoulder);
    p = body(wrist), p.elbow_ok = false;
    CHECK(step(p, true, wrist) && !hold.Live());
    p = body(wrist), p.wrist_ok = false;
    CHECK(step(p, true, wrist) && !hold.Live());
    now += 2;  // свалени очила, скрити ръце: старият лакът не важи
    CHECK(!step(lost, false, wrist));

    // Мешът: китката е по-широка, отколкото дебела, и лежи в равнината на дланта (тук XY); лакътят е кръгъл
    JointSample spread[kHandJoints];
    MakeTestHand({0, 1, 0}, true, spread);  // китката е на (0, 0.955, 0)
    HandStyle thick;
    thick.arm_margin_m = 0;
    ArmShape arm;
    arm.elbow = {0, 0.705f, 0};
    std::vector<Vec3> tris, normals;
    auto build = [&]() {
      tris.clear(), normals.clear();
      const size_t n = AppendArm(tris, spread, arm, thick, &normals);
      CHECK(tris.size() == 3 * n && normals.size() == tris.size());
      for (const Vec3& v : normals) all &= std::fabs(Length(v) - 1) < 1e-3f;
      return n;
    };
    auto half = [&](float y, bool depth) {
      float m = 0;
      for (const Vec3& v : tris)
        if (std::fabs(v.y - y) < 0.002f) m = (std::max)(m, std::fabs(depth ? v.z : v.x));
      return m;
    };
    const size_t to_elbow = build();
    CHECK(to_elbow > 0 && all);
    NEAR(half(0.955f, false), 0.030f, 0.0005);
    NEAR(half(0.955f, true), 0.021f, 0.0005);
    NEAR(half(0.705f, false), 0.045f, 0.0005);
    NEAR(half(0.705f, true), 0.045f, 0.0005);
    float low = 9, high = -9;
    for (const Vec3& v : tris) low = (std::min)(low, v.y), high = (std::max)(high, v.y);
    NEAR(low, 0.705f - 0.045f, 0.001);
    NEAR(high, 0.955f, 0.001);  // към дланта не стърчи нищо
    thick.arm_margin_m = 0.01f;
    build();
    NEAR(half(0.955f, false), 0.040f, 0.0005);
    thick.arm_margin_m = kMinArmMarginM;
    build();
    NEAR(half(0.955f, true), arm_detail::kMinArmM, 0.0005);  // не изчезва
    arm.shoulder = {0.2f, 0.9f, 0.1f}, arm.has_shoulder = true;
    thick.arm_margin_m = 0;
    CHECK(build() > to_elbow && all);
    float right = 0;
    for (const Vec3& v : tris) right = (std::max)(right, v.x);
    NEAR(right, 0.2f + 0.055f, 0.001);
    arm.elbow = spread[kWrist].p;  // няма посока
    CHECK(build() == 0);
    arm.elbow = {0, 0.705f, 0}, spread[kWrist].valid = false;
    CHECK(build() == 0);
  }

  {  // 26.12: скоростният лост (shifter.h)
    ShifterSettings s;
    s.p = {0.3f, -0.1f, 0.05f};
    WheelPlacement w;
    w.p = {1, 1.2f, -0.5f};
    Pose p = RigPose(w, s);
    NEAR(p.p.x, 1.3f, 1e-5);
    NEAR(p.p.y, 1.1f, 1e-5);
    NEAR(p.p.z, -0.45f, 1e-5);
    // каквото и да мести волана (рецентриране, нулиране на стаята), лостът остава на същото място спрямо него
    const Pose shift{QuatAxisAngle({0, 1, 0}, 0.7f), {0.4f, -0.02f, 0.9f}};
    const Vec3 moved = RigPose(ShiftPlacement(shift, w), s).p, want = Add(Rotate(shift.q, p.p), shift.p);
    NEAR(moved.x, want.x, 1e-4);
    NEAR(moved.y, want.y, 1e-4);
    NEAR(moved.z, want.z, 1e-4);
    // наклонът на волана не накланя лоста
    w.pitch_deg = 25;
    NEAR(Rotate(RigPose(w, s).q, {0, 1, 0}).y, 1.0f, 1e-5);

    // предавките при плочата (y = 0): 1 и 2 в един канал, една срещу друга; задната в крайния канал
    auto at_plate = [&](int gear, int last) {
      const Pose l = LeverPose(gear, last, s);  // точката на лоста, която пресича плочата
      const Vec3 dir = Rotate(l.q, {0, 1, 0});
      return Add({0, -kShifterPivotM, 0}, Scale(dir, kShifterPivotM / dir.y));
    };
    for (bool right : {true, false}) {
      s.reverse_right = right;
      for (int g = 1; g <= 7; ++g) {
        const Vec3 a = at_plate(g, 0);
        NEAR(a.x, SlotOf(g, s).x, 1e-5);
        NEAR(a.z, SlotOf(g, s).z, 1e-5);
        for (int o = 1; o < g; ++o) CHECK(std::fabs(a.x - SlotOf(o, s).x) + std::fabs(a.z - SlotOf(o, s).z) > 0.015f);
      }
      CHECK(SlotOf(1, s).z < 0 && SlotOf(2, s).z > 0 && SlotOf(1, s).x == SlotOf(2, s).x && SlotOf(3, s).x > SlotOf(1, s).x);
    }
    s.reverse_right = true;
    CHECK(SlotOf(7, s).x > SlotOf(6, s).x && SlotOf(7, s).z > 0);
    s.reverse_right = false;
    CHECK(SlotOf(7, s).x < SlotOf(1, s).x && SlotOf(7, s).z < 0);
    // без предавка: в канала на последната; без последна или с непозната: прав
    NEAR(at_plate(0, 5).x, SlotOf(5, s).x, 1e-5);
    NEAR(at_plate(0, 5).z, 0, 1e-5);
    NEAR(LeverPose(0, 0, s).q.w, 1.0f, 1e-6);
    NEAR(LeverPose(9, 0, s).q.w, 1.0f, 1e-6);

    // файлът: същите байтове като Python (studio/tests/test_shifter.py)
    ShifterSettings from;
    CHECK(FormatShifter(from) == "[shifter]\nposition = 0.36000 -0.14000 0.02000\nyaw = 0.000\npitch = 0.000\nscale = 1.0000\n"
                              "reverse = right\ntravel_mm = 18.0\ngate_mm = 16.3\n");
    s.yaw_deg = 12.5f, s.pitch_deg = -3, s.scale = 1.1f, s.travel_m = 0.015f, s.gate_m = 0.02f;
    CHECK(ParseShifter(FormatShifter(s), &from) && FormatShifter(from) == FormatShifter(s) && !from.reverse_right);
    CHECK(ParseShifter("[shifter]\nyaw = 5\nnew_key = a b\nscale = 9\n", &from) && from.yaw_deg == 5 && from.scale == kMaxRigScale);
    const std::string kept = FormatShifter(from);
    for (const char* broken : {"", "[shifter]\nposition = 1 2\n", "[shifter]\nreverse = up\n", "[shifter]\nyaw = nan\n", "[wheel_pose]\nyaw = 1\n"})
      CHECK(!ParseShifter(broken, &from) && FormatShifter(from) == kept);

    // табът в overlay-а: само ако лостът е включен; изключен, докато е отворен: обратно на Wheel
    OverlayMenu m;
    bool wheel_vis = true, hands_vis = true, shifter_vis = true;
    int hand_mode = 0;
    float margin = 0, finger = 0;
    PanelPlace panel;
    OverlayTarget t;
    t.wheel = &w, t.wheel_visible = &wheel_vis, t.hands_visible = &hands_vis, t.hand_mode = &hand_mode;
    t.hand_margin_m = &margin, t.hand_finger_m = &finger, t.panel = &panel;
    m.Open();
    m.row = 0;
    OverlayKeys go_left, go_right, go_down, go_enter;
    go_left.left = go_right.right = go_down.down = go_enter.select = true;
    m.Apply(go_left, t);
    CHECK(m.tab == OverlayMenu::kTabStatsList);  // 29.12: след сливането с панела с производителността той е последният
    m.Apply(go_right, t);
    m.SetObjects(true, false);
    t.shifter = &s, t.shifter_visible = &shifter_vis;
    m.Apply(go_left, t);
    CHECK(m.tab == OverlayMenu::kTabShifter && m.Lines(t)[0].label == "Shifter" && m.Rows().size() == 11);  // 29.12: + ходът наляво/надясно
    m.Apply(go_down, t);
    CHECK(m.Apply(go_enter, t) == kOvShown && !shifter_vis);
    m.Apply(go_down, t);
    const float x = s.p.x;
    CHECK(m.Apply(go_right, t) == kOvShifter);
    NEAR(s.p.x, x + 0.005f, 1e-6);
    s.travel_m = 0.010f, s.gate_m = 0.016f;
    m.row = 9;  // само наляво/надясно
    CHECK(m.Apply(go_right, t) == kOvShifter && s.gate_m > 0.0165f && s.travel_m == 0.010f);
    m.row = 10;
    CHECK(m.Apply(go_enter, t) == kOvShifter && s.p.x == ShifterSettings{}.p.x && s.scale == 1.1f && !s.reverse_right);
    // 26.12: „само воланът“: лостът остава на мястото си в стаята; „целият кокпит“: спрямо волана
    m.tab = OverlayMenu::kTabWheel;
    {  // 29.12: очилата тръгнаха завъртени с 34° и менюто показваше 37.5°: ъгълът е спрямо седалката
      const WheelPlacement wheel_before = w;
      const auto wheel_rows = m.Rows();
      const size_t turn_row = std::find(wheel_rows.begin(), wheel_rows.end(), OvRow::kTurn) - wheel_rows.begin();
      w.yaw_deg = 37.5f, t.turn_zero_deg = 34.0f;
      CHECK(m.Lines(t)[turn_row].value == "-3.5\xC2\xB0");
      w.yaw_deg = 179, t.turn_zero_deg = -179;  // през 180
      CHECK(m.Lines(t)[turn_row].value == "2.0\xC2\xB0");
      w = wheel_before, t.turn_zero_deg = 0;
    }
    CHECK(m.Rows()[2] == OvRow::kMoveAll && m.Lines(t)[2].value == "The whole cockpit");
    s.yaw_deg = 10;
    t.placed = true;
    for (bool all : {true, false}) {
      if (panel.move_all != all) {
        m.row = 2;
        CHECK(m.Apply(go_enter, t) == kOvPanel && panel.move_all == all);
      }
      for (OvRow row : {OvRow::kSide, OvRow::kHeight, OvRow::kDistance, OvRow::kTurn, OvRow::kTilt}) {
        const Pose was = RigPose(w, s);
        const ShifterSettings rel = s;
        const std::vector<OvRow> rows = m.Rows();
        m.row = static_cast<int>(std::find(rows.begin(), rows.end(), row) - rows.begin());
        CHECK(m.Apply(go_right, t) == (all ? kOvPose : kOvPose | kOvShifter));
        const Pose now = RigPose(w, s);
        const Vec3 d = Sub(now.p, was.p), f0 = Rotate(was.q, {0, 0, 1}), f1 = Rotate(now.q, {0, 0, 1});
        const float moved_mm = std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z) * 1000;
        if (all) CHECK(s.p.x == rel.p.x && s.yaw_deg == rel.yaw_deg && (row == OvRow::kTilt || moved_mm > 1));
        else CHECK(moved_mm < 0.01f && std::fabs(f0.x - f1.x) < 1e-4f);
      }
    }
    PanelPlace again;
    CHECK(ParsePanelPlace(FormatPanelPlace(panel), &again) && !again.move_all);
    CHECK(ParsePanelPlace("[overlay]\nx = 0\n", &again) && again.move_all);  // стар файл
    m.tab = OverlayMenu::kTabShifter;
    m.SetObjects(false, false);
    CHECK(m.tab == OverlayMenu::kTabWheel && m.Rows()[2] == OvRow::kSide);

    // 27.12: бутон боксът: свой файл (същите байтове като Python, test_buttonbox.py) и свой таб; лостът не се пипа
    ButtonBoxPlace bx;
    CHECK(FormatButtonBox(bx) == "[button_box]\nposition = -0.34000 -0.06000 0.00000\nyaw = 0.000\npitch = 0.000\nscale = 1.0000\n"
                                 "stretch = 1.0000 1.0000 1.0000\nresizable = 0\nbehind = 0\n");
    CHECK(ParseButtonBox("[button_box]\nyaw = 5\nnew_key = a b\nscale = 9\n", &bx) && bx.yaw_deg == 5 && bx.scale == 2.0f && bx.p.x == -0.34f);
    for (const char* broken : {"", "[button_box]\nposition = 1 2\n", "[button_box]\nyaw = nan\n", "[button_box]\nstretch = 1 2\n", "[button_box]\nbehind = 2\n", "[shifter]\nyaw = 1\n"})
      CHECK(!ParseButtonBox(broken, &bx) && bx.yaw_deg == 5);
    bx = ButtonBoxPlace{};
    bool box_vis = true;
    t.shifter = nullptr, t.button_box = &bx, t.button_box_visible = &box_vis;
    m.SetObjects(false, true);  // само бокс, без лост: табът му е след Panel
    CHECK(m.Tabs().size() == 7 && m.Rows()[2] == OvRow::kMoveAll);
    m.row = 0;
    m.Apply(go_left, t);
    CHECK(m.tab == OverlayMenu::kTabButtonBox && m.Lines(t)[0].label == "Button box" && m.Rows().size() == 10);  // + закриването от играта
    CHECK(m.Lines(t)[1].label == "Show the button box");
    m.row = 1;
    CHECK(m.Apply(go_enter, t) == kOvShown && !box_vis);
    m.row = 2;
    CHECK(m.Apply(go_right, t) == kOvButtonBox);
    NEAR(bx.p.x, -0.335f, 1e-6);
    m.row = 8;
    CHECK(m.Rows()[8] == OvRow::kBoxBehind && m.Lines(t)[8].value == "Off");
    CHECK(m.Apply(go_enter, t) == kOvButtonBox && bx.behind && m.Lines(t)[8].value == "On");
    t.game_depth = 0;
    CHECK(m.Lines(t)[8].value == "Not in this game");
    m.row = 9;
    CHECK(m.Apply(go_enter, t) == kOvButtonBox && bx.p.x == -0.34f && bx.behind);
    // 29.12 (потребителят): габаритите на простата кутия: по 5 мм, каквито се виждат; другите две не мърдат
    m.box_resizable = true;
    t.button_box_size = {0.150f, 0.120f, 0.060f};
    CHECK(m.Rows().size() == 12 && m.Rows()[7] == OvRow::kBoxWidth && m.Rows()[9] == OvRow::kBoxDepth);
    CHECK(m.Lines(t)[7].value == "150.0 mm" && m.Lines(t)[8].value == "120.0 mm" && m.Lines(t)[9].value == "60.0 mm");
    m.row = 7;
    CHECK(m.Apply(go_right, t) == kOvButtonBox && m.Apply(go_right, t) == kOvButtonBox);
    m.row = 9;
    CHECK(m.Apply(go_left, t) == kOvButtonBox);
    CHECK(m.Lines(t)[7].value == "160.0 mm" && m.Lines(t)[8].value == "120.0 mm" && m.Lines(t)[9].value == "55.0 mm");
    bx.scale = 0.5f;  // мащабът отпреди: пак се мести с 5 мм от това, което се вижда
    m.row = 8;
    CHECK(m.Lines(t)[8].value == "60.0 mm" && m.Apply(go_right, t) == kOvButtonBox && m.Lines(t)[8].value == "65.0 mm");
    for (int i = 0; i < 100; ++i) m.Apply(go_left, t);
    CHECK(m.Lines(t)[8].value == "10.0 mm");  // не изчезва: най-малко 1 cm
    ButtonBoxPlace same;
    CHECK(ParseButtonBox(FormatButtonBox(bx), &same) && FormatButtonBox(same) == FormatButtonBox(bx) && same.behind);
    m.box_resizable = false;
    // с двата предмета „само воланът“ оставя и двата в стаята
    t.shifter = &s;
    m.SetObjects(true, true);
    m.tab = OverlayMenu::kTabWheel, m.row = 3;
    const Vec3 lever_was = RigPose(w, s).p, box_was = RigPose(w, bx).p;
    CHECK(m.Apply(go_right, t) == (kOvPose | kOvShifter | kOvButtonBox));
    NEAR(RigPose(w, s).p.x, lever_was.x, 1e-5);
    NEAR(RigPose(w, bx).p.x, box_was.x, 1e-5);
    m.tab = OverlayMenu::kTabButtonBox;
    m.SetObjects(true, false);
    CHECK(m.tab == OverlayMenu::kTabWheel);

    // 27.12: отворът към краката (legs.h)
    LegsOpening legs;
    LegsOpening back_again;
    CHECK(FormatLegs(legs) == "[legs]\nposition = 0.00000 -0.20000 -0.10000\nyaw = 0.000\npitch = 0.000\nscale = 1.0000\n"
                              "width = 0.5600\nsides = 0.2200\nback = 0.8500\n");  // като в test_legs.py
    legs.p = {0.01f, -0.25f, -0.05f}, legs.width_m = 0.5f;
    CHECK(ParseLegs(FormatLegs(legs), &back_again) && back_again.p.y == -0.25f && back_again.width_m == 0.5f);
    CHECK(ParseLegs("[legs]\nwidth = 9\nnew_key = a b\n", &back_again) && back_again.width_m == kMaxLegsWidth &&
          back_again.back_m == LegsOpening{}.back_m);
    for (const char* broken : {"", "[legs]\nback = x\n", "[legs]\nsides = nan\n", "[legs]\nposition = 1\n"})
      CHECK(!ParseLegs(broken, &back_again));
    // лъч от окото към точка: минава ли през отвора (= вижда се стаята). Всичко е спрямо волана.
    legs = LegsOpening{};
    auto room = [&](Vec3 eye, Vec3 target, int compare) {
      const std::vector<Vec3> v = LegsMesh(legs, compare);
      const Vec3 o = Sub(eye, legs.p), d = Sub(target, eye);
      auto cross = [](Vec3 a, Vec3 c) { return Vec3{a.y * c.z - a.z * c.y, a.z * c.x - a.x * c.z, a.x * c.y - a.y * c.x}; };
      auto dot = [](Vec3 a, Vec3 c) { return a.x * c.x + a.y * c.y + a.z * c.z; };
      for (size_t i = 0; i + 2 < v.size(); i += 3) {
        const Vec3 e1 = Sub(v[i + 1], v[i]), e2 = Sub(v[i + 2], v[i]), h = cross(d, e2);
        const float det = dot(e1, h);
        if (std::fabs(det) < 1e-9f) continue;
        const Vec3 q0 = Sub(o, v[i]), q1 = cross(q0, e1);
        const float u = dot(q0, h) / det, vv = dot(d, q1) / det, at = dot(e2, q1) / det;
        if (u >= 0 && vv >= 0 && u + vv <= 1 && at > 0) return true;
      }
      return false;
    };
    const Vec3 seated{0, 0.35f, 0.55f}, lower{0, 0.15f, 0.55f}, pedal{0.1f, -0.45f, -0.45f};
    CHECK(room(seated, {0.15f, -0.35f, 0.25f}, 0) && room(seated, {0, -0.3f, 0.45f}, 0));   // бедрата, тялото
    CHECK(room(seated, {0.15f, -0.6f, -0.2f}, 0));                                          // подът пред седалката
    CHECK(!room(seated, pedal, 0) && room(lower, pedal, 0));                                // педалът: чак с наведена глава
    CHECK(!room(seated, {0, -0.1f, -0.6f}, 0) && !room(seated, {0.6f, -0.4f, 0.3f}, 0));    // таблото и вратата са на играта
    CHECK(!room(seated, {0.27f, -0.21f, -0.1f}, 0) && room(seated, {0, -0.21f, -0.1f}, 0)); // заоблен ъгъл
    for (int c = 1; c < kLegsCompareCount; ++c) {  // Compare: делът на стаята, и педалът без табло пред него
      int seen = 0;
      for (int i = 0; i < 400; ++i) seen += room(seated, {-0.2f + i * 0.001f + 0.0005f, -0.42f, 0.3f}, c);
      NEAR(seen / 400.0f, c * 0.25f, 0.04f);
      bool any = false;
      for (int i = 0; i < 80; ++i) any |= room(seated, {pedal.x + i * 0.001f, pedal.y, pedal.z}, c);
      CHECK(any);
    }
    // табът: последен; Compare сам включва показването, Reset връща формата
    bool legs_vis = false;
    int compare = 0;
    t.legs = &legs, t.legs_visible = &legs_vis, t.legs_compare = &compare;
    m.SetObjects(true, true, true);
    m.tab = OverlayMenu::kTabWheel, m.row = 0;
    m.Apply(go_left, t);
    CHECK(m.tab == OverlayMenu::kTabLegs && m.Lines(t)[0].label == "Legs" && m.Rows().size() == 10 && m.Notice(t).empty());
    m.row = 2;
    CHECK(m.Apply(go_enter, t) == kOvLegs && compare == 1 && legs_vis && m.Lines(t)[2].value == "25 % room");
    CHECK(!m.Notice(t).empty());
    m.Apply(go_left, t);
    CHECK(compare == 0 && m.Lines(t)[2].value == "Off");
    m.row = 3;
    CHECK(m.Apply(go_right, t) == kOvLegs);
    NEAR(legs.p.y, -0.195f, 1e-6);
    for (auto [at, v, expect_v] : {std::tuple{5, &legs.width_m, 0.57f}, {7, &legs.sides_m, 0.215f}, {8, &legs.back_m, 0.855f}}) {
      m.row = at;
      CHECK(m.Apply(go_right, t) == kOvLegs);
      NEAR(*v, expect_v, 1e-6);
    }
    m.row = 9;
    CHECK(m.Apply(go_enter, t) == kOvLegs && legs.p.y == LegsOpening{}.p.y && legs.width_m == LegsOpening{}.width_m);
    m.SetObjects(false, false, true);
    m.tab = OverlayMenu::kTabWheel, m.row = 3;       // „само воланът“: и отворът остава в стаята
    const Vec3 legs_was = RigPose(w, legs).p;
    CHECK(m.Apply(go_right, t) & kOvLegs);
    NEAR(RigPose(w, legs).p.x, legs_was.x, 1e-5);
  }

  // 24.12: панелът с производителността (perf.h); golden общ с studio/tests/test_perf.py
  {
    std::string p_path = path.substr(0, path.find_last_of("/\\") + 1) + "perf.ini";
    std::ifstream perf_file(p_path, std::ios::binary);
    std::string p_text((std::istreambuf_iterator<char>(perf_file)), {});
    PerfConfig c;
    CHECK(ParsePerf(p_text, &c) && FormatPerf(c) == p_text);
    CHECK(c.on && c.head && c.cockpit.x == -0.45f && c.cockpit.tilt_deg == -12.5f && c.front.y == -0.08f && c.front.tilt_deg == 7 && c.cockpit.roll_deg == 20 && c.front.roll_deg == -3 && c.size_m == 0.35f && c.over == kPerfOver5min);
    CHECK(!ParsePerf("[perf]\nover = 1h\n", &c));
    CHECK(c.show == (PerfBit(kPerfFps) | PerfBit(kPerfCpuCore) | PerfBit(kPerfGpuTemp) | PerfBit(kPerfVram) |
                     PerfBit(kPerfGraph)));
    PerfConfig d;
    CHECK(!d.on && !d.head && d.show == kPerfMedium);
    CHECK(ParsePerf("[perf]\nshow = none\nsize = 500\ncockpit = 30.0 -15.0\nnew_key = a b c\n", &d) && d.show == 0 &&
          d.size_m == kMaxPerfSize && d.cockpit.x == PerfConfig{}.cockpit.x);  // две числа: старите ъгли, пропускат се
    CHECK(FormatPerf(d).find("show = none\n") != std::string::npos);
    CHECK(ParsePerf("[perf]\nshow = fps from_the_future\n", &d) && d.show == PerfBit(kPerfFps));
    CHECK(!ParsePerf("[perf]\nfixed_to = moon\n", &d) && !ParsePerf("[perf]\nhead = 1\n", &d) &&
          !ParsePerf("[layer]\n", &d));

    // мястото: 1 м вдясно, лицето (+Z) към човека
    PerfConfig side;
    side.cockpit = {1, 0, 0};
    Pose lp = PerfLocalPose(side);
    Vec3 face = Rotate(lp.q, {0, 0, 1});
    NEAR(lp.p.x, 1.0f, 1e-5);
    NEAR(lp.p.z, 0.0f, 1e-5);
    NEAR(face.x, -1.0f, 1e-5);
    // където и да е, без свой наклон гледа точно към човека и не е накривен
    for (PerfPlace at : {PerfPlace{0.4f, -0.3f, 0.7f}, {-0.5f, 0.4f, 0.6f}, {0, 0.9f, 0.2f}, {0, 0, 1}}) {
      side.cockpit = at;
      lp = PerfLocalPose(side);
      const float dist = std::sqrt(lp.p.x * lp.p.x + lp.p.y * lp.p.y + lp.p.z * lp.p.z);
      face = Rotate(lp.q, {0, 0, 1});
      NEAR(face.x, -lp.p.x / dist, 1e-5);
      NEAR(face.y, -lp.p.y / dist, 1e-5);
      NEAR(face.z, -lp.p.z / dist, 1e-5);
      NEAR(Rotate(lp.q, {1, 0, 0}).y, 0, 1e-5);
    }
    side.cockpit = {0, 0, 1, 30, 0};   // обърнат надясно; после наклонен: горният край към човека
    NEAR(Rotate(PerfLocalPose(side).q, {0, 0, 1}).x, -0.5f, 1e-5);
    side.cockpit = {0, 0, 1, 0, 30};
    NEAR(Rotate(PerfLocalPose(side).q, {0, 1, 0}).z, 0.5f, 1e-5);
    // „където гледам“: седалка, завъртяна на 40°, глава, наведена напред и гледаща надолу и надясно: панелът
    // излиза на същото разстояние по погледа; наклонът му остава
    Pose sit{QuatAxisAngle({0, 1, 0}, 0.7f), {1, 1.2f, 2}};
    Pose gaze{QuatMul(sit.q, QuatMul(QuatAxisAngle({0, 1, 0}, -0.5f), QuatAxisAngle({1, 0, 0}, -0.3f))),
              {1.05f, 1.15f, 1.9f}};
    PerfConfig here;
    here.cockpit = {0, 0, 0.9f, 0, 12};
    PlacePerfWhereLooking(&here, sit, gaze);
    PerfConfig rolled;  // 29.12: + = по часовника за човека: горният край отива надясно
    rolled.cockpit = {0, 0, 1};
    rolled.cockpit.roll_deg = 90;
    NEAR(Rotate(PerfLocalPose(rolled).q, {0, 1, 0}).x, 1.0f, 1e-5);
    CHECK(!here.head && here.cockpit.x > 0 && here.cockpit.y < 0 && here.cockpit.tilt_deg == 12);
    Vec3 got = ComposePose(sit, PerfLocalPose(here)).p, want = Add(gaze.p, Rotate(gaze.q, {0, 0, -0.9f}));
    NEAR(got.x, want.x, 1e-3);
    NEAR(got.y, want.y, 1e-3);
    NEAR(got.z, want.z, 1e-3);
    // 27.12 (потребителят): закачен за погледа остава там, в средата му; мястото в кокпита не се пипа
    here.head = true;
    here.front = {0.3f, 0.4f, 1.2f};
    const float was_x = here.cockpit.x;
    PlacePerfWhereLooking(&here, sit, gaze);
    CHECK(here.head && here.front.x == 0 && here.front.y == 0 && here.cockpit.x == was_x);
    NEAR(here.front.z, 1.3f, 1e-5);

    // 90 Hz: 1000 кадъра по 11.1 ms, от тях 10 по 33.3 (по 2 изпуснати): 1% low = 30 fps
    PerfHistory h;
    for (int i = 0; i < 1000; ++i) {
      const bool slow = i % 100 == 50;
      h.Push({slow ? 33.333f : 11.111f, slow ? 30.0f : 6.0f, slow ? 3 : 1});
      h.PushGpu(9.0f);
    }
    PerfNumbers n;
    n.hz = 90;
    FillPerfNumbers(h, &n);
    NEAR(n.low, 30.0f, 0.1f);
    CHECK(n.dropped == 20 && !n.half_rate && n.fps > 80 && n.fps < 91);
    NEAR(n.gpu_ms, 9.0f, 1e-3);
    CHECK(n.limiter == PerfLimiter::kNone && n.graph_cpu.size() == kPerfGraphFrames && n.graph_gpu.size() == kPerfGraphFrames);
    CHECK(n.graph_dropped[kPerfGraphFrames - 50] && !n.graph_dropped[kPerfGraphFrames - 1]);  // най-старото е първо
    // картата е работила за играта 45 % от времето: 9 ms са с паузите, чистите са под 5.5
    PerfNumbers idle = n;
    idle.game_gpu_share = 45;
    FillPerfNumbers(h, &idle);
    // 27.12: делът е от последната секунда (вътре има един двоен кадър), а fps вече е от половин: 0.45 * 11.36 ms
    NEAR(idle.gpu_ms, 5.11f, 0.03f);
    CHECK(idle.gpu_ms < 5.7f && idle.graph_gpu.back() < 5.7f);
    // пръстенът се е превъртял: само последните кадри, в правилния ред
    for (int i = 0; i < 5000; ++i) h.Push({10.0f, static_cast<float>(i), 1});
    CHECK(h.Size() == 4500 && h.At(0).cpu_ms == 4999.0f && h.At(4499).cpu_ms == 500.0f);
    // дълга дупка (зареждане): отначало, без „1 fps“
    h.Push({4000.0f, 5.0f, 360});
    CHECK(h.Size() == 0);
    FillPerfNumbers(h, &n);
    CHECK(n.fps == 0 && n.low == 0 && n.dropped == 0 && n.graph_cpu.empty());
    // постоянно през едно опресняване: половин честота, а не изпуснати кадри
    for (int i = 0; i < 200; ++i) h.Push({22.2f, 12.0f, i == 100 ? 4 : 2});
    FillPerfNumbers(h, &n);
    CHECK(n.half_rate && n.dropped == 2);
    NEAR(n.fps, 45.0f, 0.2f);

    CHECK(FindLimiter(8, 14, 11.1f, -1) == PerfLimiter::kGpu && FindLimiter(14, 8, 11.1f, 99) == PerfLimiter::kCpu);
    // двамата над границата: времето на GPU включва чакането за CPU -> решава натоварването
    CHECK(FindLimiter(14, 13.8f, 11.1f, 60) == PerfLimiter::kCpu && FindLimiter(14, 13.8f, 11.1f, 97) == PerfLimiter::kGpu);
    CHECK(FindLimiter(0, 14, 11.1f, 99) == PerfLimiter::kUnknown);

    // CPU времето. Една нишка: 6 ms работа, 3 ms чакане в xrWaitSwapchainImage, 2 ms след xrEndFrame
    CpuFrameClock k;
    k.WaitEnter(0);
    k.WaitExit(0.001, 7);
    k.BeginExit(0.001, 7);
    k.Blocked(0.003, 7);
    NEAR(k.EndEnter(0.010), 6.0f, 1e-3);
    NEAR(k.SentMs(), 6.0f, 1e-3);  // 27.12: само до пращането на кадъра
    k.WaitEnter(0.012);  // цялата работа на нишката: 11 - 3 = 8
    k.WaitExit(0.020, 7);
    k.BeginExit(0.020, 7);
    NEAR(k.EndEnter(0.021), 8.0f, 1e-3);
    NEAR(k.SentMs(), 1.0f, 1e-3);
    // отделна нишка за рисуване (8): чака в runtime-а, но това не е чакане на нишка 7
    k.WaitEnter(0.022);  // 7: 2 ms
    k.WaitExit(0.030, 7);
    k.BeginExit(0.030, 8);
    k.Blocked(0.004, 8);
    NEAR(k.EndEnter(0.039), 5.0f, 1e-3);

    // 27.12: нашата работа в xrEndFrame (2 ms) не е време на играта
    CpuFrameClock own;
    own.WaitEnter(0);
    own.WaitExit(0.001, 7);
    own.BeginExit(0.001, 7);
    own.EndEnter(0.005);
    own.Blocked(0.002, 7);
    own.WaitEnter(0.008);
    own.WaitExit(0.010, 7);
    own.BeginExit(0.010, 7);
    NEAR(own.EndEnter(0.012), 5.0f, 1e-3);

    // 27.12: времената са за последната четвърт секунда: скок се вижда веднага, fps остава спокойно
    PerfHistory jump;
    for (int i = 0; i < 300; ++i) {
      jump.Push({11.111f, i < 270 ? 4.0f : 9.0f, 1});
      jump.PushGpu(i < 270 ? 6.0f : 10.0f);
    }
    PerfNumbers jn;
    jn.hz = 90;
    FillPerfNumbers(jump, &jn);
    NEAR(jn.cpu_ms, 9.0f, 1e-3);
    NEAR(jn.gpu_ms, 10.0f, 1e-3);
    NEAR(jn.fps, 90.0f, 0.1f);

    // 27.12: 5 минути и цялата сесия. 10 мин при 90 Hz; първите 2 мин по един двоен кадър на 100, после гладко
    PerfTotals sum;
    auto drive = [&](int n, bool rough) {
      for (int i = 0; i < n; ++i) sum.Push(rough && i % 100 == 50 ? PerfFrame{22.222f, 4, 2} : PerfFrame{11.111f, 4, 1});
    };
    float low5 = 0, low_all = 0;
    int drop5 = 0, drop_all = 0;
    drive(90, false);
    sum.Get(kPerfOverSession, &low_all, &drop_all);
    CHECK(low_all == 0 && drop_all == 0);  // под 100 кадъра няма 1% low
    drive(10800, true);
    drive(90, false);  // кадърът се брои секунда по-късно
    sum.Get(kPerfOver5min, &low5, &drop5);
    CHECK(drop5 == 108);
    NEAR(low5, 45.0f, 0.2f);
    drive(43200, false);
    sum.Get(kPerfOver5min, &low5, &drop5);
    sum.Get(kPerfOverSession, &low_all, &drop_all);
    CHECK(drop5 == 0 && drop_all == 108);
    NEAR(low5, 90.0f, 0.1f);
    CHECK(low_all > 72 && low_all < 80);   // 108 двойни от 540-те най-бавни кадъра
    drive(1000, false);
    for (int i = 0; i < 3000; ++i) sum.Push({22.222f, 4, 2});  // минава на половината херци: не са изпуснати
    sum.Get(kPerfOverSession, &low_all, &drop_all);
    CHECK(drop_all < 108 + 12);
    sum.Push({5000.0f, 4, 450});           // зареждане: не се брои и не нулира
    drive(100, false);
    int after = 0;
    sum.Get(kPerfOverSession, &low_all, &after);
    CHECK(after == drop_all);
    sum.Clear();
    sum.Get(kPerfOverSession, &low_all, &drop_all);
    CHECK(low_all == 0 && drop_all == 0);

    // 27.12: 70 fps при 4 ms CPU и 6 ms GPU: не е GPU, освен ако картата е пълна от другите програми; енкодерът
    // се познава, мрежата не
    PerfHistory vr;
    for (int i = 0; i < 300; ++i) vr.Push({14.3f, 4.0f, 1}), vr.PushGpu(6.0f);
    for (auto [gpu, enc, who] : {std::tuple{60.0f, 40.0f, PerfLimiter::kNone}, {60.0f, 98.0f, PerfLimiter::kEncoder},
                                  {99.0f, 98.0f, PerfLimiter::kGpu}, {-1.0f, -1.0f, PerfLimiter::kNone}}) {
      PerfNumbers v;
      v.hz = 90, v.gpu_load = gpu, v.encoder_load = enc;
      FillPerfNumbers(vr, &v);
      CHECK(v.limiter == who);
      v.hz = 70;  // същите кадри (69.9 fps) и толкова херци: никой не бави. Преди 72: по новите граници 70 от 72 е оранжево
      FillPerfNumbers(vr, &v);
      CHECK(v.limiter == PerfLimiter::kNone);
    }

    // 27.12: един изпуснат кадър: 88 в оранжево, докато е в средното (0.5 s), после 90 и веднага зелено (потребителят:
    // оранжево 90 е бъг; преди цветът се задържаше 1 s); броят за 30 s остава
    PerfHistory one;
    PerfNumbers on;
    on.hz = 90;
    for (int i = 0; i < 300; ++i) one.Push({i == 299 ? 22.222f : 11.111f, 4.0f, i == 299 ? 2 : 1});
    FillPerfNumbers(one, &on);
    PerfConfig fps_only;
    PerfText shown = MakePerfText(fps_only, on);
    CHECK(shown.fps == "88" && shown.fps_tone == PerfTone::kWarn);
    int green_90 = 0;
    for (int i = 0; i < 95; ++i) {
      one.Push({11.111f, 4.0f, 1});
      FillPerfNumbers(one, &on);
      shown = MakePerfText(fps_only, on);
      CHECK((shown.fps == "90" || shown.fps == "89") == (shown.fps_tone == PerfTone::kGood));
      green_90 += shown.fps == "90";
    }
    CHECK(green_90 > 45 && on.dropped == 1);

    // 27.12: спайк на GPU, докато средното на Windows за секундата е още ниско: вижда се в числото, върха и графиката
    PerfHistory spike;
    for (int i = 0; i < 300; ++i) spike.Push({11.111f, 4.0f, 1}), spike.PushGpu(i < 290 ? 7.5f : i == 295 ? 24.0f : 15.0f);
    PerfNumbers sp;
    sp.hz = 90, sp.game_gpu_share = 68;    // 7.6 ms от 11.1
    FillPerfNumbers(spike, &sp);
    CHECK(sp.gpu_ms > 10.5f);              // преди: 7.6
    NEAR(sp.gpu_max_ms, 24.0f, 0.5f);
    NEAR(sp.cpu_max_ms, 4.0f, 1e-3);
    // бави процесорът и картата чака половината време: паузите пак не се броят
    PerfHistory starved;
    for (int i = 0; i < 300; ++i) starved.Push({20.0f, 19.0f, 2}), starved.PushGpu(18.0f);
    PerfNumbers st;
    st.hz = 90, st.game_gpu_share = 40;
    FillPerfNumbers(starved, &st);
    NEAR(st.gpu_ms, 8.0f, 0.1f);

    // 27.12, новите граници на потребителя (преди: 97 % и 85 %, половин честота оранжева): последното зелено, последното
    // оранжево и първото червено за всички херци
    for (auto [rate, green, orange, red] : {std::tuple{72, 71, 69, 68}, {80, 79, 77, 76}, {90, 89, 86, 85}, {96, 95, 92, 91},
                                       {100, 99, 95, 94}, {120, 119, 114, 113}, {144, 143, 137, 136}}) {
      const float r = static_cast<float>(rate);
      auto tone = [&](int fps) { return FpsTone(static_cast<float>(fps), r, false); };
      CHECK(tone(rate) == PerfTone::kGood && tone(green) == PerfTone::kGood && tone(green - 1) == PerfTone::kWarn);
      CHECK(tone(orange) == PerfTone::kWarn && tone(red) == PerfTone::kBad && red == orange - 1);
      CHECK(FpsTone(r / 2, r, true) == PerfTone::kGood &&
            FpsTone(r / 2, r, false) == PerfTone::kBad && FpsTone(r / 3, r, true) == PerfTone::kBad);
    }
    // цветът е за числото, което се вижда: 88.6 се пише 89, а 89.98 Hz са 90
    CHECK(FpsTone(88.6f, 90, false) == PerfTone::kGood && FpsTone(88.4f, 90, false) == PerfTone::kWarn &&
          FpsTone(89, 89.98f, false) == PerfTone::kGood &&
          FpsTone(60, 90, false) == PerfTone::kBad &&
          FpsTone(0, 90, false) == PerfTone::kNormal && FpsTone(60, 0, false) == PerfTone::kNormal);

    // текстът
    PerfConfig all;
    all.show = kPerfFull;
    PerfNumbers x;
    x.fps = 71.6f, x.low = 58, x.hz = 90, x.budget_ms = 11.111f, x.cpu_ms = 6.2f, x.gpu_ms = 13.9f;
    x.limiter = PerfLimiter::kGpu;
    x.cpu_load = 31, x.cpu_core = 88, x.cpu_ghz = 4.93f, x.vram_used_gb = 9.1f, x.vram_total_gb = 12;
    x.width = 2064, x.height = 2208, x.dropped = 3;
    PerfText t = MakePerfText(all, x);
    CHECK(t.fps == "72" && t.fps_tone == PerfTone::kBad && t.hz == "90 Hz" && t.low == "1% low 58" && t.note == "GPU limit" &&
          t.limiter == PerfLimiter::kGpu && t.graph);
    CHECK(t.units.size() == 2 && t.units[0].time == "6.2 ms" && t.units[0].left == "44 % free");
    CHECK(t.units[0].details == (std::vector<std::string>{"all 31 % \u00B7 top core 88 %", "4.9 GHz"}));
    CHECK(t.units[1].time == "13.9 ms" && t.units[1].left == "-25 %" &&
          t.units[1].details.empty());  // без GPU load/temp/power/clock: не се знаят
    CHECK(t.cells.size() == 4 && t.cells[0].value == "9.1 / 12 GB" && t.cells[1].value == "3 in 30 s" &&
          t.cells[2].value == "2064 \u00D7 2208" && t.cells[3].value == "D3D11");
    x.half_rate = true;  // 45 fps: GPU не смогва -> не твърдим, че се генерират кадри; със запас: вероятно да
    CHECK(MakePerfText(all, x).note == "GPU limit");
    x.gpu_ms = 9, x.limiter = PerfLimiter::kNone;
    CHECK(MakePerfText(all, x).note == "half rate" && MakePerfText(all, x).limiter == PerfLimiter::kNone);
    x.half_rate = false;
    // 27.12: пише се само под херците: и CPU над кадъра не пречи, ако играта ги държи (две нишки)
    x.fps = 90, x.limiter = PerfLimiter::kCpu;
    CHECK(MakePerfText(all, x).note.empty());
    x.fps = 87;  // преди 80: по новите граници то е червено, а долу се иска оранжево
    CHECK(MakePerfText(all, x).note == "CPU limit" && MakePerfText(all, x).limiter == PerfLimiter::kCpu);
    x.limiter = PerfLimiter::kEncoder;
    CHECK(MakePerfText(all, x).note == "Encoding limit");
    x.limiter = PerfLimiter::kNone;  // под херците, но не знаем защо (напр. мрежата): нищо
    CHECK(MakePerfText(all, x).note.empty() && MakePerfText(all, x).fps_tone == PerfTone::kWarn);
    x.fps = 90;
    CHECK(MakePerfText(all, x).note.empty());  // 27.12: „On target“ го няма: зеленото число го казва
    all.show = PerfBit(kPerfCpuCore);
    t = MakePerfText(all, x);
    CHECK(!t.Header() && t.units.size() == 1 && t.units[0].time.empty() && t.units[0].details[0] == "top core 88 %");
    all.show = 0;
    t = MakePerfText(all, x);
    CHECK(!t.Header() && t.units.empty() && t.cells.empty() && !t.graph);
  }

  // 28.12: скокът на пространството без наклона на главата (вж. LevelShift) и седалката за Save
  {
    WheelPlacement w{{0.11f, 0.958f, -0.32f}, -10.3f, -7.4f};
    // главата гледа надолу, стаята скача: 1.18 м нагоре и 15° настрани, а в същия кадър главата кимва с 6°
    const Pose turn{QuatAxisAngle({0, 1, 0}, 15 * kDegToRad), {0.3f, 1.18f, 0.2f}};
    const Pose before{QuatAxisAngle({1, 0, 0}, -20 * kDegToRad), {0.0f, 0.05f, 0.0f}};
    const Pose nod{QuatAxisAngle({1, 0, 0}, -26 * kDegToRad), before.p};
    const Pose after = ComposePose(turn, nod);
    const Pose level = LevelShift(before, after);
    WheelPlacement moved = ShiftPlacement(level, w);
    CHECK(std::fabs(moved.pitch_deg - w.pitch_deg) < 0.02f && std::fabs(moved.yaw_deg - (w.yaw_deg + 15)) < 0.05f);
    CHECK(std::fabs(ShiftPlacement(SpaceShift(before, after), w).pitch_deg - w.pitch_deg) > 3);  // така беше
    // седалката и воланът заедно: спрямо човека нищо не се мени
    const SeatFrame seat = SeatFromHead(before);
    WheelPlacement home = RecenterPlacement(ShiftSeat(level, seat), seat, moved);
    CHECK(std::fabs(home.p.x - w.p.x) < 1e-4f && std::fabs(home.p.y - w.p.y) < 1e-4f && std::fabs(home.p.z - w.p.z) < 1e-4f);
    // Save: близо до седалката остава тя, далеч (друго сядане) - главата сега
    Pose near_seat = before, far_seat = before;
    near_seat.p.x += 0.05f;
    far_seat.p.x += 0.3f;
    CHECK(SeatForSave(seat, true, near_seat).p.x == seat.p.x);
    CHECK(std::fabs(SeatForSave(seat, true, far_seat).p.x - far_seat.p.x) < 1e-6f);
    CHECK(std::fabs(SeatForSave(seat, false, near_seat).p.x - near_seat.p.x) < 1e-6f);
  }

  // 31.12: рисуваният волан (wheel_picture.h)
  {
    CHECK(Crc32("123456789") == 0xCBF43926u && PictureFile(0xABu) == "wheel_color\\000000ab.bin");
    // два триъгълника под прав ъгъл с общ ръб: остър ръб, нормалите не се смесват
    std::vector<PictureVertex> v = PlainPicture({{0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 0}, {0, 0, -1}, {1, 0, 0}});
    CHECK(v[0].n[2] == 127 && v[0].n[1] == 0 && v[3].n[1] == -127 && v[3].n[2] == 0);
    // почти в една равнина: общият ръб е гладък, свободният връх не
    v = PlainPicture({{0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 0}, {0, -1, -0.3f}, {1, 0, 0}});
    CHECK(v[0].n[1] < 0 && v[0].n[1] == v[3].n[1] && v[2].n[1] == 0 && v[2].n[2] == 127);
    std::string file(kPictureMagic, 8);
    const uint32_t n = 3;
    file.append(reinterpret_cast<const char*>(&n), 4);
    for (int i = 0; i < 3; ++i) {
      const float p[3] = {i == 1 ? 0.1f : 0, i == 2 ? 0.1f : 0, 0};
      file.append(reinterpret_cast<const char*>(p), 12).append("\x0A\x14\x1E\x28", 4);
    }
    CHECK(ParsePicture(file, &v) && v.size() == 3 && v[1].rgba[2] == 30 && v[1].rgba[3] == 40 && v[1].n[2] == 127);
    CHECK(!ParsePicture(file.substr(0, file.size() - 1), &v) && !ParsePicture("", &v) && !ParsePicture(file + "x", &v));
    NEAR(PictureRadius(0.2f, 0.165f), 0.132f, 1e-6);
    CHECK(PictureRadius(1, 0.165f) == 0);
    // ръката с 15 мм толеранс: на 0.60 м се мери като на 0.585, а мястото в картината е същото
    const Mat4 vp = ProjectionD3D({-0.7f, 0.7f, 0.7f, -0.7f}, 0.05f, 100.0f);
    const Vec4 near_z = Transform(vp, {0.1f, 0, -0.585f}), moved = Transform(NearerDepth(vp, 0.05f, 100.0f, 0.015f, 0.6f), {0.1f, 0, -0.6f});
    NEAR(near_z.z / near_z.w, moved.z / moved.w, 1e-5);
    CHECK(moved.w == 0.6f && moved.x == Transform(vp, {0.1f, 0, -0.6f}).x);
  }

  // 21.12: видео паметта (vram.h): размер на текстура и редът, който Studio чете (sysinfo.py, _VRAM)
  {
    // целта на едно око в лога на потребителя: 3072x3264 R8G8B8A8 (28) = 40108032 байта
    CHECK(TextureBytes(3072, 3264, 1, 1, 1, 28) == 40108032ull);
    CHECK(TextureBytes(3072, 3264, 1, 4, 1, 28) == 4 * 40108032ull);         // MSAA 4x
    CHECK(TextureBytes(100, 100, 1, 1, 1, 61) == 10000ull);                   // R8 (маската)
    CHECK(TextureBytes(100, 100, 1, 1, 1, 45) == 40000ull);                   // D24S8
    CHECK(TextureBytes(4, 4, 1, 1, 3, 87) == (16ull + 4 + 1) * 4);            // B8G8R8A8 с mip нива
    CHECK(TextureBytes(4, 4, 2, 1, 0, 2) == 16ull * 2 * 16);                  // масив, R32G32B32A32
    VramStats v;
    v.gpu = 12084ull << 20;
    v.peak_all = 11000ull << 20;
    v.peak_game = 9500ull << 20;
    v.layer = 245ull << 20;
    v.samples = 12;
    v.all_known = true;
    CHECK(FormatVram(v) ==
          "vram: gpu 12084 MB; peak in the car: all programs 11000 MB, game 9500 MB, PRacing 245 MB (12 samples)");
    v.all_known = false;
    CHECK(FormatVram(v) == "vram: gpu 12084 MB; peak in the car: game 9500 MB, PRacing 245 MB (12 samples)");
    CHECK(Mb((1u << 20) - 1) == 1 && Mb(1) == 0);
  }

  if (failures == 0) std::puts("layer tests passed");
  return failures ? 1 : 0;
}
