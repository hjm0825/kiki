"""Independent post-capture evidence for Q27.10 positions 4018–4020.

This check binds one private solver request to real SDK/ROS receive windows.
Its event values are simulation milliseconds. CLOCK_MONOTONIC samples remain
nanoseconds in the recording, never extrapolated from simulated time. The
general archive, vehicle, lock, red-input and stop audits are still required.
"""
from hashlib import sha256
import json
import math
import re
import struct


_CID = 'fb65b373a90ce1c4c9e528a7d2c3e5e6136f2da6ff9e79c1067011f173462248'
_MS = 1_000_000
_BUDGET = 16 * _MS
_DELAY = 150 * _MS
# Private 64-bit Linux local-lp-deadline-v1 packet fields. No ABI padding.
# Entry includes both length-prefixed strings (Ego_001 and 32 hex characters).
_ENTRY_BYTES = 1 + 2*4 + 5*8 + 2*8 + 7 + 32 + 8*8 + 4*8 + 4
_LATE_BYTES = _ENTRY_BYTES + 2*8 + 4 + 8 + len('solver_timeout') + 1 + 2*8 + 1


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _int(x, minimum=0):
    return type(x) is int and minimum <= x <= 2**63-1


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


def _same(x, y):
    # Python's ordinary equality accepts True as 1 even inside dictionaries.
    if type(x) is not type(y):
        return False
    if type(x) is dict:
        return x.keys() == y.keys() and all(_same(x[k], v) for k, v in y.items())
    if type(x) is list:
        return len(x) == len(y) and all(_same(a, b) for a, b in zip(x, y))
    return x == y


def _matches(obj, **fields):
    return type(obj) is dict and all(k in obj and _same(obj[k], v) for k, v in fields.items())


def _digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))
    return sha256(raw.encode()).hexdigest()


def _context(case, ctx):
    n = case['slot']
    _check(_int(n) and 4018 <= n <= 4020 and
           _matches(case, cid=_CID, clause='Q27.10', category='S09', rep=n-4017,
                    step_ms=50, display_id=f'P{n}', case_id='S09-b617c315c0ec3fff',
                    source='P2-Q28-R1', objects=[], external_ops=['compound_fault']) and
           not case['program'].get('events') and not case['program'].get('p2_world') and
           _digest(case['condition']) == _CID and not case.get('supplement') and
           _digest({k:v for k,v in case.items() if k != 'case_sha256'}) == case['case_sha256'] and
           case['bundle_id'] == '29ddafbb287de23f7422e23318850c2c272265fae6acd26e4f3a7e5e760865cf', '计划位置、重复号或故障输入身份不符')
    token = ctx['task']
    _check(re.fullmatch('[0-9a-f]{32}', token) and _int(ctx['composition'], 1) and
           ctx['composition'] < 2**52 and _same(ctx, dict(
               ego='Ego_001', task=token, epoch=int(token[:13], 16) or 1, stage=1,
               map=int(case['bundle_id'][:13], 16), scene=int(case['case_sha256'][:13], 16),
               vehicle=int('08f65584104f0', 16), route=1, segment=1, composition=ctx['composition'])),
           '任务令牌、地图、车型或路线身份不符')
    return '/p2/simulation/v3/run_' + _digest(ctx)[:32] + '/control'


def _header(header, ctx, ms, source, ttl=100):
    return _same(header, dict(context=ctx, source=source, instance=ctx['task'],
                             sequence=ms//50+1, stamp_ms=ms, expires_ms=ms+ttl, version=1))


def _clock(f, last_wall, last_lease):
    clock = f['lp_clock']
    a, b, c, d = (clock[k] for k in ('planning_ns', 'planned_ns', 'request_ns', 'received_ns'))
    wall = f['resources']['wall_ns']
    _check(len(clock) == 4 and all(_int(x, 1) for x in (a, b, c, d, wall)) and
           last_wall < a < b <= c < d <= wall and wall-a <= 50*_MS,
           'SDK 规划、控制、发布的单调时序或 50 ms 窗口不符')
    dec = f['p2']['decision']
    io = dec['transport_timing']
    worker, read, total = dec['compute_us'], io['through_read_us'], dec['roundtrip_us']
    _check(_matches(io, input_ms=f['sim_ms'], worker_us=worker) and
           all(_number(v) for v in (worker, read, total)) and
           0 < worker <= read <= total <= 32000 and round(total*1000) <= b-a and
           _int(io['bytes_in'], 1) and _int(io['bytes_out'], 1),
           '规划进程实收回包、计算时间或 32 ms 预算不符')
    z = f['p2']['control']['diagnostics']
    cost, rtt = z['processing_ns'], z['round_trip_ns']
    lease, gap = z['lease_receive_s'], z['lease_gap_s']
    _check(_int(cost, 1) and _int(rtt, 1) and cost <= rtt <= min(d-c, 200*_MS) and
           _number(lease) and c <= round(lease*1e9) <= d and
           (gap is None if last_lease is None else
            _number(gap) and gap == lease-last_lease and gap > 0),
           'C1 处理时间、租约实收或 200 ms 预算不符')
    return wall, lease


def _columns(points):
    h = sha256()
    for key in ('x', 'y', 'yaw', 'speed'):
        values = [p[key] if key == 'speed' else p['pose'][key] for p in points]
        _check(all(_number(v) for v in values), '轨迹列存在非数值')
        h.update(struct.pack(f'<{len(points)}d', *values))
    return h.hexdigest()


def _control(f, ctx, ms, service, controller, last):
    p = f['p2']
    d, cmd = p['decision'], p['control']
    u, trajectory = d['permission'], d['trajectory']
    receipt, z = cmd['receipt'], cmd['diagnostics']
    seq = ms//50+1
    _check(_matches(receipt, accepted=True, grant=u['grant']) and
           _header(receipt['header'], ctx, ms, 'c1') and
           _matches(z, origin='c1_simulation_adapter', controller_pid=controller,
                    service=service, wire_version=3, request_seq=seq, ros_domain=156, fault='',
                    measurement_sequence=seq, measurement_stamp_ms=ms, lease_received=True,
                    lease_enabled=u['move'], lease_reason='accepted', authority_phase=u['phase'],
                    authority_reason=u['reason'], tracker_executed=u['move']) and
           _matches(z['controller'], frozen=True, role='control', version='C1.0.0', registration='C1_Control') and
           (last is None or _same(z['controller'], last['diagnostics']['controller'])) and
           _number(z['speed_mps']) and z['speed_mps'] == f['speed'] and
           all(_number(cmd[k]) for k in ('throttle', 'brake', 'steer', 'target_speed')),
           '未收到同一 C1 的本拍实测回执')
    points = [] if trajectory is None else trajectory['points']
    _check(_matches(z, trajectory_points=len(points), trajectory_columns_sha256=_columns(points),
                    trajectory_layout='xy_yaw_speed_columns_f64'), 'C1 实收轨迹列与当前授权不符')
    if points:
        _check(_matches(z, trajectory_sequence=seq, trajectory_stamp_ms=ms,
                        behavior=trajectory['behavior'], trajectory_reason=trajectory['reason']),
               '轨迹序号或执行时刻失配')
    else:
        _check(not any(k in z for k in ('trajectory_sequence', 'trajectory_stamp_ms',
                                         'behavior', 'trajectory_reason')) and
               cmd['state'] == 'braking' and 0 < cmd['brake'] <= 1 and
               cmd['throttle'] == cmd['target_speed'] == 0,
               '撤权后仍有轨迹、驱动或未收到制动')
    prior = None if last is None else last['receipt']
    _check(_same(p['input']['receipt'], prior) and _same(f['execution_receipt'], prior),
           '输入没有绑定上一拍实收反馈')
    if last is not None:
        _check(_matches(f['control'], source_ms=ms-50, accepted=True,
                        **{k:last[k] for k in ('throttle', 'brake', 'steer', 'reason')}),
               'S 下一拍没有施加上一拍 C1 的实际回执')

def _solved(f, ctx, ms, seq, last_seq):
    d = f['p2']['decision']
    lp = d['product']['lp']
    path = d['trajectory']
    points, timed = path['points'], lp['timed']
    expiry = path['header']['expires_ms']
    _check(_int(expiry) and expiry-ms in (50, 100) and
           _header(path['header'], ctx, ms, 'lp', expiry-ms) and
           _matches(path, grant=d['permission']['grant'], behavior='follow') and
           _matches(lp, accepted=True, status=2, source_ns=ms*_MS, expires_ns=expiry*_MS,
                    previous_success=last_seq, observation_sequence=seq) and
           d['validation']['ok'] is True and type(points) is list and type(timed) is list and
           2 <= len(points) == len(timed) <= 4096 and
           _matches(f, plan_valid=True, plan_ms=ms, plan_status='valid',
                    trajectory=[[pt['pose']['x'], pt['pose']['y']] for pt in points]) and
           _number(points[0]['speed']) and points[0]['speed'] > 0,
           '未证实当前 LP 实际运动解、序号、有效期或轨迹')
    seconds = -1
    for pt, row in zip(points, timed):
        _check(type(row) is list and len(row) == 5 and all(_number(x) for x in row) and
               row[0] > seconds and 0 <= row[1] == pt['speed'] <= 3,
               'LP 的有时序解与下发点不一致')
        seconds = row[0]
    return expiry


def _preconditions(f, ctx, ms):
    p = f['p2']
    data, decision = p['input'], p['decision']
    obs = data['observations']
    _check(_matches(obs, objects=[], complete=True) and
           _header(obs['header'], ctx, ms, 'perception') and
           _matches(decision['product']['ld'], valid=True, stop=False, source_ns=ms*_MS) and
           _matches(decision['product']['guard'], valid=True, stop=False, emergency=False),
           '超时前的感知、LD 或独立保护输入不符合真实求解条件')


def _ready(identity, expiry):
    return dict(identity, state='ready', reason='', clock='CLOCK_MONOTONIC',
                budget_ns=_BUDGET, delay_ns=_DELAY, seq=0, grant=0, at_ms=-1,
                previous_expiry_ms=expiry, request_ns=0, sent_ns=0, entered_ns=0,
                checkpoint=0, entry_read_ns=0, deadline_ns=0, expired_ns=0, expirations=0,
                resumed_ns=0, returned_ns=0, discarded_ns=0, entry_bytes=0, late_bytes=0,
                late_result=None, late_accepted=None, late_points=None)


def _cutoff(f, ready, begin, last_seq, prior_grant):
    d, clock = f['p2']['decision'], f['lp_clock']
    product, seq = d['product'], last_seq+1
    trace = product['lp_instance']['timeout']
    req, sent, entry, seen, expiry = (trace[k] for k in
        ('request_ns', 'sent_ns', 'entered_ns', 'entry_read_ns', 'expired_ns'))
    _check(all(_int(t, 1) for t in (req, sent, entry, seen, expiry)), 'LP 缺少真实纳秒时刻')
    deadline = req + _BUDGET
    expected = dict(ready, state='pending', seq=seq, grant=prior_grant, at_ms=begin,
                    request_ns=req, deadline_ns=deadline, sent_ns=sent, entered_ns=entry,
                    entry_read_ns=seen, expired_ns=expiry, expirations=1, checkpoint=3,
                    entry_bytes=_ENTRY_BYTES)
    # sendmsg returns to the parent and the child runs on another CPU. Either
    # can take its timestamp first. Both must precede the parent's entry read.
    _check(_same(trace, expected) and clock['planning_ns'] < req < sent <= seen and
           req < entry <= seen < deadline <= expiry < clock['planned_ns'] and
           expiry-req <= round(d['elapsed_us']['lp']*1000),
           '未证明同一在途 LP 已进入求解、按绝对门限超时并先于控制返回')
    _check(_matches(product['lp'], accepted=False, status=4, state=3, safety='EMERGENCY_STOP',
                    reason='lp_worker_timeout', block='lp_worker_timeout', source_ns=begin*_MS,
                    expires_ns=begin*_MS, previous_success=last_seq, observation_sequence=seq,
                    request_stop=True, timed=[], scores=[]) and
           _matches(d['permission'], reason='lp_worker_timeout', phase='stopping') and
           _matches(d['validation'], ok=False, reason='lp_worker_timeout'),
           '超时没有独立停车请求，或冒用正常 LP 结果')
    return expected


def _discard(trace, pending, clock, red_received):
    wake, done, drop = (trace[k] for k in ('resumed_ns', 'returned_ns', 'discarded_ns'))
    limit = pending['entered_ns'] + _DELAY
    _check(all(_int(x, 1) for x in (wake, done, drop)) and
           red_received < limit <= wake <= done <= drop and
           clock['planning_ns'] < drop < clock['planned_ns'] and
           _same(trace, dict(pending, state='discarded', resumed_ns=wake, returned_ns=done,
                             discarded_ns=drop, late_bytes=_LATE_BYTES, late_result='solver_timeout',
                             late_accepted=False, late_points=0)),
           '迟到求解与原请求、阻塞时长、控制实收或丢弃所在拍不符')
    return trace


class _Audit:
    def __init__(self, first, case, begin):
        p = first['p2']
        self.ctx = p['context']
        self.service = _context(case, self.ctx)
        self.case, self.begin = case, begin
        self.controller = p['control']['diagnostics']['controller_pid']
        h = p['decision']['product']['lp_instance']
        parent, child, ticks = p['planner_pid'], h['pid'], h['start_ticks']
        pids = (parent, child, self.controller)
        _check(all(_int(pid, 2) for pid in pids) and len(set(pids)) == 3 and _int(ticks, 1),
               '规划、LP 与控制进程身份重叠或缺失')
        self.proof = dict(pid=child, parent=parent, start_ticks=ticks, same_image=True)
        self.identity = dict(pid=child, parent=parent, start_ticks=ticks,
                             generation=1, commit=1, task=self.ctx['task'])
        self.wall = self.expiry = self.seq = self.plans = 0
        self.last = self.lease = self.pending = self.discarded = self.red_received = None
        self.events = {}

    def frame(self, f, ms):
        p = f['p2']
        packet, d = p['input'], p['decision']
        ctx, begin, seq = self.ctx, self.begin, ms//50+1
        product, u = d['product'], d['permission']
        h = product['lp_instance']
        trace = h['timeout']
        _check(_matches(f, sim_ms=ms, sdk_ms=ms, task_start_ms=0) and
               _matches(p, origin='S/TAD Sim SDK + T100 simulation', context=ctx,
                        planner_pid=self.proof['parent'], case_id=self.case['case_id'],
                        protection='', fault=None) and
               _matches(packet, version=1, op='step', now_ms=ms) and
               _matches(d, now_ms=ms, version=1) and d.get('origin') != 'independent_guard' and
               _matches(f['navigation'], task=ctx['task'], phase=u['phase']) and
               _header(packet['ego']['header'], ctx, ms, 'vehicle') and
               _number(f['speed']) and _matches(packet['ego'], measured=True, speed=f['speed']),
               '帧时钟、实测车体、规划进程或上下文不符')
        _check(_matches(product, lp_process_observed=self.proof, commit=1, lp_held_plan_checked=False)
               and _matches(h, **self.identity, route=ctx['route'], stage=ctx['stage'],
                            slot_clock_ms=ms, protocol='local-lp-deadline-v1', online=True,
                            parameters='P2::MotionConfig/defaults', old_pid=-1, old_start_ticks=0,
                            exit_ms=-1, restart_ms=-1, exit_status=-1),
               'LP 操作系统回读、进程代次、协议或提交点不符')
        scene = packet['scene']
        _check(type(scene) is dict and 'lp_exit' not in scene and
               (scene.get('lp_block') is True if ms == begin else 'lp_block' not in scene),
               'LP 阻塞请求缺失、重复、类型错误或混入退出')
        _check(_number(f['x']) and (ms > begin or (f['x'] >= 190.) == (ms == begin)),
               '首次触发与实测位置不符')
        if ms in (begin, begin+50):
            action = 'compound_first' if ms == begin else 'compound_second'
            _check(_same(f['incident_request'], dict(
                       id=self.case['display_id']+'/'+action, op='compound_fault', action=action,
                       source_ms=ms, params=self.case['condition']['params'])),
                   '未与当前原始故障指令匹配')
            _check(p['control']['brake'] == 1 and
                   (ms == begin or u['reason'] == 'red_intrusion'),
                   '超时或红区的实际制动回执不符')
        else:
            _check(_same(f['incident_request'], {}), '出现额外复合请求')
        self.wall, self.lease = _clock(f, self.wall, self.lease)
        moving = 0 < ms < begin
        permitted = ('preparing',) if ms == 0 else ('running',) if moving else ('stopping', 'held')
        grant = 1 if not ms else 2 if moving else 3
        _check(_matches(u, context=ctx, move=moving, grant=grant) and u['phase'] in permitted,
               '运动授权、撤权代次或当前任务不符')
        if moving or ms == begin:
            _preconditions(f, ctx, ms)
            cost = d['elapsed_us']['lp']
            _check(_number(cost) and 0 < cost <= d['compute_us'] and
                   _int(h['input_bytes'], 9) and h['input_bytes'] <= 4*1024*1024+8,
                   '本拍无真实 LP 发送或未实测调用时长')
        else:
            _check('lp' not in product and 'lp' not in d['elapsed_us'] and
                   _matches(h, input_bytes=0), '初始或撤权后仍调用 LP')
        if moving:
            self.expiry = _solved(f, ctx, ms, seq, self.seq)
            self.plans += 1
            self.seq = seq
            _check(_int(h['output_bytes'], 9) and h['output_bytes'] <= 4*1024*1024+8,
                   '运动解缺少 LP 实收字节')
        else:
            _check(_matches(h, output_bytes=0) and d['trajectory'] is None and
                   _matches(f, trajectory=[], plan_valid=False, plan_ms=None, plan_status='missing'),
                   '撤权时出现正常 LP 回执或复用旧轨迹')
        _check(_matches(h, plans=self.plans, reply_seq=self.seq), 'LP 调用计数或实收序号不符')
        _control(f, ctx, ms, self.service, self.controller, self.last)
        if ms < begin:
            _check(_same(trace, _ready(self.identity, self.expiry)), 'LP 预备阶段出现虚假请求或旧解')
        elif ms == begin:
            _check(self.expiry > begin and self.seq == seq-1 and f['speed'] > .05 and
                   self.last['receipt']['stopped'] is False and self.last['target_speed'] > 0,
                   '超时拍没有仍有效的上一拍真实行驶解')
            prior_grant = self.last['receipt']['grant']
            self.pending = _cutoff(f, _ready(self.identity, self.expiry), begin, self.seq, prior_grant)
            self.events.update(lp_previous_plan=begin-50, lp_previous_expiry=self.expiry,
                               lp_timeout=begin, lp_timeout_control=begin)
        elif ms == begin+50:
            self.red_received = f['lp_clock']['received_ns']
            _check(_same(trace, self.pending) and self.red_received < self.pending['entered_ns']+_DELAY,
                   '第二拍 C1 实收时不能证明 LP 仍在有界阻塞内')
            self.events['lp_red_control_while_blocked'] = ms
        elif self.discarded is not None:
            _check(_same(trace, self.discarded), '迟到丢弃证据被改写、回退或重复')
        elif trace['state'] == 'discarded':
            self.discarded = _discard(trace, self.pending, f['lp_clock'], self.red_received)
            self.events['lp_late_discard'] = ms
        else:
            _check(_same(trace, self.pending), '在途阻塞请求、身份或时序发生变化')
        self.last = p['control']


def verify(frames, case, begin):
    """Return simulation-ms events for a complete proof, or raise ValueError."""
    ms = None
    try:
        _check(_int(begin, 100) and begin % 50 == 0 and len(frames) >= begin//50+3,
               '未覆盖故障前轨迹、超时、第二拍控制和迟到观察窗')
        audit = _Audit(frames[0], case, begin)
        for i, frame in enumerate(frames):
            ms = i*50
            audit.frame(frame, ms)
        _check(audit.discarded is not None, '未收到可核验的真实迟到丢弃回执')
        return audit.events
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, AttributeError, struct.error) as e:
        where = '' if ms is None else f' {ms} ms'
        raise ValueError(f'LP 超时证据{where} · {e}') from e
