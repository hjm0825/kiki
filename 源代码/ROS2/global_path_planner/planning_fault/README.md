# planning_fault

`planning_fault` is a small C++14 value-object library for structured global
planning failures. It has no ROS message, node, logging, map, or search
dependencies.

Each operation owns its own `PlanFault`. Lower-level modules return that value
with their result, while the orchestration layer adopts the first concrete
failure and decides how to publish or log it. The library intentionally has no
singleton or shared global state.
