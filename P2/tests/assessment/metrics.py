"""Read-only Q28 measurement of a single recorded P2 MVP run.

The caller owns the recording audit and the functional/safety verdict. A
metric is never used as a substitute for evidence of a triggered experiment.
"""
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean

RULES_FILE = (Path(__file__).resolve().parents[3] / "openspec/changes" /
              "adapt-s-for-p1-baseline/evidence/formal/rules.json")
RULES_SHA = "5ddbf56aa2a3cbe07ca91b1ab13558efb1e3b98a6bcd685293a1029b2c8523cd"
STEP = 50
ARRIVAL = {"M01", "M02", "M04", "M06", "M08", "M09"}
RECOVERY = {"M06", "M08", "M09"}
OBSTACLE = {"M04", "M05", "M06"}
FAULT = {"M10", "M11", "M12"}
# Distinct clocks. The diagnostic thresholds use the same numeric limits as
# Q28, without reclassifying these as equivalent P1 coordinator observations.
SERVICE_SEGMENTS = {
    "c1_processing_ms": ("control", "C1 仿真适配器服务端 step 处理，含校验和回执"),
    "c1_round_trip_ms": ("control", "C1 服务请求编码至响应校验完成的 ROS 2 往返"),
    "planner_compute_ms": ("planning", "P2 规划进程输入解析至构建答复，含核心计算"),
    "planner_round_trip_ms": ("planning", "P2 规划进程管道写入至答复解析和校验完成的往返"),
}


def _rules():
    raw = RULES_FILE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != RULES_SHA:
        raise ValueError("Q28 原始门限摘要不符")
    return json.loads(raw)


def _number(v):
    return type(v) in (float, int) and math.isfinite(v)


def _get(row, *keys):
    for key in keys:
        if not isinstance(row, dict):
            return None
        row = row.get(key)
    return row


def _accepted(p, t):
    receipt = _get(p, "control", "receipt") or {}
    permit = _get(p, "decision", "permission") or {}
    h = receipt.get("header") or {}
    ctx = p.get("context")
    return (isinstance(ctx, dict) and bool(ctx.get("task")) and
            ctx == h.get("context") == permit.get("context") and
            h.get("instance") == ctx["task"] and h.get("source") == "c1" and
            h.get("version") == 1 and h.get("sequence") == t//STEP+1 and
            h.get("stamp_ms") == t and _number(h.get("expires_ms")) and h["expires_ms"] > t and
            receipt.get("accepted") is True and _number(permit.get("grant")) and
            permit["grant"] > 0 and receipt.get("grant") == permit["grant"])


def _changes(values, times, step):
    return [(abs(b-a) * step, t) for a, b, t in zip(values, values[1:], times[1:])
            if _number(a) and _number(b)]


def _elapsed(samples):
    """Nearest rank P95/P99, including an actual final scheduled step."""
    ordered = sorted(samples)
    n = len(ordered)
    return {
        "mean": (mean(value for value, _ in ordered), samples[-1][1]),
        "max": ordered[-1],
        "p95": ordered[math.ceil(.95*n)-1],
        "p99": ordered[math.ceil(.99*n)-1],
    }


class _Report:
    def __init__(self, rows, manifest):
        self.rules = _rules()
        self.rows = rows
        self.manifest = manifest
        self.case = _get(manifest, "condition", "case_id")
        self.times = [f.get("sim_ms") for f in rows]
        self.events = {}
        self.metrics = {}
        self.service_metrics = {}
        self.motion = {}
        self.supplement = {}
        self.continuous = bool(rows) and (
            manifest.get("step_ms") == STEP and
            all(_number(t) and t == i*STEP for i, t in enumerate(self.times)) and
            manifest.get("frame_count", len(rows)) == len(rows) and
            manifest.get("last_ms", self.times[-1]) == self.times[-1] and
            manifest.get("status", "complete") == "complete")
        identity = manifest.get("p2_context")
        matched = all(_get(row, "p2", "case_id") in (None, self.case) and
                      (identity is None or _get(row, "p2", "context") == identity) for row in rows)
        self.enabled = self.continuous and matched and self.case in {f"M{i:02}" for i in range(1, 13)}

    def put(self, key, method, value=None, ms=None, n=None, *, missing="", na="", reference=""):
        rule = self.rules["metrics"][reference or key]
        n = len(self.rows) if n is None else n
        if na:
            verdict, reason = "不适用", na
        elif not _number(value):
            verdict, reason = "缺证", missing or "缺少完整有效观测"
            value = None
        else:
            v = value
            # Same representational exception as S/tools/tad_sim/formal_review.py.
            # Keep the actual peak in value. No comparative tolerance is applied.
            if key == "accel" and 3. < v <= 3. + 1e-12 and rule["limit"] == 3:
                v = 3.
            passed = v <= rule["limit"] if rule["direction"] == "lower" else v >= rule["limit"]
            verdict, reason = ("通过", "") if passed else ("失败", "超出冻结门限")
        item = dict(rule, value=value, verdict=verdict, method=method,
                    samples=n, ms=ms, reason=reason)
        if reference:
            self.service_metrics[key] = dict(item, reference=reference)
        else:
            self.metrics[key] = item

    def episodes(self, key, flags, method, *, na=""):
        # A proven violation remains a failure if another frame is unknown.
        starts = [t for i, (flag, t) in enumerate(zip(flags, self.times))
                  if flag is True and (i == 0 or flags[i-1] is not True)]
        complete = len(flags) == len(self.times) and all(type(v) is bool for v in flags)
        self.put(key, method, len(starts) if starts or complete else None,
                 starts[0] if starts else self.times[-1], na=na if not starts else "",
                 missing="存在缺帧或无法判定的区间")
        self.metrics[key]["frames"] = starts
        if starts and not complete:
            self.metrics[key]["reason"] = "已证实违规，其他未决区间未计入次数"

    def peak(self, key, values, method, *, skip_first=False, na=""):
        samples = [(v, t) for v, t in zip(values, self.times) if _number(v)]
        count = len(self.rows) - int(skip_first)
        ok = len(samples) == count and (not skip_first or values[0] is None)
        v, t = max(samples, key=lambda p: p[0]) if ok and samples else (None, None)
        self.put(key, method, v, t, len(samples), na=na)

    def events_and_motion(self):
        events = self.events
        goal = _get(self.manifest, "snapshot", "goal_pose")
        valid_goal = isinstance(goal, (list, tuple)) and len(goal) == 3 and all(map(_number, goal))
        positions = all(_number(f.get("x")) and _number(f.get("y")) for f in self.rows)
        speeds = [f.get("speed") for f in self.rows]
        if all(map(_number, speeds)):
            self.motion["peak_speed_mps"] = max(map(abs, speeds))
        start = next((f["task_start_ms"] - f.get("sdk_ms", f["sim_ms"]) + f["sim_ms"]
                      for f in self.rows if _number(f.get("task_start_ms"))
                      and _number(f.get("sdk_ms", f["sim_ms"]))), None)
        if start in self.times:
            events["dispatch"] = start
        low = {}
        for f in self.rows:
            t = f["sim_ms"]
            p = f.get("p2") or {}
            tr = _get(p, "decision", "trajectory") or {}
            action = tr.get("behavior")
            reason = tr.get("reason", "")
            receipt = _get(p, "control", "receipt") or {}
            phase = _get(p, "decision", "permission", "phase")
            known = _accepted(p, t)
            active = _get(p, "decision", "permission", "move") is True
            if _number(f.get("speed")):
                if abs(f["speed"]) > .05:
                    events.setdefault("started", t)
                for key, limit in (("stopped_05", .05), ("stopped_005", .005)):
                    if "started" in events and abs(f["speed"]) <= limit:
                        low.setdefault(key, t)
                        if t - low[key] >= 1000:
                            events.setdefault(key, t)
                    else:
                        low.pop(key, None)
            else:
                low.clear()
            if known and receipt.get("stopped") is True:
                events.setdefault("stationary_confirmed", t)
                if "started" in events:
                    events.setdefault("c1_stopped", t)
                    if receipt.get("at_goal") is True:
                        events.setdefault("c1_at_goal", t)
            if f.get("arrived") is True:
                events.setdefault("arrived", t)
            obs = _get(p, "input", "observations") or {}
            if obs.get("complete") is True and obs.get("objects"):
                events.setdefault("visible", t)
            if _get(p, "input", "events"):
                events.setdefault("command", t)
            fault = p.get("fault") or {}
            if _number(fault.get("at_ms")) and fault["at_ms"] == t:
                events.setdefault("fault", t)
                if fault.get("observed") == "planner_timeout":
                    events.setdefault("planner_timeout", t)
                if _number(fault.get("elapsed_us")):
                    self.supplement["fault_wall_ms"] = fault["elapsed_us"] / 1000.
            if action == "stop" and known:
                events.setdefault("planner_stop", t)
            if action in ("avoid_left", "avoid_right") and active and known:
                events.setdefault("bypass_start", t)
            if self.case == "M04" and positions and "bypass_start" in events:
                if f["y"] > 331.5 and f["x"] >= 181.:
                    events.setdefault("passed", t)
                if ("passed" in events and f["x"] > 182. and abs(f["y"]-330.) <= .12
                        and action == "follow" and known):
                    events.setdefault("returned", t)
            if self.case == "M06" and "crossing_clear_pending" in reason:
                events.setdefault("clear_pending", t)
            if self.case in RECOVERY and "c1_stopped" in events and known and active:
                if (action == "follow" and _number(_get(p, "control", "target_speed")) and
                        p["control"]["target_speed"] > 0):
                    events.setdefault("resume_requested", t)
                if ("resume_requested" in events and _number(f.get("speed")) and
                        f["speed"] > .05 and t > events["resume_requested"]):
                    events.setdefault("resumed", t)

            trigger = ("visible" if self.case in OBSTACLE else "fault" if self.case in FAULT else
                       "command" if self.case in {"M07", "M08", "M09"} else "dispatch")
            if trigger not in events or events[trigger] > t or not known:
                continue
            if self.case in {"M01", "M02"}:
                reacted = active and action == "follow" and p["control"].get("state") == "tracking"
            elif self.case == "M03":
                reacted = phase == "rejected" and not active
            elif self.case == "M04":
                reacted = action == "avoid_left" and active
            elif self.case in {"M05", "M06"}:
                reacted = (reason.startswith(("scene_stop:", "approach_stop:")) and
                           ("road_blocked" if self.case == "M05" else "crossing") in reason)
            else:
                reacted = (not active and phase in {"stopping", "held", "cancelling", "cancelled", "fault"}
                           and _number(_get(p, "control", "brake")) and p["control"]["brake"] > 0.)
            if reacted:
                events.setdefault("trigger", events[trigger])
                events.setdefault("response", t)

        end = self.rows[-1]
        self.put("response", "首次实收触发至匹配决策获 C1 接受，仿真毫秒，非墙钟耗时",
                 events["response"] - events["trigger"] if "response" in events else None,
                 events.get("response"), missing="触发、匹配决策或 C1 接受未证实")
        arrived = end.get("arrived")
        no_goal = "" if self.case in ARRIVAL else "本场景要求拒绝、取消或安全停车，无到达义务"
        self.put("completion", "末帧导航实际到达标记", 100*int(arrived) if type(arrived) is bool else None,
                 self.times[-1], na=no_goal)
        error = None
        if valid_goal and positions:
            error = math.hypot(goal[0]-end["x"], goal[1]-end["y"])
            self.motion["final_distance_m"] = error
            if _number(end.get("yaw")):
                self.motion["final_yaw_error_rad"] = abs(math.remainder(end["yaw"]-goal[2], math.tau))
        self.put("arrival_error", "到达后轴中心至任务终点欧氏距离", error if arrived is True else None,
                 self.times[-1], 1, na=no_goal or ("未到达" if arrived is False else ""))
        recovered = None
        if self.case in RECOVERY and ("visible" if self.case == "M06" else "command") in events:
            if "c1_stopped" in events and type(arrived) is bool:
                released = ("clear_pending" in events if self.case == "M06" else
                            any(e.get("command") == "resume" for f in self.rows
                                for e in (_get(f, "p2", "input", "events") or [])))
                if released:
                    recovered = 100 * int("resumed" in events and arrived and "c1_at_goal" in events)
        self.put("recovery", "实测停稳、重新授权正速、实际复行并到达", recovered, self.times[-1], 1,
                 na="" if self.case in RECOVERY else "无计划恢复事件")
        duration = None
        if "dispatch" in events:
            duration = (self.times[-1] - events["dispatch"]) / 1000.
            self.motion["duration_s"] = duration
        distance = None
        if positions and duration is not None:
            self.dist = [0.]
            for a, b in zip(self.rows, self.rows[1:]):
                self.dist.append(self.dist[-1] + math.hypot(a["x"]-b["x"], a["y"]-b["y"]))
            distance = self.dist[-1] - self.dist[self.times.index(events["dispatch"])]
            self.motion["distance_m"] = distance
        self.put("duration", "派发至末帧仿真时长", duration, self.times[-1], na=no_goal)
        self.put("mean_speed", "后轴实驶弧长除以派发后时长",
                 distance/duration if duration and distance is not None else None, self.times[-1], na=no_goal)
        self._bypass(distance)

    def _bypass(self, distance):
        ev = self.events
        na = "" if self.case == "M04" else "无规定绕行段"
        detour = switches = None
        if (not na and distance is not None and "returned" in ev and
                _get(self.manifest, "condition", "graph", "edges")):
            first, last = map(self.times.index, (ev["bypass_start"], ev["returned"]))
            # M04 is the single straight eastbound reference. Use its progress
            # over exactly the same observed manoeuvre as the physical arc.
            progress = self.rows[last]["x"] - self.rows[first]["x"]
            detour = self.dist[last] - self.dist[first] - progress
            selected = [_get(f, "p2", "decision", "trajectory", "behavior")
                        for f in self.rows[first:last+1]
                        if _accepted(f["p2"], f["sim_ms"])]
            sides = [s for s in selected if s in ("avoid_left", "avoid_right")]
            if sides and len(selected) == last-first+1 and all(selected):
                switches = sum(a != b for a, b in zip(sides, sides[1:]))
        self.put("detour", "M04 生效绕行至回归实驶弧长减同段参考弧长", detour,
                 ev.get("returned"), na=na, missing="缺少闭合的实测绕行段")
        self.put("switches", "同一闭合机动内 C1 接受的左右换侧次数，不计回正", switches,
                 ev.get("returned"), na=na, missing="缺少可核对的连续机动和控制回执")

    def clearance(self, *, incomplete=False):
        samples = []
        unresolved = incomplete
        for row in self.rows:
            actors, value = row.get("objects"), row.get("clearance")
            if not isinstance(actors, list) or (actors and not _number(value)):
                unresolved = True
            if actors and _number(value):
                samples.append((value, row.get("sim_ms")))
        value, at = min(samples, key=lambda x: x[0], default=(None, None))
        violation = value is not None and value < self.rules["metrics"]["clearance"]["limit"]
        if incomplete and not violation:
            return  # preserve the recording audit's missing-evidence verdict
        applicable = self.case in OBSTACLE or samples or unresolved
        self.put("clearance", "实测整车外廓至真值对象的最小帧净距",
                 value if not unresolved or violation else None, at, len(samples),
                 na="" if applicable else "无场景障碍物", missing="缺对象真值或净距测量")
        if unresolved and violation:
            self.metrics["clearance"]["reason"] = "已见净距低于门限，其他区间缺证，所列为已测最小值"

    def safety(self):
        collision, boundary = [], []
        for row in self.rows:
            actors = row.get("objects")
            v = row.get("clearance")
            swept = row.get("swept_clearance_lower_m")
            if row.get("collision") is True or (_number(v) and v <= 0.):
                collision.append(True)
            elif (row.get("collision") is False and isinstance(actors, list)
                  and (not actors or (_number(swept) and swept > 0.))):
                collision.append(False)
            else:
                collision.append(None)
            road = row.get("road_margin")
            lower = row.get("swept_road_lower_m")
            if _number(road) and road < 0.:
                boundary.append(True)
            elif _number(road) and _number(lower) and lower >= 0.:
                boundary.append(False)
            else:
                boundary.append(None)
        self.episodes("collision", collision, "实测碰撞或实体接触上升沿，未决扫掠单列")
        self.episodes("boundary", boundary, "整车越过真实路界的连续区间数，未决扫掠单列")
        self.clearance()

    def decisions(self):
        unauthorized, restart, invalid_stop, wrong, waits = [], [], [], [], []
        pauses = set()
        latched = False
        data_ok = True
        observed_hold = False
        active_since = None
        for row in self.rows:
            t = row["sim_ms"]
            p = row.get("p2") or {}
            d, c = p.get("decision") or {}, p.get("control") or {}
            permit = d.get("permission") or {}
            tr = d.get("trajectory") or {}
            receipt = c.get("receipt") or {}
            constraints = d.get("constraints") or {}
            commands = _get(p, "input", "events")
            if not isinstance(commands, list):
                data_ok = False
            else:
                for command in commands:
                    key = (_get(command, "header", "source"), command.get("cause"))
                    if command.get("command") == "pause":
                        pauses.add(key)
                    elif command.get("command") == "resume":
                        pauses.discard(key)
                    elif command.get("command") == "cancel":
                        latched = True
            if self.case in FAULT and p.get("fault"):
                latched = True
            known = (data_ok and type(permit.get("move")) is bool and
                     _number(c.get("throttle")) and _number(c.get("brake")) and
                     _accepted(p, t))
            move = permit.get("move")
            forward = ((_number(c.get("throttle")) and c["throttle"] > 0.) or
                       (_number(c.get("target_speed")) and c["target_speed"] > 0.))
            prohibited = (move is False or constraints.get("stop") is True or
                          constraints.get("speed_limit") == 0. or bool(pauses) or latched)
            violation = (forward and prohibited) or (move is False and tr.get("behavior")
                                                      in ("follow", "avoid_left", "avoid_right"))
            if tr.get("behavior") in ("avoid_left", "avoid_right"):
                edges = _get(self.manifest, "condition", "graph", "edges")
                if not edges:
                    known = False
                else:
                    direction = "borrow_left" if tr["behavior"] == "avoid_left" else "borrow_right"
                    violation |= not all(edge.get(direction) is True for edge in edges)
            if move is True and (type(constraints.get("stop")) is not bool or
                                 not _number(constraints.get("speed_limit"))):
                known = False
            unauthorized.append(True if violation else False if known else None)
            if known and receipt.get("stopped") is True and "started" in self.events:
                observed_hold = True
            wrong_resume = ((forward or move is True) and (bool(pauses) or latched))
            if (self.case == "M06" and observed_hold and forward and
                    ("clear_pending" not in self.events or t-self.events["clear_pending"] < 500)):
                wrong_resume = True
            restart.append(True if wrong_resume else False if known else None)
            reason = tr.get("reason", "")
            hold = (bool(pauses) or permit.get("phase") in {"stopping", "held"} or
                    (tr.get("behavior") == "stop" and reason.startswith("scene_stop:")))
            waits.append(hold if known else None)
            expected_stop = (hold or latched or reason == "goal_hold" or
                             permit.get("phase") in {"arrived", "rejected", "cancelled", "fault"})
            if (_number(row.get("speed")) and row["speed"] <= .005 and not expected_stop and
                    t > self.events.get("started", math.inf)):
                if active_since is None:
                    active_since = t
            else:
                active_since = None
            unplanned = active_since is not None and t-active_since >= 1000
            invalid_stop.append(True if unplanned else False if known and _number(row.get("speed")) else None)
            validation = _get(d, "validation", "ok")
            if move is True and (type(validation) is not bool or "trajectory" not in d):
                known = False
            contradiction = (violation or wrong_resume or (move is True and
                             (validation is False or ("trajectory" in d and not tr))) or
                             (tr.get("behavior") == "stop" and forward) or
                             (row.get("arrived") is True and
                              (permit.get("phase") != "arrived" or "c1_at_goal" not in self.events)))
            wrong.append(True if contradiction else False if known else None)
        self.episodes("unauthorized", unauthorized, "无执行许可、停因未释或无借道许可时的通行请求区间")
        self.episodes("wrong_restart", restart, "未解除的停因、撤权或横穿清空计时内的错误放行区间",
                      na="" if self.case in RECOVERY | FAULT | {"M05", "M07"} else "无恢复事件")
        self.episodes("invalid_stop", invalid_stop, "起步后无对应停因且实速不超过 0.005 m/s 满 1 s",
                      na="" if "started" in self.events else "未起步")
        self.episodes("wrong_decision", wrong, "执行许可、停车、运动校验与终态的可观察矛盾区间")
        start = self.events.get("dispatch")
        active = waits[self.times.index(start):-1] if start in self.times else []
        wait = sum(active) * STEP / 1000. if active and None not in active else None
        self.put("wait", "派发后按区间起点累计已确认的暂停及场景等待时长", wait,
                 self.times[-1], len(active), na="" if self.case in ARRIVAL else "无按目标通行的等待义务")

    def smoothness(self):
        values = {k: [f.get(k) for f in self.rows] for k in
                  ("speed", "acceleration", "yaw_rate", "steer_deg")}
        accel = values["acceleration"]
        self.peak("accel", [abs(a) if _number(a) else None for a in accel], "实测纵向加速度绝对峰值")
        yaw = list(zip(values["speed"], values["yaw_rate"]))
        self.peak("lat_acc", [abs(v*r) if _number(v) and _number(r) else None for v, r in yaw],
                  "实速乘横摆角速度的绝对峰值")
        curvature = [r/v if _number(v) and _number(r) and abs(v) > .01 else None for v, r in yaw]
        for key, series, scale, method in (
            ("jerk", accel, 1000./STEP, "相邻实测纵向加速度绝对差除以 0.05 s 的峰值"),
            ("curvature_change", curvature, 1., "相邻有效曲率绝对差峰值，实速绝对值须高于 0.01 m/s"),
            ("steer_jitter", values["steer_deg"], 1., "相邻实测前轮角度绝对差峰值"),
        ):
            pairs = _changes(series, self.times, scale)
            ready = len(pairs) + 1 == len(self.rows) or key == "curvature_change"
            v, ms = max(pairs, default=(None, None)) if ready else (None, None)
            na = "没有两帧有效运动" if (len(self.rows) < 2 or
                                     (key == "curvature_change" and not pairs and
                                      all(_number(s) and abs(s) <= .01 for s in values["speed"]))) else ""
            self.put(key, method, v, ms, len(pairs), na=na)

    def service(self):
        """Summarize actual replies, keeping unavailable requests visible."""
        samples = {k: [] for k in SERVICE_SEGMENTS}
        tracked, flags, guards = 0, 0, 0
        if self.enabled:
            for frame in self.rows:
                p = frame.get("p2") or {}
                t = frame["sim_ms"]
                decision = p.get("decision") or {}
                if decision.get("origin") == "independent_guard":
                    # The failure step had no known reply, and latched fallback
                    # frames after that made no request. Neither is a zero.
                    fault = p.get("fault") or {}
                    if (_number(fault.get("observed_ms")) and t > fault["observed_ms"] and
                            fault.get("observed") in {"planner_timeout", "planner_exit"}):
                        guards += 1
                elif decision.get("now_ms") == t and decision.get("version") == 1:
                    self.timing_pair(samples, t, "planner_compute_ms", "planner_round_trip_ms",
                                     decision.get("compute_us"), decision.get("roundtrip_us"), 1e-3)
                diagnostics = _get(p, "control", "diagnostics") or {}
                if (diagnostics.get("origin") == "c1_simulation_adapter" and _accepted(p, t)):
                    flag = diagnostics.get("tracker_executed")
                    if type(flag) is bool:
                        tracked += int(flag)
                        flags += 1
                    self.timing_pair(samples, t, "c1_processing_ms", "c1_round_trip_ms",
                                     diagnostics.get("processing_ns"), diagnostics.get("round_trip_ns"), 1e-6)
        self.supplement["c1_tracker"] = dict(calls=tracked, known=flags, frames=len(self.rows))
        self.supplement["planner_guard_frames_without_request"] = guards
        for key, (role, title) in SERVICE_SEGMENTS.items():
            values = samples[key]
            expected = len(self.rows) - (guards if role == "planning" else 0)
            complete = self.enabled and len(values) == expected and expected > 0
            measured = _elapsed(values) if values else {}
            self.supplement[key] = dict(samples=len(values), frames=len(self.rows),
                expected=expected, complete=complete,
                **{name: value for name, (value, _) in measured.items()})
            for what in ("mean", "p95", "p99", "max"):
                v, at = measured[what] if complete else (None, None)
                method = title + "，同门限分段诊断，采样点与 P1 协调器不同"
                self.put(key+"."+what, method, v, at, len(values), reference=role+"."+what,
                         missing="实录、分段耗时或有效回执不全，未计入保护接管期间的未发请求")

    @staticmethod
    def timing_pair(samples, t, inside, outside, processing, roundtrip, factor):
        if _number(processing) and _number(roundtrip) and processing > roundtrip:
            return  # the nested monotonic interval cannot exceed the caller's
        for key, value in ((inside, processing), (outside, roundtrip)):
            if _number(value) and value > 0:
                samples[key].append((factor*value, t))

    def _deadline_flags(self, diagnostics, run, counts):
        # Only a replay of actual artifacts can supply independent flags.
        # No caller can substitute a list of booleans or cached report here.
        from P2.tests.assessment.deadline_audit import verify
        modules = {self.manifest[k]["id"] for k in ("version", "control")}
        members = [r for sample in diagnostics or []
                   for r in (_get(sample,"value","packet","moduleStatus") or [])
                   if str(r.get("name", "")).removeprefix("Ego_001-") in modules and not r.get("feedback")]
        present = [r["timeout"] for r in members if "timeout" in r]
        full = len(present) == len(members) == 2*len(self.rows) and all(type(x) is bool for x in present)
        native = "complete" if full else "partial" if present else "absent"
        info = self.supplement["deadline_evidence"] = dict(native_flags=native,verified=False)
        try:
            if run.manifest != self.manifest or not counts:
                raise ValueError("批内原生调度、唯一注册或实录身份缺证")
            if native == "partial":
                raise ValueError("原生超时字段不全或异常，不混入独立回执")
            proof = verify(run, self.rows, diagnostics, counts)
        except ValueError as exc:
            info["error"] = str(exc)
            return {}
        info.update(verified=True, summary=proof["summary"])
        return proof["flags"] if native == "absent" else {}

    def performance(self, diagnostics, deadline_run=None, counts=None):
        resources = [row.get("resources") or {} for row in self.rows]
        cpu = [None]
        for a, b in zip(resources, resources[1:]):
            value = None
            if all(_number(row.get(k)) for row in (a, b) for k in ("wall_ns", "cpu_ns")):
                wall = b["wall_ns"] - a["wall_ns"]
                elapsed = b["cpu_ns"] - a["cpu_ns"]
                if wall > 0 and elapsed >= 0:
                    value = 100. * elapsed / wall
            cpu.append(value)
        self.peak("cpu_pct", cpu, "规划 SDK 进程 CPU 时间增量除以单调墙钟增量，单核 100%",
                  skip_first=True, na="只有一帧，无相邻采样" if len(self.rows) < 2 else "")
        self.peak("rss_mib", [r.get("rss_mib") for r in resources], "规划 SDK 进程常驻内存峰值")
        sdk_times = [row.get("sdk_ms") for row in self.rows]
        names = {role: _get(self.manifest, key, "id")
                 for role, key in (("planning", "version"), ("control", "control"))}
        by_time = defaultdict(lambda: defaultdict(list))
        skip_last_control = False
        stamps = []
        for sample in diagnostics or []:
            packet = _get(sample, "value", "packet") or {}
            rows = packet.get("moduleStatus") or []
            stamp = sample.get("sim_ms")
            stamps.append(stamp)
            final = stamp == sdk_times[-1]
            packet_ok = (sample.get("source", "coordinator") == "coordinator" and
                         sample.get("sample_ms", stamp) == stamp and not sample.get("gaps") and
                         sample.get("quality") != "missing" and
                         _get(packet, "stepMessage", "timestamp") == stamp and
                         packet.get("ec") == (900 if final else 0))
            end = (final and packet_ok and
                   any(r.get("name") in (names["planning"], "Ego_001-"+str(names["planning"])) and
                       r.get("ec") == 1 and not r.get("feedback") for r in rows))
            scheduled = set()
            for r in rows:
                if r.get("feedback"):
                    continue
                for role, module in names.items():
                    if not module or r.get("name") not in (module, "Ego_001-"+module):
                        continue
                    scheduled.add(role)
                    elapsed = r.get("elapsedTime")
                    valid = (packet_ok and (not final or end) and
                             r.get("ec") == int(role == "planning" and final))
                    by_time[stamp][role].append((elapsed if valid else None,
                                                 r.get("timeout") if valid else None))
            if end and "control" not in scheduled:
                skip_last_control = True
        clock_ok = (stamps == sdk_times and all(map(_number, sdk_times)) and
                    all(b-a == STEP for a, b in zip(sdk_times, sdk_times[1:])))
        independent = (self._deadline_flags(diagnostics, deadline_run, counts)
                       if deadline_run is not None else {})
        for role in names:
            n = len(self.rows) - int(role == "control" and skip_last_control)
            samples, flags = [], []
            if clock_ok:
                for i, t in enumerate(sdk_times[:n]):
                    entries = by_time[t][role]
                    if len(entries) != 1:
                        continue
                    value, timeout = entries[0]
                    if _number(value) and value >= 0.:
                        samples.append((value, self.times[i]))
                    if type(timeout) is bool:
                        flags.append((timeout, self.times[i]))
            no_step = "" if n else "协调器未调度该模块"
            result = _elapsed(samples) if samples and len(samples) == n else {}
            for what in ("mean", "max", "p95", "p99"):
                v, t = result.get(what, (None, None))
                label = ("控制 SDK 回调，未计入 C1 服务实耗" if role == "control" else
                         "规划 SDK 回调，含规划与 C1 往返和录制")
                method = "协调器 elapsedTime，" + label + "，" + ("算术平均" if what == "mean" else "升序最近秩")
                if what == "mean" and v is not None:
                    t = self.times[-1]
                self.put(role+"."+what, method, v, t, len(samples), na=no_step,
                         missing="调度时钟或模块明细缺失、重复或异常")
            method = "明确超时周期数除以调度周期数，禁止由慢步推断超时"
            if (role in independent and not flags and clock_ok and
                    len(independent[role]) == len(samples) == n == len(self.rows)):
                flags = list(zip(independent[role], self.times))
                method = ("原生包无逐步标志。逐周期独立 Linux timerfd 回执，"
                          "SDK 50 ms 与同步通信 60000 ms 双层全覆盖，超时周期数除以实调周期数")
            failures = [t for flag, t in flags if flag]
            # A complete stream of native False values must not rescue a
            # failed or contradictory independent witness on a timed release.
            checked = deadline_run is None or self.supplement["deadline_evidence"]["verified"]
            rate = (100.*len(failures)/n if n and len(flags) == n and (checked or failures) else None)
            self.put(role+".timeout", method, rate,
                     failures[0] if failures else self.times[-1], len(flags), na=no_step,
                     missing="缺少完整的逐周期明确超时标记" if checked else "两模块时限证据不完整或冲突")
            if deadline_run is not None and failures and rate is None:
                # A positive native signal violates the zero threshold even
                # when the exact percentage cannot be reconstructed.
                self.metrics[role+".timeout"].update(
                    verdict="失败",reason="已记录原生超时，完整超时率缺证")
        self.supplement["scope"] = (
            "SDK 规划回调含新接口往返与录制。控制回调不含独立 C1 服务计算，另列服务处理和往返时间。"
            "CPU、内存只计规划 SDK 进程。故障保护事件与协调器超时率分开。"
            "服务分段仅按同一数值门槛诊断，采样点与 P1 不同。部分实测摘要不判通过。")

    def result(self, diagnostics, deadline_run=None, counts=None):
        if self.enabled:
            self.events_and_motion()
            self.safety()
            self.decisions()
            self.smoothness()
            self.performance(diagnostics, deadline_run, counts)
        else:
            for key in self.rules["metrics"]:
                self.put(key, "尚未复算", missing="场景标识、完整录制或连续 50 ms 帧证据不足")
            # Retain directly observed violations in an incomplete recording as
            # lower bounds, never elevate an incomplete stream to safe.
            self.clearance(incomplete=True)
            for key, bad in (("collision", lambda f: f.get("collision") is True or
                              (_number(f.get("clearance")) and f["clearance"] <= 0.)),
                             ("boundary", lambda f: _number(f.get("road_margin")) and f["road_margin"] < 0)):
                if any(bad(f) for f in self.rows):
                    self.episodes(key, [True if bad(f) else None for f in self.rows], "已观测违规区间下界")
        self.service()

        def selected(verdict, source):
            return [k for k, m in source.items() if m["verdict"] == verdict]
        return dict(rules_version=self.rules["version"], rules_sha256=RULES_SHA,
                    case_id=self.case, frame_count=len(self.rows), continuous=self.continuous,
                    metrics=self.metrics, events=self.events, motion=self.motion,
                    supplementary=self.supplement, failed_metrics=selected("失败", self.metrics),
                    missing_metrics=selected("缺证", self.metrics),
                    not_applicable=selected("不适用", self.metrics),
                    service_metrics=self.service_metrics,
                    failed_service_metrics=selected("失败", self.service_metrics),
                    missing_service_metrics=selected("缺证", self.service_metrics))


def evaluate(frames, manifest, diagnostics=None, *, deadline_run=None, counts=None):
    """Recompute 33 Q28 metrics. The input frames and manifest are not modified."""
    rows = [f if isinstance(f, dict) else {} for f in frames]
    return _Report(rows, manifest).result(diagnostics, deadline_run, counts)
