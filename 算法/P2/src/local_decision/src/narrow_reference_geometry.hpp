#pragma once

#include <vector>
#include <limits>

#include "local_decision/local_decision_types.hpp"

namespace local_decision {
namespace detail {

// Internal helpers shared by generation/history checks and offline regression
// tests. No history extrapolation or additional reference cache is introduced.
bool InterpolateReferenceL(const std::vector<PathPoint>& points, double station,
                           double* lateral);

// Fade to the current reference at BOTH history coverage boundaries. Never
// extrapolate an old return segment into newly observed space.
double ReferenceHistoryWeight(const std::vector<PathPoint>& history,
                              double station, double transition_length);

// Solve the final lateral reference with fixed entry/hold/end constraints.
// Uses actual station intervals, including a short terminal interval.
bool SmoothConstrainedReferenceOffsets(
    const std::vector<double>& stations, const std::vector<double>& targets,
    const std::vector<double>& lower, const std::vector<double>& upper,
    const std::vector<bool>& fixed, std::vector<double>* offsets,
    double maximum_second_derivative = std::numeric_limits<double>::infinity(),
    const std::vector<double>* initial = nullptr, const char** failure = nullptr,
    int projection_iterations = 20000);

const char* ValidateReferenceLocalCurvature(
    const std::vector<PathPoint>& points, double from_station,
    double curvature_limit);

// History may carry stations from an older rolling route, so it is rebased
// before checking order. Newly generated/output paths must also agree with
// their saved s/l; check_saved_coordinates enables that stricter check.
const char* ProjectAndValidateReferenceGeometry(
    const std::vector<PathPoint>& points, const std::vector<PathPoint>& route,
    double slice_resolution, bool check_saved_coordinates,
    std::vector<PathPoint>* projected);

}  // namespace detail
}  // namespace local_decision
