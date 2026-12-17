// 17.12: старите .txt с настройки -> .ini (ini.h). Пренасят ги и Studio (studio/pracing_mr/migrate.py), и слоят
// при старта на играта: който тръгне пръв. Без това слоят не намира .ini, пише подразбиращите се (волан пред
// главата) и Studio после трие стария .txt като по-стар (така се загуби позата на 17.12).
// Стар формат: първи ред „pracing-<вид> 1“, после „ключ стойности“; позата и седалката са само числа.
// След превръщането слоят го минава през парсера и формата на файла: махнатите ключове (soft, recenter_auto,
// старите клавиши) не остават. Без OpenXR/D3D зависимост: тества се в test_layer.cpp.
#pragma once
#include <sstream>
#include <string>
#include <vector>

#include "pracing/ini.h"

namespace pracing {

// Файловете с настройки (без разширение), които може да са останали като .txt
inline const std::vector<std::string>& LegacyFileNames() {
  static const std::vector<std::string> names = {"bindings", "display_fov", "fov", "fov_state", "gaze", "hands",
                                                 "layer", "overlay", "seat", "wheel_pose", "wheel_pose_saved",
                                                 "wheel_prev_pose"};
  return names;
}

// Стар .txt -> .ini текст; false, ако не е наш файл от версия 1. Огледало на migrate.convert_legacy.
inline bool ConvertLegacy(const std::string& text, std::string* ini) {
  std::istringstream in(text);
  std::string line, kind;
  std::vector<std::string> body;
  bool head = true;
  while (std::getline(in, line)) {
    std::string t = ini_detail::Trim(line);
    if (t.empty()) continue;
    if (head) {
      std::istringstream h(t);
      std::string magic, version, extra;
      if (!(h >> magic >> version) || (h >> extra) || magic.rfind("pracing-", 0) != 0 || version != "1") return false;
      kind = magic.substr(8);
      head = false;
      continue;
    }
    body.push_back(t);
  }
  if (head) return false;
  if (kind == "wheel-pose" || kind == "seat") {
    std::vector<std::string> nums;
    for (const std::string& b : body) {
      std::istringstream l(b);
      std::string n;
      while (l >> n) nums.push_back(n);
    }
    if (kind == "seat" && nums.size() == 4) {
      *ini = IniText("seat", "position " + nums[0] + " " + nums[1] + " " + nums[2] + "\nyaw " + nums[3] + "\n");
      return true;
    }
    if (kind == "wheel-pose" && (nums.size() == 5 || nums.size() == 6)) {
      std::string lines = "position " + nums[0] + " " + nums[1] + " " + nums[2] + "\nyaw " + nums[3] + "\npitch " +
                          nums[4] + "\n";
      if (nums.size() == 6) lines += "scale " + nums[5] + "\n";
      *ini = IniText("wheel_pose", lines);
      return true;
    }
    return false;
  }
  std::string lines;
  for (const std::string& b : body) {
    size_t sp = b.find(' ');
    std::string key = b.substr(0, sp), value = sp == std::string::npos ? "" : ini_detail::Trim(b.substr(sp + 1));
    if (kind == "fov" && key == "horizontal") lines += "outer " + value + "\ninner " + value + "\n";  // до 27.11
    else if (kind == "fov" && key == "vertical") lines += "up " + value + "\ndown " + value + "\n";   // до v0.9.2
    else if (kind == "hands" && key == "mode" && value == "virtual") lines += "mode silhouette\n";      // v0.4
    else lines += b + "\n";
  }
  *ini = IniText(kind == "fovstate" ? "fov_state" : kind.c_str(), lines);
  return true;
}

}  // namespace pracing
