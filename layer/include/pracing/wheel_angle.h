// Ъгъл на волана от споделената памет (пише го PRacing MR Studio).
// Часовникът е QPC в секунди: Python time.perf_counter_ns() на Windows е същият брояч.
// 10.12 (потребителят: воланът изостава; без предвиждане и без плъзгач): рисува се винаги последният ъгъл.
// Забавянето за синхрон с камерата (ShmBlock::delay_ms, 0..200 ms) е махнато; полето в паметта остава за формата.
#pragma once
#include "pracing/shm_layout.h"

namespace pracing {

class WheelAngle {
 public:
  explicit WheelAngle(double stale_after_s = 1.0, double alive_after_s = 3.0)
      : stale_after_(stale_after_s), alive_after_(alive_after_s) {}

  // Нов прочит от споделената памет.
  void Update(const ShmBlock& b) {
    double t = static_cast<double>(b.timestamp_us) * 1e-6;
    last_ = b;
    if (have_ && t <= last_t_) return;  // същият запис или студиото е рестартирано с по-стар часовник
    angle_ = b.angle_deg;
    last_t_ = t;
    have_ = true;
  }

  // Има ли данни от последната секунда (ъгълът е верен).
  bool Fresh(double now_s) const { return have_ && now_s - last_t_ <= stale_after_; }
  // Студиото работи: данни от последните alive_after_ s (по-дълго от Fresh: кратко забавяне не скрива волана).
  bool Alive(double now_s) const { return have_ && now_s - last_t_ <= alive_after_; }

  // Ъгъл за рисуване в градуси (+ = надясно): последният от Studio. Без пресни данни: 0.
  float Angle(double now_s) const { return Fresh(now_s) ? angle_ : 0.0f; }
  // На колко е последният ъгъл (s): за лога на латентността.
  double AgeS(double now_s) const { return have_ ? now_s - last_t_ : -1.0; }

  // 04.12 (потребителят): без студио нищо не се показва (досега воланът и ръцете бяха пуснати и трябваше да се
  // спират на ръка); със студио решава битът във visible_mask.
  bool Visible(double now_s) const { return ObjectVisible(now_s, kObjWheel); }
  // Същото за всеки обект от visible_mask (kObjHands и т.н.).
  bool ObjectVisible(double now_s, unsigned obj) const {
    return Alive(now_s) && !OutOfCar(now_s) && IsVisible(last_, obj);
  }
  // 10.12: Studio чете играта и тя казва, че играчът не е в колата (меню, зареждане, гараж): нищо от нас освен
  // рязането на полето. Без позната игра (флагът kFlagGameKnown липсва) решава само visible_mask.
  bool OutOfCar(double now_s) const {
    return Alive(now_s) && (last_.flags & kFlagGameKnown) && !(last_.flags & kFlagInCar);
  }

  // Действията, чиито бутони Studio вижда натиснати (ShmBlock::actions); 0, ако Studio не е живо.
  // 26.12: предавката на скоростния лост (ShmBlock::gear); 8 = няма лост (kGearNone); 0 без пресни данни или при непозната.
  int Gear(double now_s) const { return Fresh(now_s) && last_.gear <= 8 ? static_cast<int>(last_.gear) : 0; }
  uint32_t Actions(double now_s) const { return Fresh(now_s) ? last_.actions : 0u; }

 private:
  double stale_after_;
  double alive_after_;
  float angle_ = 0.0f;
  ShmBlock last_{};
  double last_t_ = 0;
  bool have_ = false;
};

}  // namespace pracing
