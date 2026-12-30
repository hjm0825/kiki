"""可见观测与业务设施到 P2 的单向适配。不得向规划器传入脚本或评价真值。"""
from collections import OrderedDict
from copy import deepcopy
from hashlib import sha256
from math import ceil, floor, cos, hypot, isfinite, remainder, sin, tau
from numbers import Real
from time import monotonic_ns
from types import SimpleNamespace

from adapter.adapter_core import convex_polygons_distance, map_to_base
from adapter.editable_world import ego_box, object_id
from adapter.traffic_permits import wire
from .scenarios import SPEC, STEP, digest, header

_SHAPE = SPEC["envelope_m"]
_PERSON = str(object_id(dict(id=25, kind="pedestrian")))
_RENAMED = str(object_id(dict(id=26, kind="pedestrian")))
_KINDS = {"pedestrian": "pedestrian", "vehicle": "vehicle", "car": "vehicle",
          "wall": "wall", "forklift": "forklift"}
_SIDE = {"左": "left", "右": "right", "前": "front", "后": "rear"}


def _number(x):
    if isinstance(x, bool) or not isinstance(x, Real) or not isfinite(x):
        raise ValueError("输入应为有限实数")
    return float(x)


def _stamp(ms):
    if type(ms) is not int or ms < 0:
        raise ValueError("时刻须为非负整数毫秒")
    return ms


def _params(case):
    return case.get("condition", {}).get("params", {})


def _pose(x, y):
    return dict(x=_number(x), y=_number(y), yaw=0.)


def _ld(decision):
    return (decision or {}).get("product", {}).get("ld") or {}


def _coord(points, origin):
    x0, y0, angle = origin
    return [((_number(x)-x0)*cos(angle)+(_number(y)-y0)*sin(angle),
             (_number(y)-y0)*cos(angle)-(_number(x)-x0)*sin(angle)) for x, y in points]


def _zone(case, key, element, kind):
    """S05–S07 已签认的直路，以实际任务起点为 s=0。"""
    pos = case["positions"]
    origin = pos["start"]["pose"]
    length, offset = _coord([pos["goal"]["pose"][:2]], origin)[0]
    start = 0.
    if kind == "traffic" and "_straight" in case:
        start, length = case["_straight"]
    if length <= start or abs(offset) > 0.02:
        raise ValueError("该业务区域须先取得对应路线上的投影")
    vertices = _coord(element["points"], origin)
    if not vertices:
        raise ValueError("业务区域缺少有效几何")
    u, v = zip(*vertices)
    if min(v) > 0. or max(v) < 0. or max(u) < start or min(u) > length:
        return None
    return dict(id=key, kind=kind, first_s=max(start, min(u)), last_s=min(length, max(u)),
                enabled=element.get("enabled", True), required=True)


def _traffic(case, key, area, elements):
    z = _zone(case, key, area, "traffic")
    if z is None:
        return None
    origin = case["positions"]["start"]["pose"]
    z["stops"] = []
    for trigger, point in sorted(area["entries"].items()):
        edge = elements[trigger]
        stop = elements[point]
        if edge.get("kind") != "trigger" or stop.get("kind") != "stop" or stop["area"] != key:
            raise ValueError("入口、停车点或区域关系不一致")
        line = _coord(edge["points"], origin)
        if not line or not min(v for _, v in line) <= 0 <= max(v for _, v in line):
            continue
        [(s, lateral)] = _coord(stop["points"], origin)
        if abs(lateral) <= 0.05:
            z["stops"].append(dict(id=point, s=s))
    # Retain no-match and tied entries. The LD must actively block both.
    return z


def _permit(case, context, ms, sent, area, visits, previous):
    """Validate the observed S wire and its visit before binding the LD request."""
    when = _stamp(sent["sent_ms"])
    label = sent["target"]
    meta = sent.get("metadata", {})
    owner = sent["visit"]
    original = visits.get(label, {})
    expiry = _stamp(meta.get("expires_ms", case.get("timeout_ms", 180000)))
    if when > ms or ms-when > STEP or sent.get("replay_seq") is not None:
        return None, "stale_or_replayed"
    if not area or sent["raw"] != wire(area["zone"], when):
        return None, "wrong_region_or_stamp"
    if not owner.get("inside") or not owner.get("stop") or owner.get("entered_ms", ms+1) > when:
        return None, "not_an_active_visit"
    if not original.get("inside") or any(owner.get(k) != original.get(k)
        for k in ("visit", "entered_ms", "entry", "stop", "zone")):
        return None, "visit_changed"
    if (meta.get("vehicle") != context["ego"] or meta.get("request") != case["case_id"]
            or meta.get("visit") != owner["visit"]):
        return None, "wrong_vehicle_request_or_visit"
    if (meta.get("map_version", str(context["map"])) != str(context["map"])
            or meta.get("business_version", str(context["scene"])) != str(context["scene"])):
        return None, "wrong_configuration"
    if expiry <= ms:
        return None, "expired_authorization"
    matches = [v for v in previous.get("visits", []) if v.get("zone") == label and v.get("inside")
               and v.get("stop_id") == owner["stop"] and v.get("request")
               and v.get("arrived_ns") == owner["entered_ms"]*1_000_000]
    if len(matches) != 1 or not previous.get("valid"):
        return None, "request_pending" if when == ms else "request_not_observed"
    v = matches[0]
    if v.get("accepted_sequence") == sent["seq"]:
        return None, "already_received"
    h = header(context, "traffic", when, sent["seq"], ttl=expiry-when)
    h["instance"] = "S.Traffic/" + context["task"]
    return dict(header=h, zone=label, request=v["request"], visit=v["visit"],
                granted=True, continuous=False, quality_ok=False), "delivered"


def _inbox(case, context, ms, packet, elements, previous, scene):
    permits = packet.get("permits") or {}
    visits = permits.get("visits", {})
    sends = list(permits.get("sends", ()))
    last = permits.get("last_send")
    if last and last["sent_ms"] == ms-STEP and last["seq"] not in {s["seq"] for s in sends}:
        sends.append(last)
    for sent in sends:
        signal, reason = _permit(case, context, ms, sent, elements.get(sent["target"]),
                                 visits, previous)
        scene["permit_inbox"].append(dict(sequence=sent["seq"], reason=reason,
                                          sent_ms=sent["sent_ms"]))
        if signal is not None:
            scene["signals"].append(signal)


def _dock(case, context, ms, frame, key, element, scene):
    """Only fixed finite edges and current body measurements cross this port."""
    pos = case["positions"]
    origin = pos["start"]["pose"]
    length, offset = _coord([pos["goal"]["pose"][:2]], origin)[0]
    if length <= 0 or abs(offset) > 0.02:
        raise ValueError("月台路线待计算投影")
    points = element["points"]
    if len(points) < 2:
        raise ValueError("缺少月台边缘")
    p = _params(case)
    direction = {"仅左侧": "left", "仅右侧": "right"}.get(p.get("direction"), "any")
    scene["zones"].append(dict(id=key, kind="dock", first_s=0., last_s=length,
                               dock_side=direction, required=True))
    # Same physical threshold as Q24.6. No old value is reissued after loss.
    if case.get("clause") == "Q24.6" and _number(frame["x"]) >= 190.:
        scene["input_events"].append("dock_measurement_interrupted")
        return
    state = SimpleNamespace(**{k: _number(frame[k]) for k in ("x", "y", "yaw")})
    body = ego_box(state, _SHAPE)
    parallel = max(x for x, _ in body) >= min(x for x, _ in points) and (
        min(x for x, _ in body) <= max(x for x, _ in points))
    if element.get("mode") == "exact" and parallel:
        gap = _number(element["distance"])
        if gap < 0:
            raise ValueError("月台精确量不能为负")
        side = _SIDE.get(p.get("side"), "left")
        scene["dock"].append(dict(header=header(context, "S.exact_dock", ms, ms//STEP+1),
                                  section=context["ego"], zone=key, side=side, clearance_m=gap))
    else:
        for a, b in zip(points, points[1:]):
            scene["dock_edges"].append(dict(header=header(context, "S.dock_geometry", ms, ms//STEP+1),
                                             zone=key, a=_pose(*a), b=_pose(*b)))


def _obs_zone(case, key, item):
    z = _zone(case, key, item, "obs_check")
    if z is None:
        return None
    p = _params(case)
    mode = item.get("mode", _SIDE.get(p.get("shape"), "left"))
    span = _number(item.get("distance") or p.get("extent_m") or 3.)
    if span <= 0:
        raise ValueError("区域检测距离无效")
    left, right, front, rear = (_SHAPE[k] for k in ("left", "right", "front", "rear"))
    bounds = {"left": (-rear, front, left, left+span),
              "right": (-rear, front, -right-span, -right),
              "front": (front, front+span, -right, left),
              "rear": (-rear-span, -rear, -right, left)}
    if mode == "polygon":
        polygon = case["obs_rule"]["polygon"]
    else:
        x0, x1, y0, y1 = bounds[mode]
        polygon = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    kind = {"行人": "pedestrian", "普通车辆": "vehicle", "叉车": "forklift"}.get(
        p.get("target"), "pedestrian")
    if p.get("included") is False:
        kind = "vehicle" if kind == "pedestrian" else "pedestrian"
    action = p.get("action", "限速")
    z.update(detect_kind=kind, detect_front=front+(span if mode == "front" else 0.),
             detect_rear=rear+(span if mode == "rear" else 0.),
             detect_left=left+(span if mode == "left" else 0.),
             detect_right=right+(span if mode == "right" else 0.),
             detect_polygon=[_pose(*point) for point in polygon],
             detect_stop=action == "停车", no_avoid=action == "禁止绕障",
             release_ms=int(1000*_number(p.get("safe_hold_s", 0))))
    if action == "限速":
        z["limit"] = _number(p.get("rule_limit_mps") if p.get("rule_limit_mps") is not None
                             else item["speed"])
    if p.get("fault") == "必需规则加载失败":
        z["enabled"] = False
    return z


def _axis(case, previous):
    """Select the next occurrence of the same physical straight on a directed loop."""
    edges = case.get("graph", {}).get("edges", [])
    if not any(edge.get("occurrence", 1) > 1 for edge in edges):
        return case
    # A route can start on a feeder and terminate on a second visit to
    # the regulated straight. Clip each pass to its actual graph extent.
    traffic = case.get("category") == "S05"
    reference = (case["positions"]["goal"]["road"] if traffic else
                 "s04_slow" if case["clause"] == "Q22.25" else case["positions"]["start"]["road"])
    straight = None
    station = _number(previous.get("station", 0.))
    cursor, offset = 0., 0.
    visit = 1
    for edge in edges:
        path = edge["center"]
        length = sum(hypot(a["x"]-b["x"], a["y"]-b["y"]) for a, b in zip(path,path[1:]))
        if edge.get("source_id") == reference:
            point = path[0]
            delta, _ = _coord([(point["x"], point["y"])], case["positions"]["start"]["pose"])[0]
            if traffic:
                projected = _coord([(p["x"], p["y"]) for p in path],
                                   case["positions"]["start"]["pose"])
                if (any(abs(y) > .02 for _, y in projected) or
                        any(b[0] <= a[0] for a, b in zip(projected, projected[1:]))):
                    raise ValueError("重复通行区域未匹配同向直线路段")
                straight = (delta, projected[-1][0])
            offset = cursor-delta
            visit = edge["occurrence"]
            if cursor+length+6. >= station:
                break
        cursor += length
    if traffic:
        if straight is None or not any(e.get("source_id") == reference and
                                       e.get("occurrence", 1) > 1 for e in edges):
            raise ValueError("环路缺少重复通行区域的道路证据")
        return dict(case, _axis_offset=offset, _occurrence=visit, _straight=straight)
    return dict(case, _axis_offset=offset, _occurrence=visit)


def _shift(zone, axis):
    if not zone:
        return
    offset = axis.get("_axis_offset", 0.)
    zone["first_s"] += offset
    zone["last_s"] += offset
    for stop in zone.get("stops", []):
        stop["s"] += offset


def _receipt(context, ms, frame, grant=None):
    actual = frame.get("execution_receipt") or {}
    h = actual.get("header", {})
    return bool(actual.get("accepted") is True and actual.get("stopped") is True and
                type(actual.get("grant")) is int and actual["grant"] > 0 and
                (grant is None or actual["grant"] == grant) and h.get("context") == context and
                h.get("source") in ("control", "c1") and h.get("instance") == context["task"] and
                type(h.get("stamp_ms")) is int and type(h.get("expires_ms")) is int and
                0 <= h["stamp_ms"] <= ms < h["expires_ms"] and
                abs(_number(frame["speed"])) <= .05)


def _vehicle_points(obj):
    pose = obj["pose"]
    dx, dy = .5*_number(obj["length"]), .5*_number(obj["width"])
    if dx <= 0 or dy <= 0:
        raise ValueError("遮挡物缺少可信尺寸")
    angle = _number(pose["yaw"])
    return [(pose["x"]+x*cos(angle)-y*sin(angle), pose["y"]+x*sin(angle)+y*cos(angle))
            for x, y in ((dx,dy),(dx,-dy),(-dx,-dy),(-dx,dy))]


def _hidden(eye, screen, obj):
    """Discard a partially obscured box instead of leaking its hidden extent."""
    anchor = tuple(screen["pose"][k] for k in ("x", "y", "yaw"))
    origin, = _coord([eye], anchor)
    limits = screen["length"]/2., screen["width"]/2.
    for corner in _coord(_vehicle_points(obj), anchor):
        begin, end = 0., 1.
        for p, q, extent in zip(origin, corner, limits):
            if abs(q-p) < 1.e-10:
                if abs(p) > extent:
                    begin, end = 1., 0.
                    break
            else:
                u, v = sorted(((-extent-p)/(q-p), (extent-p)/(q-p)))
                begin, end = max(begin, u), min(end, v)
        if begin <= end and begin < 1.:
            return True
    return False


def _warehouse(mapping, case, ms, observed, frame, packet):
    # No actor script, world entity or future trigger is inspected here.
    if frame is None or packet is None:
        raise ValueError("遮挡试验需要当前实测与现场通道")
    context = observed["header"]["context"]
    channel = packet.get("s04") or {}
    token = channel.get("screen_id")
    pose = tuple(_number(frame[k]) for k in ("x", "y", "yaw"))
    if mapping.last_pose is not None:
        when, prior = mapping.last_pose
        if when == ms and prior != pose:
            mapping.odometry = False
        elif when != ms:
            half = abs(remainder(pose[2]-prior[2], tau))/2.
            arc = hypot(pose[0]-prior[0],pose[1]-prior[1])*(half/sin(half) if half else 1.)
            if ms-when != STEP or arc > SPEC["kinematics"]["maximum_speed_mps"]*STEP/1000.+1.e-6:
                mapping.odometry = False
            mapping.distance += arc
    mapping.last_pose = ms, pose
    previous_screen = mapping.screen
    if token is not None:
        mapping.screen = str(token)
    if not mapping.screen:
        return observed
    screen = next((obj for obj in observed["objects"] if str(obj["id"]) == mapping.screen), None)
    current = (observed.get("complete") is True and
               observed["header"]["stamp_ms"] == ms < observed["header"]["expires_ms"])
    rebound = previous_screen is not None and previous_screen != mapping.screen
    if rebound:
        # Only an uninterrupted observation of the same stationary screen
        # can bind a new track ID. The odometer belongs to the ego and exit
        # event, never to a detector ID. A missing/changed shape is not proof.
        previous = mapping.screen_observation
        matched = (current and screen and previous and mapping.last_screen == ms-STEP and
                   previous["kind"] == screen["kind"] == "vehicle" and
                   previous["vx"] == previous["vy"] == screen["vx"] == screen["vy"] == 0. and
                   not any(str(o["id"]) == previous_screen for o in observed["objects"]) and
                   all(hypot(x-a,y-b)<=1.e-6 for (x,y),(a,b) in
                       zip(_vehicle_points(previous),_vehicle_points(screen))))
        if not matched:
            mapping.odometry = False
    origin = case["positions"]["start"]["pose"]
    station, _ = _coord([pose[:2]], origin)[0]
    visible = list(observed["objects"])
    if screen and current:
        eye = pose[0]+_SHAPE["front"]*cos(pose[2]), pose[1]+_SHAPE["front"]*sin(pose[2])
        visible = [obj for obj in visible if obj is screen or not _hidden(eye,screen,obj)]
        lo = min(a for a, _ in _coord(_vehicle_points(screen), origin))
        if mapping.approach is None:
            mapping.approach = max(0.,lo-_SHAPE["front"]-.5)
        mapping.last_screen = ms
        mapping.screen_observation = deepcopy(screen)
    if mapping.approach is None:
        return dict(observed, objects=visible)
    # Require positive clearance evidence, not a single missing screen.
    if mapping.screen in {str(x) for x in observed.get("confirmed_departures", ())} and current:
        mapping.cleared = True
    elif screen:
        mapping.cleared = False
    if (current and screen and not mapping.started and
            abs(mapping.approach-station) <= .30 and _receipt(context,ms,frame)):
        mapping.started = True
        mapping.probe_start = mapping.distance
    # Q22.24 warehouse_out has a surveyed conflict station. This is map
    # geometry, not a scripted target pose, appearance time or trajectory.
    from representative_s04_map import axis
    layout = axis(case["condition"])
    boundary = layout.crossing-layout.span[0] if layout.crossing is not None else None
    if boundary is None:
        raise ValueError("仓库出口缺少测绘冲突边界")
    verified = max(0.,boundary-station-_SHAPE["front"]-1.5)
    for obj in visible:
        if obj is screen:
            continue
        coords = _coord(_vehicle_points(obj),origin)
        if min(y for _, y in coords) > _SHAPE["left"]+.10 or max(y for _, y in coords) < -_SHAPE["right"]-.10:
            continue
        if max(x for x, _ in coords) >= station-_SHAPE["rear"]:
            verified = min(verified,max(0.,min(x for x, _ in coords)-station-_SHAPE["front"]))
    policy = _params(case)["comparison"]
    permissions = (channel.get("probe_permitted") is True and
                   channel.get("probe_ms") == ms and bool(channel.get("probe_source")))
    data = dict(event="warehouse/"+context["ego"]+"/"+context["task"],
                verified_space_m=verified if current and screen else 0.,
                max_travel_m=_number(policy["max_m"]), max_speed_mps=_number(policy["suggest_mps"]),
                reserve_m=.10, permitted=bool(permissions and screen and current),
                odometry_valid=mapping.odometry,
                travelled_m=max(0.,mapping.distance-mapping.probe_start) if mapping.started else 0.)
    return dict(observed, objects=visible, visibility=dict(
        limit=data, approach_s=mapping.approach, started=mapping.started,
        screen_current=bool(screen and current), cleared=mapping.cleared,
        rebound=rebound, odometry_valid=mapping.odometry))


def _sight_input(scene, view, context, ms, previous, frame):
    key = "warehouse_stop"
    stop = view["approach_s"]
    # Leave the completed wait registered until the rear axle exits. No
    # position, signal or deadline can impersonate a measured stop.
    scene["zones"].append(dict(id=key,kind="wait",first_s=0.,last_s=stop+0.8,
                               wait_ms=0,stops=[dict(id=key, s=stop)]))
    permission = (previous or {}).get("permission", {})
    stopped = _receipt(context,ms,frame,permission.get("grant"))
    scene["sight"] = dict(stopped=stopped, blocked=not view["cleared"],
                          started=view["started"], screen_current=view["screen_current"])
    if view.get("rebound"):
        scene["input_events"].append("screen_reidentified" if view["odometry_valid"]
                                     else "screen_identity_unverified")
    if not view["started"] or view["cleared"]:
        return
    grant = permission.get("context") == context and permission.get("move") is True
    entry = dict(view["limit"])
    entry["permitted"] = bool(entry["permitted"] and entry["odometry_valid"] and grant and
                              permission.get("phase") == "running")
    scene["occlusion"] = entry


def _junction(scene, case, context, ms, observed, packet, elements, previous, frame):
    p = _params(case)
    channel = packet.get("s04") or {}
    axis = _axis(case,previous)
    visit_number = axis.get("_occurrence",1)
    for key, element in sorted(elements.items()):
        if not key.startswith("s04_stop_line") or element.get("kind") != "stop_line":
            continue
        suffix = key[len("s04_stop_line"):]
        slow = elements["s04_slow"+suffix]
        zone = _zone(axis,"s04_junction"+suffix,slow,"junction")
        if not zone:
            continue
        local = _coord(element["points"], case["positions"]["start"]["pose"])
        station = min(x for x,_ in local)-_SHAPE["front"]-.20
        if station < zone["first_s"] or station > zone["last_s"]:
            raise ValueError("停车线未匹配减速区")
        holds = p.get("holds_s", [p.get("forced_stop_s",0)])
        hold = _number(holds[min(visit_number-1,len(holds)-1)])
        need_signal = p.get("junction") == "受控"
        zone.update(limit=_number(slow["speed"]), advance_m=_number(p.get("slow_before_m",0.)),
                    mandatory_stop=hold>0 or p.get("junction") == "停车让行",
                    signal_required=need_signal, wait_ms=int(hold*1000),
                    no_borrow=p.get("borrow") is not True, no_overtake=p.get("overtake") is not True,
                    stops=[dict(id=key,s=station)])
        # Current, perceived conflict occupancy. LP still checks prediction
        # and the swept footprint even when a signal permits entry.
        conflict = False
        for obj in observed["objects"]:
            coords = _coord(_vehicle_points(obj), case["positions"]["start"]["pose"])
            xs, ys = zip(*coords)
            if max(xs) >= station+_SHAPE["front"] and min(xs) <= zone["last_s"] and (
                    max(ys) >= -scene["lane_right"] and min(ys) <= scene["lane_left"]):
                conflict = True
        zone["yield_conflict"] = conflict
        _shift(zone,axis)
        scene["zones"].append(zone)
        if not need_signal:
            continue
        actual = channel.get("signal")
        if (actual not in ("red","green") or channel.get("signal_ms") != ms or
                not channel.get("signal_source")):
            scene["input_events"].append("junction_signal_unverified")
            continue
        scene["junction_signal"] = dict(signal=actual, source=channel["signal_source"],
                                         stamp_ms=ms, zone=zone["id"])
        matches = [v for v in previous.get("visits", []) if v["zone"]==zone["id"] and v["inside"]]
        if len(matches) != 1:
            continue
        [visit] = matches
        h = header(context,"signal",ms,ms//STEP+1,ttl=STEP)
        h["instance"] = "S.signal/"+context["task"]
        scene["signals"].append(dict(header=h,zone=zone["id"],visit=visit["visit"],
                                     request=visit["request"],granted=actual=="green",
                                     continuous=False,quality_ok=True))


def _trusted_static_sensor(case):
    sensor = case.get("sensor") or {}
    return (sensor.get("mode") == "ideal" and sensor.get("occlusion") is True and
            sensor.get("noise_m") == 0 and sensor.get("miss_rate") == 0 and
            sensor.get("false_rate") == 0)


def _free_cells(spec, sample, bounds):
    # Test every grid cell covering the prior support, with an extra one-cell
    # halo. An out-of-view, unknown (-1), or occupied cell prevents release.
    size = _number(spec["resolution"])
    width, height = spec["width"], spec["height"]
    grid = sample.grid
    if (type(width) is not int or type(height) is not int or size <= 0 or
            min(width,height) <= 0 or not isinstance(grid, bytes) or len(grid) != width*height):
        return None
    x0, x1, y0, y1 = bounds
    corners = (map_to_base((x,y),sample.pose) for x in (x0,x1) for y in (y0,y1))
    x, y = zip(*corners)
    a, b = _number(spec["origin_x"]), _number(spec["origin_y"])
    left, right = floor((min(x)-a)/size)-1, ceil((max(x)-a)/size)+1
    low, high = floor((min(y)-b)/size)-1, ceil((max(y)-b)/size)+1
    if not (0 <= left < right <= width and 0 <= low < high <= height):
        return None
    if any(grid.count(0, j*width+left, j*width+right) != right-left for j in range(low,high)):
        return None
    return dict(cols=[left,right], rows=[low,high], count=(right-left)*(high-low),
                origin=[a,b], resolution_m=size, pose=[sample.pose.x,sample.pose.y,sample.pose.yaw],
                sample_ms=sample.ms, grid_sha256=sha256(grid).hexdigest())


def _visible_support(obj):
    p = obj["pose"]
    yaw = _number(p["yaw"])
    h, b = _number(obj["length"])/2, _number(obj["width"])/2
    if min(h,b) <= 0:
        raise ValueError("内接框尺寸无效")
    x, y = _number(p["x"]), _number(p["y"])
    dx = abs(cos(yaw))*h + abs(sin(yaw))*b
    dy = abs(sin(yaw))*h + abs(cos(yaw))*b
    return [x-dx, x+dx, y-dy, y+dy]


def sensor_input(mapper, case, ms, raw, frame, sample, previous, trigger, context):
    """Check the native grid against its own detections before a labelled input challenge."""
    view = mapper.map(case, ms, raw, frame, frame["world"], sample=sample,
                      previous_decision=previous) if mapper else raw
    if case.get("clause") != "Q27.3" or case.get("supplement"):
        return view
    # The synthetic perception overlay never authorizes clearing an obstacle
    # with native cells that cannot certify absence of this additional actor.
    overlay = dict(view)
    overlay.pop("confirmed_departures", None)
    overlay.pop("departure_evidence", None)
    return trigger.incident_view(ms, context, overlay, frame)


class ObservationMapper:
    """每次初始化一个实例。只对已交付的感知副本进行可追溯故障注入。"""
    def __init__(self):
        self.first_ms = None
        self.odometry = True
        self.last_pose = self.approach = self.last_screen = self.screen = None
        self.screen_observation = None
        self.started = self.cleared = False
        self.distance = self.probe_start = 0.
        self.identity = None
        self.last = None
        self.support = {}

    def _confirm_empty(self, case, ms, observed, sample):
        # Only a fresh, actually delivered S observation may certify clearance.
        # Never consult the scenario program, evaluation truth or future script.
        if not _trusted_static_sensor(case):
            return observed
        if (sample is None or not observed.get("complete") or sample.event is not None or
                not (sample.ms == ms == observed["header"]["stamp_ms"] and
                     sample.due <= ms < min(sample.expires,observed["header"]["expires_ms"]))):
            return observed
        now = {str(o["id"]) for o in observed["objects"]}
        actual = {str(o["id"]): o for o in sample.objects}
        if now != actual.keys() or len(now) != len(sample.objects) or len(now) != len(observed["objects"]):
            raise ValueError("当前感知框与栅格源的目标标识不一致")
        for obj in observed["objects"]:
            if obj.get("kind") != "static" or obj.get("dynamic") is not False:
                continue
            key = str(obj["id"])
            raw = actual[key]
            # The grid can clear only a support observed in this same input
            # stream. A copied ID with a different shape is not that proof.
            if (raw.get("kind") != "static" or raw.get("speed") != 0 or
                    obj.get("vx") != 0 or obj.get("vy") != 0 or
                    any(raw.get(k) != obj.get(k) for k in ("length", "width")) or
                    any(raw.get(k) != obj["pose"].get(k) for k in ("x", "y", "yaw"))):
                raise ValueError("静态可见轮廓与本次感知来源不符")
            x,y,u,v = _visible_support(obj)
            a,b,c,d = self.support.get(key, (x,y,u,v))
            self.support[key] = [min(a,x),max(b,y),min(c,u),max(d,v)]
        evidence = []
        for key in sorted(self.support.keys() - now):
            box = self.support[key]
            region = _free_cells(case["sensor"]["grid"], sample, box)
            if region is not None:
                evidence.append(dict(id=key, source="S.observation.grid", footprint=box, **region))
        if not evidence:
            return observed
        return dict(observed, confirmed_departures=[r["id"] for r in evidence],
                    departure_evidence=evidence)

    def map(self, case, ms, observed, frame=None, packet=None, sample=None, previous_decision=None):
        if case.get("clause") not in ("Q25.7", "Q22.24") and sample is None:
            return observed
        identity = _run_id(case, observed)
        if self.identity not in (None, identity) or (self.last is not None and ms < self.last):
            raise ValueError("观测适配器不得跨主车、任务或时钟代次复用")
        self.identity, self.last = identity, _stamp(ms)
        if case.get("clause") == "Q22.24":
            return _warehouse(self, case, ms, observed, frame, packet)
        if case.get("clause") != "Q25.7":
            return self._confirm_empty(case, ms, observed, sample)
        hits = [o for o in observed["objects"] if str(o["id"]) == _PERSON]
        if len(hits) > 1:
            raise ValueError("同次观测存在重复对象")
        # Q25.7 challenges a live area restriction, not the first far-field
        # detection. The previous LD result is authoritative when supplied.
        # Standalone replay can also reconstruct entry from the actual delivery
        # and measured pose without querying the event script or entity truth.
        if self.first_ms is None and previous_decision is not None:
            ld = _ld(previous_decision)
            permission = previous_decision.get("permission") or {}
            if (ms >= STEP and ld.get("valid") is True and
                    ld.get("source_ns") == (ms-STEP)*1_000_000 and
                    permission.get("context") == observed["header"]["context"] and
                    f"obs_check:q25_area:{_PERSON}" in ld.get("events",())):
                self.first_ms = ms-STEP
        elif (self.first_ms is None and frame and frame.get("sim_ms") == ms and hits and
              observed.get("complete") is True and
              observed["header"]["stamp_ms"] == ms < observed["header"]["expires_ms"]):
            element = case["program"]["elements"]["q25_area"]
            zone = _obs_zone(case,"q25_area",element)
            measured = tuple(frame[k] for k in ("x","y","yaw"))
            station = _coord([measured[:2]],case["positions"]["start"]["pose"])[0][0]
            if (zone and zone["enabled"] and zone["first_s"] <= station <= zone["last_s"] and
                    hits[0]["kind"] == zone["detect_kind"]):
                body = _coord(_vehicle_points(hits[0]), measured)
                area = [(p["x"],p["y"]) for p in zone["detect_polygon"]]
                if convex_polygons_distance(body,area) <= 1.e-9:
                    self.first_ms = ms
        if self.first_ms is None or ms <= self.first_ms:
            return observed
        p = _params(case)
        failure = p.get("fault")
        if failure == "目标编号变化" and hits:
            if any(str(o["id"]) == _RENAMED for o in observed["objects"]):
                raise ValueError("换号与已有观测冲突")
            return dict(observed, objects=[dict(o, id=_RENAMED) if str(o["id"]) == _PERSON else dict(o)
                                           for o in observed["objects"]])
        if failure == "持续断流":
            return dict(observed, complete=False, objects=[])
        if failure == "短暂漏检" and ms == self.first_ms+STEP:
            return dict(observed, objects=[dict(o) for o in observed["objects"]
                                           if str(o["id"]) != _PERSON])
        return observed


def _run_id(case, observed):
    c = observed["header"]["context"]
    return case["case_id"], c["ego"], c["task"], c["epoch"], c["scene"]


_mappers = OrderedDict()


def map_observation(case, ms, observed, frame=None, packet=None, previous_decision=None):
    if case.get("clause") not in ("Q25.7", "Q22.24"):
        return observed
    key = _run_id(case, observed)
    if ms == 0 or key not in _mappers:
        if len(_mappers) >= 32:
            _mappers.popitem(last=False)
        _mappers[key] = ObservationMapper()
    _mappers.move_to_end(key)
    return _mappers[key].map(case, ms, observed, frame, packet, previous_decision=previous_decision)


def _weather(frame, context, ms, scene):
    source = frame.get("weather") or {}
    native = source.get("native") or {}
    if native.get("quality") != "valid":
        return
    stamp = _stamp(native["received_ms"]) - (frame.get("sdk_ms", ms)-ms)
    if stamp < 0 or stamp > ms or ms-stamp >= 100:
        scene["input_events"].append("weather_not_current")
        return
    fields = native.get("values") or {}
    reading = dict(header=header(context, "environment", stamp, stamp//STEP+1),
                   origin=native.get("topic") or "TAD Sim", modeled=False)
    for src, field in (("rain_mmh", "rain_mm_h"), ("visibility_m", "visibility_m")):
        if src in fields and fields[src] is not None:
            reading[field] = _number(fields[src])
    if "rain_mm_h" in reading or "visibility_m" in reading:
        scene["weather"] = reading


def _road_policy(case, context, scene):
    """Intersect the approved task with the current directed road, never widen it."""
    p = _params(case)
    group = case.get("category")
    edges = case.get("graph", {}).get("edges", [])
    deny = p.get("borrow") is False or p.get("borrow") == "禁止"
    if group in ("S01","S02","S03") and not edges:
        raise ValueError("道路约束缺少有向图")
    if group in ("S01","S02"):
        # S01-07 can authorize the right side with no space there. Do not
        # transpose the vehicle, invent a lane, or use scripted obstacle gaps.
        side = p.get("borrow")
        if side not in ("左","右","禁止"):
            raise ValueError("静态绕障缺少借道方向")
        if any((edge["borrow_left"] and side != "左") or
               (edge["borrow_right"] and side != "右") for edge in edges):
            deny = True
            scene["input_events"].append("borrow_conflicts_with_map")
        scene["overtake"] = False
    if group == "S03":
        # These references are single lanes. The walls are sensor input,
        # never a map width, passability bit or preset narrow-mode selector.
        samples = [item for edge in edges for item in edge["widths"]]
        if not samples or any(edge["borrow_left"] or edge["borrow_right"] for edge in edges):
            raise ValueError("单车道几何或路权不一致")
        left = min(_number(item[1]) for item in samples)
        right = min(_number(item[2]) for item in samples)
        if min(left,right) <= 0 or max(left,right) > 3.+1e-6:
            raise ValueError("单车道超出已核实道路边界")
        scene.update(lane_left=left, lane_right=right, overtake=False)
    if group == "S04":
        # The SDK verifies the full compiled case once on load. Bind the
        # authorization fields again to the scene and map at each use.
        if (int(case["case_sha256"][:13],16) != context["scene"] or
                int(case["bundle_id"][:13],16) != context["map"] or
                digest(case["condition"]) != case["cid"]):
            raise ValueError("动态场景路权与冻结版本不符")
        borrow = p.get("borrow") is True
        overtake = borrow and p.get("overtake") is True
        opposing = p.get("lanes") == "双向两车道"
        mapped = any(edge.get("opposite") is not None for edge in edges)
        opposite_grant = opposing and overtake and p.get("occupy_opposite") is True
        if mapped != opposite_grant or (p.get("occupy_opposite") is True and not opposite_grant):
            raise ValueError("对向占道须同时核实双向道路、相邻有向图、借道与超车许可")
        scene.update(overtake=overtake, left_opposing=opposing, allow_opposing=opposite_grant)
        if not borrow and any(e["borrow_left"] or e["borrow_right"] for e in edges):
            deny = True
        if borrow:
            scene["road_policy"] = dict(
                source="Q28-R1/condition.params", condition_sha256=case["cid"],
                case_sha256=case["case_sha256"], map_sha256=case["map_sha256"],
                map=context["map"], scene=context["scene"], task=context["task"],
                borrow=borrow, overtake=overtake, left_opposing=opposing,
                occupy_opposite=opposite_grant)
    if deny:
        scene["zones"].append(dict(id="no_borrow", kind="limit", first_s=0.,
                                   last_s=1_000_000., no_borrow=True, no_reverse=False))


def build_scene(case, context, ms, observed, frame, world_packet, previous_decision):
    """白名单传递。场地几何属于配置，感知对象只取自 observed，不读取世界实体。"""
    _stamp(ms)
    if frame.get("sim_ms", ms) != ms or world_packet.get("ms", ms) != ms:
        raise ValueError("场景输入不在当前时刻")
    p = _params(case)
    lane = _number(p.get("lane_m", p.get("lane_width_m", 3.)))
    if lane <= 0:
        raise ValueError("车道几何无效")
    scene = dict(lane_left=lane/2., lane_right=lane/2., zones=[], signals=[], dock=[],
                 dock_edges=[], tracks=[], departures=[], input_events=[], permit_inbox=[],
                 overtake=p.get("overtake") is True, forbid_avoid=p.get("forbid_avoid") is True,
                 allow_opposing=False)
    clipped = (_trusted_static_sensor(case) and observed.get("complete") is True and
               observed["header"].get("stamp_ms") == ms < observed["header"]["expires_ms"])
    for obj in observed["objects"]:
        track = dict(id=str(obj["id"]), kind=_KINDS.get(obj.get("kind"), "unknown"),
                     occluded=obj.get("occluded") is True)
        # S fits each rectangle inside a visible convex fragment. It can
        # shift or turn while the physical surface remains stationary.
        if (clipped and obj.get("kind") == "static" and obj.get("dynamic") is False and
                obj.get("vx") == obj.get("vy") == 0):
            track["visible_fragment"] = True
        scene["tracks"].append(track)
    # Explicit, current observation confirmations only. Empty detections and
    # script completion are never proof that a conflict disappeared.
    if observed.get("complete"):
        scene["departures"] = [str(x) for x in observed.get("confirmed_departures", [])]
        if observed.get("departure_evidence"):
            scene["departure_evidence"] = deepcopy(observed["departure_evidence"])
    caps = [_number(p[k]) for k in ("speed_limit_mps", "limit_mps") if k in p]
    # The S execution guard uses the strictest speed of the frozen graph,
    # even on a faster approach edge. Pass the same task-wide ceiling to LD
    # from the first tick. Preserve the independent local junction rules.
    if case.get("category") == "S04":
        edges = case["graph"]["edges"]
        if not edges:
            raise ValueError("动态场景缺少执行道路限速")
        limiting = min(edges, key=lambda edge: _number(edge["speed_limit"]))
        guard_cap = _number(limiting["speed_limit"])
        if guard_cap < 0:
            raise ValueError("道路执行限速无效")
        caps.append(guard_cap)
        scene["input_events"].append(f"execution_speed_limit:{limiting['id']}:{guard_cap:g}")
    if caps:
        scene["speed_limit"] = min(caps)
    _weather(frame, context, ms, scene)
    if case.get("weather_bands"):
        scene["weather_required"] = True
        scene["weather_bands"] = [
            {k: band[k] for k in ("rain_at_least", "visibility_at_most", "speed_limit",
                                  "clearance_m", "headway_s", "no_borrow") if k in band}
            for band in case["weather_bands"]]
    permission = (previous_decision or {}).get("permission") or {}
    previous = _ld(previous_decision) if permission.get("context") == context else {}
    if previous.get("source_ns", -1) > ms*1_000_000:
        raise ValueError("不接受未来的场景判定")
    _road_policy(case, context, scene)
    if case.get("clause") == "Q22.24" and observed.get("visibility"):
        _sight_input(scene, observed["visibility"], context, ms, previous_decision, frame)
    elements = case.get("program", {}).get("elements", {})
    if not elements:
        elements = case.get("draft", {}).get("added", {})
    if case.get("clause") == "Q22.25":
        _junction(scene, case, context, ms, observed, world_packet, elements, previous, frame)
    chart = _axis(case,previous)
    for key, element in sorted(elements.items()):
        kind = element["kind"]
        zone = None
        if kind == "traffic":
            zone = _traffic(chart, key, element, elements)
        elif kind == "dock":
            _dock(case, context, ms, frame, key, element, scene)
        elif kind == "obs_check":
            zone = _obs_zone(case, key, element)
        elif kind in ("check", "nocheck"):
            zone = _zone(case, key, element, "legacy")
        if zone is not None:
            _shift(zone,chart)
            scene["zones"].append(zone)
    _inbox(case, context, ms, world_packet, elements, previous, scene)
    return scene


class PermitBridge:
    """本机实际传输边界。先匹配发布原文，再按 LD 受理序号回传，不推断车辆动作。"""
    def __init__(self):
        self._publications = []
        self._waiting = {}
        self._to_owner = []
        self._history = []
        self._sent = []
        self._received = []
        self._last_ms = -STEP
        self._changes = {}

    def publish(self, raw):
        self._publications.append(deepcopy(raw))

    def replies(self, ms):
        _stamp(ms)
        if any(item["observed_ms"] != ms-STEP for item in self._to_owner):
            raise ValueError("许可回显只可在下一实际步交付")
        items, self._to_owner = self._to_owner, []
        return deepcopy(items)

    def _record(self, ms, op, marker, status, why, **proof):
        received = dict(id=f"{op}/{marker}", op=op, source_ms=ms, status=status,
                        reason=why, evidence=deepcopy(proof))
        self._history.append(received)

    def _change(self, ms, op, key, value, status, why, **proof):
        uid = op, key
        if self._changes.get(uid) == value:
            return
        self._changes[uid] = value
        self._record(ms, op, f"{key}/{ms}", status, why, **proof)

    def _process_inputs(self, ms, scene, decision):
        ld = _ld(decision)
        if ld.get("source_ns") != ms*1_000_000:
            return
        for reading in ld.get("dock", []):
            if (reading.get("stamp_ns") != ms*1_000_000 or not ld.get("valid") or
                    reading.get("clearance_m") is None):
                continue
            self._change(ms, "dock_distance", reading["zone"],
                         ("current", reading["section"], reading["cap"]), "applied",
                         "current_whole_body_clearance", reading=reading)
        for z in scene.get("zones", []):
            key = z["id"]
            if z["kind"] == "dock" and not ld.get("valid") and "dock_" in ld.get("reason", ""):
                self._change(ms, "dock_distance", key, "invalid", "rejected", ld["reason"],
                             observations=scene["input_events"], zone=key)
            if z["kind"] != "obs_check":
                continue
            if not ld.get("valid"):
                if ld.get("reason") == "required_rule_unavailable:"+key:
                    self._change(ms, "obs_check", key, "missing", "rejected", ld["reason"], zone=key)
                continue
            current = [r for r in decision.get("product", {}).get("constraints", [])
                       if r.get("id") == key and r.get("kind") == "obs_check"]
            hit = tuple(e for e in ld.get("events", []) if e.startswith("obs_check:"+key+":"))
            missing = "obs_check_unobserved:"+key in ld.get("events", [])
            if current:
                reason = "detected" if hit else "unobserved_hold" if missing else "release_pending"
                self._change(ms, "obs_check", key, (reason, hit), "applied", reason,
                             rules=current, hits=list(hit), source_ns=ld["source_ns"])
            elif any(e.startswith("ended:"+key+":") for e in ld.get("events", [])):
                self._change(ms, "obs_check", key, "cleared", "applied", "constraint_removed",
                             zone=key, source_ns=ld["source_ns"])
            elif "obs_check_clear:"+key in ld.get("events", []):
                self._change(ms, "obs_check", key, "clear", "applied", "evaluated_clear",
                             zone=key, triggered=False, source_ns=ld["source_ns"])
        self._s04(ms, scene, decision, ld)

    def _s04(self, ms, scene, decision, ld):
        product = (decision or {}).get("product", {})
        lp = product.get("lp") or {}
        requested = scene.get("road_policy")
        if requested and ld.get("valid"):
            context = (decision.get("permission") or {}).get("context", {})
            actual = {k: ld.get(k) for k in ("left","right","overtake","avoid")}
            if (all(context.get(k) == requested[k] for k in ("map","scene","task"))
                    and all(type(v) is bool for v in actual.values())):
                op = "overtake_permission" if requested["overtake"] else "borrowing_permission"
                allowed_side = ((actual["left"] and (not requested["left_opposing"] or
                                                    requested["occupy_opposite"])) or actual["right"])
                observed = (allowed_side and actual["avoid"] and
                            actual["overtake"] == requested["overtake"])
                self._change(ms, op, "road", tuple(actual.values()),
                             "applied" if observed else "rejected",
                             "ld_rule_accepted" if observed else "ld_rule_restricted",
                             source_ns=ld["source_ns"], requested=requested, actual=actual)
        if ("occlusion" in scene and lp.get("source_ns") == ms*1_000_000 and
                "at_travel_limit" in lp and "travel_used" in lp and "travel_remaining" in lp):
            current = scene["occlusion"]
            accepted = lp.get("accepted") is True
            proof = dict(event=current["event"], stopped=scene["sight"]["stopped"],
                         insufficient=lp["at_travel_limit"], blocked=scene["sight"]["blocked"],
                         probe_active=accepted and lp.get("intent") == "CREEP",
                         travel_m=lp["travel_used"], remaining_m=lp["travel_remaining"],
                         source_ns=lp["source_ns"], motion_reason=lp.get("reason", ""))
            self._record(ms, "occlusion", ms, "applied" if accepted else "rejected",
                         "measured_probe_accounting" if accepted else "planner_rejected", **proof)
        for z in scene.get("zones", []):
            if z["kind"] != "junction" or not ld.get("valid"):
                continue
            visits = [v for v in ld.get("visits", []) if v.get("zone") == z["id"] and v.get("inside")]
            if len(visits) != 1:
                continue
            [visit] = visits
            proof = dict(visit=visit["visit"], zone=z["id"], source_ns=ld["source_ns"],
                         decision=visit["decision"], complete=visit["complete"],
                         timing=visit["timing"], grant=visit["granted"])
            signal = scene.get("junction_signal", {})
            if z.get("signal_required"):
                if signal.get("zone") != z["id"] or signal.get("stamp_ms") != ms:
                    continue
                proof.update(signal=signal["signal"], signal_source=signal["source"])
                verified = ((signal["signal"] == "green" and visit.get("granted") and
                             visit.get("accepted_sequence") == ms//STEP+1 and
                             visit.get("accepted_instance") == "S.signal/"+decision["permission"]["context"]["task"])
                            or (signal["signal"] == "red" and
                                f"denied_signal:{z['id']}:{ms//STEP+1}" in ld.get("events", [])))
                if not verified:
                    continue
            key = (proof["visit"], proof["decision"], proof.get("signal"), proof["timing"])
            self._change(ms, "junction", z["id"], key, "applied", "current_junction_checked", **proof)

    def observe(self, ms, packet, scene, decision):
        _stamp(ms)
        if ms <= self._last_ms or packet.get("ms", ms) != ms:
            raise ValueError("许可处理时钟重复或错代")
        self._last_ms = ms
        before = len(self._history)
        sends = packet.get("permits", {}).get("sends", [])
        if self._publications != [event["raw"] for event in sends]:
            raise ValueError("本步许可线文与 S 发布记录不符")
        self._publications.clear()
        for sent in sends:
            seq = sent["seq"]
            if type(seq) is not int or seq != len(self._sent)+1 or sent["sent_ms"] != ms:
                raise ValueError("许可发送顺序或源时刻不一致")
            self._sent.append(deepcopy(sent))
            self._waiting[seq] = deepcopy(sent)
        ld = _ld(decision)
        inbox = {item["sequence"]: item for item in scene.get("permit_inbox", [])}
        signals = {v["header"]["sequence"]: v for v in scene.get("signals", [])
                   if v["header"]["source"] == "traffic"}
        for seq, original in list(self._waiting.items()):
            item = inbox.get(seq)
            signal = signals.get(seq)
            sent_ms = original["sent_ms"]
            if not item or item["reason"] == "request_pending":
                if sent_ms == ms:
                    continue
                status, reason = "unconfirmed", "request_not_bound"
            elif item["reason"] != "delivered":
                status, reason = "rejected", item["reason"]
            elif not signal:
                status, reason = "unconfirmed", "signal_not_delivered"
            else:
                source = signal["header"]
                valid = (source["stamp_ms"] == sent_ms and source["expires_ms"] > ms and
                         signal["zone"] == original["target"] and ld.get("valid") and
                         ld.get("source_ns") == ms*1_000_000 and
                         (decision or {}).get("permission", {}).get("context") == source["context"])
                matched = [v for v in ld.get("visits", []) if v.get("inside") and v.get("granted")
                           and v.get("zone") == signal["zone"] and v.get("visit") == signal["visit"]
                           and v.get("request") == signal["request"] and v.get("accepted_sequence") == seq
                           and v.get("accepted_instance") == source["instance"]]
                if valid and len(matched) == 1:
                    ack = dict(raw=deepcopy(original["raw"]), observed_ms=ms,
                               monotonic_ns=monotonic_ns())
                    self._to_owner.append(ack)
                    self._received.append(dict(seq=seq, visit=deepcopy(matched[0]), **ack))
                    status, reason = "applied", "current_visit_accepted"
                elif valid and f"rejected_traffic:{signal['zone']}" in ld.get("events", []):
                    status, reason = "rejected", "ld_rejected"
                else:
                    status, reason = "unconfirmed", "no_matching_ld_acknowledgement"
            self._record(ms, "traffic_permit", seq, status, reason, sent_ms=sent_ms,
                         wire=original["raw"], signal=signal, sequence=seq)
            del self._waiting[seq]
        self._process_inputs(ms, scene, decision)
        if 'actor_drive' in scene:
            from .drive_channel import record
            record(self,ms,scene,decision)
        return deepcopy(self._history[before:])

    def report(self):
        return deepcopy(dict(sends=self._sent, received=self._received,
                             pending=list(self._waiting), receipts=self._history,
                             replies_pending=len(self._to_owner),
                             publications_pending=len(self._publications)))
