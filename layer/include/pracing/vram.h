// 21.12 (потребителят): колко видео памет (VRAM) се ползва: всички програми, играта и слоят ни. Слоят мери
// (vram_watch.cpp: DXGI за процеса на играта, броячите на Windows за целия GPU, своите текстури сам), пише ред в
// layer.log, Studio го чете (sysinfo.py) за доклада и анонимните данни. Тук: само сметки и текст (тестват се).
#pragma once
#include <cstdint>
#include <cstdio>
#include <string>

namespace pracing {

// Байтове на точка за DXGI формат (числата от dxgiformat.h, за да няма зависимост тук)
inline uint32_t BytesPerPixel(int f) {
  if (f >= 1 && f <= 4) return 16;    // R32G32B32A32
  if (f >= 5 && f <= 8) return 12;    // R32G32B32
  if (f >= 9 && f <= 22) return 8;    // R16G16B16A16, R32G32, D32S8
  if (f >= 23 && f <= 47) return 4;   // R10G10B10A2, R11G11B10, R8G8B8A8, R16G16, R32, D24S8
  if (f >= 48 && f <= 59) return 2;   // R8G8, R16, D16
  if (f >= 60 && f <= 65) return 1;   // R8, A8
  if (f >= 85 && f <= 93) return 4;   // B8G8R8A8, B8G8R8X8
  return 4;
}

// Текстура с всичките си нива (mip) и проби (MSAA)
inline uint64_t TextureBytes(uint32_t w, uint32_t h, uint32_t array, uint32_t samples, uint32_t mips, int format) {
  uint64_t total = 0;
  const uint32_t levels = mips ? mips : 1;
  for (uint32_t i = 0; i < levels && (w || h); ++i) {
    total += static_cast<uint64_t>(w ? w : 1) * (h ? h : 1);
    w >>= 1, h >>= 1;
  }
  return total * (array ? array : 1) * (samples ? samples : 1) * BytesPerPixel(format);
}

struct VramStats {
  uint64_t gpu = 0;        // памет на картата (dedicated)
  uint64_t peak_all = 0;   // най-много, заето от всички програми (броячите на Windows), докато е в колата
  uint64_t peak_game = 0;  // най-много на процеса на играта (с нашия слой), докато е в колата
  uint64_t layer = 0;      // нашите текстури и буфери (най-много)
  int samples = 0;         // колко проби в колата
  bool all_known = false;  // броячите на Windows са сработили
};

inline uint64_t Mb(uint64_t bytes) { return (bytes + (1u << 19)) >> 20; }

// Редът в layer.log (Studio го търси: sysinfo.py, _VRAM)
inline std::string FormatVram(const VramStats& v) {
  char b[200];
  if (v.all_known)
    std::snprintf(b, sizeof(b), "vram: gpu %llu MB; peak in the car: all programs %llu MB, game %llu MB, PRacing %llu MB (%d samples)",
                  static_cast<unsigned long long>(Mb(v.gpu)), static_cast<unsigned long long>(Mb(v.peak_all)),
                  static_cast<unsigned long long>(Mb(v.peak_game)), static_cast<unsigned long long>(Mb(v.layer)),
                  v.samples);
  else
    std::snprintf(b, sizeof(b), "vram: gpu %llu MB; peak in the car: game %llu MB, PRacing %llu MB (%d samples)",
                  static_cast<unsigned long long>(Mb(v.gpu)), static_cast<unsigned long long>(Mb(v.peak_game)),
                  static_cast<unsigned long long>(Mb(v.layer)), v.samples);
  return b;
}

}  // namespace pracing
