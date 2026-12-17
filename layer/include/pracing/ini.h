// Файловете с настройки (17.12: .ini вместо .txt): една секция [име] и редове `ключ = стойност`; празни редове
// и редове с ; или # отпред се пропускат. Стойността може да има няколко числа с интервал (`key = 0 0 180`).
//   [layer]
//   msaa = 1
//   edge = 1
// Парсерите на отделните файлове работят с редове „ключ стойност“ (IniLines), форматите ги пишат така и ги
// обвиват с IniText. Без OpenXR/D3D зависимост: тества се в test_layer.cpp. Огледало: studio/pracing_mr/ini.py.
#pragma once
#include <cctype>
#include <string>

namespace pracing {

namespace ini_detail {
inline std::string Trim(const std::string& s) {
  size_t a = 0, b = s.size();
  while (a < b && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
  while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
  return s.substr(a, b - a);
}
}  // namespace ini_detail

// „ключ стойност“ на ред (както ги дава FormatXxx) -> текст на .ini файл: [section] и `ключ = стойност`.
inline std::string IniText(const char* section, const std::string& lines) {
  std::string out = std::string("[") + section + "]\n";
  size_t pos = 0;
  while (pos < lines.size()) {
    size_t end = lines.find('\n', pos);
    if (end == std::string::npos) end = lines.size();
    std::string line = ini_detail::Trim(lines.substr(pos, end - pos));
    pos = end + 1;
    if (line.empty()) continue;
    size_t sp = line.find(' ');
    if (sp == std::string::npos) out += line + " =\n";
    else out += line.substr(0, sp) + " = " + ini_detail::Trim(line.substr(sp + 1)) + "\n";
  }
  return out;
}

// Текст на .ini -> редове „ключ стойност“ от секцията `section`. false: няма такава секция или ред без `=`
// (счупен файл). Други секции и ключове без стойност се пропускат.
inline bool IniLines(const std::string& text, const char* section, std::string* lines) {
  std::string out;
  bool found = false, inside = false;
  size_t pos = 0;
  while (pos <= text.size()) {
    size_t end = text.find('\n', pos);
    if (end == std::string::npos) end = text.size();
    std::string line = ini_detail::Trim(text.substr(pos, end - pos));
    pos = end + 1;
    if (line.empty() || line[0] == ';' || line[0] == '#') continue;
    if (line[0] == '[') {
      if (line.back() != ']') return false;
      inside = ini_detail::Trim(line.substr(1, line.size() - 2)) == section;
      found = found || inside;
      continue;
    }
    size_t eq = line.find('=');
    if (eq == std::string::npos) return false;
    if (!inside) continue;
    std::string key = ini_detail::Trim(line.substr(0, eq));
    if (key.empty()) return false;
    std::string value = ini_detail::Trim(line.substr(eq + 1));
    if (value.empty()) continue;  // `ключ =` без стойност = липсващ ключ (по подразбиране)
    out += key + " " + value + "\n";
  }
  if (!found) return false;
  *lines = out;
  return true;
}

}  // namespace pracing
