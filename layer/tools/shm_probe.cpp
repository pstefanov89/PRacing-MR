// Чете споделената памет на студиото веднъж и печата ред за интеграционния тест (studio/tests/test_integration.py):
//   ok angle=<deg> delay=<ms> mask=<n> age_ms=<ms>
// age_ms е разликата между QPC сега и timestamp_us от студиото: проверява, че двата часовника съвпадат.
#include <windows.h>

#include <cstdio>

#include "pracing/shm_layout.h"

int main() {
  using namespace pracing;
  HANDLE map = OpenFileMappingW(FILE_MAP_READ, FALSE, ShmName().c_str());
  if (!map) {
    std::puts("error no-mapping");
    return 2;
  }
  const void* view = MapViewOfFile(map, FILE_MAP_READ, 0, 0, sizeof(ShmBlock));
  ShmBlock b{};
  if (!view || !ReadShmStable(view, &b)) {
    std::puts("error bad-data");
    return 3;
  }
  LARGE_INTEGER f, c;
  QueryPerformanceFrequency(&f);
  QueryPerformanceCounter(&c);
  double now_us = static_cast<double>(c.QuadPart) * 1e6 / static_cast<double>(f.QuadPart);
  std::printf("ok angle=%.3f delay=%.1f mask=%llu age_ms=%.3f\n", b.angle_deg, b.delay_ms,
              static_cast<unsigned long long>(b.visible_mask), (now_us - static_cast<double>(b.timestamp_us)) / 1000.0);
  UnmapViewOfFile(view);
  CloseHandle(map);
  return 0;
}
