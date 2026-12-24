// 24.12: картината на панела с производителността (perf.h: какво пише в него): GDI, както overlay_draw.
#pragma once
#include <cstdint>
#include <vector>

#include "pracing/perf.h"

namespace pracing {

constexpr int kPerfImageWidth = 512, kPerfImageMaxHeight = 640;

struct PerfImage {
  int width = 0, height = 0;
  std::vector<uint8_t> rgba;  // sRGB, цветът е умножен по alpha (в линейно: така го иска runtime-ът)
};

// opacity: на фона; текстът и графиката са плътни
bool DrawPerfPanel(const PerfText& text, const PerfNumbers& n, float opacity, PerfImage* out);

}  // namespace pracing
