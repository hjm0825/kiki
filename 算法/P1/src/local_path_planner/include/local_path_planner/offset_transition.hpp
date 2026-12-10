#pragma once

#include <cmath>
#include <cstddef>
#include <utility>
#include <vector>

namespace local_path_planner {
// Join an unchanged offset prefix to a constant-offset lane in reference arc
// length. The old path supplies both derivatives at the connection; sampling
// density is not assumed to be 5 cm. Collision and vehicle checks remain with
// the caller, on the resulting Cartesian path.
inline bool connectOffset(const std::vector<double>& distance,
                          const std::vector<double>& previous,
                          std::size_t begin, std::size_t end, double target,
                          std::vector<double>& result) {
  const auto size = previous.size();
  if (size < 3 || distance.size() != size || begin >= end || end >= size ||
      !std::isfinite(target)) return false;
  for (std::size_t i = 0; i < size; ++i) {
    if (!std::isfinite(previous[i]) || !std::isfinite(distance[i]) ||
        (i && distance[i] - distance[i - 1] <= 1e-9)) return false;
  }
  const auto first = begin >= 2 ? begin - 2 : 0;
  const double x0 = distance[first], x1 = distance[first + 1];
  const double x2 = distance[first + 2], x = distance[begin];
  const double slope = (previous[first + 1] - previous[first]) / (x1 - x0);
  const double divided2 = ((previous[first + 2] - previous[first + 1]) /
      (x2 - x1) - slope) / (x2 - x0);
  const double length = distance[end] - x;
  const double a0 = previous[begin];
  const double a1 = (slope + divided2 * (2 * x - x0 - x1)) * length;
  const double a2 = divided2 * length * length;
  const double change = target - a0;
  const double a3 = 10 * change - 6 * a1 - 3 * a2;
  const double a4 = -15 * change + 8 * a1 + 3 * a2;
  const double a5 = 6 * change - 3 * a1 - a2;
  auto candidate = previous;
  for (std::size_t i = begin + 1; i < end; ++i) {
    const double t = (distance[i] - x) / length;
    candidate[i] = a0 + t * (a1 + t * (a2 + t * (a3 + t * (a4 + t * a5))));
    if (!std::isfinite(candidate[i])) return false;
  }
  for (std::size_t i = end; i < size; ++i) candidate[i] = target;
  result = std::move(candidate);
  return true;
}
}  // namespace local_path_planner
