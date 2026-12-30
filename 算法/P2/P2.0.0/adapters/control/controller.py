"""Single-run, single-writer control adapter. No ROS or vehicle I/O here."""

from copy import deepcopy
import math
import time

from . import contract as c
from . import frozen
from .corridor import BrakeMonitor


class Controller:
    """A controller instance cannot move to another vehicle, task or run."""

    def __init__(self, context, vehicle, goal, *, clock=time.monotonic, corridor=None, via=None, edited=None):
        self.context = c.context(context)
        self.goal = c.pose(goal)
        self.via = c.pose(via) if via is not None else None
        self.via_ms = None
        self.core, self.tracker, self.identity = frozen.load(vehicle, edited=edited)
        self.vehicle = vehicle.copy()
        self.clock = clock
        self.monitor = BrakeMonitor(corridor)
        self.lease_wall = self.lease_gap = None
        self.lease = self.core.LeaseGate(self.context["epoch"], self.context["task"])
        self.last_tick = self.stop_since = None
        self.ego_seq = self.trajectory_seq = self.receipt_seq = self.grant = 0
        self.phase = self.fault = ""
        self.last_live = self.revoked = None
        self.arrived = self.terminated = self.pause_active = False

    def inhibit(self, reason):
        """Latch data/transport failures. An ordinary new moving frame cannot clear these."""
        self.fault = self.fault or reason
        self.tracker.reset()

    def _measure(self, ego, now, diagnostics):
        h = ego["header"]
        c.check_header(h, self.context, "vehicle", now, self.ego_seq)
        c.require(ego["measured"], "unconfirmed_vehicle_feedback")
        c.require(0 <= ego["speed"] <= self.vehicle["max_speed"], "invalid_vehicle_speed")
        state = self.core.State(*c.pose(ego["pose"]), ego["speed"])
        self.ego_seq = h["sequence"]
        if abs(state.speed) > 0.005:
            self.stop_since = None
        elif self.stop_since is None:
            self.stop_since = now
        duration = 0 if self.stop_since is None else now - self.stop_since
        # The reset contains the ordered business waypoint. Its final segment
        # can geometrically overlap an earlier edge. Only advance from measured
        # position + heading, never from distance to the later final pose.
        if self.via is not None:
            d,a,_ = self.core.destination_errors(state,self.via)
            if d<=self.core.DESTINATION_STOP_DISTANCE_M and a<=self.core.ARRIVAL_YAW_RAD:
                self.via_ms=now
                self.via=None
        active=self.via if self.via is not None else self.goal
        diagnostics.update(active_destination='via' if self.via is not None else 'goal',
                           waypoint_passed_ms=self.via_ms)
        distance, yaw, along = self.core.destination_errors(state,active)
        c.require(all(map(math.isfinite, (distance, yaw, along))), "invalid_destination_errors")
        diagnostics.update(measurement_sequence=self.ego_seq, measurement_stamp_ms=h["stamp_ms"],
                           speed_mps=state.speed, stationary_ms=duration,
                           destination_distance_m=distance, destination_yaw_error_rad=yaw,
                           along_destination_m=along,
                           position_reached=self.via is None and distance <= self.core.DESTINATION_STOP_DISTANCE_M
                           and yaw <= self.core.ARRIVAL_YAW_RAD)
        return state, duration >= 1000

    def _authorize(self, permission, now, stopped, diagnostics):
        grant, phase, move = (permission[k] for k in ("grant", "phase", "move"))
        c.require(permission["context"] == self.context, "authority_context_mismatch")
        c.require(phase in ("idle", "preparing", "running", "stopping", "held", "cancelling",
                            "cancelled", "rejected", "arrived", "fault"), "unknown_phase")
        c.require(move == (phase == "running"), "phase_authority_conflict")
        c.require(grant >= self.grant, "old_authority")
        if self.phase and move != (self.phase == "running"):
            c.require(grant > self.grant, "authority_generation_unchanged")
        if move:
            c.require(not self.fault, self.fault)
            c.require(not self.terminated, "terminal_authority_revoked")
            if self.phase == "running":
                c.require(grant == self.grant, "unexpected_moving_grant")
            if self.pause_active:
                c.require(self.phase == "held" and stopped, "resume_without_proven_hold")
                self.pause_active = False
        elif phase in ("stopping", "held"):
            self.pause_active = True
        elif phase in ("cancelling", "cancelled", "arrived", "fault", "rejected"):
            self.terminated = True
        elif self.phase == "running" or self.pause_active:
            raise ValueError("invalid_authority_transition")
        # The synchronous v1 permission is delivered with the current measured tick.
        # Lease renewal sequence is distinct from the generation used on revocation.
        sim, wall = now / 1000., self.clock()
        self.lease_gap = None if self.lease_wall is None else wall - self.lease_wall
        self.lease_wall = wall
        received = self.lease.receive(self.context["epoch"], self.context["task"], self.ego_seq,
                                      move, sim, sim, wall,
                                      suspended=phase in ("idle", "preparing", "stopping", "held"))
        permitted = self.lease.valid(sim, wall)
        diagnostics.update(authority_phase=phase, authority_reason=permission["reason"],
                           lease_received=received, lease_reason=self.lease.last_receipt_reason,
                           lease_enabled=permitted, lease_closed=self.lease.closed)
        c.require(received, self.lease.last_receipt_reason)
        c.require(not move or permitted, "c1_lease_expired_or_withheld")
        if self.grant != grant:
            self.tracker.reset()
        self.grant, self.phase = grant, phase

    def _forget_revoked(self, now, diagnostics):
        # Keep provenance only, never a reusable path or a second control source.
        if self.revoked is None:
            return
        prior=self.revoked
        self.revoked=None
        try:
            c.check_header(prior["header"],self.context,"lp",now,self.trajectory_seq)
            c.require(prior["grant"]==self.grant,"trajectory_authority_mismatch")
        except ValueError as exc:
            diagnostics["revoked_trajectory"]=dict(
                header=prior["header"],prior_grant=prior["grant"],current_grant=self.grant,
                moving=prior["moving"],at_ms=now,accepted=False,reason=str(exc),
                expired=prior["header"]["expires_ms"]<=now)
            return
        raise ValueError("revoked_trajectory_still_valid")

    def _execute(self, traj, state, now, stopped, result):
        diagnostics = result["diagnostics"]
        if self.phase != "running":
            c.require(traj is None, "trajectory_after_revocation")
            if self.last_live is not None:
                self.revoked,self.last_live=self.last_live,None
            self.tracker.reset()
            result.update(state="braking", reason=self.phase)
            return
        self._forget_revoked(now, diagnostics)
        c.require(traj is not None, "missing_trajectory")
        c.check_header(traj["header"], self.context, "lp", now, self.trajectory_seq)
        c.require(traj["grant"] == self.grant, "trajectory_authority_mismatch")
        c.require(traj["behavior"] in ("follow", "avoid_left", "avoid_right", "stop"),
                  "unsupported_behavior")
        self.trajectory_seq = traj["header"]["sequence"]
        diagnostics.update(trajectory_sequence=self.trajectory_seq,
                           trajectory_stamp_ms=traj["header"]["stamp_ms"],
                           behavior=traj["behavior"], trajectory_reason=traj["reason"])
        c.require(not self.core.destination_overshot(diagnostics["destination_distance_m"],
                                                    diagnostics["along_destination_m"]),
                  "destination_overshoot")
        points = [self.core.Point(p["pose"]["x"], p["pose"]["y"], p["speed"])
                  for p in traj["points"]]
        c.require(len(points) >= 2, "missing_trajectory_points")
        c.require(all(0 <= p.speed <= self.vehicle["max_speed"] for p in points),
                  "invalid_trajectory_speed")
        for p, q, sample in zip(points, points[1:], traj["points"]):
            yaw = sample["pose"]["yaw"]
            c.require((q.x-p.x)*math.cos(yaw) + (q.y-p.y)*math.sin(yaw) > 0,
                      "non_forward_or_degenerate_trajectory")
        if traj["behavior"] == "stop":
            c.require(self.core.projection(points, state.x, state.y)[2] <= 0.5,
                      "stop_trajectory_too_far")
            c.require(all(p.speed == 0 for p in points), "nonzero_stop_profile")
            c.require(bool(traj["reason"]), "unspecified_stop")
            self.tracker.reset()
            if traj["reason"] == "goal_hold":
                c.require(diagnostics["position_reached"], "goal_outside_tolerance")
                self.arrived = stopped
            at_goal = self.arrived and traj["reason"] == "goal_hold"
            result.update(reason=traj["reason"], state="arrived" if at_goal else "braking")
            return

        c.require(not self.arrived, "motion_after_arrival")
        throttle, brake, steer, target, cte = self.tracker.step(
            points, state, self.via if self.via is not None else self.goal, self.vehicle["wheelbase"], self.vehicle["steer_limit_rad"],
            c.STEP_MS / 1000.)
        c.require(0 <= throttle <= self.tracker.config.throttle_limit and 0 <= brake <= 1
                  and -1 <= steer <= 1 and 0 <= target <= self.vehicle["max_speed"]
                  and 0 <= cte <= 0.5 and not (throttle and brake), "invalid_c1_output")
        self.last_live=dict(header=deepcopy(traj["header"]),grant=traj["grant"],
                            moving=any(pt.speed>0 for pt in points))
        diagnostics["tracker_executed"] = True
        result.update(throttle=throttle, brake=brake, steer=steer, target_speed=target, cte=cte,
                      state="tracking" if target > 0 else "braking",
                      reason=self.tracker.stop_reason or "tracking")

    def _handoff(self, frame):
        p=frame["permission"]
        if p["context"]==self.context:
            return
        # Only the route revision may advance. A switch consumes a distinct
        # zero-motion grant with no trajectory, after the old route has stopped.
        c.require(p["context"]==dict(self.context,route=self.context["route"]+1,segment=1)
                  and self.phase=="running" and self.grant+1==p["grant"]
                  and not self.pause_active and not self.fault and not self.terminated
                  and not self.arrived and p["phase"]=="preparing" and p["move"] is False
                  and p["reason"]=="route_rebind" and frame["trajectory"] is None
                  and self.stop_since is not None and self.last_tick is not None
                  and self.last_tick-self.stop_since>=1000 and frame["ego"]["speed"]==0.
                  and frame["now_ms"]==self.last_tick+c.STEP_MS,
                  "authority_context_mismatch")
        c.check_header(frame["ego"]["header"],p["context"],"vehicle",frame["now_ms"],self.ego_seq)
        self.context=c.context(p["context"])
        self.phase="preparing"
        self.trajectory_seq=0
        self.tracker.reset()

    def step(self, frame):
        """Consume one simultaneous S measurement, authority and optional LP output."""
        begin = time.monotonic_ns()
        diagnostics = dict(origin="c1_simulation_adapter", controller=deepcopy(self.identity),
                           profile=c.PROFILE, adapter_version=c.VERSION, tracker_executed=False)
        result = c.fail_safe("no_valid_frame")
        result["diagnostics"] = diagnostics
        measured = accepted = stopped = False
        try:
            if "engineering_edit" in self.identity:
                actual = vars(self.tracker.config).copy()
                diagnostics["tracker_parameters"] = actual
                c.require(actual == self.identity["effective_parameters"] and
                          all(type(v) is float for v in actual.values()), "tracker_configuration_changed")
            c.frame_shape(frame)
            self._handoff(frame)
            now, permission = frame["now_ms"], frame["permission"]
            self.receipt_seq += 1
            header = dict(context=self.context.copy(), source="c1", instance=self.context["task"],
                          sequence=self.receipt_seq, stamp_ms=now, expires_ms=now+c.TTL_MS,
                          version=c.VERSION)
            if permission["context"] == self.context:
                result["receipt"] = dict(header=header, grant=permission["grant"],
                                         accepted=False, stopped=False, at_goal=False)
            previous = self.last_tick
            if previous is None or now > previous:
                self.last_tick = now
            c.require(previous is None or now == previous + c.STEP_MS,
                      "replayed_or_missing_world_tick")
            state, stopped = self._measure(frame["ego"], now, diagnostics)
            measured = True
            self._authorize(permission, now, stopped, diagnostics)
            self._execute(frame["trajectory"], state, now, stopped, result)
            stop = self.monitor.step(frame, healthy=not self.fault and self.lease_gap is not None
                                    and 0 <= self.lease_gap < .5)
            if stop is not None:
                diagnostics["stop"] = stop
                result["brake"] = stop["brake"]
            accepted = True
        except (ValueError, TypeError, OverflowError, KeyError) as error:
            if not measured:
                self.stop_since = None
            self.inhibit(str(error))
            result.update(state="rejected", reason=str(error), brake=1., steer=0.,
                          throttle=0., target_speed=0., cte=None)
        if result["receipt"] is not None:
            result["receipt"].update(accepted=accepted, stopped=stopped,
                                     at_goal=accepted and stopped and result["state"] == "arrived")
        diagnostics.update(fault=self.fault, processing_ns=time.monotonic_ns()-begin)
        return result
