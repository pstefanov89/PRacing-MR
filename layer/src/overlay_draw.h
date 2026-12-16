// 14.12: картината на overlay-а (overlay_menu.h): текстът се рисува с GDI (Segoe UI, сиво антиалиасиране, без
// ClearType: цветните ръбове се виждат в очилата) в RGBA картина; слоят я рисува закачена към главата, отгоре.
// Цветовете са като в Studio („Pit Wall“, theme.py), далеч от цвета на ключа (иначе VD ще ги пробие).
#pragma once
#include <string>
#include <vector>

#include "pracing/helmet.h"
#include "pracing/overlay_menu.h"

namespace pracing {

// Ширината и височината на картината (пиксели) и мястото ѝ пред очите (тангенти): център и половин ширина.
constexpr int kPanelWidth = 1000;
constexpr float kPanelSpanX = 0.40f;  // само пропорцията е от значение: размерът и мястото са в PanelPlace (15.12)

// Рисува панела: табовете, редовете и подсказката най-долу. out->span_x/span_y: половин размер в тангенти.
// notice (17.12): надпис под редовете (напр. „PREVIEW · ... restart“); bright = оранжев фон (мига: слоят сменя
// bright два пъти в секунда и рисува наново).
bool DrawOverlayPanel(const OverlayMenu& menu, const std::vector<OverlayLine>& lines, const std::string& hint,
                      HelmetImage* out, const std::string& notice = "", bool bright = true);

}  // namespace pracing
