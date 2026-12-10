// Емулиран поглед (09.12, идея на потребителя): Quest 3 няма проследяване на очите, а iRacing (foveated) държи
// острата зона в средата -> рисува тавана остро, а волана не. Слоят подава на играта поглед през
// XR_EXT_eye_gaze_interaction: посоката на главата, наведена надолу с `pitch` градуса (отрицателно = надолу).
// Файл %LOCALAPPDATA%\PRacing-MR\gaze.txt (чете се при старта на играта; без файл = изключено):
//   pracing-gaze 1
//   on 1
//   pitch -12
// Без OpenXR/D3D зависимост: тества се в test_layer.cpp.
#pragma once
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>

#include "xr_math.h"

namespace pracing {

constexpr float kMinGazePitchDeg = -40.0f, kMaxGazePitchDeg = 20.0f;

struct GazeConfig {
  bool on = false;
  float pitch_deg = -12.0f;  // наведен надолу
};

inline std::string FormatGaze(const GazeConfig& g) {
  char buf[64];
  std::snprintf(buf, sizeof(buf), "pracing-gaze 1\non %d\npitch %.1f\n", g.on ? 1 : 0, g.pitch_deg);
  return buf;
}

// Непознатите ключове се пропускат; счупена стойност = невалиден файл (out не се пипа). Наклонът се ограничава.
inline bool ParseGaze(const std::string& text, GazeConfig* out) {
  std::istringstream in(text);
  std::string magic, key;
  int version = 0;
  if (!(in >> magic >> version) || magic != "pracing-gaze" || version != 1) return false;
  GazeConfig g = *out;
  while (in >> key) {
    float v = 0;
    if (!(in >> v)) return false;
    if (key == "on") g.on = v != 0;
    else if (key == "pitch") g.pitch_deg = v < kMinGazePitchDeg ? kMinGazePitchDeg : v > kMaxGazePitchDeg ? kMaxGazePitchDeg : v;
  }
  *out = g;
  return true;
}

// Позата на погледа: главата (VIEW в базовото пространство), завъртяна около своята ос x с наклона, после
// отместването на пространството на действието (poseInActionSpace). Гледа по -z на резултата.
inline Pose GazePose(const Pose& head, float pitch_deg, const Pose& in_action_space) {
  Pose tilt{QuatAxisAngle({1, 0, 0}, pitch_deg * 3.14159265f / 180.0f), {0, 0, 0}};
  return ComposePose(ComposePose(head, tilt), in_action_space);
}

}  // namespace pracing
