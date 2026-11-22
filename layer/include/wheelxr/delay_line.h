// Огледало на DelayLine в studio/wheelxr/steering.py.
#pragma once
#include <cstddef>
#include <deque>
#include <stdexcept>
#include <utility>

namespace wheelxr {

class DelayLine {
 public:
  explicit DelayLine(double max_age_s = 0.5) : max_age_(max_age_s) {}

  void Push(double t, double v) {
    if (!pts_.empty() && t <= pts_.back().first) throw std::invalid_argument("non-increasing time");
    pts_.emplace_back(t, v);
    // пази поне един елемент преди cutoff
    while (pts_.size() > 2 && pts_[1].first <= t - max_age_) pts_.pop_front();
  }

  double AngleAt(double t) const {
    if (pts_.empty()) throw std::out_of_range("empty");
    if (t <= pts_.front().first) return pts_.front().second;
    if (t >= pts_.back().first) return pts_.back().second;
    size_t i = 1;
    while (pts_[i].first < t) ++i;
    const auto& [t0, v0] = pts_[i - 1];
    const auto& [t1, v1] = pts_[i];
    return v0 + (t - t0) / (t1 - t0) * (v1 - v0);
  }

  size_t Size() const { return pts_.size(); }

 private:
  double max_age_;
  std::deque<std::pair<double, double>> pts_;
};

}  // namespace wheelxr
