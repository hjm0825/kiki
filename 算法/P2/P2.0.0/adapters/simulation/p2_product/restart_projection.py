"""Q22.15 source review. No planner input, endpoint, permissions or safety verdict.

Accept complete wall-independent 50 ms windows only. Rebuild projections from
the measured rear axle and vehicle box, never from the reported phase. Compare
the actual restart to a trigger inferred from those measurements. All optional
timestamps are None if that event was not observed.
"""
import math
import re

from .restart_bound import bound
from .scenarios import SPEC, STEP, context, digest, header

_PHASES = ('车身首次跨越分界线', '主车头与前车尾平齐', '两车头平齐', '主车尾与前车头平齐且尚未回归')
_LINE = _PHASES[0]
_END = 90000
_LEAD = (3 << 30) + 1
_CAR = SPEC['envelope_m']
_DIM = SPEC['dimensions']
_START = 10.+_CAR['front']+5.+_DIM['length_m']/2


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def _finite(*values):
    return all(type(v) in (int, float) and math.isfinite(v) for v in values)


def _near(a, b):
    # Arithmetic of local and map coordinates only. Never shift an event edge.
    return _finite(a, b) and abs(a-b) <= 1e-9


def _case(case, frames):
    _check(bound(case) and case['step_ms'] == STEP == 50 and case['timeout_ms'] == _END,
           '原始场景、脚本、车辆、地图或重复位不匹配')
    _check(len(frames) == _END//STEP+1, '需要从 0 到 90000 ms 的完整观察窗')
    ctx = frames[0]['p2']['context']
    rev, token = ctx['composition'], ctx['task']
    _check(type(rev) is int and 0 < rev < 2**52 and re.fullmatch('[0-9a-f]{32}', token)
           and digest(ctx) == digest(context(token, case, format(rev, '013x'))), '运行上下文不匹配')
    first = frames[0]['sdk_ms']
    _check(type(first) is int and first >= 0, 'SDK 起钟无效')
    return case['condition']['params']['phase'], ctx, first


def _measure(f, case, ctx, sdk0, t, prev):
    p, w = f['p2'], f['world']
    _check(type(f['sim_ms']) is type(f['sdk_ms']) is type(f['task_start_ms']) is int
           and f['sim_ms'] == t and f['sdk_ms'] == sdk0+t and f['task_start_ms'] == 0
           and type(w['ms']) is type(w['epoch']) is int and w['ms'] == t
           and w['token'] == ctx['task'] and w['epoch'] == ctx['epoch']
           and p['case_id'] == case['case_id'] and digest(p['context']) == digest(ctx),
           '时序、运行令牌、代次或场景发生变化')
    _check(set(w) == {'token','epoch','ms','results','entities','events','clearances','permits',
                       'event_overrides','manual_triggers','script_contacts','ego_contacts','s04'}
           and digest(w['permits']) == digest(dict(visits={}, sends=[], replies=[], last_send=None, last_reply=None))
           and w['clearances'] == {}, '场景夹带额外世界动作')
    _check(type(w['entities']) is type(f['objects']) is list and len(f['objects']) == 1
           and digest(w['entities']) == digest(f['objects'])
           and w['results'] == w['events'] == w['manual_triggers'] == []
           and w['event_overrides'] == {} and w['script_contacts'] == []
           and type(w['ego_contacts']) is list, '前车世界、实体副本或事件来源不符')
    o = f['objects'][0]
    x, y, yaw, v = (f[k] for k in ('x','y','yaw','speed'))
    _check(_finite(x, y, yaw, v) and v >= 0 and _finite(o['x'], o['y'], o['yaw'], o['speed']),
           '实测位姿或速度无效')
    # Verify the measured axle independently of stage, authority and commands.
    packet = p['input']
    got = packet['ego']
    _check(type(packet['now_ms']) is int and packet['now_ms'] == t
           and got['measured'] is True and _finite(got['speed']) and got['speed'] == v
           and digest(got['header']) == digest(header(ctx, 'vehicle', t, t//STEP+1))
           and all(_finite(got['pose'][k]) and got['pose'][k] == f[k] for k in ('x','y','yaw')),
           '主车实测位姿、实速与同拍实际输入不符')
    identity = dict(id=_LEAD, script_id=1, kind='vehicle', source='S', created_ms=0, source_ms=t,
                    length=_DIM['length_m'], width=_DIM['width_m'], height=_DIM['height_m'])
    _check(digest({k:v for k,v in o.items() if k not in ('x','y','yaw','speed')}) == digest(identity)
           and o['yaw'] == 0 and o['y'] == 400.+(_CAR['left']-_CAR['right'])/2,
           '前车来源、编号、尺寸、朝向或横向位置不符')
    if prev is None:
        # The native WGS84 round trip perturbs the axle x/y on this road.
        # Use the existing queue-window tolerance only for the initial
        # comparison. Every projection below uses the actual unrounded pose.
        gap = o['x']-o['length']/2-(x+_CAR['front'])
        _check(abs(x-160.) <= 1.e-8 and abs(y-400.) <= 1.e-8 and abs(gap-5.) <= 1.e-8
               and yaw == v == o['speed'] == 0 and o['x'] == 150.+_START, '初始位姿或 5 m 净距不符')
    else:
        old = prev['objects'][0]
        # The velocity change at t applies to [t,t+50), not the completed step.
        expected = old['speed']*STEP/1000
        _check((o['x'] == old['x'] if not expected else _near(o['x']-old['x'], expected)),
               '前车位移与上一拍实速不符')
    return o


def _project(f, actor, centre):
    # On this original road, tangent is +x, left normal is +y. Use the
    # measured asymmetric T100 axle offsets, not an axle/centre crossing.
    a = math.remainder(f['yaw'], math.tau)
    c, s = math.cos(a), math.sin(a)
    x, y = f['x']-150., f['y']-400.
    # Resolve the measured body centre first, preserving the local coordinate
    # arithmetic at equality. A change of evaluation order can flip a zero.
    ux, uy = (_CAR['front']-_CAR['rear'])/2, (_CAR['left']-_CAR['right'])/2
    mx, my = x+ux*c-uy*s, y+ux*s+uy*c
    hx, hy = (_CAR['front']+_CAR['rear'])/2, (_CAR['left']+_CAR['right'])/2
    corners = [(mx+dx*c-dy*s, my+dx*s+dy*c)
               for dx in (-hx,hx) for dy in (-hy,hy)]
    xs, ys = zip(*corners)
    tail, head, low, high = min(xs), max(xs), min(ys), max(ys)
    # The map origin rounds away bits that decide tangency. Start at the
    # verified local centre and integrate only previously observed speed.
    # Compare every mapped centre before using its sub-ulp local precision.
    _check(actor['x'] == 150.+centre, '前车局部位移和逐拍实测位置不符')
    half = actor['length']/2
    aft, nose = centre-half, centre+half
    raw = dict(zip(_PHASES, (high-1.5, head-aft, head-nose, tail-nose)))
    parallel = bool(low > 1.5 and tail < nose and head > aft)
    _check(digest(f['world']['s04']['projected']) == digest(dict(raw, 完全驶离并行=parallel)),
           '实测轮廓和原始局部投影不符')
    return raw


def _step(stats, last, now, t):
    for name, value in now.items():
        row = stats[name]
        if row['max_m'] is None or value > row['max_m']:
            row.update(max_m=value, max_ms=t)
        row['last_m'] = value
        if last is None:
            continue
        reached = last[name] <= 0 < value if name == _LINE else last[name] < 0 <= value
        if reached:
            if row['first_crossing_ms'] is None:
                row['first_crossing_ms'] = t
            if now[_LINE] > 0 and row['first_eligible_ms'] is None:
                row['first_eligible_ms'] = t


def _world(f, case, fired, prev):
    proof = f['world']['s04']
    selected = {k:v for k,v in proof.items() if k != 'projected'}
    expected = dict(cid=case['cid'], trigger_ms=fired, rejected=None, turning=[],
                    ego_turning=prev is not None and f['yaw'] != prev['yaw'])
    _check(digest(selected) == digest(expected), '单次触发、时刻或世界回读不符')


def _summary(case, trigger, stats, phase, fired, restart, final):
    line, target = stats[_LINE], stats[phase]
    expected = dict(slot=case['slot'], cid=case['cid'], case_sha256=case['case_sha256'],
                    program_sha256=digest(case['program']), verified_frames=_END//STEP+1,
                    last_ms=_END, dispatch_ms=0, actions={}, actors_first_ms={str(_LEAD):0},
                    events_first_ms={}, trigger_ms=fired, incident={}, reroute={},
                    untriggered=['s04'] if fired is None else [], incomplete_actions={}, errors=[],
                    interruption=None, permit_sends=0, permit_replies=0,
                    required_external_evidence=case['requirements'])
    _check(digest({k:trigger[k] for k in expected}) == digest(expected), '实测事件和触发汇总不符')
    proof = trigger['traffic']
    _check(set(proof) == {'projection','visits'} and proof['visits'] == {}, '交通汇总字段不符')
    proj = proof['projection']
    numeric = dict(max_line_projection_m=line['max_m'], max_target_projection=target['max_m'],
                   last_line_projection_m=line['last_m'], last_target_projection=target['last_m'])
    facts = dict(target=phase, first_line_crossing_ms=line['first_crossing_ms'],
                 first_target_crossing_ms=target['first_crossing_ms'], lead_restarted_ms=restart,
                 initial_speed_mps=case['condition']['params']['front_mps'], last_ms=_END,
                 last_lead_mps=final['speed'])
    _check(digest(proj) == digest(dict(facts, **numeric)), '触发汇总的投影、初速、过零或实际起步不符')


def audit(case, frames, trigger, *, allow_partial=False):
    """Return only independently reviewed geometry, clocks and actual actor motion.

    External permission receipts and safety remain separate audits. In particular
    this function must not turn an untriggered run into a pass or a failure.
    An explicit None skips only the external summary for raw receipt review.
    allow_partial retains the observed, self-consistent prefix of a late ramp
    in a full 90 s window. Fewer than 40 ramp samples cannot prove completion.
    """
    t = 0
    try:
        _check(type(allow_partial) is bool, '末段观察参数必须为布尔值')
        phase, ctx, sdk0 = _case(case, frames)
        stats = {k:dict(max_m=None, max_ms=None, last_m=None, first_crossing_ms=None,
                        first_eligible_ms=None) for k in _PHASES}
        last = prev = restart = displaced = reached = None
        centre = _START
        count = 0
        for i, f in enumerate(frames):
            t = i*STEP
            o = _measure(f, case, ctx, sdk0, t, prev)
            if prev is not None:
                centre += prev['objects'][0]['speed']*(STEP/1000.)
            now = _project(f, o, centre)
            _step(stats, last, now, t)
            fired = stats[phase]['first_eligible_ms']
            _world(f, case, fired, prev)
            speed = o['speed']
            if speed > 0 and restart is None:
                restart = t
            if prev is not None and o['x'] != prev['objects'][0]['x'] and displaced is None:
                displaced = t
            if speed == 1 and reached is None:
                reached = t
            ticks = 0 if fired is None else (t-fired)//STEP
            _check(speed == min(ticks, 40)/40., '前车实速与触发后的 40 拍加速或保持不符')
            if 1 <= ticks <= 40:
                count += 1
            last, prev = now, f
        if fired is not None:
            remaining = (_END-fired)//STEP
            _check(count == min(40,remaining)
                   and restart == (fired+STEP if remaining >= 1 else None)
                   and displaced == (fired+2*STEP if remaining >= 2 else None)
                   and reached == (fired+40*STEP if remaining >= 40 else None),
                   '触发、起步、首位移或目标速度时序不符')
            _check(allow_partial or count == 40, '起步、首位移或加速区间未完整实测')
        if trigger is not None:
            _summary(case, trigger, stats, phase, fired, restart, o)
        return dict(leader=str(_LEAD), phase=phase, frames=len(frames), observed_ms=t,
                    triggered=fired is not None, trigger_ms=fired,
                    first_line_crossing_ms=stats[_LINE]['first_crossing_ms'],
                    first_target_crossing_ms=stats[phase]['first_crossing_ms'],
                    lead_restarted_ms=restart, lead_displaced_ms=displaced, lead_at_target_ms=reached,
                    max_line_projection_m=stats[_LINE]['max_m'], max_target_projection_m=stats[phase]['max_m'],
                    ramp_samples=count, projections=stats)
    except (KeyError, IndexError, AttributeError, TypeError, ArithmeticError, ValueError) as exc:
        raise ValueError(f'Q22.15 实测投影 {t} ms · {exc}') from exc
