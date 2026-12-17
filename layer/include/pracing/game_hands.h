// 12.12: ръцете за играта. VD дава на играта следените ръце (XR_EXT_hand_tracking), а жестовете - като бутони и поза
// на контролер (юмрук = grip, свити пръсти = trigger). С hide_hands (layer.ini) играта не ги вижда: ставите ѝ са
// неактивни, а действията на ръка, която се следи от камерите (жест, не контролер), са неактивни. Истински контролер
// (ръката не се следи) работи както досега.
// Без OpenXR зависимост: тества се в test_layer.cpp.
#pragma once
#include <string>

namespace pracing {

// Ръцете в пътя на връзка (xrSuggestInteractionProfileBindings): бит 0 = лява, бит 1 = дясна.
inline int HandMaskOfBinding(const std::string& path) {
  if (path.rfind("/user/hand/left/", 0) == 0) return 1;
  if (path.rfind("/user/hand/right/", 0) == 0) return 2;
  return 0;
}

// Ръката на subactionPath: 0 лява, 1 дясна, -1 без/друго.
inline int HandOfSubaction(const std::string& path) {
  return path == "/user/hand/left" ? 0 : path == "/user/hand/right" ? 1 : -1;
}

// Да се скрие ли от играта: sub_hand - ръката от subactionPath (-1 = двете заедно), mask - ръцете от връзките на
// действието, gesture - ръката се следи от камерите. Без subaction: само ако всички ръце на действието са жестове.
inline bool HideFromGame(int mask, int sub_hand, const bool gesture[2]) {
  if (sub_hand == 0 || sub_hand == 1) return gesture[sub_hand];
  if (mask == 0) return false;  // не е действие на ръка (напр. погледът)
  for (int h = 0; h < 2; ++h)
    if ((mask >> h & 1) && !gesture[h]) return false;
  return true;
}

}  // namespace pracing
