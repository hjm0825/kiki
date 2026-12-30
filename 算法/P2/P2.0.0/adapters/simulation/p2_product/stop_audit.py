"""Independent post-recording proof for wire 3 T100 stops.

Checks the raw S delivery, a fixed straight road and the measured response to
each revoked command. The general receipt audit still owns run completeness,
the original planning fault, motion leases and the 1 s stop acknowledgement.
"""

from base64 import b64decode
from copy import deepcopy
from hashlib import sha256
import json
import math


# Canonical JSON digests of the locked T100 dimensions/actuators, directed
# A(140,330)->B(220,330) static edge, and ideal 20 Hz 360° S sensor respectively.
_VEHICLE = "08f65584104f0de3c3d9133d57bbe2435b02228524856b5aa3f2ce5762306779"
_ROAD = "59ca61670d15fafab63589e00540752179dae4995d35d80994d59694aa6a655a"
_PILOT = "d06be15be3bc8986b83b0968448cd6c6bf08b871061c9612dfe498ac0f060e3a"
_SENSOR = "370753cba1f0f9a20da333a3f9d57c04718cccc83f97cace46f014c5d0dacf93"
_CAUSES = {("stopping","takeover_suspension"), ("cancelling", "cancellation_pending:cancel"), ("stopping", "stopping_for_pause"),
           ("fault", "perception_invalid_or_expired"), ("fault", "planner_timeout"),
           ("fault", "planner_exit"), ("fault","localization_fault"),
           ("fault","localization_identity"), ("fault","localization_not_confirmed")}


def _digest(obj):
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(text.encode()).hexdigest()


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _num(x):
    return type(x) in (int, float) and math.isfinite(x)


def _same(obj, **fields):
    return all(type(obj[k]) is type(v) and obj[k] == v for k, v in fields.items())


def _equal(x, y):
    return _num(x) and x == y


def _profile(speed, previous_speed):
    """Reconstruct the shortest admissible symmetric impulse in integer units.

    One weight unit is .01 m/s² over 50 ms. Recover the terminal impulse
    directly from residual speed. A profile beyond the 900 ms proof is invalid.
    """
    a0 = (speed - previous_speed) / .05
    _require(0. < speed <= 1.5 and 0. <= previous_speed <= 3. and abs(a0) <= 3. + 1e-12,
             "停车前实测速度或初始加速度不符")
    for n in range(1, 19):
        weights = [min(300, 49 * min(k, n + 1 - k)) for k in range(1, n + 1)]
        capacity = sum(weights) / 2000.
        if speed > capacity or abs(a0 + speed * .49 / capacity) > .49:
            continue
        v = speed
        impulses = []
        for i, weight in enumerate(weights):
            brake = speed * weight / (300. * capacity)
            if i == n - 1:
                brake = min(1., math.nextafter(v / .05 / 3., 1.))
            after = max(0., v - 3. * brake * .05)
            impulses.append((brake, (v + after) * .025))
            v = after
        return [(brake, math.fsum(d for _, d in impulses[i:])) for i, (brake, _) in enumerate(impulses)]
    raise ValueError("初始实测条件无九百毫秒内的受控停车解")


def _traffic(f):
    raw = b64decode(f["native_messages"]["TRAFFIC"], validate=True)
    if raw:
        from traffic_pb2 import Traffic
        from google.protobuf.message import DecodeError
        try:
            traffic = Traffic.FromString(raw)
        except DecodeError as error:
            raise ValueError("原生交通记录损坏") from error
        _require(not (traffic.cars or traffic.staticObstacles or traffic.dynamicObstacles),
                 "受控停车存在原生交通")


class StopAudit:
    def __init__(self, condition, vehicle, context):
        self.condition, self.vehicle, self.context = deepcopy((condition, vehicle, context))
        from .delivery_audit import DeliveryAudit, loss_case
        self.loss = DeliveryAudit(context) if loss_case(condition) else None
        self.last = None
        self.preceding = None
        self.event = None
        self.locked = False
        self.rest = False
        self.schedule = []
        self.invalid = False
        self.profile_digest = None

    def _domain(self):
        if self.profile_digest is not None:
            return
        c = self.condition
        key=_digest(c["graph"])
        target=_digest({k:v for k,v in c.items() if k!="case_sha256"})
        _require(key in (_ROAD,_PILOT) and _digest(c["sensor"]) == _SENSOR
                 and target==c["case_sha256"] and not c["program"].get("events")
                 and not c.get("challenge_profile") and not c["program"].get("p2_world")
                 and ((key==_ROAD and c["category"] in ("S01","S02")) or
                      (key==_PILOT and c["category"]=="S09" and not c["objects"]))
                 and _digest(self.vehicle) == _VEHICLE and c["step_ms"] == 50
                 and self.context["vehicle"] == int(_VEHICLE[:13], 16)
                 and self.context["scene"] == int(target[:13], 16),
                 "停车地图、传感器、车型或场景非冻结版本")
        self.origin=(160.,370.) if key==_PILOT else (140.,330.)
        for item in c["objects"]:
            obj = item["command"]
            speed = obj.get("speed", 0.)
            _require(obj["op"] == "add" and _num(speed) and 0. <= speed <= 3.
                     and type(item["at_ms"]) is int and item["at_ms"] >= 0
                     and all(_num(obj[k]) and obj[k] > 0. for k in ("length", "width")),
                     "停车域有编辑、非法尺寸或未证明的脚本速度")
            diameter = math.hypot(obj["length"], obj["width"])
            _require(diameter <= (2. if item["at_ms"] or speed else 6.4)
                     and (not item["at_ms"] or _num(obj["y"]) and abs(obj["y"] - 330.) >= 5.5),
                     "动态目标或新增目标可能侵入停车域")
        self.profile_digest = _digest(dict(graph=c["graph"], sensor=c["sensor"], vehicle=self.vehicle))

    def _header(self, h, source, ms):
        return (_same(h, source=source, instance=self.context["task"], version=1,
                      stamp_ms=ms, sequence=ms // 50 + 1, expires_ms=ms + 100)
                and _digest(h["context"]) == _digest(self.context))

    def _clearance(self, f, grant):
        self._domain()
        ms, p, v = f["sim_ms"], f["p2"], self.vehicle
        view, obs = p["stop_view"], f["observation"]
        _require(_same(view, grant=grant, profile_sha256=self.profile_digest,
                       sample_expires_ms=ms + 500) and self._header(view["header"], "stop_monitor", ms),
                 "停车视图缺证、过期或绑定错误")
        _require(_same(obs, mode="ideal", source="S", seed=1, override=None, state="empty",
                       delivered_ms=ms, sample_ms=ms, expires_ms=ms + 500, objects=[],
                       discarded=[], transitions=[], sample_event=None)
                 and _same(obs["capture"], ms=ms, due_ms=ms, expires_ms=ms + 500, ids=[],
                           missed=[], false_ids=[], offsets_m={}), "没有同拍有效 S 空域实测")
        if (p["decision"]["permission"]["reason"].startswith("localization_") or
                self.condition["clause"] in ("Q27.1","Q27.2")):
            tr=f["localization"]
            sample=tr["active_sample"]
            actual=p["input"]["scene"]["position_fix"]
            _require(self.origin==(160.,370.) and self.condition["clause"]=="Q27.2"
                     and self.condition["condition"]["params"]["mode"]=="行驶中切换"
                     and tr.get("moving_switch") is True and tr.get("switch_region")==tr.get("target")
                     and any(z["id"]==tr["switch_region"] and z["kind"]=="localization" and
                             z.get("moving_switch") is True for z in p["input"]["scene"]["zones"])
                     and tr["active_mode"]==tr["active_before"]==sample["mode"]==actual["mode"]
                     and sample["quality"] is actual["quality"] is True and sample["source_ms"]==ms
                     and self._header(actual["header"],"localization",ms)
                     and all(_equal(sample["map_pose"][i],f[k]) and _equal(actual["pose"][k],f[k])
                             for i,k in enumerate(("x","y","yaw"))),
                     "改用受控制动时缺少独立现用定位和连续性证明")
        _traffic(f)
        _require(_same(f, objects=[], traffic_changes=[], collision=False, clearance=None,
                       swept_clearance_lower_m=None)
                 and _num(f["road_margin"]) and f["road_margin"] > .1
                 and _num(f["swept_road_lower_m"]) and f["swept_road_lower_m"] > .1,
                 "停车帧有障碍、碰撞或扫掠余量不足")
        ego = p["input"]["ego"]
        _require(ego["measured"] is True and self._header(ego["header"], "vehicle", ms)
                 and _equal(ego["speed"], f["speed"])
                 and all(_num(f[k]) and _equal(pose[k], f[k]) for k in ("x", "y", "yaw")
                         for pose in (ego["pose"], obs["pose"], view["pose"])), "停车位置或速度失配")
        x, y, yaw = f["x"], f["y"], f["yaw"]
        _require(abs(yaw) <= 1e-6 and abs(y - self.origin[1]) <= .1 and x - self.origin[0] >= v["rear"] + .12
                 and 1.5 - .1 - max(v["left"], v["right"]) - .001 > .1,
                 "受控停车离开本车道或后界")
        return min(25., self.origin[0]+80. - x) - v["front"] - .12

    def _response(self, f):
        old = self.last
        ms = f["sim_ms"]
        _require(type(ms) is int and ms == (0 if old is None else old["ms"] + 50)
                 and _num(f["speed"]) and 0. <= f["speed"] <= 3., "停车证据时钟或速度非法")
        if old is None or old["move"] and not old["denied"]:
            return
        applied = f["control"]
        expected = self.loss.applied if self.loss else dict(source_ms=old["ms"], accepted=not old["denied"])
        _require(_same(applied, **expected)
                 and _equal(applied["throttle"], 0.) and _equal(applied["steer"], 0.)
                 and _equal(applied["brake"], old["brake"]), "上一拍停车命令未原样施加")
        expected = max(0., old["speed"] - 3. * old["brake"] * .05)
        _require(f["speed"] == expected and (old["speed"] == 0. or expected < old["speed"]),
                 "制动无效、响应异常或已停后发生运动")
        a = (f["speed"] - old["speed"]) / .05
        jerk = (a - old["a"]) * 1000. / 50
        _require(_equal(f["acceleration"], a) and _equal(f["jerk"], jerk),
                 "停车实测加速度或 Jerk 与相邻帧不符")
        if old["controlled"] or old["release"]:
            _require(abs(jerk) <= 10., "受控制动或末拍释放 Jerk 超限")
        if old["controlled"]:
            _require(bool(self.schedule) == (expected > 0.), "受控停车未在承诺拍到零")
            length = (old["speed"] + expected) * .025
            x, y, heading = old["pose"]
            _require(_equal(f["yaw"], heading) and _num(f["x"]) and _num(f["y"])
                     and abs(f["x"] - (x + length * math.cos(heading))) < 1e-11
                     and abs(f["y"] - (y + length * math.sin(heading))) < 1e-11,
                     "实测位置偏离零转角停车扫掠")

    def _controlled(self, f, permission, output, proof):
        old = self.last
        grant, phase, reason = (permission[k] for k in ("grant", "phase", "reason"))
        _require(old and not self.locked and not self.rest and not old["denied"]
                 and (phase, reason) in _CAUSES, "停车资格无效、硬停锁定或已停后重启")
        key = (grant, phase, reason)
        if self.event is None:
            _require(old["move"] and old["phase"] == "running" and grant == old["grant"] + 1,
                     "受控停车首拍未从运行撤权")
            self.event = key
            self.schedule = _profile(f["speed"], old["speed"])
        _require(self.event == key and self.schedule, "停车代次、停因或期限失配")
        available = self._clearance(f, grant)
        _require(_equal(proof["available_m"], available) and _same(proof, reason="braking",
                 remaining_steps=len(self.schedule)), "停车净距或剩余拍数失配")
        brake, distance = self.schedule.pop(0)
        _require(_num(proof["required_m"]) and proof["required_m"] > 0.
                 and math.isclose(proof["required_m"], distance, rel_tol=1e-12, abs_tol=0.)
                 and available >= proof["required_m"], "停车所需距离与直道净余量不符")
        _require(0. < output["brake"] <= 1.
                 and math.isclose(output["brake"], brake, rel_tol=1e-12, abs_tol=0.),
                 "制动不符合独立复算的首个可行包络")
        prior_a = (f["speed"] - old["speed"]) / .05
        _require(_equal(f["acceleration"], prior_a) and _num(old["a"])
                 and _equal(f["jerk"], (prior_a - old["a"]) * 1000. / 50),
                 "受控停车首拍加速度依据不实")
        after = max(0., f["speed"] - 3. * output["brake"] * .05)
        a = (after - f["speed"]) / .05
        _require(after < f["speed"] and abs(a - prior_a) <= .5
                 and (bool(self.schedule) == (after > 0.)) and (after > 0. or abs(a) <= .5),
                 "当拍制动无效、Jerk 超限或末拍未精确停住")

    def _verify(self, f):
        self._response(f)
        if self.loss:
            self.loss.verify(f)
        else:
            _require("execution_link" not in f and "actuator_delivery" not in f, "条件外的断流证明")
        from .rebind_audit import verify as verify_transfer
        binding = verify_transfer(self.preceding, f, self.context, self.condition)
        if binding is not None:
            _require(not self.loss and not self.locked and self.last and self.last["move"]
                     and self.last["stopped"] and not self.last["denied"],"改路前未持停或保护已锁定")
            self.context = binding
        p, ms = f["p2"], f["sim_ms"]
        decision, result = p["decision"], p["control"]
        u = decision["permission"]
        move, phase, grant = u["move"], u["phase"], u["grant"]
        _require(move is (phase == "running") and type(grant) is int and grant > 0
                 and _digest(p["context"]) == _digest(u["context"]) == _digest(self.context),
                 "停车授权身份、代次或阶段错误")
        receipt, z = result.get("receipt") or {}, result.get("diagnostics") or {}
        denied = receipt.get("accepted") is not True
        proof = z.get("stop")
        mode = None
        view = p["stop_view"]
        if move:
            _require(view is None and proof is None, "运动帧夹带停车证明")
            _require(not self.last or not self.last["denied"] or denied, "拒绝控制后恢复运动")
            if self.last and not self.last["move"]:
                # Initial stationary rendezvous is not a pause or a recovery.
                launch_ms = 250 if self.loss else 50
                launch = (ms == launch_ms and self.last["ms"] == launch_ms - 50 and self.last["phase"] == "preparing"
                          and grant == 2 and self.last["brake"] == 1. and u["reason"] == "route_activated")
                handoff = (self.last.get("rebind") and self.last["phase"] == "preparing"
                           and self.last["stopped"] and self.last["brake"] == 1.
                           and u["reason"] == "route_activated" and not self.schedule)
                _require((launch or handoff or self.last["phase"] == "held" and self.last["stopped"])
                         and not self.last["denied"] and self.last["speed"] == f["speed"] == 0.
                         and grant == self.last["grant"] + 1, "未证实持停就恢复运动")
                self.event, self.schedule, self.rest, self.locked = None, [], False, False
        else:
            _require(decision["trajectory"] is None and f["trajectory"] == []
                     and _same(f, plan_valid=False, plan_ms=None, plan_status="missing", target_speed=None),
                     "撤权后残留可执行轨迹或目标速度")
        if denied or not move:
            _require(_equal(result["throttle"], 0.) and _equal(result["steer"], 0.)
                     and _num(result["brake"]), "停车仍有油门、转向或无制动量")
        if denied:
            _require(proof is None and result["brake"] == 1., "回执被拒后未全制动")
            self.locked = True
        elif not move:
            _require(self._header(receipt["header"], "c1", ms) and _same(receipt, grant=grant, at_goal=False)
                     and _same(z, lease_received=True, lease_enabled=False, tracker_executed=False,
                               authority_phase=phase, authority_reason=u["reason"])
                     and _equal(result["target_speed"], 0.) and result["cte"] is None
                     and _same(result, reason=phase, state="braking"), "停车未撤销执行授权或仍在跟踪")
            mode = proof["mode"]
            _require(mode in ("controlled", "held", "hard") and _equal(proof["brake"], result["brake"]),
                     "停车诊断与实际制动不一致")
            if mode == "controlled":
                self._controlled(f, u, result, proof)
            else:
                _require(result["brake"] == 1. and _same(proof, remaining_steps=0),
                         "非受控分支未施加全制动")
                if mode == "held":
                    _require(f["speed"] == 0. and not self.locked and not self.schedule
                             and _equal(proof["required_m"], 0.) and proof["reason"] == "zero_speed",
                             "未实停或锁定后冒充持停")
                    key = grant, phase, u["reason"]
                    if self.event is None:
                        _require(self.last and self.last["move"] and grant == self.last["grant"] + 1,
                                 "未从运动撤权就持停")
                        self.event = key
                    _require(key == self.event and (phase, u["reason"]) in _CAUSES
                             and _equal(proof["available_m"], self._clearance(f, grant))
                             and proof["available_m"] > 0., "持停空域证明或停因失配")
                else:
                    self.locked = True
                self.schedule = []
        if not move and f["speed"] == 0.:
            self.rest = True
        release = bool(self.last and self.last["controlled"] and f["speed"] == 0.)
        self.preceding = f if self.condition.get("category") == "S08" else None
        self.last = dict(ms=ms, speed=f["speed"], a=f["acceleration"], move=move, phase=phase,
                         rebind=binding is not None,
                         pose=(f["x"], f["y"], f["yaw"]), grant=grant, brake=result["brake"],
                         controlled=mode == "controlled",
                         release=release, denied=denied, stopped=receipt.get("stopped") is True)

    def verify(self, f):
        """Accept one chronological wire 3 frame or invalidate the proof permanently."""
        _require(not self.invalid, "早先停车证据不完整")
        try:
            self._verify(f)
        except (ValueError, KeyError, IndexError, TypeError, ArithmeticError, AttributeError, ImportError) as e:
            self.invalid = True
            raise ValueError("停车证明不成立 " + str(e)) from e
