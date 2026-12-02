# Narrow Channel MPC Test Debug Summary

## 1. Background

The `mpc_planner_test` narrow channel test was used to verify obstacle visualization, MPC solving, dynamic replay, and RViz trajectory display.

During debugging, several problems appeared in sequence:

- Obstacles were not shown in RViz.
- Obstacles were shown, but the solver returned `exit = 4`.
- The solver succeeded initially, but failed after many iterations.
- The test needed to run as a dynamic closed-loop replay.
- RViz trajectory did not appear to refresh in real time.
- The planned speed was too high.
- The planned trajectory occasionally moved outside the narrow channel.

This document summarizes the symptoms, causes, fixes, and remaining recommendations.

## 2. RViz Did Not Show Obstacles

### Symptom

`/mpc_test/obstacles` existed, but RViz did not show obstacles.

Example:

```bash
rostopic echo -n 1 /mpc_test/obstacles
```

Output:

```text
markers: []
```

### Cause

The visualization topic was not continuously publishing useful obstacle markers when RViz subscribed.

Also, if the node had already exited or only published an empty `MarkerArray`, RViz could only receive an empty message.

### Fix

The obstacle publisher was changed to a latched publisher, and debug output was added in `publishObstacles()`.

Expected log:

```text
publishObstacles size = 28
```

### Result

RViz started showing all 28 generated obstacles.

## 3. Solver Failed With `exit = 4`

### Symptom

After obstacles appeared in RViz, the solver repeatedly failed:

```text
solver exit = 4, reason = QP Failure: Minimal Step Reached
```

### Cause

The test node directly called:

```cpp
solver->solve();
```

but did not fill all solver parameters.

At that point, the test only set:

```cpp
reference_velocity
goal_x
goal_y
```

However, the active solver required parameters such as:

```text
acceleration
angular_velocity
velocity
reference_velocity
goal_weight
ego_disc_radius
ego_disc_0_offset
ego_disc_1_offset
ellipsoid_obst_0...4
```

Therefore, RViz displayed obstacles, but the optimizer did not receive complete obstacle, ego shape, and objective parameters.

### Fix

The test node was modified to fill parameters for every prediction step `k`:

- Objective weights:
  - `acceleration`
  - `angular_velocity`
  - `velocity`
  - `reference_velocity`
  - `goal_weight`
- Goal point:
  - `goal_x`
  - `goal_y`
- Ego collision model:
  - `ego_disc_radius`
  - `ego_disc_0_offset`
  - `ego_disc_1_offset`
- Obstacle model:
  - `ellipsoid_obst_0...4`

Only the closest 5 obstacles are passed to the solver because the current solver supports `ellipsoid_obst_0` through `ellipsoid_obst_4`.

### Result

The solver started succeeding:

```text
Solver_acados_solve(): SUCCESS!
solver exit = 1, reason = Success
```

## 4. Solver Failed After Many Iterations

### Symptom

The solver succeeded initially, but after more than 1300 iterations it failed:

```text
Iteration 1316
solver exit = 4, reason = QP Failure: Max Iterations
```

### Cause

The path length was 60 m, but the test loop continued running long after the vehicle had reached or passed the path end.

At 20 Hz:

```text
1316 / 20 = 65.8 s
```

With a speed around 2 m/s, the vehicle had already passed the test path. The target point stayed clamped to the end of the path, making the optimization problem unreasonable.

### Fix

An end-of-path stop condition was added.

The test exits when the vehicle is close to the path end or has progressed beyond the configured path length.

Expected log:

```text
Reached end of reference path, stop test
```

## 5. Dynamic Closed-Loop Replay

### Original Behavior

The state was advanced by manually integrating the control command:

```cpp
state.set("v", cmd_v);
state.set("x", state.get("x") + cmd_v * std::cos(state.get("psi")) * dt);
state.set("y", state.get("y") + cmd_v * std::sin(state.get("psi")) * dt);
state.set("psi", state.get("psi") + cmd_w * dt);
```

### Desired Behavior

The test should move the vehicle according to the MPC planned trajectory.

### Fix

The state update was changed to use the next MPC prediction point:

```cpp
state.set("x", solver->getOutput(1, "x"));
state.set("y", solver->getOutput(1, "y"));
state.set("psi", solver->getOutput(1, "psi"));
state.set("v", solver->getOutput(1, "v"));
```

The control frequency was also aligned with the MPC integration step:

```yaml
control_frequency: 5
integrator_step: 0.2
```

This means each loop advances by one MPC prediction step.

## 6. RViz Trajectory Did Not Refresh Properly

### Symptom

The planned trajectory in RViz appeared static or stale.

### Cause

The trajectory topic is published from:

```cpp
test/src/visualizer.cpp
Visualizer::publishTrajectory(int N)
```

The old markers were not always cleared before new trajectory markers were published.

### Fix

`publishTrajectory()` was modified to send a `DELETEALL` marker before publishing the current trajectory.

The trajectory and velocity text markers were also given stable IDs, updated timestamps, and short lifetimes.

The update chain is:

```text
main.cpp loop
 -> solver->solve()
 -> visualizer.publishAll()
 -> publishTrajectory()
 -> /mpc_test/trajectory
 -> RViz
```

The topic update rate can be checked by:

```bash
rostopic hz /mpc_test/trajectory
```

Expected value after using 5 Hz replay:

```text
about 5 Hz
```

## 7. Planned Speed Was Too High

### Symptom

The solver produced speeds around:

```text
cmd_v = 2.3 m/s
```

This was too fast for the narrow channel test.

### Current Solver Velocity Bound

The generated solver model has:

```yaml
v:
- x
- 5
- -0.01
- 3.0
```

Therefore, the hard maximum speed is:

```text
3.0 m/s
```

### Cause

The speed was not hitting the hard maximum, but the objective parameters made the optimizer too aggressive:

```yaml
goal_weight: 10.0
velocity: 0.1
reference_velocity: 1.5
```

This made the planner strongly chase the goal while weakly penalizing speed deviation.

### Fix

The parameters were adjusted to make the planner more conservative:

```yaml
goal_weight: 2.0
velocity: 5.0
acceleration: 1.0
reference_velocity: 1.0
```

### Result

The planned speed decreased and the trajectory became more stable.

## 8. Trajectory Moved Outside The Narrow Channel

### Symptom

During planning, the predicted trajectory sometimes moved outside the visually displayed narrow channel.

### Main Cause

RViz showed 28 obstacles, but the optimizer only used 5 obstacle slots:

```text
ellipsoid_obst_0 ... ellipsoid_obst_4
```

Therefore, the visual narrow channel was more complete than the actual constraints seen by the MPC solver.

### Additional Causes

The narrow channel is represented by discrete cylindrical obstacles. It is not a continuous road boundary.

If obstacles are spaced far apart, the optimizer may find a route between or outside them.

The simplified goal-based solver does not impose a strong road-boundary constraint. It mainly solves:

```text
goal tracking + obstacle avoidance + control smoothness
```

It does not strictly enforce:

```text
stay inside left and right road boundaries
```

Before tuning, the objective also encouraged aggressive progress toward the goal.

### Why Parameter Tuning Helped

After reducing `goal_weight`, increasing `velocity` and `acceleration` weights, and lowering `reference_velocity`, the optimizer became less aggressive.

As a result, it no longer preferred to cut outside the channel.

### Remaining Risk

The current fix is a tuning-based mitigation. It does not mathematically guarantee that the trajectory will always stay inside the narrow channel.

## 9. Recommended Future Improvements

### Add Continuous Road Boundary Constraints

The most robust solution is to add explicit left and right road boundary constraints.

The planner should understand the narrow channel as continuous constraints, not only as point obstacles.

### Increase Solver Obstacle Capacity

The current solver only accepts 5 ellipsoid obstacles. If the narrow channel is represented by many obstacles, the solver should either:

- be regenerated with more obstacle slots, or
- use a better obstacle selection strategy.

### Improve Obstacle Selection

Instead of selecting only the nearest 5 obstacles by Euclidean distance, the test should select obstacles that are most relevant along the prediction horizon.

For a corridor, a better strategy is to select:

- front-left obstacle near the current progress,
- front-right obstacle near the current progress,
- next left obstacle,
- next right obstacle,
- nearest dynamic or blocking obstacle.

This better preserves the corridor structure seen by the optimizer.

### Use The Full Planner Pipeline

The test currently directly calls the solver. The production planner has modules that fill parameters more systematically.

For long-term maintainability, the test should eventually use the normal `Planner` pipeline or share the same parameter-preparation code.

## 10. Final Status

After the fixes and tuning:

```text
RViz obstacle display works.
MPC solver succeeds.
The vehicle moves dynamically along planned points.
The trajectory topic refreshes in RViz.
The planned speed is reduced.
The trajectory no longer moves outside the narrow channel in the tested case.
```

The main remaining limitation is that the narrow channel is still represented by discrete obstacles rather than continuous boundary constraints.
