#pragma once
#include <p2/motion.hpp>

namespace p2::product {
// Independent public check. Does not call the planner, trust its success
// flag, or silently replace rejected samples with an earlier candidate.
Check inspect(const World&, const Constraints&, const MotionResult&, const MotionConfig& = {});
} // namespace p2::product
