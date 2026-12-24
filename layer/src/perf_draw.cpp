#include "perf_draw.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>

#include "gdi_text.h"

namespace pracing {

namespace {
constexpr COLORREF kCpuColor = RGB(0x1F, 0xA2, 0xF0), kGpuColor = RGB(0xFF, 0x7A, 0x2E), kGood = RGB(0x3D, 0xDC, 0x84),
                   kBad = RGB(0xFF, 0x5C, 0x5C);
constexpr int kPad = 16, kBigH = 62, kRowH = 33, kGraphH = 130;

void Curve(HDC dc, const std::vector<float>& ms, const RECT& r, float top_ms, COLORREF color) {
  if (ms.size() < 2) return;
  std::vector<POINT> p;
  const float step = static_cast<float>(r.right - r.left) / static_cast<float>(kPerfGraphFrames - 1);
  const size_t skip = kPerfGraphFrames - (std::min)(ms.size(), kPerfGraphFrames);  // най-новото е вдясно
  for (size_t i = 0; i < ms.size(); ++i) {
    const float k = (std::min)(ms[i] / top_ms, 1.0f);
    p.push_back({r.left + static_cast<LONG>(step * static_cast<float>(i + skip)),
                 r.bottom - 2 - static_cast<LONG>(k * static_cast<float>(r.bottom - r.top - 4))});
  }
  HPEN pen = CreatePen(PS_SOLID, 2, color);
  HGDIOBJ old = SelectObject(dc, pen);
  Polyline(dc, p.data(), static_cast<int>(p.size()));
  SelectObject(dc, old);
  DeleteObject(pen);
}

void Graph(HDC dc, HFONT font, const PerfNumbers& n, RECT r) {
  Fill(dc, r, kDark);
  const float budget = n.budget_ms > 0 ? n.budget_ms : 11.1f, top = budget * 2.0f;
  const float step = static_cast<float>(r.right - r.left) / static_cast<float>(kPerfGraphFrames - 1);
  const size_t skip = kPerfGraphFrames - (std::min)(n.graph_dropped.size(), kPerfGraphFrames);
  for (size_t i = 0; i < n.graph_dropped.size(); ++i)
    if (n.graph_dropped[i]) {
      const LONG x = r.left + static_cast<LONG>(step * static_cast<float>(i + skip));
      Fill(dc, {(std::max)(r.left, x - 2), r.bottom - 14, (std::min)(r.right, x + 2), r.bottom}, kBad);
    }
  const LONG y = r.bottom - 2 - static_cast<LONG>(budget / top * static_cast<float>(r.bottom - r.top - 4));
  for (LONG x = r.left; x < r.right; x += 14) Fill(dc, {x, y - 1, (std::min)(r.right, x + 8), y + 1}, kText);
  Curve(dc, n.graph_cpu, r, top, kCpuColor);
  Curve(dc, n.graph_gpu, r, top, kGpuColor);
  wchar_t label[24];
  swprintf_s(label, L"%.1f ms", budget);
  Text(dc, font, label, {r.left, y - 26, r.right - 6, y - 2}, kText, DT_RIGHT);
  Text(dc, font, L"CPU", {r.left + 8, r.top + 2, r.right, r.top + 26}, kCpuColor, DT_LEFT);
  Text(dc, font, L"GPU", {r.left + 58, r.top + 2, r.right, r.top + 26}, kGpuColor, DT_LEFT);
}

// Умножен по alpha цвят в sRGB: runtime-ът чете текстурата като sRGB и смесва в линейно.
struct Premultiply {
  std::array<float, 256> linear;
  std::array<uint8_t, 4097> srgb;
  Premultiply() {
    for (int i = 0; i < 256; ++i) linear[i] = ShaderValueForByte(i, true);
    for (int i = 0; i <= 4096; ++i)
      srgb[i] = static_cast<uint8_t>(std::lround(LinearToSrgb(static_cast<float>(i) / 4096.0f) * 255.0f));
  }
  uint8_t operator()(uint8_t c, float a) const { return srgb[static_cast<size_t>(linear[c] * a * 4096.0f + 0.5f)]; }
};
}  // namespace

bool DrawPerfPanel(const PerfText& t, const PerfNumbers& n, float opacity, PerfImage* out) {
  const int w = kPerfImageWidth;
  const bool head = !t.big.empty() || !t.big_note.empty() || !t.limit.empty();
  int h = kPad * 2 - 6 + (head ? kBigH : 0) + static_cast<int>(t.rows.size()) * kRowH + (t.graph ? kGraphH + 12 : 0);
  h = std::clamp(h, kRowH + kPad, kPerfImageMaxHeight);
  GdiCanvas canvas(w, h);
  if (!canvas) return false;
  HDC dc = canvas.dc();
  HFONT f_big = Font(56, FW_BOLD), f_row = Font(24, FW_NORMAL), f_val = Font(24, FW_SEMIBOLD),
        f_small = Font(18, FW_SEMIBOLD);
  HGDIOBJ old_font = SelectObject(dc, f_row);
  auto tone = [](PerfTone x) { return x == PerfTone::kBad ? kBad : x == PerfTone::kGood ? kGood : kText; };

  Fill(dc, {0, 0, w, h}, kPanel);
  int y = kPad - 6;
  if (head) {
    int x = kPad;
    if (!t.big.empty()) {
      const std::wstring big = Wide(t.big);
      Text(dc, f_big, big, {x, y, w, y + kBigH - 4}, kText, DT_LEFT);
      x += TextWidth(dc, f_big, big) + 8;
      Text(dc, f_row, Wide(t.big_unit), {x, y + 16, w, y + kBigH - 4}, kMuted, DT_LEFT);
      x += TextWidth(dc, f_row, Wide(t.big_unit)) + 22;
    }
    Text(dc, f_val, Wide(t.big_note), {x, y + 16, w, y + kBigH - 4}, kText, DT_LEFT);
    Text(dc, f_val, Wide(t.limit), {kPad, y + 16, w - kPad, y + kBigH - 4}, tone(t.limit_tone), DT_RIGHT);
    y += kBigH;
  }
  for (const PerfRow& r : t.rows) {
    if (y + kRowH > h) break;
    Text(dc, f_row, Wide(r.label), {kPad, y, w, y + kRowH}, kMuted, DT_LEFT);
    Text(dc, f_val, Wide(r.value), {kPad, y, w - kPad, y + kRowH}, tone(r.tone), DT_RIGHT);
    y += kRowH;
  }
  if (t.graph && y + 8 + kGraphH <= h) Graph(dc, f_small, n, {kPad, y + 8, w - kPad, y + 8 + kGraphH});

  static const Premultiply premultiply;
  out->width = w;
  out->height = h;
  out->rgba.resize(4ull * w * h);
  const uint8_t* src = canvas.Bits();  // BGRA
  const int bg[3] = {static_cast<int>(kPanel >> 16 & 0xFF), static_cast<int>(kPanel >> 8 & 0xFF),
                     static_cast<int>(kPanel & 0xFF)};  // COLORREF е 0x00BBGGRR
  for (size_t p = 0; p < static_cast<size_t>(w) * h; ++p) {
    const uint8_t* c = src + 4 * p;
    int d = 0;  // колко се различава от фона: фонът е прозрачен, буквите (и ръбовете им) не
    for (int k = 0; k < 3; ++k) d = (std::max)(d, std::abs(c[k] - bg[k]));
    const float a = opacity + (1.0f - opacity) * (std::min)(static_cast<float>(d) / 96.0f, 1.0f);
    for (int k = 0; k < 3; ++k) out->rgba[4 * p + k] = premultiply(c[2 - k], a);
    out->rgba[4 * p + 3] = static_cast<uint8_t>(std::lround(a * 255.0f));
  }
  SelectObject(dc, old_font);
  for (HFONT f : {f_big, f_row, f_val, f_small}) DeleteObject(f);
  return true;
}

}  // namespace pracing
