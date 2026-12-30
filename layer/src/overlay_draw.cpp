#include "overlay_draw.h"

#include <cstring>

#include "gdi_text.h"

namespace pracing {

namespace {
constexpr int kPad = 28, kTabH = 76, kRowH = 58, kHintH = 56, kMaxRows = 12;

}  // namespace

bool DrawOverlayPanel(const OverlayMenu& menu, const std::vector<OverlayLine>& lines, const std::string& hint,
                      HelmetImage* out, const std::string& notice, bool bright) {
  const int w = kPanelWidth;
  const int h = kPad + kTabH + 12 + kMaxRows * kRowH + 12 + kHintH + kPad / 2;
  BITMAPINFO bi{};
  bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
  bi.bmiHeader.biWidth = w;
  bi.bmiHeader.biHeight = -h;  // отгоре надолу
  bi.bmiHeader.biPlanes = 1;
  bi.bmiHeader.biBitCount = 32;
  bi.bmiHeader.biCompression = BI_RGB;
  void* bits = nullptr;
  HDC dc = CreateCompatibleDC(nullptr);
  if (!dc) return false;
  HBITMAP bmp = CreateDIBSection(dc, &bi, DIB_RGB_COLORS, &bits, nullptr, 0);
  if (!bmp || !bits) {
    DeleteDC(dc);
    return false;
  }
  HGDIOBJ old_bmp = SelectObject(dc, bmp);
  HFONT f_tab = Font(34, FW_SEMIBOLD), f_row = Font(30, FW_NORMAL), f_val = Font(30, FW_SEMIBOLD),
        f_hint = Font(22, FW_NORMAL), f_brand = Font(22, FW_SEMIBOLD), f_notice = Font(26, FW_SEMIBOLD);
  HGDIOBJ old_font = SelectObject(dc, f_row);
  SetBkMode(dc, TRANSPARENT);

  Fill(dc, {0, 0, w, h}, kPanel);
  Fill(dc, {0, 0, w, 2}, kLine);
  Fill(dc, {0, h - 2, w, h}, kLine);
  Fill(dc, {0, 0, 2, h}, kLine);
  Fill(dc, {w - 2, 0, w, h}, kLine);

  // Табовете: избраният с оранжева черта; ред 0 избран = рамка около лентата
  const bool tabs_focus = !lines.empty() && lines[0].selected;
  int x = kPad;
  const int ty = kPad;
  int tab_pad = 40, names_w = 0;  // 27.12: с всички предмети табовете са повече: по-събрани, вместо отрязани
  const std::vector<int> tabs = menu.Tabs();
  const int n_tabs = static_cast<int>(tabs.size());
  for (int px = 34;; px -= 2) {  // не се събират и събрани: по-дребен шрифт
    names_w = 0;
    for (int t : tabs) names_w += TextWidth(dc, f_tab, Wide(OverlayMenu::TabName(t)));
    if (names_w + 24 * n_tabs <= w - 2 * kPad || px <= 22) break;
    SelectObject(dc, f_row);
    DeleteObject(f_tab);
    f_tab = Font(px - 2, FW_SEMIBOLD);
  }
  const int room = w - 2 * kPad - names_w - 8 * n_tabs;
  tab_pad = std::clamp(room / n_tabs, 10, tab_pad);
  const bool brand = room - tab_pad * n_tabs > TextWidth(dc, f_brand, L"PRacing MR") + 10;
  for (int t : tabs) {
    std::wstring name = Wide(OverlayMenu::TabName(t));
    int tw = TextWidth(dc, f_tab, name) + tab_pad;
    RECT r{x, ty, x + tw, ty + kTabH};
    if (t == menu.tab) {
      Fill(dc, r, kRaised);
      Fill(dc, {r.left, r.bottom - 5, r.right, r.bottom}, kAccent);
    }
    Text(dc, f_tab, name, r, t == menu.tab ? kText : kMuted, DT_CENTER);
    x += tw + 8;
  }
  if (x + TextWidth(dc, f_brand, L"PRacing MR") <= w - kPad)  // 24.12: шест таба: надписът само ако се събира цял
    Text(dc, f_brand, L"PRacing MR", {x, ty, w - kPad, ty + kTabH}, kMuted, DT_RIGHT);
  if (tabs_focus) {
    Fill(dc, {kPad - 8, ty - 8, kPad - 2, ty + kTabH + 8}, kAccent);
  }
  Fill(dc, {kPad, ty + kTabH + 6, w - kPad, ty + kTabH + 8}, kLine);

  // Редовете
  int y = ty + kTabH + 12 + 6;
  // 24.12: таб с повече редове от събиращите се (Stats list): превърта се след избрания, той е към средата
  size_t first = 1;
  if (lines.size() > static_cast<size_t>(kMaxRows) + 1) {
    size_t sel = 1;
    for (size_t i = 1; i < lines.size(); ++i)
      if (lines[i].selected) sel = i;
    const size_t half = kMaxRows / 2, last_first = lines.size() - kMaxRows;
    first = sel > half + 1 ? (sel - half < last_first ? sel - half : last_first) : 1;
  }
  for (size_t i = first; i < lines.size() && i < first + kMaxRows; ++i) {
    const OverlayLine& l = lines[i];
    RECT r{kPad, y, w - kPad, y + kRowH - 6};
    if (l.selected) {
      Fill(dc, r, kRaised);
      Fill(dc, {r.left, r.top, r.left + 6, r.bottom}, kAccent);
    }
    Text(dc, f_row, Wide(l.label), {r.left + 24, r.top, r.right - 300, r.bottom}, l.selected ? kText : kMuted,
         DT_LEFT);
    std::wstring v = Wide(l.value);
    if (l.button) {
      int vw = TextWidth(dc, f_val, v) + 36;
      RECT b{r.right - 16 - vw, r.top + 7, r.right - 16, r.bottom - 7};
      Fill(dc, b, l.selected ? kAccent : kLine);
      Text(dc, f_val, v, b, l.selected ? kDark : kText, DT_CENTER);
    } else {
      if (l.selected) v = L"‹  " + v + L"  ›";  // ‹ стойност › : стрелките я менят
      Text(dc, f_val, v, {r.right - 420, r.top, r.right - 20, r.bottom}, l.selected ? kAccent : kText, DT_RIGHT);
    }
    y += kRowH;
  }
  // Надписът (мига): на следващия свободен ред
  if (!notice.empty() && lines.size() <= static_cast<size_t>(kMaxRows)) {
    RECT r{kPad, y + 4, w - kPad, y + kRowH - 6};
    Fill(dc, r, bright ? kAccent : kRaised);
    Text(dc, f_notice, Wide(notice), r, bright ? kDark : kAccent, DT_CENTER);
  }

  // Подсказката
  Fill(dc, {kPad, h - kPad / 2 - kHintH - 2, w - kPad, h - kPad / 2 - kHintH}, kLine);
  Text(dc, f_hint, Wide(hint), {kPad, h - kPad / 2 - kHintH, w - kPad, h - kPad / 2}, kMuted, DT_CENTER);

  GdiFlush();
  out->width = static_cast<uint32_t>(w);
  out->height = static_cast<uint32_t>(h);
  out->span_x = kPanelSpanX;
  out->span_y = kPanelSpanX * static_cast<float>(h) / static_cast<float>(w);
  out->rgba.resize(4ull * w * h);
  const uint8_t* src = static_cast<const uint8_t*>(bits);  // BGRA, alpha от GDI е безсмислена
  for (size_t p = 0; p < static_cast<size_t>(w) * h; ++p) {
    out->rgba[4 * p + 0] = src[4 * p + 2];
    out->rgba[4 * p + 1] = src[4 * p + 1];
    out->rgba[4 * p + 2] = src[4 * p + 0];
    out->rgba[4 * p + 3] = 255;  // панелът е плътен
  }

  SelectObject(dc, old_font);
  SelectObject(dc, old_bmp);
  for (HFONT f : {f_tab, f_row, f_val, f_hint, f_brand, f_notice}) DeleteObject(f);
  DeleteObject(bmp);
  DeleteDC(dc);
  return true;
}

}  // namespace pracing
