// Качество на нашия слой: MSAA (колко гладък е ръбът на волана, ръцете и каската). Слоят е винаги в пълната
// резолюция на очите: при намалено поле носи и картината на играта (по-малка резолюция би я размазала), а без него
// по-ниската резолюция пестеше само ~0.2-0.3 ms (v0.9.1: настройката за резолюция е махната; стар ред `scale`
// във файла се пренебрегва).
// Файл %LOCALAPPDATA%\PRacing-MR\layer.txt (пише го Studio; чете се при старта на играта):
//   pracing-layer 1
//   msaa 4
//   edge 0
//   key 128 0 128
//   recenter_auto 1
//   hide_hands 1
//   soft 0
// soft (17.12): мек ръб на ключа в пиксели (0..kMaxSoft): извън волана и ръцете цветът на ключа избледнява към
// играта. Компресията на VD размазва цвета на 2-4 px и рязкият ръб излизаше като синя/розова линия; MSAA дава
// само ~1 px преход (пробвано 17.12: не стига). 0 = без.
// edge (10.12): черна ивица от толкова пиксела точно извън ключа (волана, ръцете): остатъкът от розовия ръб след
// компресията на VD се вижда като тънка тъмна линия (воланът е черен); 0 = без нея.
// key (10.12): цветът на ключа (sRGB 0..255); трябва да е същият като Chroma key цвета във Virtual Desktop.
// recenter_auto (10.12): при рецентриране на очилата (събитие от runtime-а) воланът идва при седалката (seat.h),
// както при нашето действие Recenter; 0 = само с действието.
// hide_hands (12.12): играта не вижда ръцете: ставите (XR_EXT_hand_tracking) и жестовете, които VD дава като бутони
// на контролера (game_hands.h). Истинският контролер работи. 0 = играта получава всичко.
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp. Огледало: studio/pracing_mr/layer_quality.py.
#pragma once
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>

namespace pracing {

struct LayerQuality {
  int msaa = 4;  // 1 (без), 2 или 4
  int edge = 0;  // пиксела черно извън ключа (0..kMaxEdge); 10.12 пробвано с 3: розовото става тъмнолилава линия, не изчезва
  int key[3] = {128, 0, 128};
  bool recenter_auto = true;  // 11.12: вече не се ползва от слоя (рецентрирането на очилата мести и волана)
  bool hide_hands = true;
  int soft = 0;
};

constexpr int kMaxEdge = 8;
constexpr int kMaxSoft = 8;
inline int ClampMsaa(int m) { return m >= 4 ? 4 : m >= 2 ? 2 : 1; }
inline int ClampEdge(int e) { return e < 0 ? 0 : e > kMaxEdge ? kMaxEdge : e; }
inline int ClampSoft(int e) { return e < 0 ? 0 : e > kMaxSoft ? kMaxSoft : e; }

inline std::string FormatLayerQuality(const LayerQuality& q) {
  char buf[180];
  std::snprintf(buf, sizeof(buf),
                "pracing-layer 1\nmsaa %d\nedge %d\nkey %d %d %d\nrecenter_auto %d\nhide_hands %d\nsoft %d\n", q.msaa,
                q.edge, q.key[0], q.key[1], q.key[2], q.recenter_auto ? 1 : 0, q.hide_hands ? 1 : 0, q.soft);
  return buf;
}

// Непознатите ключове (и старият `scale`) се пропускат; счупена стойност = невалиден файл (out не се пипа).
inline bool ParseLayerQuality(const std::string& text, LayerQuality* out) {
  std::istringstream in(text);
  std::string magic, key;
  int version = 0;
  if (!(in >> magic >> version) || magic != "pracing-layer" || version != 1) return false;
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
    if (key == "recenter_auto") q.recenter_auto = v != 0;
    if (key == "hide_hands") q.hide_hands = v != 0;
    if (key == "soft") q.soft = ClampSoft(static_cast<int>(std::lround(v)));
  }
  *out = q;
  return true;
}

}  // namespace pracing
