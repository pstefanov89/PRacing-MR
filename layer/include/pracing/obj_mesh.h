// Минимален OBJ парсер за меша на волана (от studio: pracing-mesh). Чете само "v x y z" и "f a b c ..."
// (индекси от 1, отрицателни = от края, форми "a/b/c" се приемат). Многоъгълниците се разбиват на ветрило.
#pragma once
#include <cstdlib>
#include <sstream>
#include <string>
#include <vector>

#include "pracing/xr_math.h"

namespace pracing {

// Връща списък от триъгълници (по 3 върха). Празен при грешка; error описва причината.
inline std::vector<Vec3> ParseObjTriangles(const std::string& text, std::string* error = nullptr) {
  std::vector<Vec3> verts, out;
  std::istringstream in(text);
  std::string line;
  int line_no = 0;
  auto fail = [&](const char* what) {
    if (error) *error = std::string(what) + " at line " + std::to_string(line_no);
    return std::vector<Vec3>{};
  };
  while (std::getline(in, line)) {
    ++line_no;
    std::istringstream ls(line);
    std::string tag;
    if (!(ls >> tag)) continue;
    if (tag == "v") {
      Vec3 v{};
      if (!(ls >> v.x >> v.y >> v.z)) return fail("bad vertex");
      verts.push_back(v);
    } else if (tag == "f") {
      std::vector<size_t> idx;
      std::string tok;
      while (ls >> tok) {
        long i = std::strtol(tok.c_str(), nullptr, 10);
        long n = static_cast<long>(verts.size());
        long k = i > 0 ? i - 1 : n + i;
        if (i == 0 || k < 0 || k >= n) return fail("bad face index");
        idx.push_back(static_cast<size_t>(k));
      }
      if (idx.size() < 3) return fail("face with fewer than 3 vertices");
      for (size_t j = 1; j + 1 < idx.size(); ++j) out.insert(out.end(), {verts[idx[0]], verts[idx[j]], verts[idx[j + 1]]});
    }
  }
  if (out.empty()) return fail("no faces");
  return out;
}

}  // namespace pracing
