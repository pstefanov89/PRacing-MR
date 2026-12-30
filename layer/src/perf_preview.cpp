// 27.12 (потребителят: „в Studio да се показва и като си го редиш, да се променя“): картината на панела с примерни
// числа, за страницата Performance panel в Studio (studio/pracing_mr/perf_preview.py). Рисува я същият код, който
// рисува и в играта: двете не могат да се разминат. Не пипа OpenXR, D3D, файлове и лога.
#include <algorithm>
#include <cmath>
#include <cstring>

#include "perf_draw.h"

// ini: текстът на perf.ini. rgba: capacity байта; цветът е sRGB, умножен по alpha в линейно. Връща 1, ако е нарисувано.
extern "C" __declspec(dllexport) int pracing_perf_preview(const char* ini, unsigned char* rgba, int capacity, int* width,
                                                          int* height) {
  using namespace pracing;
  PerfConfig c;
  if (!ini || !rgba || !width || !height || !ParsePerf(ini, &c)) return 0;
  PerfHistory h;
  for (int i = 0; i < 900; ++i) {
    const float t = static_cast<float>(i);
    const bool late = i % 400 == 260;
    h.Push({late ? 22.2f : 11.11f, 4.0f + 0.5f * std::sin(t * 0.7f) + (i % 23 == 0 ? 1.5f : 0.0f), late ? 2 : 1});
    h.PushGpu(7.4f + 0.6f * std::sin(t * 0.31f) + (late ? 7.0f : 0.0f));
  }
  PerfNumbers n;
  n.hz = 90, n.width = 2297, n.height = 2247, n.over = c.over;
  n.cpu_load = 31, n.cpu_core = 72, n.cpu_ghz = 4.4f;
  n.gpu_load = 84, n.gpu_temp = 64, n.gpu_watt = 310, n.gpu_mhz = 1860, n.encoder_load = 47;
  n.vram_used_gb = 6.8f, n.vram_total_gb = 12;
  FillPerfNumbers(h, &n);
  PerfImage img;
  if (!DrawPerfPanel(MakePerfText(c, n), n, c.opacity, &img) || static_cast<int>(img.rgba.size()) > capacity) return 0;
  std::memcpy(rgba, img.rgba.data(), img.rgba.size());
  *width = img.width;
  *height = img.height;
  return 1;
}
