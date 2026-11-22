#include <cmath>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <string>
#include <vector>

#include "wheelxr/delay_line.h"
#include "wheelxr/shm_layout.h"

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
  using namespace wheelxr;

  // Golden файл, записан от Python енкодера
  std::string path = argc > 1 ? argv[1] : "tests_golden/shm_v1.bin";
  std::ifstream f(path, std::ios::binary);
  std::vector<char> buf((std::istreambuf_iterator<char>(f)), {});
  CHECK(buf.size() == 40);
  ShmBlock b{};
  CHECK(ParseShm(buf.data(), buf.size(), &b));
  CHECK(b.seq == 4);
  CHECK(b.flags == kFlagInCar);
  CHECK(b.timestamp_us == 1234567890123ull);
  NEAR(b.angle_deg, -123.5f, 1e-6);
  NEAR(b.delay_ms, 42.5f, 1e-6);
  CHECK(IsVisible(b, 0) && !IsVisible(b, 1) && IsVisible(b, 2) && !IsVisible(b, 64));

  // Отхвърляне на лоши данни
  std::vector<char> bad = buf;
  bad[0] ^= 0x55;
  CHECK(!ParseShm(bad.data(), bad.size(), &b));
  CHECK(!ParseShm(buf.data(), 10, &b));
  std::vector<char> odd = buf;
  odd[8] = 5;  // seq нечетно
  CHECK(!ParseShm(odd.data(), odd.size(), &b));

  // DelayLine: същите стойности като Python теста
  DelayLine d;
  for (int i = 0; i <= 10; ++i) d.Push(i * 0.01, i * 10.0);
  NEAR(d.AngleAt(0.055), 55.0, 1e-9);
  NEAR(d.AngleAt(0.10 - 0.04), 60.0, 1e-9);
  NEAR(d.AngleAt(-1), 0.0, 1e-12);
  NEAR(d.AngleAt(5), 100.0, 1e-12);

  DelayLine t(0.05);
  for (int i = 0; i < 100; ++i) t.Push(i * 0.01, i);
  CHECK(t.Size() < 15);
  NEAR(t.AngleAt(0.99 - 0.03), 96.0, 1e-9);
  bool threw = false;
  try { t.Push(0.5, 0); } catch (const std::invalid_argument&) { threw = true; }
  CHECK(threw);

  if (failures == 0) std::puts("layer tests passed");
  return failures ? 1 : 0;
}
