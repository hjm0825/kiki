"""Partition only observed waits with a unique, contemporaneous explanation.

The original wait measurement and its threshold are retained. These additional
checks do not replace the C1/physics audit or the scenario-specific verdict.
"""
import math

from .attempt import AFTER_STOP
from .metrics import STEP, _accepted, _number


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _header(h, ctx, source, t, multiplier=1):
    return (h["context"] == ctx and h["instance"] == ctx["task"] and h["source"] == source
            and type(h["version"]) is int and h["version"] == 1
            and type(h["sequence"]) is int and h["sequence"] == (t // STEP + 1) * multiplier
            and type(h["stamp_ms"]) is int and h["stamp_ms"] == t
            and type(h["expires_ms"]) is int and h["expires_ms"] > t)


def _operation(f, ctx, params, session, action, op, reason):
    t = f["sim_ms"]
    p = f["p2"]
    request, wire = f["incident_request"], f["execution_input"]
    prod = p["decision"]["product"]
    reply = prod["operation_reply"]
    ack = prod["incident"]["ack"]
    ev = ack["evidence"]
    choice = op == "choice"
    sender = "operator" if choice else "execution_monitor"
    rid = request["id"]
    _require(isinstance(rid, str) and rid and rid == wire["id"] == ack["id"] == reply["id"]
             and request["source_ms"] == ack["source_ms"] == reply["source_ms"] == t
             and request["op"] == ack["op"] == "takeover" and request["action"] == action
             and request["params"] == params and wire["action"] == reply["action"] == op
             and wire["session"] == reply["session"] == session and wire["choice"] == "continue"
             and wire == p["input"]["scene"]["operation_request"]
             and _header(wire["header"], ctx, sender, t)
             and ack["status"] == "applied" and reply["accepted"] is True
             and ev["stopped"] is p["control"]["receipt"]["stopped"]
             and ack["reason"] == reply["reason"] == reason
             and ev["module"] == reply and ev["receipt"] == p["control"]["receipt"]
             and ev["grant"] == p["decision"]["permission"]["grant"] and ev["move"] is choice
             and ev["locks"] == [] and ev["speed"] == f["speed"]
             and ev["pose"] == [f[k] for k in ("x", "y", "yaw")],
             "接管、交还或客户选择未绑定当前会话、仿真测量及执行回执")
    return rid


def _applied(f, nxt):
    c = f["p2"]["control"]
    actual = nxt["control"]
    return (actual["source_ms"] == f["sim_ms"] and actual["accepted"] is True
            and c["receipt"] == nxt["execution_receipt"] == nxt["p2"]["input"]["receipt"]
            and c["receipt"]["header"]["expires_ms"] > nxt["sim_ms"]
            and all(actual[k] == c[k] for k in ("throttle", "steer", "brake", "reason")))


def _original(case):
    # compile_case binds each unsupplemented position to either the sealed S
    # program or the registered P2 condition. This does not imply P1 comparability.
    return not case.get("supplement") and case["source"] in ("S-Q28-R1", "P2-Q28-R1")


def _timeline(report, raw):
    o, case = report.o, report.condition
    rows, flags = report.rows, report.wait_intervals
    ctx = report.manifest["p2_context"]
    _require(report.enabled and report.continuous and case["category"] == "S09"
             and case["condition"]["params"]["stopped_hold_s"] == 1
             and o["findings"] == [] and o["arrival"] is True and report.events["dispatch"] == 0,
             "缺少完整独立核验或本场景无到达义务")
    _require(len(rows) == len(flags) + 1 == report.manifest["frame_count"]
             and all(type(f["sim_ms"]) is int and f["sim_ms"] == i * STEP
                     and f["p2"]["context"] == ctx and f["p2"]["case_id"] == case["case_id"]
                     for i, f in enumerate(rows))
             and all(type(flag) is bool for flag in flags) and raw["samples"] == len(flags)
             and _number(raw["value"]) and raw["value"] == sum(flags) * STEP / 1000,
             "暂停区间、帧和全程计时不能逐拍对应")
    return ctx, [i * STEP for i, v in enumerate(flags) if v]


def _tick(rows, ctx, t, stop, *, switch=False, event=False):
    """A fresh C1 lease, this frame's measurement and next frame's applied command."""
    i = t // STEP
    f = rows[i]
    p = f["p2"]
    d, c = p["decision"], p["control"]
    perm, prod, z = d["permission"], d["product"], c["diagnostics"]
    _require(_accepted(p, t) and _applied(f, rows[i + 1])
             and _header(c["receipt"]["header"], ctx, "c1", t)
             and z["lease_received"] is True and z["lease_reason"] == "accepted"
             and p["input"]["now_ms"] == d["now_ms"] == t
             and _number(f["speed"]) and f["speed"] == z["speed_mps"]
             and z["measurement_stamp_ms"] == t and z["measurement_sequence"] == i + 1
             and z["lease_enabled"] is perm["move"] and z["authority_phase"] == perm["phase"]
             and z["authority_reason"] == perm["reason"], "C1 逐拍测量、实收或相邻施加回读不符")
    ld = prod["ld"]
    _require(not p["fault"] and (event or p["input"]["events"] == [])
             and p["input"]["observations"]["complete"] is True
             and not prod.get("interlocks") and not prod.get("outage")
             and prod["guard"]["valid"] is True and prod["guard"]["stop"] is False
             and ld["valid"] is True and ld["stop"] is switch
             and (ld["speed_limit"] == 0 if switch else ld["speed_limit"] > 0),
             "暂停期间存在其他停因或不可核实的保护状态")
    zero = stop - 1000
    _require((f["speed"] > .005 if t < zero else f["speed"] == 0)
             and z["stationary_ms"] == max(0, t - zero)
             and c["receipt"]["stopped"] is (t >= stop),
             "实速、连续停稳时长和回执不同步")
    return f, p, d, c, perm, prod, z


def _profile(f, nxt, c, t, zero, back):
    stop_data = c["diagnostics"]["stop"]
    ticks = stop_data["remaining_steps"]
    _require(c["throttle"] == 0 and c["target_speed"] == 0 and c["brake"] > 0
             and type(ticks) is int and stop_data["brake"] == c["brake"], "制动证明与实收命令不符")
    if t < zero:
        _require(stop_data["mode"] == "controlled" and stop_data["reason"] == "braking"
                 and ticks > 0 and t + ticks * STEP == zero
                 and 0 < stop_data["required_m"] <= stop_data["available_m"]
                 and 0 <= nxt["speed"] < f["speed"], "制动未逐拍收敛至首次实停")
    else:
        held = (stop_data["mode"], stop_data["reason"])
        _require(ticks == 0 and c["brake"] == 1. and (held == ("held", "zero_speed")
                 or (t == back and held == ("hard", "stop_unauthorized"))),
                 "确认停稳或交还期间缺少实停制动")


def _manual(rows, ctx, params, begin, zero, back, end, evidence):
    ops = [f for f in rows if (f.get("incident_request") or f.get("execution_input")
           or f["p2"]["input"]["scene"].get("operation_request")
           or f["p2"]["decision"]["product"].get("operation_reply")
           or (f["p2"]["decision"]["product"].get("incident") or {}).get("ack"))]
    _require([f["sim_ms"] for f in ops] == [begin, back, end], "操作或回执重复、缺失或乱序")
    session = ops[0]["incident_request"]["id"]
    steps = (("takeover", "takeover", "automatic_authority_revoked"),
             ("return_auto", "automatic", "customer_decision_required"),
             ("choose", "choice", "customer_resumed"))
    ids = [_operation(f, ctx, params, session, *step) for f, step in zip(ops, steps)]
    _require(len(set(ids)) == 3, "重复使用操作编号")
    f = ops[-1]
    fix = f["p2"]["input"]["scene"]["position_fix"]
    _require(f["p2"]["decision"]["product"]["operation_reply"]["relocalized"] is True
             and fix["quality"] is True and f["absolute_measurement"] == fix
             and _header(fix["header"], ctx, "localization", end)
             and all(fix["pose"][k] == f[k] for k in ("x", "y", "yaw")),
             "客户确认后缺少当拍重定位")
    # The initial-to-return displacement includes the automatic braking path.
    # It is not evidence of an operator driving the vehicle after it stopped.
    def path(a, b):
        return sum(math.hypot(y["x"]-x["x"], y["y"]-x["y"])
                   for x, y in zip(rows[a//STEP:b//STEP], rows[a//STEP+1:b//STEP+1]))
    distance = path(zero, end)
    evidence.update(session=session, operations=ids, braking_path_m=path(begin, zero),
                    stopped_path_m=distance, manual_motion_proven=False)
    _require(params["displaced"] is False and distance == 0 and
             all(f["yaw"] == rows[zero//STEP]["yaw"] for f in rows[zero//STEP:end//STEP+1]),
             "未独立证实停稳后的人工移位，自动制动行程不视为人工行驶")
    status = ops[1]["p2"]["decision"]["product"]["operation_reply"].get("takeover")
    _require(status and status["returned"] is True and status["session"] == session
             and status["displaced"] is False, "原地接管与移位回执不符")


def _stale(rows, ctx, case, begin, end, revoked, evidence):
    """C1 rechecks only the retained revoked header. No stale path is sent."""
    start, finish = rows[begin//STEP], rows[end//STEP]
    params = case["condition"]["params"]
    first = start["incident_request"]
    ack = finish["p2"]["decision"]["product"]["incident"]["ack"]
    ev = ack["evidence"]
    operations = [f["sim_ms"] for f in rows if (f.get("incident_request")
                  or f["p2"]["input"]["events"] or f["p2"]["decision"].get("event_results")
                  or (f["p2"]["decision"]["product"].get("incident") or {}).get("ack"))]
    _require(rows[begin//STEP - 1]["x"] < 190 <= start["x"] and operations == [begin, end]
             and first["op"] == first["action"] == ack["op"] == "invalid_recovery"
             and first["params"] == params and first["id"] == ack["id"] == case["display_id"]+"/invalid_recovery"
             and first["source_ms"] == begin == ev["pause_ms"] and ack["source_ms"] == end == ev["attempt_ms"]
             and ack["status"] == "applied" and ack["reason"] == "stale_rejected_current_used",
             "补充请求、实收或唯一控制回执不符")
    stop = end - 2 * STEP
    for t in range(begin, end + STEP, STEP):
        p = rows[t//STEP]["p2"]
        incident = p["decision"]["product"]["incident"]
        _require(incident["source_ms"] == t and incident["begin_ms"] == begin and incident["missing"] == 0
                 and incident["pending"] == (["invalid_recovery"] if t < end else [])
                 and incident["stopped_ms"] == (None if t < stop else stop)
                 and bool(p["control"]["diagnostics"].get("revoked_trajectory")) is (t == end),
                 "恢复请求冲突、丢失、提前完成或重复核验旧轨迹头")
    for f, key, op, why in ((start, "pause", "pause", "revoked"), (finish, "attempt", "resume", "resumed")):
        cmd, = f["p2"]["input"]["events"]
        ans, = f["p2"]["decision"]["event_results"]
        _require(_header(cmd["header"], ctx, "operator", f["sim_ms"], multiplier=32)
                 and cmd["command"] == op and cmd["cause"] == "operator_request"
                 and ans == ev[key] and ans["ok"] is True and ans["reason"] == why,
                 "暂停或恢复未绑定同拍操作及处理结果")
    low = next((t for t in range(begin, end, STEP) if abs(rows[t//STEP]["speed"]) <= .05), None)
    _require(low is not None and low == ev["low_ms"] and end - low >= 1000
             and ev["hold_grant"] == revoked, "低速持续时间或实停后的授权不符")
    prior = rows[begin//STEP - 1]["p2"]["decision"]["trajectory"]
    tr = finish["p2"]["decision"]["trajectory"]
    z = finish["p2"]["control"]["diagnostics"]
    old = z["revoked_trajectory"]
    _require(prior["behavior"] == "follow" and prior["grant"] < revoked
             and prior["grant"] == rows[begin//STEP - 1]["p2"]["control"]["receipt"]["grant"]
             and _header(prior["header"], ctx, "lp", begin - STEP)
             and ev["original"] == {k:prior[k] for k in ("header", "grant", "behavior")}
             and old == ev["old"] and old["header"] == prior["header"] and old["prior_grant"] == prior["grant"]
             and old["current_grant"] == tr["grant"] and old["at_ms"] == end
             and old["expired"] is True and old["header"]["expires_ms"] <= end
             and old["accepted"] is False and old["moving"] is True
             and old["reason"] == "lp_sequence_not_increasing"
             and ev["current"] == {k:tr[k] for k in ("header", "grant")}
             and z["tracker_executed"] is True and z["trajectory_sequence"] == tr["header"]["sequence"],
             "C1 撤销旧轨迹头复核或新轨迹实收证据不符")
    evidence.update(request=first["id"], check="C1 复查已撤销的轨迹头，无旧轨迹正文重传",
                    stale_id=old["header"]["sequence"], accepted_id=tr["header"]["sequence"],
                    rejected_reason=old["reason"], expired=old["expired"], header_expires_ms=old["header"]["expires_ms"],
                    prior_grant=prior["grant"], hold_grant=revoked, current_grant=tr["grant"])


def _revocation(report, ctx, active, evidence):
    o, case, rows = report.o, report.condition, report.rows
    params = case["condition"]["params"]
    manual = case["clause"] == "Q27.7"
    begin, stop = o["trigger_ms"], o["events"]["实测停稳"]
    zero, back = stop - 1000, stop + STEP
    if manual:
        _require(_original(case)
                 and params["choice"] == "继续执行" and params["require_current_confirmation"] is True
                 and back == o["events"]["交回自动"], "非已核对的人工接管继续分支")
        end = o["events"]["客户选择"]
        pause, halt, resume = "control:manual", "takeover_suspension", "customer_resumed"
    else:
        _require(case["clause"] == "Q27.9" and params["invalid"] == "旧轨迹"
                 and case["supplement"] == AFTER_STOP and case["source"] == "P2-" + AFTER_STOP,
                 "仅对登记的实停后补充请求核对撤销轨迹头")
        end = o["events"]["实停后补充请求"]
        pause, halt, resume = "operator:operator_request", "stopping_for_pause", "resumed"
    _require(o["recovered"] is True and o["recovery"] is True
             and all(type(t) is int and t % STEP == 0 for t in (begin, stop, end))
             and STEP <= begin == o["response_ms"] < zero < stop < back < end < rows[-1]["sim_ms"]
             and end == back + STEP and active == o["prohibited_ms"] == list(range(begin, end, STEP)),
             "暂停未覆盖唯一禁止区间或未在首个实停回执后依次复核")
    prior, first = rows[begin//STEP-1:begin//STEP+1]
    before = prior["p2"]["decision"]["permission"]
    revoked = first["p2"]["decision"]["permission"]["grant"]
    _require(_accepted(prior["p2"], begin - STEP) and before["move"] is True and _applied(prior, first)
             and revoked > before["grant"] and first["speed"] > .05, "撤权前行驶授权不明")
    for t in range(begin, end + STEP, STEP):
        f, p, d, c, perm, prod, z = _tick(rows, ctx, t, stop, event=not manual and t in (begin, end))
        if t < end:
            _profile(f, rows[t//STEP+1], c, t, zero, back)
            status = ("held", "pause_confirmed") if t == back else ("stopping", halt)
            _require(perm["move"] is False and perm["grant"] == revoked
                     and (perm["phase"], perm["reason"]) == status
                     and d["pauses"] == [pause] and not d.get("trajectory"), "未持续独占撤权")
    tr = d["trajectory"]
    _require(perm["move"] is True and d["pauses"] == [] and perm["grant"] > revoked
             and perm["phase"] == "running" and perm["reason"] == resume and d["validation"]["ok"] is True
             and tr["grant"] == perm["grant"] and _header(tr["header"], ctx, "lp", end)
             and z["trajectory_stamp_ms"] == end and c["throttle"] > 0
             and rows[end//STEP + 1]["speed"] > f["speed"], "缺少新轨迹、新授权或实际复驶")
    if manual:
        _manual(rows, ctx, params, begin, zero, back, end, evidence)
    else:
        _stale(rows, ctx, case, begin, end, revoked, evidence)
    return [("接管制动" if manual else "暂停制动", begin, zero),
            ("C1 连续停稳核验", zero, stop), ("停稳回执至暂停确认", stop, back),
            ("交回自动至客户确认" if manual else "暂停确认至实停后补充请求", back, end)]


def _position(frame, ctx, mode):
    t, loc = frame["sim_ms"], frame["localization"]
    fix = frame["p2"]["input"]["scene"]["position_fix"]
    sample = loc["active_sample"]
    origin = [180., 370.] if mode == "indoor" else [0., 0.]
    pose = [frame[k] for k in ("x", "y", "yaw")]
    _require(loc["simulated"] is True and sample["simulated"] is True and loc["ms"] == t
             and loc["measured_x"] == frame["x"] and sample["source_ms"] == t
             and sample["mode"] == loc["active_mode"] == fix["mode"] == mode
             and sample["quality"] is True and fix["quality"] is True and sample["origin"] == origin
             and sample["local_pose"] == [pose[0]-origin[0], pose[1]-origin[1], pose[2]]
             and sample["map_pose"] == [fix["pose"][k] for k in ("x", "y", "yaw")]
             and math.dist(sample["map_pose"], pose) <= 1.e-6
             and _header(fix["header"], ctx, "localization", t), "定位源、仿真位姿或本拍定位输入不符")


def _boundary(rows, ctx, ack, zone, mode, x):
    pending = ack - STEP
    stop = pending - STEP
    zero = stop - 1000
    begin, end = zero - STEP, ack + STEP
    _require(begin >= STEP and end < rows[-1]["sim_ms"], "边界核验窗口不完整")
    frame = rows[ack//STEP]
    loc = frame["localization"]
    req, reply = loc["request"], loc["reply"]
    old = "outdoor" if mode == "indoor" else "indoor"
    _require(req["context"] == ctx and req["region"] == zone and req["mode"] == mode
             and req["request"] and type(req["visit"]) is int and req["visit"] > 0
             and req["direction"] == 1 and req["rolling"] is False and loc["moving_switch"] is False
             and req["begin_ns"] == pending * 1000000 and req["deadline_ns"] > ack * 1000000
             and loc["eligibility"] == "verified" and loc["current"] is True
             and loc["scheduled_ms"] == ack and loc["candidate"] == loc["active_sample"]
             and reply["request"] == req and _header(reply["header"], ctx, "localization", ack)
             and reply == frame["p2"]["input"]["scene"]["localization"]
             and reply["acknowledged"] is True and reply["confirmed"] is True
             and reply["quality"] is True and reply["jump"] is False and reply["actual_mode"] == mode,
             "定位切换请求与当前访问、时钟、目标源或确认回执不符")
    prev = rows[begin//STEP-1]
    before = prev["p2"]["decision"]["trajectory"]
    _require(_accepted(prev["p2"], begin-STEP) and _applied(prev, rows[begin//STEP])
             and before["behavior"] == "follow" and before["reason"] == zone+":localization",
             "缺少定位停车前接近边界的已执行轨迹")
    for t in range(begin, end + STEP, STEP):
        f, p, d, c, perm, prod, z = _tick(rows, ctx, t, stop, switch=t == ack)
        _position(f, ctx, old if t < ack else mode)
        nav, tr, ld = prod["localization"], d["trajectory"], prod["ld"]
        visit, = ld["visits"]
        state = ("waiting_for_measured_stop" if t < pending else
                 "awaiting_localization" if t == pending else "verified_switch")
        _require(abs(f["x"] - x) <= .30 and 367. <= f["y"] <= 373.
                 and f["localization"]["active_before"] == (old if t <= ack else mode)
                 and nav["result"] == state and nav["mode"] == (old if t < ack else mode)
                 and nav["pending"] == (req if t == pending else None)
                 and nav["confirmed"] == (req if t >= ack else None)
                 and nav["authorized"] is (t >= ack) and visit["granted"] is (t >= ack)
                 and visit["inside"] is True and visit["visit"] == req["visit"]
                 and visit["zone"] == zone and visit["request"] == req["request"]
                 and visit["stop_id"] == zone+"_stop"
                 and (t != ack or (visit["accepted_instance"] == ctx["task"]
                                   and visit["accepted_sequence"] == reply["header"]["sequence"])),
                 "定位进出区的停车位置、来源、访问或生效时间冲突")
        _require(perm["phase"] == "running" and perm["move"] is True and d["pauses"] == []
                 and d["validation"]["ok"] is True and tr["grant"] == perm["grant"] == before["grant"]
                 and _header(tr["header"], ctx, "lp", t) and z["trajectory_stamp_ms"] == t
                 and z["trajectory_sequence"] == tr["header"]["sequence"] and z["behavior"] == tr["behavior"]
                 and z["trajectory_reason"] == tr["reason"], "定位切换期间 LP 与 C1 回执不符")
        if t < end:
            reason = ("upstream:stop_requested," if t == ack else "") + zone+":localization"
            _require(tr["behavior"] == "stop" and ld["reason"] == tr["reason"] == reason
                     and tr["points"] and all(pt["speed"] == 0 for pt in tr["points"])
                     and z["tracker_executed"] is False and c["brake"] > 0
                     and c["throttle"] == c["target_speed"] == 0, "定位停车时有驱动或不明停因")
        else:
            _require(tr["behavior"] == "follow" and z["tracker_executed"] is True
                     and c["throttle"] > 0 and rows[t//STEP+1]["speed"] > 0, "确认后未首拍复驶")
    return [(zone + " 定位制动", begin, zero), (zone + " C1 连续停稳核验", zero, stop),
            (zone + " 停稳回执至发起请求", stop, pending), (zone + " 请求至切换确认", pending, ack),
            (zone + " 切换确认至恢复驱动", ack, end)]


def _positioning(report, ctx, evidence):
    case, rows, o = report.condition, report.rows, report.o
    params = case["condition"]["params"]
    _require(_original(case)
             and params["mode"] == "停车切换" and params["edge"] in ("入区", "离区"),
             "仅核对原始双边界停车定位切换")
    requests = [f for f in rows if (f["localization"]["request"] or f["localization"]["reply"]
                or f["p2"]["input"]["scene"].get("localization"))]
    times = [f["sim_ms"] for f in requests]
    _require(len(times) == 2 and times == o["prohibited_ms"] and times[0] < times[1]
             and o["response_ms"] == o["trigger_ms"] == times[0 if params["edge"] == "入区" else 1]
             and o["events"]["position_switch_confirmed"] == o["trigger_ms"], "两次定位交接须分别核验")
    pending = [f["sim_ms"] for f in rows if f["p2"]["decision"]["product"]["localization"].get("pending")]
    receipts = [f for f in rows if f["p2"]["decision"]["product"]["incident"].get("ack")]
    target = requests[0 if params["edge"] == "入区" else 1]
    initial = rows[0]["incident_request"]
    ack = target["p2"]["decision"]["product"]["incident"]["ack"]
    detail = ack["evidence"]
    _require(pending == [t-STEP for t in times] and len(receipts) == 1 and receipts[0] is target
             and initial["id"] == ack["id"] == case["display_id"]+"/switch"
             and initial["source_ms"] == 0 and initial["action"] == "switch"
             and initial["op"] == ack["op"] == "localization_switch"
             and all(initial["params"][k] == v for k, v in params.items())
             and ack["source_ms"] == target["sim_ms"] and ack["status"] == "applied"
             and ack["reason"] == "position_switch_confirmed" and detail["quality"] is True
             and detail["request"] == target["localization"]["request"]
             and detail["reply"] == target["localization"]["reply"]
             and detail["actual_mode"] == target["localization"]["active_mode"]
             and detail["x"] == target["x"] and detail["speed"] == target["speed"],
             "目标定位切换、请求和独立操作回执不能一一对应")
    evidence["switches"] = []
    spans = []
    for t, name, mode, x in zip(times, ("q27_enter", "q27_exit"), ("indoor", "outdoor"), (180., 210.)):
        _require(o["events"][name+" 请求"] == o["events"][name+" 确认"] == t, "缺少当前进出区定位回执")
        spans.extend(_boundary(rows, ctx, t, name, mode, x))
        crossing = next((f for f in rows[t//STEP:] if f["x"] >= x), None)
        _require(crossing and 367. <= crossing["y"] <= 373. and crossing["speed"] > 0,
                 "定位切换后未测到通过对应边界")
        _position(crossing, ctx, mode)
        evidence["switches"].append(dict(zone=name, mode=mode, confirmed_ms=t,
                                         crossed_ms=crossing["sim_ms"],
                                         request=rows[t//STEP]["localization"]["request"]["request"]))
    _require(len({s["request"] for s in evidence["switches"]}) == 2, "进出区切换请求号重复")
    return spans


def partition(report, raw):
    """Upper-bound confirmation is allowed only after every active tick is attributed."""
    evidence = {}
    try:
        ctx, active = _timeline(report, raw)
        if report.condition["clause"] == "Q27.1":
            spans = _positioning(report, ctx, evidence)
        else:
            spans = _revocation(report, ctx, active, evidence)
        assigned = [t for _, a, b in spans for t in range(a, b, STEP)]
        _require(active and active == assigned, "已核对的业务区间未精确覆盖逐拍暂停")
        required = sum(b - a for _, a, b in spans)
        return dict(verified=True, required_ms=required, avoidable_ms=len(active)*STEP-required,
                    unknown_ms=0, intervals=[dict(reason=why, begin_ms=a, end_ms=b, duration_ms=b-a)
                                             for why, a, b in spans], **evidence)
    except (KeyError, TypeError, AttributeError, IndexError, ValueError, ArithmeticError) as exc:
        return dict(verified=False, reason=str(exc), required_ms=None, avoidable_ms=None,
                    unknown_ms=round(raw["value"] * 1000) if _number(raw.get("value")) else None,
                    **evidence)
