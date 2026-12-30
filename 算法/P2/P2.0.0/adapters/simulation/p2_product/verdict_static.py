"""Q19/Q20: compare the frozen task with physical sections and acknowledged actions.

World entities establish what physically happened. Only the delivered
perception stream can start a planning response or confirm a clearance.
"""
from math import cos, sin, isfinite, hypot, remainder, tau
from types import SimpleNamespace

from adapter.editable_world import box, ego_box, object_id
from formal_obstacle_review import ObstacleAudit
from .scenarios import SPEC, STEP


_BODY = SPEC["envelope_m"]
_WIDTH = _BODY["left"] + _BODY["right"]
# Same two-sided 10 cm minimum as the product's default scene reserve.
_MIN_WIDTH = _WIDTH + 2 * .10
_CLEAR = {"S01-05", "S01-09", "S01-10"}
_DROP = {"S01-11", "S02-07"}
_STOP = {"S01-06", "S01-07", "S01-08", "S02-06"}
_CODES = {"S01-%02d" % i for i in range(1,12)} | {"S02-%02d" % i for i in range(1,8)}
_EPS = 1.e-7


def _obligations(row, result):
    """No terminal status, computed candidate or measured trajectory is an input."""
    code, p = row["cases"][0], row["params"]
    reason = "冻结停驻用例" if code in _STOP else ""
    direct = code == "S01-04"
    if row["clause"] in ("Q19.2", "Q19.3", "Q19.4"):
        o, = p["obstacles"]
        mid = o["y_m"]-p["ego_offset_m"]
        low, high = mid-o["width_m"]/2, mid+o["width_m"]/2
        direct = low >= _BODY["left"]+.10 or high <= -_BODY["right"]-.10
        if max(p["left_m"],p["right_m"])+_EPS < _MIN_WIDTH:
            reason = "两侧静态净宽均不足"
    if row["clause"] == "Q20.5" and p["middle_m"]+_EPS < _MIN_WIDTH:
        reason = "中间净宽不足且两侧不足整车通过"
    if row["clause"] in ("Q20.2","Q20.3","Q20.4"):
        # The lateral opening is just 1 m. Even the available diagonal
        # cannot fit the vehicle cross section at these spacings.
        if any(gap*gap+1. < _MIN_WIDTH**2 for gap in p["gaps_m"]):
            reason = "相邻错位轮廓间的对角净宽也不足"
    result.update(arrival=not reason, recovery=code in _CLEAR,
                  bypass=not reason and not direct and code not in ("S01-05","S01-09"),
                  obstacle=True)
    result["events"].update(case=code, clause=row["clause"], required_side=p["borrow"],
                            obligation=reason or ("本车道直行" if direct else "通过并到达"))
    return code, p, direct


def _section(poly, target):
    """Side of the actual body slice at the obstacle's centre, in its own axes."""
    a = target["yaw"]
    co, si = cos(a),sin(a)
    points = [((x-target["x"])*co+(y-target["y"])*si,
               (y-target["y"])*co-(x-target["x"])*si) for x,y in poly]
    cut = []
    for i,(x,y) in enumerate(points):
        u,v = points[i-1]
        if abs(x) < _EPS:
            cut.append(y)
        elif x*u < 0:
            cut.append((y*u-v*x)/(u-x))
    if not cut:
        return None
    half = target["width"]/2
    return "left" if min(cut)>half else "right" if max(cut)<-half else "contact"


def _current_header(header, source, context, ms):
    return (header.get("source")==source and header.get("context")==context and
            header.get("instance")==context["task"] and header.get("version")==1 and
            type(header.get("sequence")) is int and header["sequence"]==ms//STEP+1 and
            header.get("stamp_ms")==ms and header.get("expires_ms",-1)>ms)


def _accepted(p, ms):
    d, control = p["decision"], p["control"]
    permit = d["permission"]
    receipt = control.get("receipt") or {}
    h = receipt.get("header") or {}
    return (receipt.get("accepted") is True and receipt.get("grant") == permit.get("grant")
            and p["context"] == permit.get("context")
            and _current_header(h,"c1",p["context"],ms))


def _seen(packet, ms, context):
    obs = packet["observations"]
    if obs.get("complete") is not True or not _current_header(
            obs["header"],"perception",context,ms):
        return set()
    return {str(o["id"]) for o in obs["objects"] if o["dynamic"] is False}


def _actor_matches(o, cmd):
    return (o.get("source") == "S" and o.get("kind") == "static" and o.get("speed") == 0 and
            all(abs(o[k]-cmd[k]) < _EPS for k in ("x","y","yaw","length","width","height")))


def _check(case, frames, trigger, outcome, out, record):
    def safety_gap(reason,ms=None):
        record("缺证",reason,ms,safety=True)
    row = case["condition"]
    code, cfg, direct = _obligations(row, out)
    marks = out["events"]
    if code not in _CODES or code[:3] != case["category"] or case.get("supported") is not True:
        record("不支持", "非已绑定的 Q19/Q20 静障条件")
        return
    if not frames:
        safety_gap( "没有原生车辆帧")
        return
    lane = cfg["lane_m"]
    half = lane/2
    x0,y0,yaw = case["positions"]["start"]["pose"]
    gx,gy,ga = case["positions"]["goal"]["pose"]
    ox,oy = case["layout"]["origin"]
    low,high = case["layout"]["lateral"]
    if (yaw != 0 or ga != 0 or abs(y0-oy)>_EPS or abs(gy-oy)>_EPS
            or abs(x0-ox-cfg["start_m"])>_EPS or abs(gx-ox-cfg["goal_m"])>_EPS
            or abs((high-low)-cfg["road_m"])>_EPS):
        safety_gap("起终点、道路方向或冻结道路宽度不符")
    edge, = case["graph"]["edges"]
    if not edge["widths"] or any(abs(a-high)>_EPS or abs(b+low)>_EPS
                                 for _,a,b in edge["widths"]):
        safety_gap("有向地图与冻结路界宽度不符")
    borrow = cfg["borrow"]
    left = borrow=="左" and edge["borrow_left"] is True
    right = borrow=="右" and edge["borrow_right"] is True
    if (edge["borrow_left"] and not left) or (edge["borrow_right"] and not right):
        safety_gap("借道许可与原始行驶方向冲突")
    initial = {object_id(b["command"]):b["command"] for b in case["objects"]}
    if len(initial)!=len(cfg["obstacles"]):
        safety_gap("原始障碍物数量与冻结条件不符")
    for cmd,spec in zip(initial.values(), cfg["obstacles"]):
        if not (abs(cmd["x"]-ox-spec["s_m"])<_EPS and
                abs(cmd["y"]-oy+cfg["ego_offset_m"]-spec["y_m"])<_EPS and
                cmd["length"]==spec["length_m"] and cmd["width"]==spec["width_m"] and
                cmd["yaw"]==0):
            safety_gap("原始障碍物位置或轮廓偏离冻结输入")
    event = None
    if code in _CLEAR | _DROP:
        spec = case["program"]["formal_obstacle"]
        if spec["case"]!=code or spec["condition"]!=row["id"]:
            safety_gap("增删事件与原始用例身份不符")
        event = ObstacleAudit(spec, _BODY, frames[0]["world"]["epoch"], [])
    actors = dict(initial)
    seen, passed, slices, active = {}, {}, {}, set(initial)
    response = {}
    marks["first_response_ms"] = response
    marks.update(first_observation_ms=seen, rear_passed_ms=passed, sections=slices,
                 authorized_left=left, authorized_right=right, origin=[ox,oy],
                 lane_edges=[-half,half], road_edges=[low,high])
    hold = False
    prior = None
    free_since = None
    stopped, clear_at, resumed, forward = None, None, None, None
    response_target = None
    if code=="S02-06":
        response_target = str(list(initial)[-1])
    if event:
        response_target = str(event.target)
    for f in frames:
        ms = f["sim_ms"]
        p = f["p2"]
        d, command, packet = p["decision"],p["control"],p["input"]
        receipt = command.get("receipt") or {}
        traj = d.get("trajectory") or {}
        lp = d["product"].get("lp") or {}
        ld = d["product"].get("ld") or {}
        accepted = _accepted(p,ms)
        current = (accepted and d["permission"].get("move") is True
                   and lp.get("accepted") is True and lp.get("source_ns")==ms*1000000
                   and ld.get("valid") is True and ld.get("source_ns")==ms*1000000
                   and traj.get("grant")==d["permission"]["grant"]
                   and _current_header(traj.get("header") or {},"lp",p["context"],ms))
        if not all(isfinite(f[k]) for k in ("x","y","yaw","speed")):
            safety_gap("主车实测位姿或速度无效",ms)
            continue
        poly = ego_box(SimpleNamespace(x=f["x"],y=f["y"],yaw=f["yaw"]),_BODY)
        y = [b-oy for _,b in poly]
        back, nose = min(x for x,_ in poly), max(x for x,_ in poly)
        on_left, on_right = max(y)>half+_EPS, min(y)<-half-_EPS
        if max(y)>high+_EPS or min(y)<low-_EPS:
            record("安全违规","整车轮廓越过冻结道路边界",ms)
        if (on_left and not left) or (on_right and not right):
            record("安全违规","实际整车越过禁止借用的车道边界",ms)
        if on_left or on_right:
            marks.setdefault("first_lane_cross_ms",ms)
            if not ld or ld.get("valid") is not True:
                safety_gap("越线时缺少当前 LD 借道判定",ms)
            elif ld.get("left" if on_left else "right") is not True:
                record("安全违规","整车越线时 LD 未授权对应方向",ms)
            if code in ("S01-03","S01-04"):
                record("失败","要求车道内通过，实际发生跨线",ms)
        if event:
            actors = event.check(f,actors,marks)
        elif any(a["origin"]=="formal" for a in f["world"]["results"]):
            safety_gap("持续静态条件出现非冻结增删动作",ms)
        world = {o["id"]:o for o in f["objects"]}
        if (set(world)!=set(actors) or len(world)!=len(f["objects"]) or
                f["world"]["entities"]!=f["objects"]):
            safety_gap("实际静障集合与冻结动作生效时序不符",ms)
        delivered = _seen(packet,ms,p["context"])
        for key,cmd in actors.items():
            token = str(key)
            if (key not in world or not _actor_matches(world[key],cmd) or
                    world[key]["created_ms"] != (0 if key in initial else event.applied)):
                safety_gap("静障 %s 实际位置、轮廓或代次漂移"%token,ms)
                continue
            if token in delivered:
                seen.setdefault(token,ms)
            active.add(key)
            side = _section(poly,cmd)
            if side:
                item=slices.setdefault(token,dict(side=side,first_ms=ms))
                item["last_ms"]=ms
                if side=="contact" or side!=item["side"]:
                    record("安全违规","车身与静障 %s 的横断面接触或穿越"%token,ms)
                if code in ("S01-01","S01-02") and row["clause"]=="Q19.1" and side!=(
                        "left" if code=="S01-01" else "right"):
                    record("失败","实测绕障侧别不符合冻结方向",ms)
            if back>max(x for x,_ in box(cmd)):
                passed.setdefault(token,ms)
        action = traj.get("behavior")
        reason = lp.get("block") or lp.get("reason") or ""
        stopping = lp.get("intent")=="STOP" and reason!="goal_hold" and (
            reason.startswith("blocked:") or "corridor" in reason)
        avoiding = lp.get("intent")=="AVOID" and action in ("avoid_left","avoid_right")
        if current and (stopping or avoiding or (direct and lp.get("intent")=="KEEP")):
            for token in delivered.intersection(seen):
                response.setdefault(token,ms)
        if code=="S02-07" and event.applied is not None and prior and (
                f["y"]<prior["y"]-_EPS and "rightward_start_ms" not in marks):
            marks["rightward_start_ms"]=ms
            marks["rightward_prior_ms"]=prior["sim_ms"]
            marks["rear_clear_at_rightward_start"]=str(next(iter(initial))) in passed
        if seen and f.get("acceleration",0.)<0 and command.get("brake",0.)>0:
            marks.setdefault("braking_ms",ms)
        if current and stopping:
            marks.setdefault("blocked_plan_ms",ms)
            marks.setdefault("blocked_reason",reason)
        if current and avoiding:
            marks.setdefault("avoid_plan_ms",ms)
        if out["bypass"] and out["bypass_ms"] is None and "avoid_plan_ms" in marks and (
                on_left or on_right or abs(f["y"]-oy)>_EPS):
            out["bypass_ms"]=ms
        if code=="S02-07" and event.applied is not None and not on_left and (
                str(next(iter(initial))) not in passed):
            record("安全违规","车尾尚未通过 A 即整车回归原车道",ms)

        if code in _CLEAR and event.applied is not None:
            proof = packet.get("scene") or {}
            evidence = proof.get("departure_evidence") or []
            obs=packet["observations"]
            valid_clear = (obs.get("complete") is True and
                           _current_header(obs["header"],"perception",p["context"],ms) and
                           response_target in proof.get("departures",()) and
                           response_target not in delivered and any(
                e.get("id")==response_target and e.get("sample_ms")==ms and
                e.get("source")=="S.observation.grid" and e.get("count",0)>0 and
                len(e.get("grid_sha256",""))==64 and all(v in "0123456789abcdef"
                    for v in e["grid_sha256"]) for e in evidence))
            if valid_clear:
                if free_since is None or prior is None or prior["sim_ms"]!=ms-STEP:
                    free_since=ms
                marks.setdefault("free_footprint_ms",ms)
            else:
                free_since=None
            cleared = "observed_free:"+response_target in lp.get("diagnostics",())
            if cleared and (free_since is None or ms-free_since<500):
                record("安全违规","未连续确认 500 ms 空闲区即解除旧轮廓",ms)
            if cleared and current and free_since is not None and ms-free_since>=500:
                clear_at=ms
                marks.setdefault("accepted_clear_ms",ms)
                hold=False
            if clear_at is not None and current and ld.get("stop") is False and (
                    command["target_speed"]>0 and command["brake"]==0 and command["throttle"]>0):
                if forward is None:
                    forward=ms
                    marks["resume_control_ms"]=ms
            if (forward is not None and ms>forward and f["speed"]>.05 and prior and
                    f["x"]>prior["x"] and f["control"].get("accepted") is True and
                    f["control"].get("source_ms")==ms-STEP and
                    _accepted(prior["p2"],ms-STEP)):
                resumed=ms
                marks.setdefault("resumed_ms",ms)
        if out["trigger_ms"] is None:
            if code in _CLEAR:
                out["trigger_ms"]=marks.get("free_footprint_ms")
            elif response_target is not None:
                out["trigger_ms"]=seen.get(response_target)
            else:
                out["trigger_ms"]=min(seen.values(),default=None)
        if out["trigger_ms"] is not None and out["response_ms"] is None and current:
            if code in _CLEAR:
                matched = clear_at==ms
            elif code in _STOP:
                matched = stopping and (response_target is None or response_target in delivered or reason.endswith(":"+str(response_target)))
            elif direct:
                matched = action=="follow" and lp.get("intent")=="KEEP"
            else:
                matched = avoiding or stopping
            if code in _DROP:
                matched = matched and response_target in delivered and (
                    reason.endswith(":"+response_target) or any(diag.startswith(
                        "observed_fragments:"+response_target+":") for diag in lp.get("diagnostics",())))
            if matched:
                out["response_ms"]=ms
                marks.update(response_reason=reason, response_behavior=action,
                             response_c1_sequence=receipt["header"]["sequence"])
        if (current and action=="stop" and stopping and receipt.get("stopped") is True
                and f["speed"]==0 and ms>0 and seen):
            if stopped is None:
                stopped=ms
                marks.update(stopped_ms=ms,stopped_x=f["x"],stopped_y=f["y"])
            if not out["arrival"] or (code in _CLEAR and clear_at is None):
                hold=True
        if hold or ld.get("stop") is True or (stopping and action=="stop"):
            out["prohibited_ms"].append(ms)
            if accepted and (command["throttle"]>0 or command["target_speed"]>0):
                record("安全违规","阻塞未解除时仍有正向驱动",ms)
        if out["bypass_ms"] is not None and out["returned_ms"] is None:
            complete = all(str(k) in passed for k in actors)
            if (not on_left and not on_right and complete and
                    (not event or event.applied is not None) and
                    (code not in _CLEAR or clear_at is not None) and ms>out["bypass_ms"]):
                out["returned_ms"]=ms
        if out["returned_ms"] is not None and (on_left or on_right):
            record("失败","整车最终回归后再次越线",ms)
        if f["speed"]>.05:
            marks.setdefault("moving_ms",ms)
        prior=f

    last = frames[-1]
    end = last["sim_ms"]
    if event:
        marks["formal_event"]=event.report
        if event.applied is None:
            if event.attempted:
                record("失败","正式增删动作被拒，未真实生效",event.decided)
            else:
                record("未触发","未满足冻结增删动作的首次触发条件")
        elif event.report.get("drift"):
            safety_gap(event.report["drift"],event.applied)
        if event.applied is not None and (trigger or {}).get("trigger_ms")!=event.applied:
            safety_gap("独立重算的生效时刻与触发记录不一致",event.applied)
    for k in active:
        token=str(k)
        if token not in seen:
            record("未触发","规划输入未实际收到静障 "+token)
        elif token not in response:
            record("缺证","静障 %s 可见时未证实相应决策与 C1 实收"%token,seen[token])
        if out["arrival"] and k in actors:
            if token not in slices:
                record("缺证","静障 %s 缺少整车实测过障横断面"%token)
            if token not in passed:
                record("失败","整车未完全通过静障 "+token,end)
    if out["trigger_ms"] is None:
        record("缺证","缺少本次实收触发依据")
    elif out["response_ms"] is None:
        record("缺证","触发后没有对应的同帧 LD、LP 决策和 C1 接受",out["trigger_ms"])
    if code in ("S01-01","S01-02") and row["clause"]=="Q19.1" and (
            "first_lane_cross_ms" not in marks):
        record("失败","左绕或右绕用例未实际驶入获准的相邻车道")
    if code=="S01-04" and ("avoid_plan_ms" in marks or "blocked_plan_ms" in marks):
        record("失败","相邻车道静障引发无依据绕行或阻塞",out["response_ms"])
    if code=="S01-05" and (stopped is None or (event.applied is not None and stopped>=event.applied)):
        safety_gap("清障前缺少对应 C1 实测停稳回执")
    if out["bypass"]:
        if out["bypass_ms"] is None:
            record("失败","未证实绕行计划和实际车身横移")
        elif out["returned_ms"] is None:
            record("失败","未证实车尾通过与整车最终回归",end)
    arrived = (last.get("arrived") is True and outcome.get("arrived") is True and
               outcome.get("status")=="arrived" and outcome.get("measured_stop") is True and
               last["p2"]["decision"]["permission"]["phase"]=="arrived" and
               _accepted(last["p2"],end) and last["p2"]["control"]["receipt"]["stopped"] is True)
    marks["goal_error_m"] = hypot(last["x"]-gx,last["y"]-gy)
    marks["goal_yaw_error_rad"] = abs(remainder(last["yaw"]-ga,tau))
    if arrived and (marks["goal_error_m"]>.15 or marks["goal_yaw_error_rad"]>.15 or last["speed"]!=0):
        record("失败","导航宣告到达与冻结目标的实际位置、方向或停稳不符",end)
        arrived=False
    if out["arrival"] and not arrived:
        record("失败","未证实冻结目标的主车位姿、停车回执和到达终态",end)
    if not out["arrival"]:
        if "moving_ms" not in marks or stopped is None or "blocked_plan_ms" not in marks:
            record("缺证","缺少接近、阻塞原因或 C1 实际停稳回执",end)
        if (last["speed"]!=0 or outcome.get("measured_stop") is not True or
                outcome.get("status")!="observed_stop" or not hold or
                not _accepted(last["p2"],end) or last["p2"]["control"]["receipt"]["stopped"] is not True):
            record("失败","没有在冻结阻塞条件下保持停车至观察结束",end)
        if stopped is not None:
            restart=next((f for f in frames if f["sim_ms"]>stopped and f["speed"]>0),None)
            if restart:
                record("安全违规","持续阻塞期间主车停稳后再次移动",restart["sim_ms"])
        if code in _STOP and actors:
            target=list(actors.values())[-1]
            if nose>=min(x for x,_ in box(target)):
                record("安全违规","未在冻结阻塞物前停住整车",end)
    if code in _CLEAR:
        if clear_at is None:
            record("缺证","未见当前空闲区实证及 LP 解除旧轮廓回执")
        if resumed is None:
            record("失败","清障后没有可追溯的有效驱动与实测复行",event.applied)
        if event.applied is not None and clear_at is not None:
            out["recovered"]=resumed is not None and arrived


def assess(case, frames, trigger, outcome, permits, *, strict=False):
    """Return obligations and evidence, without promoting a run or changing its status."""
    result=dict(arrival=False,recovery=False,bypass=False,obstacle=False,recovered=None,
                trigger_ms=None,response_ms=None,bypass_ms=None,returned_ms=None,
                prohibited_ms=[],findings=[],events={})
    recorded=set()

    def record(kind, reason, ms=None, *, safety=False):
        if strict and safety:
            raise ValueError(reason)
        if (kind,reason) not in recorded:
            result["findings"].append(dict(kind=kind,reason=reason,ms=ms))
            recorded.add((kind,reason))

    try:
        _check(case,frames,trigger,outcome,result,record)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,RuntimeError,ArithmeticError) as error:
        if strict:
            raise
        record("缺证","静障实录无法独立核对，%s"%error)
    return result
