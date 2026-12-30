"""Read-only, post-capture checks for the isolated T100 P2 SDK/ROS path.

No controller, planner, ROS, simulator or P1 runtime is imported. Call audit(run,
list(run.frames())) using S/venv with S/vendor/tad-python-sdk-1.0.0 on PYTHONPATH.
The archive records published payloads, not independent subscriber acknowledgments.
"""
from base64 import b64decode
from collections import Counter
from hashlib import sha256
import json
import math
import re
import struct

STEP = 50
MISSING, UNSAFE, MISMATCH = "缺证", "安全违规", "不符"
WHEELBASE, MAX_ANGLE = 1.1989967077011539, math.radians(25)
PROFILE = "S/T100/map-ENU/rear-axle/Ackermann/forward/metres-radians-ms"
# Frozen C1.0.0 identity including tracker, YAML and effective parameters.
C1_DIGEST = "e9b11b855e2f70ffc80acacf1d8b4bcf7c6067b286c74d702cffb5145d099c47"
# Single T100, SDK v1.0.0 rear-axle measurement bytes, independent of the scene.
T100_DIGEST = "009e0009b7cfe098869279ffdb6c29a2e75503e6d128307b5ed517d952b02d3e"
INPUT_ERRORS = (KeyError, TypeError, IndexError, ValueError, ArithmeticError, AttributeError, OSError)


def _digest(obj, ascii_only=False):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=ascii_only,
                     allow_nan=False).encode()
    return sha256(raw).hexdigest()


def _read(path):
    return json.loads(path.read_bytes())


def _number(v):
    return type(v) in (int, float) and math.isfinite(v)


def _near(actual, expected, tolerance=1e-8):
    return _number(actual) and _number(expected) and abs(actual - expected) <= tolerance


def _same(values, **expected):
    return all(k in values and type(values[k]) is type(v) and values[k] == v
               for k, v in expected.items())


# The release manifest binds wire selection to the sender and generated schema.
# V1 is read-only. Never infer a version from the reply being audited.
_WIRE_SCHEMAS = {
    "p2-simulation-v1": (1, {
        "CMakeLists.txt": "c43a4f7b12d83b049b41a3c13b7f9bda5c0f94725840c1b0c3747cc54d9cbdf4",
        "srv/StepV1.srv": "783f500e4e2d767fb666237333b8f2b3f331e33666eb61f81b2b1d339bd4cab3",
        "msg/Trajectory.msg": "9017f77e312b5310d267d68b5caeb76d5674df984f58d1e80f196c5691499ad7",
        "msg/Point.msg": "e676932707c58bd98a5a1d197475331b42c1b51c7a06166a15a75c5dc354e1ea",
    }),
    "p2-simulation-v3": (3, {
        "msg/StopView.msg": "b3694baf19c1101b75083e14ce5d4bed0db3937291ba8716495b30c98bb6ddf3",
        "srv/StepV3.srv": "28114069d1bd3596287dd67a1c124c18c604a9914facfe67c30346275ed1a005",
        "CMakeLists.txt": "06f86114fa3da6a840440c3daf3dd5b2523c8bbdc58f0e32e803ef6d63783eea",
        "msg/TrajectoryColumns.msg": "4dbe3ee152c9a18c88ff87f5e5ca08b4396a027e779e6ddbe5debf967f9d0d57",
    }),
    "p2-simulation-v2": (2, {
        "CMakeLists.txt": "3d94f48ab9550900e0bbc4135f7becb1b0536bd07c0e76ec48409ecd083626a0",
        "srv/StepV2.srv": "37b52592a48497744a884075e00724b861561dc105986862157b48f8de796354",
        "msg/TrajectoryColumns.msg": "4dbe3ee152c9a18c88ff87f5e5ca08b4396a027e779e6ddbe5debf967f9d0d57",
    }),
}


def _wire_version(versions):
    interface = versions["planning"]["interface"]
    if interface not in _WIRE_SCHEMAS:
        raise ValueError("未知的控制传输版本")
    version, schema = _WIRE_SCHEMAS[interface]
    sources = versions["sources"]
    if (_digest(sources) != versions["planning"]["source_sha256"]
            or not all(sources.get("adapters/ros2/" + k) == h for k, h in schema.items())):
        raise ValueError("冻结的传输版本与接口文件摘要不符")
    return version


def _wire_confirmed(wire, z, trajectory):
    if wire == 1:
        return not any(k in z for k in ("wire_version", "trajectory_layout",
                                        "trajectory_points", "trajectory_columns_sha256"))
    points = trajectory["points"] if trajectory else []
    digest = sha256()
    for field in ("x", "y", "yaw", "speed"):
        values = (pt[field] if field == "speed" else pt["pose"][field] for pt in points)
        digest.update(struct.pack(f"<{len(points)}d", *values))
    return wire in (2, 3) and _same(z, wire_version=wire, trajectory_layout="xy_yaw_speed_columns_f64",
                                trajectory_points=len(points), trajectory_columns_sha256=digest.hexdigest())


def _braked(command):
    return all(_near(command[k], value, 0) for k, value in
               (("throttle", 0), ("brake", 1), ("steer", 0)))


def _kinematics(previous, command):
    """Integrate a clamped linear speed ramp, then the rear axle's circular arc."""
    v0 = previous["speed"]
    throttle, brake, steering = (command[k] for k in ("throttle", "brake", "steer"))
    accel = -3 * brake if brake else 3 * throttle if throttle else -.15
    dt = STEP / 1000
    speed = min(3., max(0., v0 + dt * accel))
    ramp = (speed - v0) / accel
    length = dt * speed + ramp * (v0 - speed) / 2
    curvature = -math.tan(steering * MAX_ANGLE) / WHEELBASE
    angle = length * curvature
    yaw = previous["yaw"] + angle
    chord = length if not angle else 2 * math.sin(angle / 2) / curvature
    measured = (speed - v0) / dt
    return dict(x=previous["x"] + chord * math.cos(yaw - angle / 2),
                y=previous["y"] + chord * math.sin(yaw - angle / 2),
                yaw=math.remainder(yaw, math.tau), speed=speed,
                acceleration=measured, jerk=(measured - previous["acceleration"]) / dt,
                yaw_rate=speed * curvature, steer_deg=steering * 25)


class _Native:
    def __init__(self, projection):
        from location_pb2 import Location
        from trajectory_pb2 import Trajectory
        from google.protobuf.message import DecodeError
        from pyproj import Geod, Transformer
        self.location, self.trajectory, self.decode_error = Location, Trajectory, DecodeError
        self.project = Transformer.from_crs(projection, "EPSG:4326", always_xy=True).transform
        self.bearing = Geod(ellps="WGS84").inv

    def verify(self, f, check):
        msgs = f["native_messages"]
        x, y, theta = f["x"], f["y"], f["yaw"]
        lon, lat = self.project(x, y, errcheck=True)
        ahead = self.project(x + math.cos(theta), y + math.sin(theta), errcheck=True)
        azimuth = self.bearing(lon, lat, *ahead)[0]
        yaw = math.remainder(math.radians(90 - azimuth), math.tau)
        location = self.location(t=f["sdk_ms"] / 1000)
        location.position.x, location.position.y, location.rpy.z = lon, lat, yaw
        location.angular.z = f["yaw_rate"]
        for vector, value in ((location.velocity, f["speed"]), (location.acceleration, f["acceleration"])):
            vector.x, vector.y = value * math.cos(yaw), value * math.sin(yaw)
        check(_near(f["location_enu_yaw"], yaw), "LOCATION 航向与地图实测不符")
        trajectory = self.trajectory()
        if f["trajectory"]:
            lons, lats = self.project(*zip(*f["trajectory"]), errcheck=True)
            for u, v in zip(lons, lats):
                trajectory.point.add(x=u, y=v)
        for key, expected in (("LOCATION", location), ("TRAJECTORY", trajectory)):
            try:
                raw = b64decode(msgs[key], validate=True)
                actual = type(expected).FromString(raw)
            except (KeyError, TypeError, ValueError, self.decode_error):
                check(False, key + " 原始载荷缺失或无法解码", MISSING)
            else:
                check(actual == expected, key + " 原始载荷与实测或轨迹不符")


class _Audit:
    def __init__(self):
        self.ms = None
        self.issues = []
        self.counts = Counter()
        self.planner = self.first = self.guard = self.stationary = None
        self.last_permission = self.last_reply = self.last_pose = None
        self.terminal = self.proven_stop = self.proven_goal = False
        self.native = None
        self.control_failure = self.control_fault = ""
        self.guard_reason = self.guard_fault = None
        self.installation = None
        self.speed_proof = None
        self.follow_route = self.condition = None

    def check(self, ok, reason, kind=MISMATCH):
        if not ok:
            self.issues.append(dict(ms=self.ms, kind=kind, reason=reason))
        return ok

    def setup(self, run, n):
        m, path = run.manifest, run.path
        token = run.run_id
        if not re.fullmatch("[0-9a-f]{32}", token) or token != path.name:
            raise ValueError("无效 SDK 运行编号")
        self.context = m["p2_context"]
        self.controller = m["binding"]["control"]["identity"]
        self.goal = m["snapshot"]["goal_pose"]
        self.via=self.via_ms=None
        self.condition=c=m["condition"]
        self.rebinding=False
        if c.get("clause")=="Q23.5" and c.get("positions",{}).get("via"):
            self.via=c["positions"]["via"]["pose"]
        check = self.check
        check(run.status == "complete" and not run.sdk_error and n > 0 and
              _same(m, schema=2, request_id=token, run_id=token, status="complete", record=True,
                    step_ms=STEP, plan_valid_ms=100, frame_count=n, last_ms=(n-1)*STEP)
              and _same(self.context, ego="Ego_001", task=token), "未完成录制或清单与帧数不符", MISSING)
        root = path.parents[1]
        session = root / "sessions" / token
        freeze = _read(root / "freeze.json")
        self.wire = _wire_version(freeze["versions"])
        suffix = _digest(self.context, True)[:32]
        self.service = f"/p2/simulation/v{self.wire}/run_{suffix}/control"
        vehicle = freeze["vehicle"]
        self.stop_audit = self.previous_lease = self.loss = None
        # V1/V2 used a larger planner wait. Use the recorded budget, not today's value.
        budget = freeze.get("budgets_ms", {}).get("planner_wait")
        self.wait_us = budget * 1000 if type(budget) is int and 0 < budget <= 500 else None
        if self.wire == 3:
            from .stop_audit import StopAudit
            self.stop_audit = StopAudit(m["condition"], vehicle, self.context)
            self.loss = self.stop_audit.loss
            check(self.wait_us == 32000, "规划内部时限有变化", MISSING)
        original = _digest(self.controller) == C1_DIGEST
        if "module_profile" in c or str(c.get("supplement","")).startswith("S-module-v1-") or "engineering_edit" in self.controller:
            from .edited import verified_control, check_archive
            check_archive(c, freeze, C1_DIGEST)
            from .editor_origin import verify as verify_origin
            verify_origin(freeze, root.name, token, m)
            original = verified_control(c, freeze["versions"], self.controller, C1_DIGEST)
        check(original and
              _same(vehicle, wheelbase=WHEELBASE, brake_mps2=3., max_speed=3., steer_limit_rad=MAX_ANGLE)
              and freeze["step_ms"] == STEP, "冻结 C1.0.0 或 T100 物理参数不符")
        members = _read(path / "sdk-members.json")
        sidecar, = (session / "data/scenario/scene").glob("*.t100.json")
        inputs = _read(sidecar)
        if "module_profile" in c:
            from .editor_origin import verify_reset
            verify_reset(m, inputs)
        check(all(m[k] == v for k, v in inputs.items()) and
              _same(inputs, request_id=token, p2_context=self.context, step_ms=STEP),
              "SDK 接收的输入与运行清单不符")
        self.pids = {}
        for role, registration, name in (("planning", "P2Product_Planning", "version"),
                                         ("control", "C1Product_Control", "control")):
            entry = members[role]
            identity = m["binding"][role]["identity"]
            pid = self.pids[role] = entry["pid"]
            check(type(pid) is int and pid > 0 and entry == _read(session / (role + "-reset.json"))
                  and _same(entry, token=token, role=role, scheme_id=m["scheme_id"],
                            registration=registration, identity=identity, manifest_digest=_digest(inputs))
                  and m[name] == dict(identity, id=registration) and identity == freeze["versions"][role],
                  role + " SDK 注册、进程、版本或 Reset 输入不符")
        check(self.pids["planning"] != self.pids["control"], "规划和控制 SDK 进程未隔离")
        versions = freeze["versions"]
        if ("deployment" in versions or "deployment" in m or "deployment" in inputs
                or "adapters/simulation/p2_product/deployment.py" in versions.get("sources", {})):
            from .deployment import read_archive
            try:
                route = _read(path / "route.json")
                self.installation = read_archive(m, versions, members, route)
                self.follow_route = route.get('reply')
                from .drive_channel import PROTOCOL, bound as drive_bound, selected as drive_selected
                from .restart_bound import bound as restart_bound, selected as restart_selected
                if restart_selected(c) or c.get('clause')=='Q22.15':
                    check(restart_bound(c) and 'actor_drive' not in route['request'] and
                          'actor_drive' not in self.follow_route, '重启工况未绑定或混入故障来源',MISSING)
                if drive_selected(c):
                    check(drive_bound(c) and route['request']['actor_drive']==PROTOCOL and
                          self.follow_route['actor_drive']==PROTOCOL,
                          '缺少本次故障车诊断通道重置请求或原生确认',MISSING)
                if c.get('speed_exercise'):
                    from .speed_exercise import Proof, enabled
                    from .cases import verify
                    verify(c)
                    enabled(c,freeze['acceptance'],freeze.get('interactive'),len(freeze['cases']))
                    setup=route['reply']
                    self.speed_proof=Proof(c,self.installation[0],setup['lp_instance'])
                    check(setup['lp_process_observed']==self.speed_proof.witness and
                          self.speed_proof.worker['pid'] not in self.pids.values(),
                          'LP 进程身份或 Reset 回读不符', UNSAFE)
                check(inputs["deployment"] == m["deployment"], "Reset 的插件配置与实录不一致", UNSAFE)
            except INPUT_ERRORS as exc:
                check(False,"运行组合身份或实际载入证据无效 "+str(exc), MISSING)
        sdk = _read(path / "sdk-execution.json")
        stop = _read(session / "control-stop.json")
        summary = _read(path / "audit.json")
        self.first = sdk["first_sdk_ms"]
        timing = dict(first_sdk_ms=self.first, last_sdk_ms=self.first+(n-1)*STEP, steps=n)
        check(type(self.first) is int and self.first >= 0 and
              _same(sdk, sdk="v1.0.0", task_start_ms=0, **timing), "规划 SDK 调度步数或时间不符")
        check(_same(stop, pid=self.pids["control"], service_error=None, ros_requests=n, **timing)
              and summary["control_sdk"] == stop, "控制 SDK 步数、时钟、ROS 请求数或服务退出不符")
        check(_same(summary, status="complete", frames=n, outcome=m["outcome"])
              and summary["audit"]["status"] == "verified", "原始归档完整性或终态缺少核验", MISSING)
        reset = sdk["native_reset"]
        self.start = reset["start"]
        geometry = reset["measured_geometry"]
        measurement, = reset["vehicle_measurements"]
        check(sha256(bytes.fromhex(measurement["protobuf_hex"])).hexdigest() == T100_DIGEST
              and geometry == dict(m["snapshot"]["ego_geometry"], axle=dict(wheelbase=WHEELBASE))
              and reset["loaded_inputs"] == m["loaded_inputs"]
              and math.dist(self.start, m["snapshot"]["start_pose"]) <= .03
              and math.dist(reset["goal_xy"], self.goal[:2]) <= .03, "SDK 实收车型、场景或起终点不符")
        try:
            self.native = _Native(m["snapshot"]["projection"])
        except (ImportError, RuntimeError, ValueError, TypeError):
            check(False, "缺少可用的 SDK protobuf、pyproj 或投影", MISSING)

    def header(self, h, source):
        allowed=(STEP,100) if source=="lp" else (100,)
        return (type(h.get("expires_ms")) is int and h["expires_ms"]-self.ms in allowed
                and _same(h,context=self.context,source=source,instance=self.context["task"],
                          sequence=self.ms//STEP+1,stamp_ms=self.ms,version=1))

    def motion(self, f):
        check = self.check
        applied, prev = f["control"], self.last_pose
        if not prev:
            expected = dict(source_ms=None, accepted=False, throttle=0., brake=1., steer=0.,
                            reason="initial_idle")
            x, y, yaw = self.start
            state = dict(x=x, y=y, yaw=yaw, speed=0., acceleration=0., yaw_rate=0., steer_deg=0.)
            check(f["jerk"] is None, "首帧不应有 Jerk")
        else:
            last = self.last_reply
            confirmed = bool(last and last.get("receipt") and last["receipt"]["accepted"] is True)
            if self.loss and self.loss.applied:
                expected = self.loss.applied
            elif confirmed:
                expected = dict(source_ms=self.ms-STEP, accepted=True, **{k: last[k] for k in
                                ("throttle", "steer", "brake", "reason")})
            else:
                expected = dict(source_ms=self.ms-STEP, accepted=False, throttle=0., brake=1.,
                                steer=0., reason=prev["p2"]["protection"])
            state = _kinematics(prev, applied)
            self.counts["applied_pairs"] += 1
        check(_same(applied, **expected), "实收命令与下一拍施加的来源、时刻或数值不符", UNSAFE)
        check(all(_near(f[k], v) for k, v in state.items()), "T100 实测与独立运动学复算不符")
        if not expected["throttle"] and expected["brake"] == 1:
            check(_braked(applied) and (not prev or f["speed"] <= prev["speed"] + 1e-9),
                  "制动未施加或制动后加速", UNSAFE)

    def authorize(self, p, d, u):
        check = self.check
        phase, move, grant = u["phase"], u["move"], u["grant"]
        check(u["context"] == self.context and type(grant) is int and grant > 0
              and phase in ("preparing", "running", "stopping", "held", "cancelling", "cancelled",
                            "fault", "arrived", "rejected") and move is (phase == "running"),
              "权限身份、阶段或代次非法", UNSAFE)
        prior = self.last_permission
        if prior:
            old = prior["phase"]
            renewal = old != phase and not (old, phase) in (("stopping", "held"),
                                                           ("cancelling", "cancelled"))
            renewal |= bool(self.control_failure and self.guard is None)
            check(grant == prior["grant"] + int(renewal), "授权代次未按撤销或恢复更新", UNSAFE)
            if move:
                launch = (self.ms == (250 if self.loss else STEP) and old == "preparing" and prior["grant"] == 1
                          and prior["reason"] == "waiting_for_control" and u["reason"] == "route_activated"
                          and self.last_pose["speed"] == p["input"]["ego"]["speed"] == 0.
                          and _same(self.last_reply["receipt"], accepted=True, grant=1)
                          and _braked(self.last_reply) and d["product"]["commit"] == 1
                          and d["product"]["navigation"] == "navigating")
                handoff = (old == "preparing" and prior["reason"] == "route_rebind"
                           and self.last_pose.get("route_transition") and self.proven_stop
                           and u["reason"] == "route_activated" and d["product"]["navigation"] == "navigating"
                           and d["product"]["commit"] == self.last_pose["p2"]["decision"]["product"]["commit"]
                           and self.last_pose["speed"] == p["input"]["ego"]["speed"] == 0.
                           and _braked(self.last_reply) and _same(self.last_reply["receipt"], accepted=True,
                                                               stopped=True,grant=prior["grant"]))
                check(not self.terminal and (launch or handoff or old == "running" or old == "held" and self.proven_stop)
                      and not self.proven_goal, "未证实暂停停稳就恢复或终态后又获授权", UNSAFE)
            if phase in ("held", "cancelled", "arrived"):
                check(self.proven_stop and (phase != "arrived" or self.proven_goal),
                      "未获得上一拍有效实测回执就宣告已停或到达", UNSAFE)
        else:
            first_guard = d.get("origin") == "independent_guard" and phase == "fault" and grant == 2
            starting = (phase == "preparing" and self.ms == 0 and grant == 1 and not move
                        and p["input"]["ego"]["speed"] == 0. and d["trajectory"] is None
                        and d["product"]["navigation"] == "committed_waiting_for_control"
                        and d["product"]["commit"] == 1 and u["reason"] == "waiting_for_control")
            check(first_guard or starting or phase == "rejected" and grant == 1,
                  "首帧未撤权等待 C1，或初始权限代次不符", UNSAFE)
        preflight = bool(self.loss and self.ms in (50,100,150,200) and prior and
                         prior["phase"] == "preparing" and grant == 1 and
                         u["reason"] == "waiting_for_control" and not move and
                         p["input"]["scene"].get("dispatch_inhibited") is True)
        check(phase != "preparing" or (not prior and self.ms == 0) or preflight or self.rebinding, "重复启动复用准备态", UNSAFE)
        self.terminal |= phase in ("cancelling", "cancelled", "fault", "arrived", "rejected")
        reply = p["control"]
        receipt = reply.get("receipt")
        denied = (not receipt or receipt.get("accepted") is not True)
        rejection = ("missing_control_receipt" if not receipt else
                     "control_rejected:" + str(reply.get("reason"))) if denied else ""
        if d.get("origin") == "independent_guard":
            fault = p["fault"] or {}
            if self.guard is None:
                self.guard = self.ms
                self.guard_reason = self.control_failure or u["reason"]
                self.guard_fault = _digest(fault)
            reason = self.guard_reason
            check(phase == "fault" and not move and u["reason"] == reason
                  and p["protection"] == (rejection or reason)
                  and set(d) == {"origin", "permission", "trajectory"} and d["trajectory"] is None,
                  "独立保护时刻或原因不符，或冒充规划输出", UNSAFE)
            if reason in ("planner_timeout", "planner_exit", "planner_invalid"):
                injected = "at_ms" in fault
                check(_same(fault, observed=reason, observed_ms=self.guard)
                      and bool(fault.get("detail")) and fault.get("pid", self.planner) == self.planner
                      and (not injected or (reason != "planner_invalid" and
                           _same(fault, pid=self.planner, kind=reason, at_ms=self.guard))),
                      "独立保护未匹配实际的规划故障", UNSAFE)
                check(_digest(fault) == self.guard_fault, "独立保护故障证据跨帧变化", MISSING)
                if not injected and self.ms == self.guard:
                    check(False, "发生未预置的规划故障 " + reason)
                elif injected and self.ms == self.guard:
                    elapsed = fault.get("elapsed_us")
                    measured = self.wait_us is not None and _number(elapsed) and elapsed > 0
                    check(measured, "独立保护计时或冻结预算缺失", MISSING)
                    if reason == "planner_timeout":
                        check(fault.get("detail") in ("planner_wait", "planner_budget", "planner_write")
                              and "exit_code" not in fault, "独立保护超时原因不符", MISSING)
                        if measured:
                            check(self.wait_us <= elapsed <= 500000, "独立保护超时时刻超出窗口")
                    elif reason == "planner_exit":
                        check(_same(fault, detail="module_exit", exit_code=0),
                              "独立保护退出原因或退出码不符", MISSING)
                        if measured:
                            check(elapsed <= self.wait_us, "独立保护退出超过冻结等待上限")
            else:
                check(self.control_failure and self.control_failure == reason,
                      "独立保护缺少上一拍控制失败依据", UNSAFE)
                self.counts["control_guard_frames"] += 1
            self.counts["guard_frames"] += 1
        else:
            check(self.guard is None and not self.control_failure,
                  "保护后继续冒用正常决策", UNSAFE)
            check(p["protection"] == rejection and _same(d, version=1, now_ms=self.ms)
                  and 0 < d["roundtrip_us"] <= 200000, "无正常规划回包或保护原因不符")
            if self.wire == 3:
                check(d["roundtrip_us"] <= self.wait_us, "内部规划等待已超限", UNSAFE)
            self.counts["planner_frames"] += 1
        if rejection and not self.control_failure:
            self.control_failure = rejection
            self.control_fault = str(reply["reason"]) if receipt else ""

    def trajectory(self, f, d, u):
        check = self.check
        t = d["trajectory"]
        points = [] if t is None else t["points"]
        check((t is not None) == u["move"], "撤权后仍有轨迹或授权时无轨迹", UNSAFE)
        check(_same(f, plan_ms=self.ms if points else None, plan_valid=bool(points),
                    plan_status="valid" if points else "missing")
              and f["trajectory"] == [[pt["pose"]["x"], pt["pose"]["y"]] for pt in points],
              "SDK 轨迹与规划输出或实际时刻不符")
        if t is not None:
            check(d["validation"]["ok"] is True and self.header(t["header"], "lp")
                  and _same(t, grant=u["grant"])
                  and t["behavior"] in ("follow", "avoid_left", "avoid_right", "stop"),
                  "LP 轨迹的校验、时效或授权失配", UNSAFE)
            check(2 <= len(points) <= 4096 and all(
                _number(pt["speed"]) and 0 <= pt["speed"] <= 3 and
                all(_number(pt["pose"][k]) for k in ("x", "y", "yaw")) for pt in points),
                "轨迹点缺失或无效", UNSAFE)
            if t["behavior"] == "stop":
                check(t["reason"] and all(pt["speed"] == 0 for pt in points),
                      "停车轨迹含移动速度或无原因", UNSAFE)

    def feedback(self, f, control, u, t):
        check = self.check
        receipt, z = control.get("receipt"), control.get("diagnostics") or {}
        if "engineering_edit" in self.controller:
            check(_digest(z.get("tracker_parameters")) == _digest(self.controller["effective_parameters"]),
                  "C1 当前跟踪器参数缺证或偏离已保存配置", UNSAFE)
        seq = self.ms // STEP + 1
        grant, phase = u["grant"], u["phase"]
        if not receipt or receipt.get("accepted") is not True:
            check(False, "无控制反馈或仅有边界制动" if not receipt else "C1 拒绝执行",
                  MISSING if not receipt else MISMATCH)
            check(_braked(control) and not (receipt or {}).get("at_goal"),
                  "未确认控制即移动或宣告到达", UNSAFE)
            if receipt:
                check(self.header(receipt["header"], "c1") and _same(receipt, grant=grant, accepted=False)
                      and _wire_confirmed(self.wire, z, t) and control["state"] == "rejected"
                      and _same(z, service=self.service, controller_pid=self.pids["control"],
                                request_seq=seq, controller=self.controller, ros_domain=156),
                      "拒绝回执身份、时刻、授权或实收列异常", UNSAFE)
            if self.wire == 3:
                self.previous_lease = z.get("lease_receive_s")
            self.counts["unconfirmed_frames"] += 1
            # A refusal may occur after C1 has actually measured this tick.
            # Verify measurement continuity independently. Never treat the
            # refused command as an acknowledgement of stopping or arrival.
            if (receipt and _same(z, measurement_stamp_ms=self.ms, measurement_sequence=seq)
                    and _near(z.get("speed_mps"),f["speed"]) and abs(f["speed"])<=.005):
                since=self.ms if self.stationary is None else self.stationary
                duration=self.ms-since
                if check(_same(z, stationary_ms=duration) and
                         _same(receipt, stopped=duration>=1000, at_goal=False),
                         "未接受命令时的实测停稳时长无法复算", MISSING):
                    self.stationary=since
                else:
                    self.stationary=None
            else:
                self.stationary = None
            return False, False
        check(self.header(receipt["header"], "c1") and _same(receipt, grant=grant),
              "C1 回执身份、时刻、序号或代次失配", UNSAFE)
        check(_same(z, origin="c1_simulation_adapter", profile=PROFILE, adapter_version=1,
                    controller=self.controller, controller_pid=self.pids["control"], ros_domain=156,
                    service=self.service, request_seq=seq, fault=self.control_fault)
              and 0 < z["processing_ns"] <= z["round_trip_ns"] <= 200000000,
              "控制服务、时限、请求号或独立 C1 进程不符")
        check(_wire_confirmed(self.wire, z, t), "实收轨迹列摘要或控制版本不符", UNSAFE)
        if self.wire == 3:
            receive, gap = z["lease_receive_s"], z["lease_gap_s"]
            check(_number(receive) and receive > 0 and
                  (gap is None if self.previous_lease is None else
                   _number(gap) and gap > 0 and gap == receive - self.previous_lease),
                  "缺少控制接收时序或间隔无法复算", MISSING)
            if gap is not None and (u["move"] or (z.get("stop") or {}).get("mode") == "controlled"):
                check(_number(gap) and 0 < gap < .5, "墙钟授权已经失效", UNSAFE)
            self.previous_lease = receive
        self.counts["accepted_frames"] += 1
        self.counts["authorized_frames"] += int(u["move"])
        check(_same(z, lease_received=True, lease_enabled=u["move"], lease_reason="accepted",
                    lease_closed=self.terminal and self.counts["authorized_frames"] > 0,
                    authority_phase=phase, authority_reason=u["reason"]),
              "C1 租约或授权记录不符", UNSAFE)
        if abs(f["speed"]) > .005:
            self.stationary = None
        elif self.stationary is None:
            self.stationary = self.ms
        duration = 0 if self.stationary is None else self.ms - self.stationary
        stopped = duration >= 1000
        if self.via is not None and self.via_ms is None:
            if (math.hypot(self.via[0]-f["x"],self.via[1]-f["y"])<=.12 and
                    abs(math.remainder(self.via[2]-f["yaw"],math.tau))<=math.radians(8)):
                self.via_ms=self.ms
        pending=self.via is not None and self.via_ms is None
        if self.via is not None:
            check(_same(z,active_destination="via" if pending else "goal",waypoint_passed_ms=self.via_ms),
                  "未独立实测通过途经点或当前访问身份冲突",MISSING)
        target=self.via if pending else self.goal
        dx, dy, yaw = target[0] - f["x"], target[1] - f["y"], target[2]
        distance, rotation = math.hypot(dx, dy), abs(math.remainder(yaw - f["yaw"], math.tau))
        along = dx * math.cos(yaw) + dy * math.sin(yaw)
        reached = not pending and distance <= .12 and rotation <= math.radians(8)
        check(_same(z, measurement_sequence=seq, measurement_stamp_ms=self.ms,
                    position_reached=reached, stationary_ms=duration)
              and _near(z["speed_mps"], f["speed"]) and _near(z["destination_distance_m"], distance)
              and _near(z["destination_yaw_error_rad"], rotation)
              and _near(z["along_destination_m"], along), "C1 实收车体测量与实际位置、速度或时钟不符")
        if t is not None:
            check(_same(z, trajectory_sequence=seq, trajectory_stamp_ms=self.ms,
                        behavior=t["behavior"], trajectory_reason=t["reason"]), "C1 实收轨迹与 LP 不符")
            check(not (distance < 1 and along < -.08), "超越目标后仍接受轨迹", UNSAFE)
        else:
            check(not any(k in z for k in ("trajectory_sequence", "trajectory_stamp_ms",
                                           "behavior", "trajectory_reason")), "无轨迹却记录实收轨迹")
        tracker = t is not None and t["behavior"] != "stop"
        goal_hold = t is not None and not tracker and t["reason"] == "goal_hold"
        at_goal = stopped and reached and goal_hold
        check(not goal_hold or reached, "离开到位容差却宣告到位", UNSAFE)
        check(receipt["stopped"] is stopped and receipt["at_goal"] is at_goal,
              "停稳或到达回执不符合连续 1 秒实测、位置或朝向条件", UNSAFE)
        check(z["tracker_executed"] is tracker, "跟踪器执行标记与停车或撤权不符")
        throttle, brake, steer, speed = (control[k] for k in ("throttle", "brake", "steer", "target_speed"))
        check(all(map(_number, (throttle, brake, steer, speed))) and 0 <= throttle <= .15
              and 0 <= brake <= 1 and abs(steer) <= 1 and 0 <= speed <= 3 and not (throttle and brake),
              "执行器命令越界或油门与制动并发", UNSAFE)
        if tracker:
            self.counts["tracking_frames"] += 1
            prev_steer = self.last_reply["steer"] if self.last_reply else 0.
            check(abs(steer-prev_steer) <= .05 + 1e-9 and 0 <= control["cte"] <= .5
                  and control["state"] == ("tracking" if speed else "braking")
                  and (speed > 0 or not throttle and brake == 1), "跟踪状态、偏差或转向速率异常", UNSAFE)
        else:
            self.counts["braking_frames"] += 1
            controlled = (self.wire == 3 and self.valid_stop and not u["move"] and
                          (z.get("stop") or {}).get("mode") == "controlled")
            if controlled:
                self.counts["controlled_frames"] += 1
            check((_braked(control) or controlled) and speed == 0 and control["cte"] is None
                  and control["state"] == ("arrived" if at_goal else "braking")
                  and control["reason"] == (t["reason"] if t else phase),
                  "停车、撤权或保护后未执行制动", UNSAFE)
        check(f["target_speed"] == (speed if t else None) and f["tracker_reason"] == control["reason"],
              "SDK 记录的控制目标速度或原因失配")
        return stopped, at_goal

    def frame(self, f, last):
        check, p = self.check, f["p2"]
        check(_same(f, sim_ms=self.ms, sdk_ms=self.first+self.ms, task_start_ms=0),
              "SDK 时间轴不连续或与任务时钟不符")
        if self.planner is None:
            self.planner = p["planner_pid"]
        from .rebind_audit import verify as verify_transfer
        self.rebinding=False
        try:
            next_context=verify_transfer(self.last_pose,f,self.context,self.condition)
        except INPUT_ERRORS as exc:
            check(False,"改路凭证核验失败 "+str(exc),UNSAFE)
        else:
            if next_context:
                self.context=next_context
                self.rebinding=True
                self.counts["route_transitions"]+=1
        check(_same(p, origin="S/TAD Sim SDK + T100 simulation", context=self.context,
                    planner_pid=self.planner) and type(self.planner) is int and self.planner > 0
              and self.planner not in self.pids.values(), "SDK 来源或规划计算进程标识失配")
        self.motion(f)
        self.valid_stop = False
        if self.stop_audit:
            try:
                self.stop_audit.verify(f)
                self.valid_stop = True
            except ValueError as exc:
                check(False, str(exc), UNSAFE)
        if self.native:
            self.native.verify(f, check)
            self.counts["native_frames"] += 1
        packet, d, reply = p["input"], p["decision"], p["control"]
        if self.installation:
            from .deployment import verify_step, installed_identity
            actual, controller = self.installation
            check(p['product'].get('installation')==installed_identity(actual),
                  '当前帧的插件摘要与启动回读不一致', UNSAFE)
            check(int(actual["planner_instance"].split("/")[1]) == p["planner_pid"],
                  "规划子进程身份与启动回读不符", UNSAFE)
            if d.get("origin") != "independent_guard":
                try:
                    verify_step(packet, d, actual, controller if self.ms else None, self.speed_proof)
                except INPUT_ERRORS as exc:
                    check(False,"插件状态或五路反馈失配 "+str(exc), UNSAFE)
            else:
                check(not d["permission"]["move"] and not d.get("trajectory"),
                      "独立保护代替插件发布运动", UNSAFE)
        ego, u = f["route_transition"]["ego"] if self.rebinding else packet["ego"], d["permission"]
        prior = self.last_reply.get("receipt") if self.last_reply else None
        check(_same(packet, op="step", version=1, now_ms=self.ms, receipt=prior),
              "规划输入的时刻或上一拍 C1 反馈失配", UNSAFE)
        check(ego["measured"] is True and self.header(ego["header"], "vehicle")
              and _near(ego["speed"], f["speed"])
              and all(_near(ego["pose"][k], f[k]) for k in ("x", "y", "yaw")),
              "无有效实测反馈或车辆测量不符", UNSAFE)
        self.authorize(p, d, u)
        self.trajectory(f, d, u)
        stop, goal = self.feedback(f, reply, u, d["trajectory"])
        check(not f["arrived"] or (last and u["phase"] == "arrived" and self.proven_goal
                                  and stop and d.get("settled") is True and not f["failed"]),
              "SDK 无有效到达回执或提前宣告成功", UNSAFE)
        if self.control_failure:
            check(f["failed"] == self.control_failure and not f["arrived"],
                  "控制失败未锁定原判", UNSAFE)
        tail = bool(f["failed"] and (self.control_failure or u["phase"] == "fault"))
        check(last or (tail or not f["failed"]) and u["phase"] not in ("arrived", "cancelled"),
              "终态后仍有执行帧")
        self.last_permission, self.last_reply = u, reply
        self.proven_stop, self.proven_goal = stop, goal

    def finish(self, outcome, f, frames=None, *, grade=True):
        phase = f["p2"]["decision"]["permission"]["phase"]
        if self.control_failure:
            self.check(outcome["status"] == "failed" and outcome["reason"] == self.control_failure,
                       "终态丢失控制失败原判", UNSAFE)
        if grade and (f["failed"] or outcome["status"] == "failed"):
            self.check(False, "实际执行失败，未形成成功闭环")
        from .sequence_follow import selected
        from .queue_window import selected as queue_selected, verify_road
        from .drive_channel import selected as drive_selected
        from .restart_bound import selected as restart_selected
        if restart_selected(self.condition):
            from .restart_rights import verify_route as verify_restart_route
            self.check(outcome['status'] in ('observed_stop','observed_follow'),
                       '前车重启未取得完整观察终点', MISSING)
            verify_restart_route(self.condition,self.follow_route,frames,self.context)
            if outcome['status']=='observed_stop':
                from .traffic_window import verify_follow
                verify_follow(self.condition,frames,outcome)
        if drive_selected(self.condition):
            from .drive_window import verify_route as verify_drive_route
            self.check(outcome['status'] in ('observed_stop','observed_follow'),
                       '故障占道未取得完整观察终点',MISSING)
            verify_drive_route(self.condition,self.follow_route,frames,self.context)
            if outcome['status']=='observed_stop':
                from .traffic_window import verify_follow
                verify_follow(self.condition,frames,outcome)
        if queue_selected(self.condition):
            self.check(outcome['status']=='observed_follow','管制或停因复核缺少绑定的观察终点', MISSING)
            verify_road(self.condition,self.follow_route['route'])
            from .follow_route import verify_route
            verify_route(self.follow_route,frames,self.context)
        if selected(self.condition) and outcome["status"] in ("observed_stop","observed_follow"):
            from .follow_route import verify_route
            verify_route(self.follow_route,frames,self.context)
        if selected(self.condition) and outcome["status"] == "observed_stop":
            from .traffic_window import verify_follow
            verify_follow(self.condition, frames, outcome)
        if outcome["status"] == "observed_follow":
            from .traffic_window import verify_follow
            verify_follow(self.condition, frames, outcome)
            self.check(phase == "running" and self.proven_stop is False and
                       f["arrived"] is False and not self.control_failure,
                       "观察终点不能冒充已完成任务、停稳或消除故障", UNSAFE)
            return
        self.check(self.proven_stop and outcome["measured_stop"] is True,
                   "结束前未取得连续停稳实测回执，末拍指令不能证明已施加", MISSING)
        self.check(outcome["measured_stop"] is self.proven_stop
                   and f["arrived"] is outcome["arrived"] is (outcome["status"] == "arrived")
                   and (not outcome["arrived"] or phase == "arrived" and self.proven_stop),
                   "终态虚报到达或停稳", UNSAFE)
        if not f["failed"]:
            status = "observed_stop" if phase == "running" else phase
            self.check(status == outcome["status"] and status in
                       ("arrived", "cancelled", "fault", "rejected", "observed_stop", "held"),
                       "终态与实际执行阶段不符")

    def result(self):
        return dict(ok=not self.issues, issues=self.issues, checked_frames=self.counts["checked_frames"],
                    **{k: self.counts[k] for k in ("native_frames", "applied_pairs", "planner_frames",
                        "guard_frames", "control_guard_frames", "accepted_frames", "unconfirmed_frames", "tracking_frames",
                        "braking_frames", "authorized_frames", "controlled_frames", "route_transitions")})


def audit(run, frames):
    """Audit exactly one P2 recording. Never fill a gap with synthesized motion or receipts."""
    return _review(run, frames, grade=True)


def verify_continuation(run, frames):
    """Retain every execution proof check, without grading the business result."""
    result = _review(run, frames, grade=False)
    if result["issues"]:
        first = result["issues"][0]
        raise ValueError(f"控制证据不完整或有冲突，首项 {first['ms']} ms · {first['reason']}")
    n = len(frames)
    if not n or any(result[k] != n for k in ("checked_frames","native_frames","accepted_frames")) or (
            result["unconfirmed_frames"] or result["control_guard_frames"]):
        raise ValueError("控制实收、SDK 原件或全帧审计不足")


def _review(run, frames, *, grade):
    a = _Audit()
    try:
        a.setup(run, len(frames))
    except INPUT_ERRORS as exc:
        a.check(False, f"SDK 注册、冻结或结束材料缺失或损坏 {exc}", MISSING)
        return a.result()
    for index, frame in enumerate(frames):
        a.ms = index * STEP
        a.counts["checked_frames"] += 1
        try:
            a.frame(frame, index == len(frames)-1)
        except INPUT_ERRORS as exc:
            a.check(False, f"逐帧证据缺失或损坏 {exc}", MISSING)
            a.last_reply = a.stationary = None
            a.proven_stop = a.proven_goal = False
        a.last_pose = frame
    if frames:
        try:
            a.finish(run.outcome, frames[-1], frames, grade=grade)
        except INPUT_ERRORS as exc:
            a.check(False, f"终态材料缺失或损坏 {exc}", MISSING)
    return a.result()
