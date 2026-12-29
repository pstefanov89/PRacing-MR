// Качество на нашия слой: MSAA (колко гладък е ръбът на волана, ръцете и каската). Слоят е винаги в пълната
// резолюция на очите: при намалено поле носи и картината на играта (по-малка резолюция би я размазала), а без него
// по-ниската резолюция пестеше само ~0.2-0.3 ms (v0.9.1: настройката за резолюция е махната).
// Файл %LOCALAPPDATA%\PRacing-MR\layer.ini (пише го Studio; чете се при старта на играта):
//   [layer]
//   msaa = 4
//   edge = 0
//   key = 128 0 128
//   hide_hands = 1
//   recenter_headset = 0
// edge (10.12): черна ивица от толкова пиксела точно извън ключа (волана, ръцете): остатъкът от розовия ръб след
// компресията на VD се вижда като тънка тъмна линия (воланът е черен); 0 = без нея.
// 17.12: със син ключ и Similarity ~15-20% във VD `edge 1` скрива синята линия по ръба.
// key (10.12): цветът на ключа (sRGB 0..255); трябва да е същият като Chroma key цвета във Virtual Desktop.
// hide_hands (12.12): играта не вижда ръцете: ставите (XR_EXT_hand_tracking) и жестовете, които VD дава като бутони
// на контролера (game_hands.h). Истинският контролер работи. 0 = играта получава всичко.
// recenter_headset (28.12, отметка в Studio): нулиране на гледката от очилата (задържан Meta) = и нашият Recenter. 0 =
// воланът остава на мястото си в стаята. Ново име, не recenter_auto от 10.12: старите файлове го носят включено.
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp. Огледало: studio/pracing_mr/layer_quality.py.
#pragma once
#include "pracing/ini.h"
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>

namespace pracing {

struct LayerQuality {
  int msaa = 4;  // 1 (без), 2 или 4
  int edge = 0;  // пиксела черно извън ключа (0..kMaxEdge); 10.12 пробвано с 3: розовото става тъмнолилава линия, не изчезва
  int key[3] = {128, 0, 128};
  bool hide_hands = true;
  bool recenter_headset = false;
};

constexpr int kMaxEdge = 8;
inline int ClampMsaa(int m) { return m >= 4 ? 4 : m >= 2 ? 2 : 1; }
inline int ClampEdge(int e) { return e < 0 ? 0 : e > kMaxEdge ? kMaxEdge : e; }

inline std::string FormatLayerQuality(const LayerQuality& q) {
  char buf[160];
  std::snprintf(buf, sizeof(buf), "msaa %d\nedge %d\nkey %d %d %d\nhide_hands %d\nrecenter_headset %d\n", q.msaa,
                q.edge, q.key[0], q.key[1], q.key[2], q.hide_hands ? 1 : 0, q.recenter_headset ? 1 : 0);
  return IniText("layer", buf);
}

// Непознатите ключове се пропускат; счупена стойност = невалиден файл (out не се пипа).
inline bool ParseLayerQuality(const std::string& text, LayerQuality* out) {
  std::string lines, key;
  if (!IniLines(text, "layer", &lines)) return false;
  std::istringstream in(lines);
  LayerQuality q = *out;
  while (in >> key) {
    if (key == "key") {
      int c[3];
      if (!(in >> c[0] >> c[1] >> c[2])) return false;
      for (int i = 0; i < 3; ++i) q.key[i] = c[i] < 0 ? 0 : c[i] > 255 ? 255 : c[i];
      continue;
    }
    float v = 0;
    if (!(in >> v)) return false;
    if (key == "msaa") q.msaa = ClampMsaa(static_cast<int>(std::lround(v)));
    if (key == "edge") q.edge = ClampEdge(static_cast<int>(std::lround(v)));
    if (key == "hide_hands") q.hide_hands = v != 0;
    if (key == "recenter_headset") q.recenter_headset = v != 0;
  }
  *out = q;
  return true;
}

}  // namespace pracing
