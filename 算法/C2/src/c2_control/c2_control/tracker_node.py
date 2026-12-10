"""Single-task lightweight tracker. Restart with runtime for every S6 run."""

import json
import math
import time
from .diagnostic_events import (capture_lease_receipt, record_lease_receipt,
                                remember_lease_context, capture_lease_evaluation)

import rclpy
from rclpy.signals import SignalHandlerOptions
from .deferred_stop import DeferredStopSignals
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from carla_sim_msgs.msg import (
    ControlCommand, ControlLease, TaskContext, VehicleGeometry,
)
from ld_control_feedback_msgs.msg import ControlFeedback
from ld_decider_msgs.msg import PlanningInput
from ld_planning_msgs.msg import TrajectoryInfos
from nav_msgs.msg import Odometry
from std_msgs.msg import String

from .tracker_core import (
    ARRIVAL_DISTANCE_M, ARRIVAL_YAW_RAD, DESTINATION_STOP_DISTANCE_M,
    LeaseGate, Point, State, Tracker,
    TrackerConfig, destination_errors, destination_overshot, fresh, trajectory_speed,
)


def seconds(stamp):
    return stamp.sec + stamp.nanosec * 1e-9


def pose_tuple(pose):
    q = pose.orientation
    values = (pose.position.x, pose.position.y, q.x, q.y, q.z, q.w)
    if not all(math.isfinite(v) for v in values):
        raise ValueError('non-finite pose')
    if abs(q.x*q.x + q.y*q.y + q.z*q.z + q.w*q.w - 1.0) > 0.01:
        raise ValueError('invalid quaternion')
    return (pose.position.x, pose.position.y,
            math.atan2(2*(q.w*q.z + q.x*q.y), 1-2*(q.y*q.y + q.z*q.z)))


class TrackerNode(Node):
    def __init__(self):
        super().__init__('c2_control')
        from .diagnostic_source import DiagnosticSource
        self._module_diagnostics = DiagnosticSource(self, 'tracker', stale_after={'tracker': .5}, background=True)
        self.declare_parameter('task_id', 's6_acceptance')
        self.declare_parameter('scene_epoch', 1)
        self.task = self.get_parameter('task_id').value
        self.epoch = self.get_parameter('scene_epoch').value
        self.lease = LeaseGate(self.epoch, self.task)
        defaults = TrackerConfig()
        for name, value in vars(defaults).items():
            self.declare_parameter(name, value)
        self.core = Tracker(TrackerConfig(**{
            name: self.get_parameter(name).value for name in vars(defaults)
        }))
        self.odom = self.traj = self.geometry = None
        self.odom_wall = self.traj_wall = -math.inf
        self.previous_odom = self.previous_traj = None
        self.previous_odom_wall = self.previous_traj_wall = -math.inf
        self.sequence = 0
        self.stage = None
        self.stage_stamp = -math.inf
        self.sent = False
        self.cancel = False
        self.cancel_sent = False
        self.context_seen = False
        self.navigation_goal = None
        self.user_paused = False
        self.stopped_since = None
        self.fault = ''
        self.last_reason = ''
        self.last_wall = time.monotonic()
        self.command_pub = self.create_publisher(ControlCommand, '/sim/control_cmd', 1)
        self.feedback_pub = self.create_publisher(ControlFeedback, '/control_feedback', 10)
        self.status_pub = self.create_publisher(String, '/sim/tracker_status', 10)
        self.create_subscription(
            Odometry, '/chassis/odom', self.on_odom,
            QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT))
        self.create_subscription(TrajectoryInfos, '/trajectory_infos', self.on_traj, 1)
        self.create_subscription(PlanningInput, '/local_planner/planning_input', self.on_stage, 10)
        self.create_subscription(ControlLease, '/sim/control_lease', self.on_lease, 1)
        context_qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(
            TaskContext, '/sim/task_context', self.on_task_context, context_qos
        )
        qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(VehicleGeometry, '/sim/vehicle_geometry', self.on_geometry, qos)
        # Wall timer must keep braking when /clock stops.
        self.timer = self.create_timer(0.05, self.tick, clock=Clock(clock_type=ClockType.STEADY_TIME))

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def on_task_context(self, msg):
        if msg.scene_epoch < self.epoch:
            return
        self.context_seen = True
        self.navigation_goal = ((msg.goal.pose.position.x, msg.goal.pose.position.y)
                                if msg.goal.header.frame_id == 'map' and msg.task_id else None)
        paused = msg.phase_code in (TaskContext.PAUSING, TaskContext.PAUSED)
        if getattr(self, 'user_paused', False) and msg.control_allowed:
            self.previous_traj = self.traj = None
            self.core.reset()
        self.user_paused = paused
        changed = msg.scene_epoch != self.epoch or msg.task_id != self.task
        if changed:
            self.epoch, self.task = msg.scene_epoch, msg.task_id
            self.lease.reset(self.epoch, self.task)
            self.core.reset()
            self.sequence = 0
            self.stage = None
            self.stage_stamp = -math.inf
            self.traj = None
            self.previous_traj = None
            self.previous_traj_wall = -math.inf
            self.sent = False
            self.cancel = False
            self.cancel_sent = False
            self.stopped_since = None
            self.fault = ''
        if msg.control_allowed:
            self.cancel = False
            self.cancel_sent = False
        elif msg.task_id and msg.phase_code in (
                TaskContext.STOPPING, TaskContext.SUCCEEDED,
                TaskContext.FAILED, TaskContext.CANCELED):
            self.cancel = True
        remember_lease_context(self, msg)

    def on_lease(self, msg):
        stamp, sim, wall = seconds(msg.header.stamp), self.now(), time.monotonic()
        accepted = self.lease.receive(msg.scene_epoch, msg.task_id, msg.sequence, msg.enabled,
                                      stamp, sim, wall, suspended=msg.suspended)
        receipt = capture_lease_receipt(self, msg, self.lease, accepted, sim, wall)
        record_lease_receipt(self, receipt)

    def on_geometry(self, msg):
        values = [msg.wheelbase_m, msg.max_steer_rad, *msg.speed_kmh, *msg.steer_fraction]
        if (not all(math.isfinite(v) for v in values)
                or not 1 < msg.wheelbase_m < 5 or not 0.1 < msg.max_steer_rad < 1.6
                or not msg.speed_kmh or len(msg.speed_kmh) != len(msg.steer_fraction)
                or any(v <= 0 or v > 1 for v in msg.steer_fraction)
                or any(a >= b for a, b in zip(msg.speed_kmh, msg.speed_kmh[1:]))):
            self.fault = 'invalid_vehicle_geometry'
            return
        self.geometry = msg

    def on_odom(self, msg):
        self.previous_odom, self.previous_odom_wall = self.odom, self.odom_wall
        self.odom, self.odom_wall = msg, time.monotonic()
        # No synchronous console/file output on the control executor.
        if getattr(self, '_module_diagnostics', None) is not None:
            self._module_diagnostics.tracker_received(
                wall=self.odom_wall, sim=self.now(), stamp=seconds(msg.header.stamp),
                epoch=self.epoch, task=self.task)

    def on_traj(self, msg):
        self.previous_traj, self.previous_traj_wall = self.traj, self.traj_wall
        self.traj, self.traj_wall = msg, time.monotonic()
        if msg.task_type.command == 9 and not self.context_seen:
            self.cancel = True

    def on_stage(self, msg):
        if msg.user_task_type.type == 2 and not self.context_seen:
            self.cancel = True
        if msg.has_curve:
            key = tuple((p.x, p.y) for p in msg.curve.points)
            stamp = seconds(msg.header.stamp)
            if stamp > self.stage_stamp or (stamp == self.stage_stamp and key != self.stage):
                self.stage, self.stage_stamp = key, stamp
                self.sent, self.stopped_since = False, None
                self.core.reset()

    def feedback(self, code):
        msg = ControlFeedback()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = 'map'
        msg.feedback = code
        self.feedback_pub.publish(msg)

    def steering_limit(self, speed):
        g = self.geometry
        x = abs(speed) * 3.6
        fraction = g.steer_fraction[-1]
        if x <= g.speed_kmh[0]:
            fraction = g.steer_fraction[0]
        else:
            for i in range(1, len(g.speed_kmh)):
                if x <= g.speed_kmh[i]:
                    t = (x-g.speed_kmh[i-1])/(g.speed_kmh[i]-g.speed_kmh[i-1])
                    fraction = (1-t)*g.steer_fraction[i-1] + t*g.steer_fraction[i]
                    break
        return g.max_steer_rad * fraction

    def tick(self):
        wall, sim = time.monotonic(), self.now()
        diagnostic_tick_gap = wall-self.last_wall
        dt = min(0.1, max(0.001, wall-self.last_wall))
        self.last_wall = wall
        throttle, brake, steer = 0.0, 1.0, 0.0
        target, cte = 0.0, None
        distance = yaw_error = along = None
        stop_reason = ''
        reason = 'waiting'
        permitted = self.lease.valid(sim, wall)
        lease_evaluation = capture_lease_evaluation(self, self.lease, permitted, sim, wall)
        # DDS orders messages within one topic, not across /clock and inputs.
        # If the newest input is ahead of our clock, retain the preceding frame
        # only while it still satisfies the unchanged freshness and stage gates.
        odom, odom_wall = self.odom, self.odom_wall
        traj, traj_wall = self.traj, self.traj_wall
        if odom is not None and seconds(odom.header.stamp) > sim+1e-6:
            odom, odom_wall = self.previous_odom, self.previous_odom_wall
        if traj is not None and seconds(traj.header.stamp) > sim+1e-6:
            if traj.estop_command.command != 0 or traj.task_type.command != 0:
                # A received stop is never deferred behind a preceding moving frame.
                traj, traj_wall = None, -math.inf
            else:
                traj, traj_wall = self.previous_traj, self.previous_traj_wall
        try:
            state_valid = (odom is not None and fresh(
                seconds(odom.header.stamp), odom_wall, sim, wall))
            if not state_valid:
                reason = 'stale_state'
                self.stopped_since = None
            else:
                if odom.header.frame_id != 'odom' or odom.child_frame_id != 'base_link':
                    raise ValueError('unexpected odometry frame')
                state = State(*pose_tuple(odom.pose.pose), odom.twist.twist.linear.x)
                if not math.isfinite(state.speed):
                    raise ValueError('non-finite speed')
                latest_stationary = (odom is self.odom or (
                    math.isfinite(self.odom.twist.twist.linear.x)
                    and abs(self.odom.twist.twist.linear.x) <= 0.005))
                if abs(state.speed) <= 0.005 and latest_stationary:
                    if self.stopped_since is None:
                        self.stopped_since = sim
                else:
                    self.stopped_since = None
                # A preceding frame can support tracking, never terminal proof
                # while a newer truth frame awaits its clock.
                stopped = (odom is self.odom and self.stopped_since is not None
                           and sim-self.stopped_since >= 1.0)
                if self.cancel:
                    reason = 'canceled'
                    if stopped and not self.cancel_sent:
                        self.feedback(9)
                        self.cancel_sent = True
                elif self.fault:
                    reason = self.fault
                elif not permitted:
                    reason = 'no_task_lease'
                elif self.geometry is None:
                    reason = 'no_vehicle_geometry'
                elif traj is None or not fresh(
                        seconds(traj.header.stamp), traj_wall, sim, wall):
                    reason = 'stale_trajectory'
                elif self.stage is None or seconds(traj.header.stamp) < self.stage_stamp:
                    reason = 'waiting_stage_trajectory'
                elif seconds(odom.header.stamp) < self.stage_stamp:
                    # Teleport/start callbacks and truth arrive on different
                    # topics. Never evaluate a new stage against queued truth
                    # from before that stage, even inside the freshness window.
                    reason = 'waiting_stage_state'
                    self.stopped_since = None
                else:
                    msg = traj
                    if (msg.header.frame_id != 'map' or msg.chassis_type.type != 0
                            or msg.run_direction_type.type != 0):
                        raise ValueError('unsupported trajectory frame/chassis/direction')
                    if msg.task_type.command not in (0, 8, 9):
                        raise ValueError('unsupported task command')
                    if msg.destination_info.command not in (1, 2):
                        raise ValueError('missing stage destination')
                    points = [Point(p.pose.position.x, p.pose.position.y,
                                    p.longitudinal_velocity_mps) for p in msg.trajectory.points]
                    if any(not all(math.isfinite(v) for v in (p.x, p.y, p.speed))
                           or p.speed < 0 for p in points):
                        raise ValueError('invalid trajectory points')
                    goal = pose_tuple(msg.destination_info.position)
                    distance, yaw_error, along = destination_errors(state, goal)
                    final_xy = getattr(self, 'navigation_goal', None)
                    final_stage = (final_xy is not None and msg.destination_info.command == 1 and
                                   math.hypot(goal[0] - final_xy[0], goal[1] - final_xy[1]) <= 1.0)
                    if final_stage:
                        near = math.hypot(state.x - final_xy[0], state.y - final_xy[1]) <= 1.0
                    else:
                        near = distance <= ARRIVAL_DISTANCE_M and yaw_error <= ARRIVAL_YAW_RAD
                    if msg.estop_command.command != 0 or msg.task_type.command != 0:
                        reason = 'planner_stop'
                    elif len(points) < 2:
                        reason = 'empty_trajectory'
                    elif self.sent:
                        reason = 'stage_arrived'
                    elif near and stopped and trajectory_speed(points, state) == 0.0:
                        self.feedback(2)
                        self.sent = True
                        reason = 'stage_arrived'
                    elif (stopped and trajectory_speed(points, state) == 0.0
                          and destination_overshot(distance, along)):
                        raise ValueError('destination_overshoot_outside_arrival_tolerance')
                    elif (stopped and trajectory_speed(points, state) == 0.0
                          and distance <= DESTINATION_STOP_DISTANCE_M):
                        raise ValueError('destination_heading_outside_arrival_tolerance')
                    else:
                        throttle, brake, steer, target, cte = self.core.step(
                            points, state, goal, self.geometry.wheelbase_m,
                            self.steering_limit(state.speed), dt)
                        reason = 'tracking' if target > 0 else 'trajectory_stop'
                        stop_reason = self.core.stop_reason
        except (ValueError, OverflowError) as error:
            self.fault = str(error)
            reason = self.fault
        if reason not in ('tracking', 'trajectory_stop'):
            self.core.reset()
        command = ControlCommand()
        command.header.stamp = self.get_clock().now().to_msg()
        command.scene_epoch, command.task_id = self.epoch, self.task
        self.sequence += 1
        command.sequence = self.sequence
        command.throttle, command.brake, command.steer = throttle, brake, steer
        self.command_pub.publish(command)
        status = dict(reason=reason, fault=self.fault, sequence=self.sequence,
                      target_speed=target, cross_track_error=cte,
                      stage_arrived=self.sent, cancel_feedback=self.cancel_sent,
                      sim_time=sim, geometry_ready=self.geometry is not None,
                      task_id=self.task, scene_epoch=self.epoch,
                      destination_distance_m=distance, destination_yaw_error_rad=yaw_error,
                      along_destination_m=along, stop_reason=stop_reason,
                      odom_stamp=seconds(odom.header.stamp) if odom is not None else None,
                      stage_stamp=self.stage_stamp if math.isfinite(self.stage_stamp) else None,
                      trajectory_stamp=seconds(traj.header.stamp) if traj is not None else None,
                      received_odom_stamp=seconds(self.odom.header.stamp) if self.odom is not None else None,
                      received_trajectory_stamp=seconds(self.traj.header.stamp) if self.traj is not None else None)
        self.status_pub.publish(String(data=json.dumps(status)))
        if getattr(self, '_module_diagnostics', None) is not None:
            self._module_diagnostics.tracker_status(status, lease_evaluation=lease_evaluation, timing=dict(
                wall=wall, tick_gap=diagnostic_tick_gap,
                tick_duration_before_observer=time.monotonic()-wall,
                received_wall_age=wall-self.odom_wall if math.isfinite(self.odom_wall) else None,
                consumed_wall_age=wall-odom_wall if math.isfinite(odom_wall) else None,
                trajectory_points=len(traj.trajectory.points) if traj is not None else 0,
            ))
        self.last_reason = reason

    def destroy_node(self):
        if getattr(self, '_module_diagnostics', None) is not None:
            self._module_diagnostics.close()
        return super().destroy_node()


def main(args=None):
    with DeferredStopSignals() as stop:
        rclpy.init(args=args, signal_handler_options=SignalHandlerOptions.NO)
        node = None
        try:
            if not stop.requested:
                node = TrackerNode()
                stop.spin(node)
        except KeyboardInterrupt:
            pass
        finally:
            try:
                if node is not None:
                    node.destroy_node()
            finally:
                rclpy.try_shutdown()
