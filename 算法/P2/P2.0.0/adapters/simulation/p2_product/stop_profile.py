"""Frozen Q28-R1 S04-02-01…04 scripts and measured stop/restart windows.

Only script, sensor and measured feedback evidence is handled here. A complete
observation does not establish a controller response, a verdict or arrival.
Elapsed clocks use simulation milliseconds. Missing events have null times.
"""
import math
import re

from .scenarios import STEP, context, digest, header

# Hash the complete case except the four separately checked repeat fields.
_GROUPS = {
    2092: 'e6ef838f83a3da87af78ef905421554f1b67bbe0e05465b1e9ecdb56cdaf11f9',
    2119: 'ea146df0431ed3c620be94bb606f5f7704f0903e68059d2b6c22d5a7aee8db19',
    2149: 'f94686cbc29022b84b0bab44cef17e24133eff400a6d5e32c160e5c4aa6eb328',
    2194: '9cafc61a9cabf21d0449ce619ce5dcace4370f1596c4d458fe39a7ecc56d513e',
}
_LEADER = 3221225494
_BAD = (KeyError, IndexError, TypeError, ValueError, OverflowError, AttributeError)
_WORLD = {'token', 'epoch', 'ms', 'results', 'entities', 'events', 'clearances',
          'permits', 'event_overrides', 'manual_triggers', 'script_contacts', 'ego_contacts'}
_PERMITS = dict(visits={}, sends=[], replies=[], last_send=None, last_reply=None)


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _bind(case, ctx):
    slot, rep = case['slot'], case['rep']
    first = case['program']['formal_s04']['first']
    bound = {k: v for k, v in case.items() if k != 'case_sha256'}
    _check(type(slot) is type(rep) is type(first) is int and 1 <= rep <= 3
           and slot == first+rep-1 and case['display_id'] == f'P{slot:04d}'
           and STEP == case['step_ms'] == 50 and digest(bound) == case['case_sha256']
           and digest({k: v for k, v in bound.items() if k not in ('slot', 'rep', 'display_id')})
           == _GROUPS[first], '未绑定 Q22.9–11 原始核心组、脚本或重复位')
    _check(type(ctx['composition']) is int and 0 < ctx['composition'] < 2**52
           and re.fullmatch('[0-9a-f]{32}', ctx['task'])
           and digest(ctx) == digest(context(ctx['task'], case, format(ctx['composition'], '013x'))),
           '停车场景、地图、车型或任务代次不符')
    return case['program']['events']['q22_follow']['actions']['spawn']['command']


def _clock(case, first):
    from .traffic_window import _schedule

    _check(type(first) is int and first in (40000, 40050), '前车实际里程触发时钟不符')
    starts, sends, changes = _schedule(case, first)
    p = case['condition']['params']
    cmd = case['program']['events']['q22_follow']['actions']['spawn']['command']
    # Keep the original discrete distance test. At 0.8 m/s the nominal
    # 40 s increment leaves the actor just short of the required 32 m.
    x = cmd['x']
    for _ in range(first//STEP):
        before = x
        x += cmd['speed']*STEP/1000.
    _check(before-cmd['x'] < p['at_m'] <= x-cmd['x'], '原里程首次触发与事件时钟不符')
    # Independently derive the prescribed phases, including the wait from
    # actual zero, and the cruise from restored speed before the next brake.
    expected = []
    at = first
    for cycle in range(p.get('cycles_count', 1)):
        if cycle:
            at += 1000*p['cruise_per_cycle_s']
        end = at + round(1000*p['front_mps']/p['brake_mps2'])
        expected.append(dict(sign=-1, trigger_ms=at, ms=at+STEP, end_ms=end,
                             from_mps=p['front_mps'], to_mps=0))
        if 'hold_s' in p:
            start = end + 1000*p['hold_s']
            at = start + round(1000*p['resume_mps']/p['accel_mps2'])
            expected.append(dict(sign=1, trigger_ms=start, ms=start+STEP, end_ms=at,
                                 from_mps=0, to_mps=p['resume_mps']))
    _check(changes == expected and changes[-1]['end_ms'] < case['timeout_ms'],
           '前车制动、静止保持、恢复或重复间隔与原条款不符')
    return starts, sends, changes, x


def _sample(f, ms, ctx, command, x, speed, action, events, active):
    from .traffic_window import _event_clock, _finite, _gap, _leader, _near

    w, sample, raw = f['world'], f['observation'], f['sensor_input']
    _check(type(f['sim_ms']) is type(f['task_start_ms']) is type(w['ms']) is type(w['epoch']) is int
           and f['sim_ms'] == ms and f['task_start_ms'] == 0 and w.keys() == _WORLD
           and w['permits'] == _PERMITS and w['clearances'] == w['event_overrides'] == {}
           and w['manual_triggers'] == [] and type(w['events']) is list
           and digest(w['entities']) == digest(f['objects']),
           '原始世界、任务时钟、额外许可或干预不符')
    _event_clock(w, ms, events, active)
    obj = _leader(f, ms, command, ctx, (x, speed, action))
    _check(type(obj['created_ms']) is type(obj['source_ms']) is type(obj['id']) is type(obj['script_id']) is int
           and 'route' not in obj and _finite(obj['yaw']) and abs(obj['x']-x) < 1.e-8
           and all(type(r['scene_epoch']) is int and r['target_created_ms'] is None for r in w['results']),
           '前车身份、位置或实发事件代次不符')
    seen, = sample['objects']
    _check(type(sample['sample_ms']) is type(sample['delivered_ms']) is type(sample['expires_ms']) is int
           and type(sample['seed']) is int and sample['seed'] == 1 and sample['expires_ms'] == ms+500
           and sample['sample_event'] is sample['override'] is None
           and sample['discarded'] == sample['transitions'] == []
           and digest(sample['capture']) == digest(dict(ms=ms, due_ms=ms, expires_ms=ms+500,
                  ids=[_LEADER], missed=[], false_ids=[], offsets_m={}))
           and all(_near(sample['pose'][k], f[k]) for k in ('x', 'y', 'yaw'))
           and type(seen['id']) is int and _near(seen['height'], obj['height'])
           and seen['speed'] == raw['objects'][0]['vx'] == obj['speed'] and raw['objects'][0]['vy'] == 0
           and digest(raw['header']) == digest(header(ctx, 'perception', ms, ms//STEP+1)),
           '前车真实采集、传感器位姿或输入时效不符')
    return _gap(f, obj)


def endpoint(case, ms, frame, ctx, event_starts):
    """SDK endpoint before the p2 fields exist. The full history needs audit_profile."""
    if type(ms) is not int or ms not in (90000, 180000):
        return False
    try:
        if ms != case['timeout_ms']:
            return False
        cmd = _bind(case, ctx)
        first = event_starts['q22_segment_001']
        starts, sends, _, x = _clock(case, first)
        _check(digest(starts) == digest(event_starts), '前车事件起始记录不符')
        speed, last = cmd['speed'], first
        for at, (_, action) in sends.items():
            x += speed*(at-last)/1000.
            speed, last = action['speed'], at
        x += speed*(ms-last)/1000.
        _sample(frame, ms, ctx, cmd, x, speed, None, case['program']['events'], {})
        return True
    except _BAD:
        return False


def _report(case, trigger, starts, sends):
    if trigger is None:
        return
    expected = dict(incident={}, reroute={}, slot=case['slot'], cid=case['cid'],
                    case_sha256=case['case_sha256'], traffic=dict(projection={}, visits={}),
                    program_sha256=digest(case['program']), verified_frames=case['timeout_ms']//STEP+1,
                    last_ms=case['timeout_ms'], dispatch_ms=0, actions=dict(event=len(sends)+1),
                    actors_first_ms={str(_LEADER): 0}, events_first_ms=starts, trigger_ms=None,
                    untriggered=[], incomplete_actions={}, errors=[], interruption=None,
                    permit_sends=0, permit_replies=0, required_external_evidence=[], receipts=[],
                    missing_external_ops=[], rejected=[], unconfirmed=[])
    _check(digest(trigger) == digest(expected), '原脚本、全部触发回读、实发计数或外部干预不符')


def _feedback(f, ms, case, ctx, duration):
    from .traffic_window import _near

    data = f['p2']
    packet, ctl = data['input'], data['control']
    r, z = ctl['receipt'], ctl['diagnostics']
    seq = ms//STEP+1
    _check(digest(data['context']) == digest(ctx) and data['case_id'] == case['case_id']
           and type(packet['now_ms']) is int and packet['now_ms'] == ms
           and digest(packet['observations']) == digest(f['sensor_input'])
           and r['accepted'] is True and digest(r['header']) == digest(header(ctx, 'c1', ms, seq))
           and type(z['measurement_sequence']) is type(z['measurement_stamp_ms']) is int
           and z['measurement_sequence'] == seq and z['measurement_stamp_ms'] == ms
           and _near(z['speed_mps'], f['speed']) and type(z['stationary_ms']) is int
           and z['stationary_ms'] == duration and r['stopped'] is (duration >= 1000),
           '前车感知进入规划的证据或后车实速、连续静止、C1 实收不符')
    return r['stopped']


def _cycle(number, rows, gaps, business, stopped, brake, resume, until):
    """Use observed edges only. No search extends into a following brake."""
    lo, hi = brake['ms']//STEP, until//STEP
    indices = range(lo, hi)

    def lead(i):
        return rows[i]['objects'][0]['speed']

    def v(i):
        return rows[i]['speed']

    def first(predicate, begin=lo):
        return next((i for i in range(begin, hi) if predicate(i)), None)

    def t(i):
        return None if i is None else i*STEP

    def gap(i):
        return None if i is None else gaps[i]

    br = first(lambda i: lead(i) < lead(i-1))
    zero = first(lambda i: lead(i) == 0)
    _check(br == lo and t(zero) == brake['end_ms'], '未实测前车按原条款制动停车')
    go = first(lambda i: lead(i) > 0, zero+1)
    full = None
    if resume:
        _check(t(go) == resume['ms'], '未实测前车按原条款重新起步')
        full = first(lambda i: lead(i) == resume['to_mps'], go)
        _check(t(full) == resume['end_ms'], '未实测前车完全恢复')
    else:
        _check(go is None, '前车停车至观察结束期间出现额外启动')
    last = (go if go is not None else hi)-1

    # Preserve all transitions. A vehicle that never moved cannot establish
    # a business stop. A previous cycle's stationary state is no new edge.
    exact = [i for i in indices if v(i) == 0 < v(i-1)]
    moving = [i for i in indices if v(i) > 0 == v(i-1)]
    lows = [i for i in indices if business[i] and not business[i-1]]
    c1 = [i for i in indices if stopped[i] and not stopped[i-1]]
    raw = next(iter(exact), None)
    # An edge confirmed here can belong to a low-speed run that began
    # before this brake. Keep the edge but do not credit another stop.
    low = next((i for i in lows if (i-lo)*STEP >= 1000), None)
    confirmed = next((i for i in c1 if (i-lo)*STEP >= 1000), None)

    def travel(i):
        # Distance over the stationary overlap through the last zero-speed
        # leader sample. No resumed-motion sample is folded into the hold.
        if i is None or i > last:
            return None
        return sum((math.hypot(rows[j]['x']-rows[j-1]['x'], rows[j]['y']-rows[j-1]['y'])
                    for j in range(max(zero, i)+1, last+1)), 0.)

    restart = resume_05 = None
    if go is not None and business[go] and low is not None and low <= go:
        resume_05 = first(lambda i: v(i) > .05, go+1)
        if v(go) == 0 and raw is not None and raw <= go:
            restart = first(lambda i: v(i) > 0, go+1)
    closest = min(indices, key=gaps.__getitem__)
    strongest = min(indices, key=lambda i: rows[i]['acceleration'])
    return dict(
        cycle=number, trigger_ms=brake['trigger_ms'], brake_ms=t(br), stop_ms=t(zero),
        resume_trigger_ms=resume['trigger_ms'] if resume else None,
        restart_ms=t(go), restored_ms=t(full), until_exclusive_ms=until,
        last_stationary_ms=t(last), stationary_span_ms=t(last)-t(zero),
        before_mps=v(lo-1), before_lead_mps=lead(lo-1), before_gap_m=gap(lo-1),
        gap_min_m=gap(closest), gap_min_ms=t(closest), gap_end_m=gap(hi-1),
        min_accel_mps2=rows[strongest]['acceleration'], min_accel_ms=t(strongest),
        max_accel_mps2=max(rows[i]['acceleration'] for i in indices),
        peak_abs_jerk_mps3=max(abs(rows[i]['jerk']) for i in indices),
        ego_at_stop_mps=v(zero), gap_at_stop_m=gap(zero),
        ego_zero_ms=t(raw), ego_zero_gap_m=gap(raw), ego_stop_ms=t(low), ego_stop_gap_m=gap(low),
        c1_stop_ms=t(confirmed), c1_stop_gap_m=gap(confirmed),
        post_zero_travel_m=travel(raw), post_stop_travel_m=travel(low), post_c1_travel_m=travel(confirmed),
        ego_zero_events_ms=list(map(t, exact)), ego_motion_events_ms=list(map(t, moving)),
        ego_stop_events_ms=list(map(t, lows)), c1_stop_events_ms=list(map(t, c1)),
        early_motion_ms=[t(i) for i in moving if zero <= i <= last],
        ego_at_restart_mps=v(go) if go is not None else None,
        ego_at_restart_accel_mps2=rows[go]['acceleration'] if go is not None else None,
        ego_at_restart_stopped=business[go] if go is not None else None,
        c1_at_restart_stopped=stopped[go] if go is not None else None,
        ego_restart_ms=t(restart), restart_delay_ms=t(restart)-t(go) if restart is not None else None,
        ego_resume_05_ms=t(resume_05), resume_05_delay_ms=t(resume_05)-t(go) if resume_05 is not None else None)


def audit_profile(case, frames, ctx, trigger=None):
    """Read the full window. Caller separately checks native execution and verdicts."""
    from .traffic_window import _finite, _near

    ms = 0
    try:
        cmd = _bind(case, ctx)
        end, events = case['timeout_ms'], case['program']['events']
        _check(len(frames) == end//STEP+1, '停车观察窗口不完整')
        x, speed = cmd['x'], cmd['speed']
        x0 = frames[0]['objects'][0]['x']
        threshold = case['condition']['params']['at_m']
        first = next((i*STEP for i, f in enumerate(frames) if f['objects'][0]['x']-x0 >= threshold), None)
        starts, sends, changes, _ = _clock(case, first)
        _report(case, trigger, starts, sends)
        active = {}
        for key, begin in starts.items():
            last = begin + max(a.get('delay_ms', 0) for a in events[key]['actions'].values())
            for at in range(begin, last+STEP, STEP):
                active.setdefault(at, {})[key] = begin

        gaps, business, stopped = [], [], []
        low = still = None
        started = False
        for i, f in enumerate(frames):
            ms = i*STEP
            if i:
                x += speed*STEP/1000.
            if ms in sends:
                speed = sends[ms][1]['speed']
            gap = _sample(f, ms, ctx, cmd, x, speed, sends.get(ms), events, active.get(ms, {}))
            gaps.append(gap)
            for trace in f['world']['events']:
                start = frames[trace['trigger_ms']//STEP]
                tx, ty = trace['xy']
                _check(_near(tx, start['x']) and _near(ty, start['y']), '前车事件开拍位置不符')
            v = f['speed']
            _check(type(f['sdk_ms']) is int and _finite(f['acceleration']), '采样时钟或实测加速度无效')
            if not i:
                _check(v == f['acceleration'] == 0 and f['jerk'] is None and abs(gap-5.) < 1.e-8
                       and _near(f['x'], 160.) and _near(f['y'], 400.) and _near(f['yaw'], 0.),
                       '初始车速、位姿或纵向净距不符')
            else:
                prev = frames[i-1]
                a, b = prev['objects'][0], f['objects'][0]
                # The rear axle can reach zero partway through a tick. The
                # exact clamped integration is checked by the C1 receipt audit.
                _check(f['sdk_ms'] == prev['sdk_ms']+STEP
                       and abs(b['x']-a['x']-STEP*a['speed']/1000.) < 1.e-8
                       and 0 <= f['x']-prev['x'] <= 1.5*STEP/1000.+1.e-7
                       and math.hypot(f['x']-prev['x'], f['y']-prev['y']) <= max(v, prev['speed'])*STEP/1000.+1.e-7
                       and _near(f['acceleration'], (v-prev['speed'])*1000/STEP)
                       and _near(f['jerk'], (f['acceleration']-prev['acceleration'])*1000/STEP),
                       '前车里程、后车运动或时钟不连续')
            started |= v > .05
            if started and v <= .05:
                if low is None:
                    low = ms
            else:
                low = None
            if v <= .005:
                if still is None:
                    still = ms
            else:
                still = None
            business.append(low is not None and ms-low >= 1000)
            stopped.append(_feedback(f, ms, case, ctx, 0 if still is None else ms-still))

        cycles = []
        for k in range(0, len(changes), 2):
            up = changes[k+1] if k+1 < len(changes) else None
            until = changes[k+2]['ms'] if k+2 < len(changes) else end+STEP
            cycles.append(_cycle(len(cycles)+1, frames, gaps, business, stopped, changes[k], up, until))
        nearest = min(range(len(gaps)), key=gaps.__getitem__)
        return dict(leader=str(_LEADER), frames=len(frames), observed_ms=end,
                    distance_trigger_ms=first, trigger_distance_m=frames[first//STEP]['objects'][0]['x']-x0,
                    leader_travel_m=frames[-1]['objects'][0]['x']-x0, changes=changes, cycles=cycles,
                    gap_min_m=gaps[nearest], gap_min_ms=nearest*STEP)
    except _BAD as exc:
        raise ValueError(f'Q22.9–11 停车观察复核 {ms} ms：{exc}') from exc
