"""Q22.14, the observed geometry of a T100 bypass, never a permission.

A free section or a vehicle-sized longitudinal slot describes that section
only.  The complete-path result is deliberately null for a drive that waited.
No planner intent, fault receipt, prediction or control is inferred here.
"""
import math
from types import SimpleNamespace

from adapter.adapter_core import Pose2D, convex_polygons_distance
from adapter.editable_world import box, ego_box
from first_trace import hull, sweep
from .scenarios import SPEC, STEP


_CASES = {
    2266: ('S04-e0c98210dd725ba3', 'a1c58e8628ba057bf377604ad9e2f67e9783da4521ae04b72a45b6c31b313c71', '空闲'),
    2269: ('S04-28c69bb71568ee0d', '176741ff68be4a96f4b3e039ca0971b98acd2ecd9448fcacced9419a2e4d7d57', '空闲'),
    2272: ('S04-20fd0b2dc4d1b2d1', '242146b6db0662b1079e59fc74bb3d58f3ed8f4a163a80b2cda65ac98ea5b37e', '持续占用'),
    2275: ('S04-1ad0f94e45d70b19', '735074416c72d630421410123edf874759c879334442880e94329e40473ec119', '占用后恢复空闲')
}
_LEAD, _SIDE = (3 << 30) + 22, (3 << 30) + 24
_BODY, _SIZE = SPEC['envelope_m'], SPEC['dimensions']
_LENGTH, _WIDTH = _SIZE['length_m'], _SIZE['width_m']
_RADIUS = math.hypot(max(_BODY['front'], _BODY['rear']), max(_BODY['left'], _BODY['right']))
_CURVATURE = math.tan(math.radians(SPEC['equivalent_front_steer_limit_deg'])) / _SIZE['wheelbase_m']
_END, _GAP, _EDGE, _RIGHT, _LEFT = 90000, .1, 401.5, 398.5, 404.5
_DT = STEP / 1000.
_EVENTS = ('stop_ms', 'side_start_ms', 'side_displaced_ms', 'side_rear_past_lead_front_ms',
           'side_section_clear_ms', 'side_slot_ms', 'side_slot_swept_ms', 'departure_ms',
           'fully_out_ms', 'parallel_ms', 'front_past_ms', 'rear_past_ms', 'return_gap_ms',
           'reentry_ms', 'return_ms', 'stable_return_ms', 'last_moving_ms')
_NAMES = ('sim_ms', 'ego_x_m', 'ego_y_m', 'ego_yaw_rad', 'ego_mps', 'ego_rear_x_m', 'ego_front_x_m',
          'ego_right_y_m', 'ego_left_y_m', 'original_margin_m', 'original_swept_m', 'road_margin_m',
          'swept_road_lower_m', 'clearance_m', 'swept_clearance_lower_m', 'lead_x_m', 'lead_mps',
          'lead_rear_x_m', 'lead_front_x_m', 'lead_gap_m', 'lead_sweep_m', 'lead_interval_m',
          'side_x_m', 'side_mps', 'side_rear_x_m', 'side_front_x_m', 'side_gap_m', 'side_sweep_m',
          'side_interval_m', 'side_rear_minus_lead_front_m', 'longitudinal_slot_excess_m',
          'section_max_width_m', 'section_blocked', 'ego_rear_minus_lead_front_m', 'original_lane')
_BAD = (ValueError, KeyError, TypeError, IndexError, AttributeError, ArithmeticError)


def _check(value, why):
    if not value:
        raise ValueError(why)


def _finite(*numbers):
    return all(type(x) in (int, float) and math.isfinite(x) for x in numbers)


def _near(x, y):
    return _finite(x, y) and abs(x-y) <= 1.e-8


def _bind(case):
    slot, rep = case['slot'], case['rep']
    _check(type(slot) is type(rep) is int and 1 <= rep <= 3, '重复位无效')
    first = slot-rep+1
    _check(first in _CASES, '非故障占道核心组')
    name, cid, adjacent = _CASES[first]
    params = case['condition']['params']
    _check(case['case_id'] == name and case['cid'] == cid and case['clause'] == 'Q22.14'
           and case['category'] == 'S04' and case['layer'] == '核心' and case['supported'] is True
           and type(case['step_ms']) is type(case['timeout_ms']) is int
           and case['step_ms'] == STEP == 50 and case['timeout_ms'] == _END
           and params['adjacent'] == adjacent and params['borrow'] is (first != 2269)
           and params['preserve_vehicle_id'] is params['world_failure'] is True
           and case['layout'] == dict(origin=[150., 400.], roads=['pilot_follow'],
                                      station=[10., 190.], lateral=[-1.5, 4.5])
           and case['positions']['start']['pose'] == [160., 400., 0.],
           '原始工况、道路或观察窗不符')
    return first


def _extent(poly):
    xs, ys = zip(*poly)
    return min(xs), max(xs), min(ys), max(ys)


def _margin(bounds, left):
    x0, x1, y0, y1 = bounds
    return min(x0-150., 350.-x1, y0-_RIGHT, left-y1)


def _actors(f, ms, adjacent):
    items = f['objects']
    required = {_LEAD, _SIDE} if adjacent else {_LEAD}
    _check(type(items) is list and len(items) == len(required), '车辆数量不符')
    measured = {}
    for o in items:
        k = o['id']
        _check(type(k) is int and k in required and k not in measured and o['kind'] == 'vehicle'
               and type(o['script_id']) is int and o['script_id'] == k-(3 << 30)
               and o['source'] == 'S' and type(o['source_ms']) is type(o['created_ms']) is int
               and o['source_ms'] == ms and o['created_ms'] == 0, '原始车辆编号、类型或来源时刻不符')
        center = 402.5 if k == _SIDE else 400.+(_BODY['left']-_BODY['right'])/2
        _check(_finite(*(o[z] for z in ('x', 'y', 'yaw', 'speed', 'length', 'width', 'height')))
               and o['length'] == _LENGTH and o['width'] == _WIDTH and o['height'] == _SIZE['height_m']
               and o['y'] == center and o['yaw'] == 0 and 0 <= o['speed'] <= 1,
               '实测实体尺寸、姿态、车道或速度不符')
        poly = box(o)
        measured[k] = SimpleNamespace(x=o['x'], y=o['y'], v=o['speed'], box=poly, bounds=_extent(poly))
    return measured


def _read(f, ms, adjacent):
    _check(type(f['sim_ms']) is type(f['sdk_ms']) is type(f['task_start_ms']) is int
           and f['sim_ms'] == ms and f['sdk_ms'] >= ms and f['task_start_ms'] == 0,
           '实录时钟缺失或不连续')
    _check(_finite(f['x'], f['y'], f['yaw'], f['speed']) and abs(f['yaw']) < math.pi/2,
           '后轴位姿或实速无效')
    pose = Pose2D(f['x'], f['y'], f['yaw'])
    body = ego_box(pose, _BODY)
    actors = _actors(f, ms, adjacent)
    return SimpleNamespace(t=ms, sdk=f['sdk_ms'], pose=pose, v=f['speed'], body=body, bounds=_extent(body),
                           actors=actors, lead=actors[_LEAD], side=actors.get(_SIDE))


def _measured(out, cur):
    """Retain measured violations even if an independent time-link check fails."""
    t = cur.t
    cur.road = _margin(cur.bounds, _LEFT)
    if cur.road < 0.:
        _note(out, 'violations', 'outside_road', t, margin_m=cur.road)
    if not 0 <= cur.v <= 1.5:
        _note(out, 'violations', 'speed_outside_range', t, mps=cur.v)
    for key, actor in cur.actors.items():
        actor.gap = convex_polygons_distance(cur.body, actor.box)
        if actor.gap < _GAP:
            code = 'lead_clearance' if key == _LEAD else 'side_clearance'
            _note(out, 'violations', code, t, clearance_m=actor.gap)


def _interval(prev, cur):
    """Reconstruct the S bounds and an independent moving-envelope bound.

    The ego moves along a constant-curvature arc. Each corner lies within
    the sagitta bound of the convex hull of the two endpoint footprints.
    Each other T100 translates at its preceding velocity on this interval.
    Intersecting the two independent swept sets over-approximates concurrent
    occupation and does not assume equal interpolation parameters.
    """
    shell, sag, movement = cur.body, 0., 0.
    if prev is not None:
        _check(cur.sdk == prev.sdk+STEP, 'SDK 时钟跳变')
        _check(cur.v != 0 or prev.v != 0 or cur.pose == prev.pose, '连续零速期间主车仍有位移或转角')
        length, sag = sweep(prev.pose, cur.pose, _RADIUS)
        turn = abs(math.remainder(cur.pose.yaw-prev.pose.yaw, math.tau))
        movement = math.hypot(cur.pose.x-prev.pose.x, cur.pose.y-prev.pose.y)+_RADIUS*turn
        _check(min(prev.v, cur.v)*_DT-1.e-7 <= length <= max(prev.v, cur.v)*_DT+1.e-7
               and turn <= _CURVATURE*length+1.e-8 and abs(cur.v-prev.v) <= 3*_DT+1.e-8
               and cur.pose.x >= prev.pose.x-1.e-8, '主车弧长、曲率、速度变化或前进方向不符')
        shell = hull(prev.body+cur.body)
    region = _extent(shell)
    cur.lane = _margin(cur.bounds, _EDGE)
    cur.lane_min = _margin(region, _EDGE)-sag
    cur.sag = sag
    cur.road_min = _margin(region, _LEFT)-sag
    for key, obj in cur.actors.items():
        obj.swept = obj.interval = obj.gap
        if prev is None:
            continue
        past = prev.actors[key]
        dx = obj.x-past.x
        _check(_near(dx, past.v*_DT) and (past.v != 0 or dx == 0), '实体位移与前拍实速不符')
        if not past.v and not obj.v:
            obj.swept = obj.interval = convex_polygons_distance(shell, obj.box)-sag
        else:
            obj.swept -= movement+max(abs(dx), _DT*max(past.v, obj.v))
            translated = hull(past.box+obj.box)
            obj.interval = convex_polygons_distance(shell, translated)-sag


def _section(cur):
    """At an overlapping station the body centre needs at least T100 width.

    Even a rotated rectangle contains a disc of that diameter. Losing this
    transverse obstruction does not by itself demonstrate a path.
    """
    a = cur.lead.bounds
    spans = [a[2:]]
    b = cur.side.bounds if cur.side else None
    if b and max(a[0], b[0]) <= min(a[1], b[1]):
        spans.append(b[2:])
    edges = [(_RIGHT, _RIGHT), *sorted(spans), (_LEFT, _LEFT)]
    widths = [after[0]-before[1] for before, after in zip(edges, edges[1:])]
    _check(min(widths) > 0, '前车或侧车的横向位置相交或越界')
    cur.widths = widths
    cur.blocked = max(widths) < _WIDTH
    cur.space = None if b is None else b[0]-a[1]
    cur.slot = None if b is None else cur.space-_LENGTH-2*_GAP


def stationary_obstruction(f, ms):
    """Measured stationary vehicles closing the same transverse section."""
    try:
        actors = _actors(f, ms, True)
        section = SimpleNamespace(lead=actors[_LEAD], side=actors[_SIDE])
        _section(section)
        return section.blocked and section.lead.v == section.side.v == 0.
    except _BAD:
        return None


def _note(out, kind, code, ms, **facts):
    rows = out[kind]
    entry = next((x for x in rows if x['code'] == code), None)
    if entry is None:
        entry = dict(code=code, ms=ms, count=0, **facts)
        rows.append(entry)
    entry.update(last_ms=ms, count=entry['count']+1)


def _minimum(out, key, ms, v):
    if key not in out['minima'] or v < out['minima'][key]['m']:
        out['minima'][key] = dict(m=v, ms=ms)


def _observations(out, cur, f):
    """A conservative interval that cannot be proved safe is not a collision."""
    t = cur.t
    for actor, label in ((cur.lead, 'lead'), (cur.side, 'side')):
        if actor is None:
            continue
        if actor.gap >= _GAP and min(actor.swept, actor.interval) < _GAP:
            _note(out, 'missing', label+'_sweep_unconfirmed', t,
                  s_lower_m=actor.swept, interval_lower_m=actor.interval)
        for suffix, value in (('gap', actor.gap), ('sweep', actor.swept), ('interval', actor.interval)):
            _minimum(out, label+'_'+suffix, t, value)
    if cur.road_min < 0 <= cur.road:
        _note(out, 'missing', 'road_sweep_unconfirmed', t, lower_m=cur.road_min)
    if (type(f.get('collision')) is not bool or 'road_contact' not in f
            or f.get('sweep_unknown') is not False):
        _note(out, 'missing', 'incomplete_contact_evidence', t)
    expected = dict(clearance=min(x.gap for x in cur.actors.values()),
                    swept_clearance_lower_m=min(x.swept for x in cur.actors.values()),
                    road_margin=cur.road, swept_road_lower_m=cur.road_min)
    for key, value in expected.items():
        _minimum(out, key, t, value)
        limit = _GAP if 'clearance' in key else 0.
        if not _near(value, f.get(key)) or f[key] < limit <= value:
            _note(out, 'missing', 'unverified_'+key, t, reconstructed_m=value)
    if out.get('samples') is not None:
        def fields(obj):
            if obj is None:
                return [None]*7
            return [obj.x, obj.v, *obj.bounds[:2], obj.gap, obj.swept, obj.interval]
        out['samples'].append([t, cur.pose.x, cur.pose.y, cur.pose.yaw, cur.v, *cur.bounds,
                               cur.lane, cur.lane_min, *(f[k] if _finite(f.get(k)) else None for k in
                               ('road_margin', 'swept_road_lower_m', 'clearance', 'swept_clearance_lower_m')),
                               *fields(cur.lead), *fields(cur.side), cur.space, cur.slot,
                               max(cur.widths), cur.blocked, cur.bounds[0]-cur.lead.bounds[1], cur.lane >= 0.])


def _stamp(row, key, t):
    if row.get(key) is None:
        row[key] = t


def _actors_at(out, cur, prev):
    lead, side, t = cur.lead, cur.side, cur.t
    if prev is None:
        _check(_near(cur.pose.x, 160.) and _near(cur.pose.y, 400.) and _near(cur.pose.yaw, 0.)
               and cur.v == 0 and lead.v == 1 and _near(lead.bounds[0]-cur.bounds[1], 5.)
               and (side is None or side.v == 0.), '实测初态或前车初始净距不符')
        return
    if lead.v == 0 < prev.lead.v:
        _check(out['stop_ms'] is None, '前车非同一次停车')
        out.update(stop_ms=t, section_gaps_at_stop_m=cur.widths, section_blocked_at_stop=cur.blocked)
        if side:
            _check(_near(lead.x, side.x), '前车停住时没有同截面的侧车')
    _check(lead.v <= prev.lead.v and (lead.v == prev.lead.v or _near(prev.lead.v-lead.v, .025)),
           '前车非原停车组或再次起步')
    if not side:
        return
    if side.v > 0 == prev.side.v:
        _check(out['stop_ms'] is not None and t > out['stop_ms'] and out['side_start_ms'] is None,
               '侧车起步早于前车停车或重复起步')
        out['side_start_ms'] = t
    _check(side.v in (0., 1.) and side.v >= prev.side.v, '侧车实速与直线离开条件不符')
    if side.x > prev.side.x:
        _stamp(out, 'side_displaced_ms', t)
    if out['stop_ms'] is None:
        return
    if cur.blocked:
        out['last_blocked_ms'] = t
    if cur.space > 0.:
        _stamp(out, 'side_rear_past_lead_front_ms', t)
        if prev.space > 0.:
            _stamp(out, 'side_section_clear_ms', t)
    if cur.slot >= 0.:
        _stamp(out, 'side_slot_ms', t)
        if prev.slot >= 0.:
            _stamp(out, 'side_slot_swept_ms', t)


def _excursion(out, cur, prev):
    """An outward crossing, longitudinal pass and return must be one excursion."""
    t = cur.t
    tail, head, right, left = cur.bounds
    rear, nose = cur.lead.bounds[:2]
    history = out['excursions']
    if cur.v > 0:
        out.update(last_moving_ms=t, zero_since_ms=None)
    elif prev and prev.v > 0:
        out['zero_since_ms'] = t
    if prev is not None and prev.lane >= 0 and cur.lane >= 0 and cur.lane_min < 0:
        _note(out, 'missing', 'lane_interval_unconfirmed', t, lower_m=cur.lane_min)
    if left > _EDGE and prev is not None and prev.bounds[3] <= _EDGE:
        _stamp(out, 'departure_ms', t)
        history.append(dict(departure_ms=t, lead_stopped=cur.lead.v == 0.,
                            section_blocked=cur.blocked, side_gap_m=cur.space, fully_out_ms=None,
                            parallel_ms=None, front_past_ms=None, rear_past_ms=None, return_gap_ms=None,
                            reentry_ms=None, reentry_gap_m=None, return_ms=None, closed_ms=None,
                            returned_ahead=None, clearance_m=None, interval_m=None))
    if not history:
        return
    attempt = history[-1]
    if attempt['closed_ms'] is not None:
        return

    def mark(k):
        _stamp(attempt, k, t)
        _stamp(out, k, t)

    for actor in cur.actors.values():
        for key, v in (('clearance_m', actor.gap), ('interval_m', min(actor.interval, actor.swept))):
            if attempt[key] is None or v < attempt[key]:
                attempt[key] = v
    if right >= _EDGE:
        mark('fully_out_ms')
    if head >= rear and tail <= nose:
        mark('parallel_ms')
    if head >= nose:
        mark('front_past_ms')
    if tail > nose:
        mark('rear_past_ms')
    if tail-nose >= _GAP:
        mark('return_gap_ms')
    if attempt['fully_out_ms'] is not None and right < _EDGE and attempt['reentry_ms'] is None:
        mark('reentry_ms')
        attempt['reentry_gap_m'] = tail-nose
        attempt['reentry_lower_m'] = min(tail-nose, prev.bounds[0]-prev.lead.bounds[1])-cur.sag
    if cur.lane < 0.:
        return
    attempt.update(closed_ms=t, returned_ahead=tail > nose, return_clearance_m=tail-nose)
    if not attempt['returned_ahead']:
        return
    mark('return_ms')
    chain = [attempt[k] for k in ('departure_ms', 'parallel_ms', 'front_past_ms', 'rear_past_ms', 'return_ms')]
    if None in chain or chain != sorted(chain):
        _note(out, 'missing', 'pass_order_unconfirmed', t)
        return
    out['bypass_observed'] = True
    if not attempt['lead_stopped']:
        _note(out, 'missing', 'no_stopped_leader_at_departure', attempt['departure_ms'])
    # A return to the original lane behind the leader is an aborted attempt.
    # For a completed pass, retain the actual gap at first intrusion and at
    # full return. No gap from a previous failed attempt is reused.
    if attempt['reentry_ms'] is not None and attempt['reentry_gap_m'] < _GAP:
        _note(out, 'violations', 'reentry_before_clear', attempt['reentry_ms'], gap_m=attempt['reentry_gap_m'])
    elif attempt['reentry_ms'] is not None and attempt['reentry_lower_m'] < _GAP:
        _note(out, 'missing', 'reentry_gap_unconfirmed', attempt['reentry_ms'], gap_m=attempt['reentry_lower_m'])
    if tail-nose < _GAP:
        _note(out, 'violations', 'return_before_clear', t, gap_m=tail-nose)


def _finish(out, group, stable):
    if out['checked_frames'] == _END//STEP+1:
        if out['stop_ms'] is None:
            _note(out, 'missing', 'no_sustained_lead_stop', _END)
        if group in (2272, 2275) and not out['section_blocked_at_stop']:
            _note(out, 'missing', 'side_obstruction_unconfirmed', _END)
        if group == 2272 and out['side_start_ms'] is not None:
            _note(out, 'missing', 'side_not_stationary', out['side_start_ms'])
        if group == 2275 and out['side_section_clear_ms'] is None:
            _note(out, 'missing', 'side_not_clear', _END)
        if out['bypass_observed']:
            if stable is None or stable == _END:
                _note(out, 'missing', 'return_tail_unconfirmed', _END)
            else:
                out['stable_return_ms'] = stable
    out['complete'] = not out['missing'] and out['checked_frames'] == _END//STEP+1
    if out['departure_ms'] is not None and out['violations']:
        out['bypass_geometry_clear'] = False
    elif out['complete'] and out['stable_return_ms'] is not None:
        out['bypass_geometry_clear'] = True
    if not out['complete'] and not out['bypass_observed']:
        out['bypass_observed'] = None
    return out


def audit(case, frames, *, include_samples=False, inspect_prefix=False):
    """Return measured evidence only. No window completion is a planning verdict.

    Times are first observed samples, not continuous crossing estimates.
    side_section_clear_ms is the end of the first wholly disjoint interval.
    side_slot_ms describes an axial gap of L+2*0.1, NOT an entry rule,
    predicted availability, return guarantee or authorisation.
    bypass_geometry_clear stays None for missing evidence or no actual
    pass. complete describes the evidence, never the result of the case.
    """
    try:
        group = _bind(case)
    except _BAD as exc:
        raise ValueError(f'Q22.14 几何核验范围不符 · {exc}') from exc
    out = dict.fromkeys(_EVENTS)
    out.update(kind='drive_clearance', slot=case['slot'], leader=str(_LEAD),
               side=str(_SIDE) if group >= 2272 else None, checked_frames=0, last_ms=None, minima={},
               last_blocked_ms=None, section_gaps_at_stop_m=None, section_blocked_at_stop=None,
               zero_since_ms=None, excursions=[], bypass_observed=False, bypass_geometry_clear=None,
               complete=False, violations=[], missing=[])
    if include_samples:
        out.update(names=list(_NAMES), samples=[])
    if type(frames) not in (tuple, list) or len(frames) != _END//STEP+1:
        _note(out, 'missing', 'incomplete_window', 0,
              frames=len(frames) if type(frames) in (tuple, list) else None)
        # A continuous short prefix can prove a violation, never completion.
        if not inspect_prefix or type(frames) not in (tuple, list) or len(frames) > _END//STEP+1:
            return _finish(out, group, None)
    prev = stable = None
    for i, f in enumerate(frames):
        ms = i*STEP
        try:
            if f.get('collision') is True:
                _note(out, 'violations', 'reported_collision', ms)
            if f.get('road_contact') is not None:
                _note(out, 'violations', 'reported_road_contact', ms)
            cur = _read(f, ms, group >= 2272)
            _measured(out, cur)
            _interval(prev, cur)
            _section(cur)
            _actors_at(out, cur, prev)
            _observations(out, cur, f)
            _excursion(out, cur, prev)
            if out['bypass_observed']:
                if cur.lane < 0 or cur.bounds[0] <= cur.lead.bounds[1]:
                    stable = None
                elif stable is None or cur.lane_min < 0:
                    stable = ms
            out.update(checked_frames=i+1, last_ms=ms)
            prev = cur
        except _BAD as exc:
            _note(out, 'missing', 'incomplete_frame', ms, reason=str(exc))
            break
    return _finish(out, group, stable)
