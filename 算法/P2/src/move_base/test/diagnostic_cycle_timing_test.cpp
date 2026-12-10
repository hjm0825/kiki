#include "move_base/diagnostic_cycle_timing.hpp"
#include <iostream>
#include <numeric>

using Timing = move_base_ros2::CycleStageTiming;
int main() {
  int failed = 0;
  auto check = [&](bool condition, const char * name) {
    if (!condition) { std::cerr << name << '\n'; ++failed; }
  };
  Timing normal(100);
  normal.mark(Timing::WAIT_RESULT, 110);
  normal.mark(Timing::WAIT_DECIDER_LOCK, 610);
  normal.mark(Timing::WAIT_RESULT, 620);
  normal.finish(640);
  check(normal.valid(), "completed timing valid");
  check(normal.elapsed()[Timing::PREPARE] == 10, "preparation retained");
  check(normal.elapsed()[Timing::WAIT_RESULT] == 520, "repeated wait accumulates");
  check(normal.elapsed()[Timing::WAIT_DECIDER_LOCK] == 10, "lock wait separate");
  check(std::accumulate(normal.elapsed().begin(), normal.elapsed().end(), uint64_t{0}) == normal.total(), "partition equals whole cycle");
  normal.finish(1000);
  check(normal.total() == 540, "finish cannot double count");
  normal.mark(Timing::DECIDER_CALL, 1001);
  check(!normal.valid() && normal.total() == 540, "post-finish mark invalid without mutation");
  Timing early(10); early.finish(15);
  check(early.valid() && early.elapsed()[Timing::PREPARE] == 5, "early return retains final segment");
  Timing backward(100); backward.mark(Timing::WAIT_RESULT, 90); backward.finish(110);
  check(!backward.valid() && backward.total() == 10, "backward time never underflows");
  Timing bad_stage(100); bad_stage.mark(Timing::COUNT, 110); bad_stage.finish(120);
  check(!bad_stage.valid() && bad_stage.elapsed()[Timing::PREPARE] == 20, "invalid index rejected");
  Timing zero(42); zero.mark(Timing::WAIT_RESULT, 42); zero.finish(42);
  check(zero.valid() && zero.total() == 0, "equal timestamps valid");
  Timing unfinished(42);
  check(!unfinished.valid(), "unfinished is not complete evidence");
  return failed ? 1 : 0;
}
