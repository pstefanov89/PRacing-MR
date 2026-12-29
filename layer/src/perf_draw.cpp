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
// 27.12: по-събран: заглавие, CPU и GPU един до друг, другото по две на ред, по-ниска графика
constexpr int kPad = 14, kHeadH = 52, kUnitH = 34, kLineH = 25, kGap = 8, kGraphH = 92;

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
  Text(dc, font, label, {r.left, y - 22, r.right - 6, y - 1}, kMuted, DT_RIGHT);
  // най-бавният кадър в графиката: числата горе са средни и един бавен кадър се губи в тях
  int x = r.left + 8;
  auto top_of = [&](const wchar_t* name, float ms, COLORREF color) {
    wchar_t t[32];
    swprintf_s(t, L"%s max %.1f", name, ms);
    Text(dc, font, t, {x, r.top + 1, r.right, r.top + 21}, color, DT_LEFT);
    x += TextWidth(dc, font, t) + 14;
  };
  if (n.cpu_max_ms > 0) top_of(L"CPU", n.cpu_max_ms, kCpuColor);
  if (n.gpu_max_ms > 0) top_of(L"GPU", n.gpu_max_ms, kGpuColor);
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
  const int half = (kPerfImageWidth - 2 * kPad) / 2;
  size_t lines = 0;
  bool times = false;
  for (const PerfUnit& u : t.units) {
    lines = (std::max)(lines, u.details.size());
    times |= !u.time.empty() || !u.left.empty();
  }
  const int units_h = t.units.empty() ? 0 : (times ? kUnitH : 0) + static_cast<int>(lines + (times ? 0 : 1)) * kLineH + kGap;
  const int cells_h = t.cells.empty() ? 0 : static_cast<int>((t.cells.size() + 1) / 2) * kLineH + kGap;
  int h = 2 * kPad - kGap + (t.Header() ? kHeadH : 0) + units_h + cells_h + (t.graph ? kGraphH + kGap : 0);
  h = std::clamp(h, kLineH + kPad, kPerfImageMaxHeight);
  HFONT f_big = Font(54, FW_BOLD), f_num = Font(29, FW_BOLD), f_row = Font(20, FW_NORMAL), f_val = Font(20, FW_SEMIBOLD),
        f_small = Font(16, FW_SEMIBOLD);
  // 27.12 (потребителят: „да не е толкова дълъг“): само заглавието = толкова широко, колкото е текстът му
  int w = kPerfImageWidth;
  if (t.units.empty() && t.cells.empty() && !t.graph) {
    GdiCanvas measure(8, 8);
    if (!measure) return false;
    auto width = [&](HFONT f, const std::string& s) { return s.empty() ? 0 : TextWidth(measure.dc(), f, Wide(s)); };
    const int left = t.fps.empty() ? width(f_small, t.hz)
                                   : width(f_big, t.fps) + (t.hz.empty() ? 0 : 8 + (std::max)(width(f_row, "fps"), width(f_small, t.hz)));
    const int right = (std::max)(width(f_val, t.low), width(f_val, t.note));
    w = std::clamp(2 * kPad + left + (right ? 22 + right : 0), 96, kPerfImageWidth);
  }
  GdiCanvas canvas(w, h);
  if (!canvas) return false;
  HDC dc = canvas.dc();
  HGDIOBJ old_font = SelectObject(dc, f_row);
  auto tone = [](PerfTone x) {
    return x == PerfTone::kBad ? kBad : x == PerfTone::kGood ? kGood : x == PerfTone::kWarn ? kAccent : kText;
  };

  Fill(dc, {0, 0, w, h}, kPanel);
  int y = kPad - 4;
  if (t.Header()) {  // „88“ с „90 Hz“ горе и „fps“ долу до него; вдясно 1% low и кой бави
    int x = kPad;
    if (!t.fps.empty()) {
      const std::wstring big = Wide(t.fps);
      Text(dc, f_big, big, {x, y - 6, w, y + kHeadH - 6}, tone(t.fps_tone), DT_LEFT);
      x += TextWidth(dc, f_big, big) + 8;
      // 27.12 (потребителят): без херците над него „fps“ стои само, а цветното число е ясно и така
      if (!t.hz.empty()) Text(dc, f_row, L"fps", {x, y + 22, w, y + 22 + kLineH}, kMuted, DT_LEFT);
    }
    Text(dc, f_small, Wide(t.hz), {x, y + 2, w, y + 22}, kMuted, DT_LEFT);
    Text(dc, f_val, Wide(t.low), {kPad, y, w - kPad, y + kLineH}, kText, DT_RIGHT);
    // 27.12 (потребителят): кой бави е в цвета на CPU и GPU по-долу и в графиката
    const COLORREF limit = t.limiter == PerfLimiter::kCpu ? kCpuColor : t.limiter == PerfLimiter::kGpu ? kGpuColor : kText;
    Text(dc, f_val, Wide(t.note), {kPad, y + 22, w - kPad, y + 22 + kLineH}, limit, DT_RIGHT);
    y += kHeadH;
  }
  for (size_t i = 0; i < t.units.size(); ++i) {
    const PerfUnit& u = t.units[i];
    const int x = kPad + static_cast<int>(i) * half, right = x + half - kGap;
    const COLORREF color = u.label == "CPU" ? kCpuColor : kGpuColor;  // като линиите на графиката
    int yy = y;
    Text(dc, f_val, Wide(u.label), {x, yy + (times ? 6 : 0), right, yy + (times ? kUnitH : kLineH)}, color, DT_LEFT);
    if (times) {
      const int num = x + TextWidth(dc, f_val, Wide(u.label)) + 8;
      Text(dc, f_num, Wide(u.time), {num, yy, right + kGap, yy + kUnitH}, kText, DT_LEFT);
      const int after = u.time.empty() ? num : num + TextWidth(dc, f_num, Wide(u.time)) + 8;
      Text(dc, f_small, Wide(u.left), {after, yy + 8, right + kGap, yy + kUnitH}, kMuted, DT_LEFT);
    }
    yy += times ? kUnitH : kLineH;
    for (const std::string& d : u.details) {
      Text(dc, f_row, Wide(d), {x, yy, right + kGap, yy + kLineH}, kText, DT_LEFT);
      yy += kLineH;
    }
  }
  y += units_h;
  for (size_t i = 0; i < t.cells.size(); ++i) {
    const PerfCell& c = t.cells[i];
    const int x = kPad + static_cast<int>(i % 2) * half, yy = y + static_cast<int>(i / 2) * kLineH;
    const std::wstring label = Wide(c.label);
    Text(dc, f_row, label, {x, yy, x + half, yy + kLineH}, kMuted, DT_LEFT);
    Text(dc, f_val, Wide(c.value), {label.empty() ? x : x + TextWidth(dc, f_row, label) + 8, yy, x + half, yy + kLineH}, tone(c.tone), DT_LEFT);
  }
  y += cells_h;
  if (t.graph && y + kGraphH <= h) Graph(dc, f_small, n, {kPad, y, w - kPad, y + kGraphH});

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
  for (HFONT f : {f_big, f_num, f_row, f_val, f_small}) DeleteObject(f);
  return true;
}

}  // namespace pracing
