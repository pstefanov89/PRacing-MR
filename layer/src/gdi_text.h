// Общото за картините с текст (overlay_draw.cpp, perf_draw.cpp): GDI, Segoe UI, сиво антиалиасиране; цветовете
// са като в Studio (theme.py).
#pragma once
#include "xr_common.h"

#include <string>

namespace pracing {

// theme.py
constexpr COLORREF kPanel = RGB(0x16, 0x19, 0x1E), kRaised = RGB(0x1D, 0x21, 0x27), kLine = RGB(0x3A, 0x40, 0x4A),
                   kText = RGB(0xE8, 0xEA, 0xED), kMuted = RGB(0x9A, 0xA1, 0xAC), kAccent = RGB(0xFF, 0x7A, 0x2E),
                   kDark = RGB(0x0F, 0x11, 0x14);

inline std::wstring Wide(const std::string& s) {
  if (s.empty()) return L"";
  int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), nullptr, 0);
  std::wstring w(n, L'\0');
  MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), w.data(), n);
  return w;
}

inline void Fill(HDC dc, RECT r, COLORREF c) {
  HBRUSH b = CreateSolidBrush(c);
  FillRect(dc, &r, b);
  DeleteObject(b);
}

inline void Text(HDC dc, HFONT font, const std::wstring& t, RECT r, COLORREF c, UINT align) {
  SelectObject(dc, font);
  SetTextColor(dc, c);
  DrawTextW(dc, t.c_str(), static_cast<int>(t.size()), &r, align | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX);
}

inline int TextWidth(HDC dc, HFONT font, const std::wstring& t) {
  SelectObject(dc, font);
  SIZE sz{};
  GetTextExtentPoint32W(dc, t.c_str(), static_cast<int>(t.size()), &sz);
  return sz.cx;
}

inline HFONT Font(int px, int weight) {
  return CreateFontW(-px, 0, 0, 0, weight, FALSE, FALSE, FALSE, DEFAULT_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS,
                     ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_SWISS, L"Segoe UI");
}

// Картина за рисуване с GDI: 32 бита BGRA, отгоре надолу
class GdiCanvas {
 public:
  GdiCanvas(int w, int h) {
    BITMAPINFO bi{};
    bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
    bi.bmiHeader.biWidth = w;
    bi.bmiHeader.biHeight = -h;
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 32;
    bi.bmiHeader.biCompression = BI_RGB;
    dc_ = CreateCompatibleDC(nullptr);
    if (!dc_) return;
    void* bits = nullptr;
    bmp_ = CreateDIBSection(dc_, &bi, DIB_RGB_COLORS, &bits, nullptr, 0);
    if (!bmp_ || !bits) return;
    old_ = SelectObject(dc_, bmp_);
    SetBkMode(dc_, TRANSPARENT);
    bits_ = static_cast<const uint8_t*>(bits);
  }
  ~GdiCanvas() {
    if (old_) SelectObject(dc_, old_);
    if (bmp_) DeleteObject(bmp_);
    if (dc_) DeleteDC(dc_);
  }
  GdiCanvas(const GdiCanvas&) = delete;
  GdiCanvas& operator=(const GdiCanvas&) = delete;
  explicit operator bool() const { return bits_ != nullptr; }
  HDC dc() const { return dc_; }
  const uint8_t* Bits() const {
    GdiFlush();
    return bits_;
  }

 private:
  HDC dc_ = nullptr;
  HBITMAP bmp_ = nullptr;
  HGDIOBJ old_ = nullptr;
  const uint8_t* bits_ = nullptr;
};

}  // namespace pracing
