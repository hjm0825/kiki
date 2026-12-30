#pragma once
#include "checks.hpp"

namespace p2::product::motion_detail {
struct Barrier {
    std::string id;
    double entry{}, exit{}, low{}, high{};
};
struct Knot { double s{}, lateral{}; };
struct Curve {
    std::string id;
    std::vector<Knot> knots;
    int side{};
    std::string denial;
};
std::vector<Curve> curves(const MotionProblem&, const std::vector<Barrier>&);
Check sample_path(const MotionProblem&, const Curve&, std::vector<Pose>&);
Check speed_profile(const MotionProblem&, const Curve&, const std::vector<Pose>&,
                    std::vector<TimedPoint>&, double merge_cap=space::inf,
                    const std::vector<const Object*>& prior_walls={});
void score(CandidateScore&,const MotionProblem&,const MotionResult&,
           const std::vector<TimedPoint>& previous,int previous_side);
void project_execution(MotionResult&,bool stationary);
} // namespace p2::product::motion_detail
