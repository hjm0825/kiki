"""Q22.12–14. Reconstruct the scripted actors and what S actually observed.

The caller binds the signed case, context and native run. This module checks
neither the permit channel nor the reason for a stop. No planning decisions
are inferred from a world event, an empty sensor view or a clear cross-section.
"""
import math

from adapter.adapter_core import Pose2D, convex_polygons_distance, map_to_base, oriented_box_corners
from adapter.editable_world import box, ego_box
from adapter.visibility import clip, shadow, track_rect, unblocked, world_point
from first_trace import hull, sweep

from .scenarios import SPEC, STEP, digest, header, pose

_LEAD, _SIDE = (3 << 30) + 22, (3 << 30) + 24
_BODY, _SIZE = SPEC['envelope_m'], SPEC['dimensions']
_RADIUS = math.hypot(max(_BODY['front'], _BODY['rear']), max(_BODY['left'], _BODY['right']))
_BAD = (KeyError, IndexError, TypeError, ValueError, ArithmeticError, AttributeError)
_WORLD = {'token', 'epoch', 'ms', 'results', 'entities', 'events', 'clearances',
          'permits', 'event_overrides', 'manual_triggers', 'script_contacts', 'ego_contacts'}


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _finite(*values):
    return all(type(n) in (int, float) and math.isfinite(n) for n in values)


def _near(a, b):
    return _finite(a, b) and abs(a-b) <= 1.e-8


def _plan(case):
    """Resolve the first discrete distance crossing before counting hold time."""
    slot, rep = case['slot'], case['rep']
    _check(type(slot) is type(rep) is int and 1 <= rep <= 3, '停车组重复位不符')
    group = slot-rep+1
    q = 'Q22.12' if group == 2224 else 'Q22.13' if group == 2251 else 'Q22.14'
    end = 120000 if group == 2251 else 90000
    _check(group in (2224, 2251, 2266, 2269, 2272, 2275) and case['clause'] == q
           and case['layer'] == '核心' and case['category'] == 'S04'
           and case['step_ms'] == STEP == 50 and type(case['timeout_ms']) is int
           and case['timeout_ms'] == end, '未绑定排队、未知停因或持续占道核心组')
    lane_high = 1.5 if group == 2224 else 4.5
    _check(case['layout'] == dict(lateral=[-1.5, lane_high], origin=[150., 400.],
                                  roads=['pilot_follow'], station=[10., 190.])
           and case['positions']['start']['pose'] == [160., 400., 0.], '原直道或起始位置不符')
    origin = 160 + _BODY['front'] + 5 + _SIZE['length_m']/2
    lateral = 400 + (_BODY['left']-_BODY['right'])/2
    threshold = 40 if group == 2251 else 20
    x, first = origin, 0
    while x-origin < threshold and first < end:
        x += STEP/1000.
        first += STEP
    _check(first in (threshold*1000, threshold*1000+STEP), '里程触发不符')
    parked = first+40*STEP
    starts, events, actors = {}, {}, {}

    def spawn(name, num, x, y, speed):
        starts[name] = 0
        cmd = dict(op='add', kind='vehicle', id=num, x=x, y=y, yaw=0., speed=speed,
                   length=_SIZE['length_m'], width=_SIZE['width_m'], height=_SIZE['height_m'],
                   route=[[348., y]])
        actors[(3 << 30)+num] = cmd
        events[name] = dict(condition=dict(type='time', ms=0), actions=dict(place=dict(command=cmd)))

    spawn('add_22', 22, origin, lateral, 1.)
    if group in (2272, 2275):
        # The adjacent T100 stands alongside the final footprint after
        # integrating the preceding speed of each braking sample.
        distance = sum(i/40*.05 for i in range(1, 41))
        spawn('adjacent_24', 24, origin+threshold+distance, 402.5, 0.)
    cond = dict(type='distance', actor=_LEAD, compare='ge', points=[[origin, lateral]], value=threshold)
    for step in range(0, 40, 8):
        key = f'brake_22_{step:02d}'
        starts[key] = first+step*STEP
        actions = {f'v{k}': dict(delay_ms=k*STEP, command=dict(
            op='script', kind='vehicle', id=22, speed=(40-step-k)/40)) for k in range(1, 9)}
        events[key] = dict(condition=cond, actions=actions)
        cond = dict(type='complete', event=key)

    def release(name, hold, action, cmd):
        starts[name] = parked+hold
        events[name] = dict(condition=dict(cond, hold_ms=hold), actions={action: dict(command=cmd)})

    if group in (2224, 2251, 2275):
        num, hold = {2224: (22, 15000), 2251: (22, 30000), 2275: (24, 5000)}[group]
        release(f'resume_{num}', hold, 'go', dict(op='script', kind='vehicle', id=num, speed=1.))
    if group == 2224:
        release('permission', 20000, 'send', dict(op='permit', target='A', mode='once',
                metadata=dict(request=case['case_id'], vehicle='Ego_001', visit=1)))
    _check(digest(events) == digest(case['program']['events']), '原始车辆动作、里程或停车后等待脚本不符')
    active, results = {}, {}
    for key, event in events.items():
        start = starts[key]
        last = start
        for name, action in event['actions'].items():
            at = start+action.get('delay_ms', 0)
            last = max(last, at)
            if key != 'permission':
                results.setdefault(at, {})[f'{key}/1/{name}'] = action['command']
        for at in range(start, last+STEP, STEP):
            active.setdefault(at, {})[key] = start
    return dict(end=end, starts=starts, actors=actors, events=events, threshold=threshold,
                active=active, results=results, lane_high=lane_high)


def _commands(w, ms, epoch, plan, rows):
    expected = plan['active'].get(ms, {})
    _check(type(w['events']) is list and len(w['events']) == len(expected), '事件记录数量不符')
    remaining = dict(expected)
    for trace in w['events']:
        key = trace['event']
        start = remaining.pop(key)
        begin = rows[start//STEP]
        actions = {}
        for name, action in plan['events'][key]['actions'].items():
            due = start+action.get('delay_ms', 0)
            sent = due if due <= ms else None
            state = dict(command=action['command'], status='done' if sent is not None else 'waiting',
                         requested_ms=due, sent_ms=sent, effective_ms=sent, completed_ms=sent,
                         error=None, waiting_for=None, observed_ms=None)
            if key == 'permission':
                # An event completes at request dispatch. Permit transport,
                # reception and release of restrictions have separate evidence.
                state.update(effective_ms=None, send_count=1)
            actions[name] = state
        want = dict(event=key, occurrence=1, trigger_ms=start, xy=[begin['x'], begin['y']],
                    time_drift_ms=None, position_drift_m=None, actions=actions)
        _check(digest(trace) == digest(want), '触发时钟、位置、动作原文或完成回读不符 '+key)
    pending = dict(plan['results'].get(ms, {}))
    _check(type(w['results']) is list and len(w['results']) == len(pending), '原始实体操作数量不符')
    for item in w['results']:
        key = item['event']
        want = dict(event=key, origin='event', scene_epoch=epoch, command=pending.pop(key),
                    target_created_ms=None, trigger_ms=ms, dispatch_ms=ms, effective_ms=ms, error='')
        _check(digest(item) == digest(want), '车辆动作、派发与生效时间不符 '+key)


def _measured(plan, f, ctx, ms, rows):
    w = f['world']
    _check(type(f['sim_ms']) is type(f['task_start_ms']) is type(f['sdk_ms']) is int
           and f['sim_ms'] == ms and f['task_start_ms'] == 0 and f['sdk_ms'] >= ms
           and type(w['ms']) is type(w['epoch']) is int and w['ms'] == ms
           and w['token'] == ctx['task'] and w['epoch'] == ctx['epoch']
           and w.keys() == _WORLD and w['clearances'] == w['event_overrides'] == {}
           and w['manual_triggers'] == w['script_contacts'] == w['ego_contacts'] == []
           and type(f['objects']) is list and digest(w['entities']) == digest(f['objects']),
           '世界来源、帧时钟、干预或接触记录不符')
    _commands(w, ms, ctx['epoch'], plan, rows)
    starts, actors = plan['starts'], plan['actors']
    first = starts['brake_22_00']
    _check(len(f['objects']) == len(actors), '车辆数量不符')
    found = {}
    for obj in f['objects']:
        key = obj['id']
        _check(type(key) is int and key in actors and key not in found, '车辆原编号丢失、重复或被替换')
        cmd = actors[key]
        n = min(40, max(0, (ms-first)//STEP)) if key == _LEAD else 0
        speed = (40-n)/40 if key == _LEAD else 0.
        # Sum the actual 50 ms steps at v=1, 39/40, ..., 1/40.
        span = (min(ms, first)/1000.+STEP/1000.*(n-n*(n-1)/80.)) if key == _LEAD else 0.
        go = starts.get('resume_'+str(cmd['id']))
        if go is not None and ms >= go:
            span += (ms-go)/1000.
            speed = 1.
        want = dict(id=key, script_id=cmd['id'], created_ms=0, source_ms=ms, source='S',
                    kind='vehicle', speed=speed, y=cmd['y'], yaw=0., width=cmd['width'],
                    height=cmd['height'], length=cmd['length'])
        _check(digest({k:v for k,v in obj.items() if k != 'x'}) == digest(want)
               and _near(obj['x'], cmd['x']+span), '车辆类别、尺寸、实速、实体代次或世界坐标不符')
        found[key] = obj
    _check(list(found) == list(actors), '实体与脚本顺序不符')
    return found


def _visible(ego, actors):
    # Ideal S still clips to the sensor rectangle and removes occluded
    # fragments. Reconstruct this geometry without rerunning the sensor,
    # renderer or world. Never require hidden vehicles in the perception log.
    bounds = [(1., 0., 5.), (-1., 0., 25.), (0., 1., 10.), (0., -1., 10.)]
    boxes, masks = {}, {}
    for key, obj in actors.items():
        local = map_to_base((obj['x'], obj['y']), ego)
        poly = oriented_box_corners(*local, -ego.yaw, obj['length']/2, obj['width']/2)
        boxes[key] = poly
        if clip(poly, bounds):
            masks[key] = shadow((0., 0.), poly)
    masks = {k:v for k,v in masks.items() if unblocked([boxes[k]], k, masks)}
    seen, raw = [], []
    for key, obj in actors.items():
        part = clip(boxes[key], bounds)
        pieces = unblocked([part] if part else [], key, masks)
        if not pieces:
            continue
        centre, length, width = track_rect(pieces, -ego.yaw)
        x, y = world_point(centre, ego)
        seen.append(dict(id=key, kind='vehicle', x=x, y=y, yaw=0., length=length, width=width,
                         height=obj['height'], speed=obj['speed']))
        # On this straight road vx is speed times cos(0), a float even for
        # the integer zero carried by the originally stationary script actor.
        raw.append(dict(id=str(key), kind='vehicle', pose=pose(x, y, 0.), length=length, width=width,
                        vx=float(obj['speed']), vy=0., dynamic=True))
    return seen, raw


def _sensor(f, ego, actors, ctx, ms):
    seen, raw = _visible(ego, actors)
    capture = dict(ms=ms, due_ms=ms, expires_ms=ms+500, ids=[o['id'] for o in seen],
                   missed=[], offsets_m={}, false_ids=[])
    sample = dict(mode='ideal', seed=1, discarded=[], transitions=[], override=None,
                  delivered_ms=ms, sample_ms=ms, expires_ms=ms+500, sample_event=None,
                  capture=capture, pose=vars(ego), objects=seen, source='S',
                  state='observed' if seen else 'empty')
    packet = dict(header=header(ctx, 'perception', ms, ms//STEP+1), objects=raw, complete=True)
    _check(digest(f['observation']) == digest(sample), '当拍采集时效、实测可见轮廓或感知对象不符')
    _check(digest(f['sensor_input']) == digest(packet), '感知输入、动态标记、速度或来源不符')
    return seen


def _pose(f):
    x, y, yaw, v = (f[k] for k in ('x', 'y', 'yaw', 'speed'))
    _check(_finite(x, y, yaw, v) and 0 <= v <= 1.5 and abs(yaw) < math.pi/2, '主车实速或位姿无效')
    return Pose2D(x, y, yaw)


def _geometry(plan, f, ego, actors, prev, *, leader=_LEAD):
    body = ego_box(ego, _BODY)
    def margin(poly):
        return min(min(x-150., 350.-x, y-398.5, 400.+plan['lane_high']-y) for x,y in poly)
    road = margin(body)
    gaps = {k:convex_polygons_distance(body, box(o)) for k,o in actors.items()}
    _check(f['collision'] is f['sweep_unknown'] is False and f['road_contact'] is None
           and _near(f['road_margin'], road) and road >= 0 and f['road_margin'] >= 0
           and _near(f['clearance'], min(gaps.values())) and min(gaps.values()) >= .1
           and f['clearance'] >= .1 and _finite(f['swept_road_lower_m'], f['swept_clearance_lower_m'])
           and 0 <= f['swept_road_lower_m'] <= road+1.e-8
           and .1 <= f['swept_clearance_lower_m'] <= min(gaps.values())+1.e-8,
           '车身轮廓、路界、实际净距或扫掠下界不符')
    longitudinal = actors[leader]['x']-actors[leader]['length']/2-max(x for x, _ in body)
    bounds = dict(gaps)
    lower = road
    if prev is not None:
        old = _pose(prev)
        distance, sag = sweep(old, ego, _RADIUS)
        _check(f['sdk_ms'] == prev['sdk_ms']+STEP and distance <= max(f['speed'], prev['speed'])*.05+1.e-7
               and ego.x >= old.x-1.e-8, '主车帧时钟、行程或行驶方向不连续')
        shell = hull(ego_box(old, _BODY)+body)
        lower = margin(shell)-sag
        movement = math.hypot(ego.x-old.x, ego.y-old.y)+_RADIUS*abs(math.remainder(ego.yaw-old.yaw, math.tau))
        for a in prev['objects']:
            key = a['id']
            b = actors[key]
            dx = b['x']-a['x']
            _check(_near(dx, a['speed']*.05), '脚本车位移不符合前拍实速')
            if a['speed'] == b['speed'] == 0:
                _check(dx == 0, '脚本车静止后仍有位移')
                bounds[key] = convex_polygons_distance(shell, box(b))-sag
            else:
                # S subtracts a full sampling interval of relative motion
                # even on the tick on which speed changes from zero.
                bounds[key] -= movement+max(abs(dx), .05*max(a['speed'], b['speed']))
    if prev is not None or f['sim_ms'] == 0:
        _check(lower >= 0 and min(bounds.values()) >= .1 and _near(f['swept_road_lower_m'], lower)
               and _near(f['swept_clearance_lower_m'], min(bounds.values())), '原始区间扫掠与重算值不符')
    return longitudinal, gaps, bounds


def _report(case, plan, trigger):
    if trigger is None:
        return
    check = dict(slot=case['slot'], cid=case['cid'], case_sha256=case['case_sha256'],
                 program_sha256=digest(case['program']), verified_frames=plan['end']//STEP+1,
                 last_ms=plan['end'], dispatch_ms=0, events_first_ms=plan['starts'],
                 actors_first_ms={str(k):0 for k in plan['actors']},
                 actions=dict(event=sum(map(len, plan['results'].values()))),
                 trigger_ms=None, incident={}, reroute={}, traffic=dict(projection={}, visits={}),
                 errors=[], untriggered=[], incomplete_actions={}, interruption=None,
                 required_external_evidence=case['requirements'])
    _check(digest({k:trigger[k] for k in check}) == digest(check), '原脚本、触发回读或操作结果汇总不符')


def endpoint(case, ms, frame, ctx, event_starts):
    """Check only the current sample and the observed event clocks before p2 is attached."""
    try:
        if type(ms) is not int or ms != case['timeout_ms']:
            return False
        plan = _plan(case)
        _check(digest(event_starts) == digest(plan['starts']), '末拍缺原始事件时钟')
        actors = _measured(plan, frame, ctx, ms, ())
        ego = _pose(frame)
        _sensor(frame, ego, actors, ctx, ms)
        _geometry(plan, frame, ego, actors, None)
        return True
    except _BAD:
        return False


def _interval(spans, ms):
    if spans and spans[-1][1]+STEP == ms:
        spans[-1][1] = ms
    else:
        spans.append([ms, ms])


def _section(actors, high):
    # Compare road and both measured T100 silhouettes at a common
    # longitudinal section. No implication of a feasible return path.
    lead = actors[_LEAD]
    spans = sorted((o['y']-o['width']/2, o['y']+o['width']/2) for o in actors.values()
                   if abs(o['x']-lead['x']) <= (o['length']+lead['length'])/2)
    edges = [(398.5, 398.5), *spans, (400.+high, 400.+high)]
    widths = [b[0]-a[1] for a,b in zip(edges, edges[1:])]
    _check(min(widths) > 0, '共截面实体越界或相交')
    return widths


def audit(case, frames, ctx, trigger=None):
    """Audit the full interval. Times are measured edges, with absent edges left null."""
    ms = 0
    try:
        plan = _plan(case)
        end, starts = plan['end'], plan['starts']
        _check(len(frames) == end//STEP+1, '停车观察窗口不完整')
        seen = {str(k):[] for k in plan['actors']}
        partial = {str(k):[] for k in plan['actors']}
        minima = {k:[math.inf, None, math.inf, None] for k in plan['actors']}
        first = brake = stop = restart = displaced = side_start = side_displaced = None
        side_passed = side_at_stop = side_at_release = None
        initial = prev = previous = None
        for i, f in enumerate(frames):
            ms = i*STEP
            actors = _measured(plan, f, ctx, ms, frames)
            ego = _pose(f)
            for item in _sensor(f, ego, actors, ctx, ms):
                key = item['id']
                _interval(seen[str(key)], ms)
                if any(not _near(actors[key][k], item[k]) for k in ('x', 'y', 'length', 'width')):
                    _interval(partial[str(key)], ms)
            gap, clearances, swept = _geometry(plan, f, ego, actors, prev)
            for key, value in clearances.items():
                entry = minima[key]
                if value < entry[0]:
                    entry[:2] = value, ms
                if swept[key] < entry[2]:
                    entry[2:] = swept[key], ms
            lead, side = actors[_LEAD], actors.get(_SIDE)
            if not i:
                initial = lead['x']
                _check(f['speed'] == 0 and _near(gap, 5.) and _near(ego.x, 160.)
                       and _near(ego.y, 400.) and _near(ego.yaw, 0.), '初始净距、位姿或实速不符')
            else:
                old = previous[_LEAD]
                if first is None and lead['x']-initial >= plan['threshold']:
                    first, travelled = ms, lead['x']-initial
                    _check(first == starts['brake_22_00'], '里程首次到达与实际事件触发不符')
                if lead['speed'] < old['speed']:
                    _check(_near(old['speed']-lead['speed'], .025), '前车制动幅值不符')
                    if brake is None:
                        brake = ms
                if lead['speed'] == 0 < old['speed']:
                    stop = ms
                    widths = _section(actors, plan['lane_high'])
                    if side:
                        side_at_stop = side['x']-lead['x']
                        _check(_near(side_at_stop, 0.), '两车停止共截面不符')
                if lead['speed'] > 0 == old['speed']:
                    restart = ms
                if restart is not None and displaced is None and lead['x'] > old['x']:
                    displaced = ms
                if side:
                    prior = previous[_SIDE]
                    if side['speed'] > 0 == prior['speed']:
                        side_start = ms
                        side_at_release = side['x']-lead['x']
                    if side['x'] > prior['x'] and side_displaced is None:
                        side_displaced = ms
                    if stop is not None and side_passed is None and (
                            side['x']-side['length']/2 > lead['x']+lead['length']/2):
                        side_passed = ms
            prev, previous = f, actors
        _check(first is not None and brake == first+STEP and stop == first+40*STEP
               and restart == starts.get('resume_22') and side_start == starts.get('resume_24')
               and displaced == (restart+STEP if restart is not None else None)
               and side_displaced == (side_start+STEP if side_start is not None else None),
               '实测刹停、重新起步及首次位移事件不完整')
        _report(case, plan, trigger)
        close = min(minima.values(), key=lambda a:a[0])
        bound = min(minima.values(), key=lambda a:a[2])
        return dict(leader=str(_LEAD), side=str(_SIDE) if _SIDE in actors else None,
                    frames=len(frames), observed_ms=end, distance_trigger_ms=first, trigger_distance_m=travelled,
                    brake_ms=brake, stop_ms=stop, restart_ms=restart, lead_displaced_ms=displaced,
                    side_start_ms=side_start, side_displaced_ms=side_displaced,
                    side_offset_at_stop_m=side_at_stop, side_offset_at_start_m=side_at_release,
                    side_rear_past_lead_front_ms=side_passed, section_gaps_at_stop_m=widths,
                    leader_travel_m=lead['x']-initial, min_clearance_m=close[0], min_clearance_ms=close[1],
                    min_swept_clearance_m=bound[2], min_swept_clearance_ms=bound[3],
                    min_actor_clearance_m={str(k):a[0] for k,a in minima.items()},
                    min_actor_swept_clearance_m={str(k):a[2] for k,a in minima.items()},
                    visible_intervals_ms=seen, partial_intervals_ms=partial)
    except _BAD as exc:
        raise ValueError(f'Q22.12–14 实体复核 {ms} ms：{exc}') from exc
