"""Independent positive proof of bounded SDK ticks, without editing native packets.

The 50 ms SDK callback guard and the enclosing 60 s synchronous transport
window have different clocks from simulation time. Neither timer measures
the planning worker or C1 service in isolation. Do not import producer code.
"""
from hashlib import sha256
import json
import re

ROLES = {'control': 'C1Product_Control', 'planning': 'P2Product_Planning'}
INNER, OUTER, MARGIN = 50_000_000, 60_000_000_000, 2_000_000
WINDOW = 8
TIMES = ('arm_ns', 'arm_done_ns', 'read_before_ns', 'read_after_ns',
         'disarm_before_ns', 'disarm_after_ns')


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _int(value, low=0):
    return type(value) is int and low <= value < 2**63


def _match(obj, **expected):
    return all(type(obj[k]) is type(v) and obj[k] == v for k, v in expected.items())


def _unique(pairs):
    obj = dict(pairs)
    _check(len(obj) == len(pairs), '证据字段重复')
    return obj


def _digest(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                             separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _load(path, proofs):
    _check(not path.is_symlink() and path.is_file(), '缺失独立证据文件 '+path.name)
    raw = path.read_bytes()
    proofs[path.name] = sha256(raw).hexdigest()
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=lambda x: _check(False, x))


def _timer(t, budget):
    # would_block alone says nothing about an expiration racing with disarm.
    stamps = [t[k] for k in TIMES]
    _check(all(_int(x, 1) for x in stamps) and stamps == sorted(stamps)
           and stamps[0] < stamps[1] < stamps[2] and stamps[4] < stamps[5]
           and _int(t['deadline_ns']) and t['deadline_ns'] == stamps[0] + budget,
           '定时器时钟倒序或截止时间失配')
    remaining = t['remaining_ns']
    margin = MARGIN if budget == OUTER else 0
    _check(set(t) == set(TIMES) | {'deadline_ns', 'remaining_ns', 'read_status',
                                   'expirations', 'timeout', 'reason'}, '定时器证据字段不符')
    if budget == INNER and t['timeout'] is True:
        # A bounded callback may overrun with a fully completed response.
        # Count only an actual one-shot expiry, never duration or a disarm race.
        _check(t['reason'] == 'timerfd_expired' and t['read_status'] == 'count'
               and _match(t, expirations=1, remaining_ns=0)
               and stamps[2] >= t['deadline_ns'], 'SDK 到期计数或时钟不符')
        return 0
    _check(t['timeout'] is False and t['reason'] == 'disarmed_with_remaining'
           and t['read_status'] == 'would_block' and t['expirations'] is None
           and _int(remaining, margin + 1)
           and stamps[4] <= t['deadline_ns'] - remaining <= stamps[5],
           '内核读数、解除余量或时限异常')
    return remaining


def _config(cfg, dispatch, sha):
    scheme = cfg['scheme']
    active = [s for s in scheme['schemes'] if s['id'] == 1]
    names = list(ROLES.values())
    _check(_match(dispatch, pid=1, mode=1, period_ms=50, timeout_ms=60000,
                  scheme='\n'.join(name+':50' for name in names), config_sha256=sha,
                  window=WINDOW, resumes=1) and _match(cfg, coordinationMode=1)
           and _match(scheme, active=1) and len(active) == 1
           and active[0]['modules'] == [dict(name=name, priority=50) for name in names],
           '调度配置、唯一启动或原文件指纹不符')
    for name in names:
        records = [r for r in cfg['configs'] if r['name'] == name]
        _check(len(records) == 1 and _match(records[0], execPeriod=50, stepTimeout=60000)
               and not records[0].get('shadowId'), '模块超时配置不符 '+name)


def _packet(sample, step, ms, last, expired):
    value = sample['value']
    packet = value['packet']
    _check(sample['source'] == 'coordinator' and sample['quality'] == 'recorded'
           and sample['gaps'] == {} and sample['sim_ms'] == sample['sample_ms'] == ms
           and not any(isinstance(sample[k], bool) for k in ('sim_ms', 'sample_ms'))
           and step['packet_sha256'] == _digest(packet)
           and _match(packet, ec=900 if last else 0) and _match(packet['stepMessage'], timestamp=ms),
           '调度包损坏、缺失或末步不符')
    found = {}
    for item in packet['moduleStatus']:
        name = item['name'].removeprefix('Ego_001-')
        if name not in ROLES.values():
            _check(item['name'] in ('Traffic', 'Enviroment') and _match(item, ec=0),
                   '出现未识别或异常的调度成员')
            continue
        expected = int(last and name == ROLES['planning'])
        # A native contradiction vetoes the proof. Absence supplies no flag.
        _check(name not in found and _match(item, feedback='', ec=expected)
               and ('timeout' not in item or item['timeout'] is expired[name])
               and _int(item['elapsedTime']) and
               (item['elapsedTime'] >= 50 if expired[name] else item['elapsedTime'] <= 50),
               f'{ms} ms 模块调度缺证、重复、异常或与独立计时不符 '+name)
        found[name] = item['elapsedTime']
    _check(list(found) == list(ROLES.values()), '控制或规划调度顺序不符')
    return found, value['monotonic_ns']


def _header(run, counts, n, dispatch, members, data, ready, stopped):
    m = run.manifest
    token = run.run_id
    meta = m['snapshot']['p2_product']
    ctx = m['p2_context']
    lines = [counts[k] for k in ('setup_line', 'reset_line', 'status_line')]
    _check(all(_int(x, 1) for x in lines) and lines[0] < lines[1] < lines[2],
           '原生日志行号不全或倒序')
    _check(n > 0 and run.status == 'complete' and not run.sdk_error
           and _match(m, run_id=token, request_id=token, frame_count=n, step_ms=50,
                      last_ms=(n-1)*50, status='complete', scheme_id=1)
           and _match(ctx, task=token, ego='Ego_001')
           and _match(counts, run_id=token, frames=n, case_id=meta['case_id'], repeat=meta['repeat'])
           and m['condition']['case_id'] == meta['case_id'], '运行或原生行不符')
    clock = dispatch['clock']
    _check(_match(clock, kind='CLOCK_MONOTONIC', resolution_ns=1, offset_ns=0)
           and re.fullmatch(r'time:\[[1-9]\d*\]', clock['namespace'])
           and dispatch['coordinator_time_ns'] == clock['namespace'], '计时源或命名空间不符')
    pids = [dispatch['coordinator_pid']]
    instances = set()
    for role, name in ROLES.items():
        member, evidence, native = members[role], data[role], counts[role]
        pids.append(member['pid'])
        instances.add(native['instance'])
        _check(_match(evidence, role=role, pid=member['pid']) and evidence['clock'] == clock
               and _match(evidence['clock'], resolution_ns=1, offset_ns=0)
               and _match(member, token=token, registration=name, role=role, scheme_id=1)
               and m['version' if role == 'planning' else role]['id'] == name
               and member['identity'] == m['binding'][role]['identity']
               and _match(native, module='Ego_001-'+name, step_count=n)
               and _int(native['time_out']) and native['time_out'] <= n
               and _int(native['cumulative_steps'], n) and _int(native['cumulative_time_out'])
               and 0 <= native['cumulative_time_out']-native['time_out'] <= native['cumulative_steps']-n
               and re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', native['instance']), '成员或原生计数不符 '+role)
    _check(len(instances) == 2 and len(set(pids)) == 3 and all(_int(p, 2) for p in pids),
           '模块进程或实例身份缺失、重复')
    path = '/p2/simulation/v3/run_'+_digest(ctx)[:32]+'/control'
    _check(_match(ready, ready=True, wire_version=3, domain=156, path=path,
                  token=token, pid=members['planning']['pid'])
           and _match(stopped, pid=members['control']['pid'], steps=n, ros_requests=n,
                      first_sdk_ms=0, last_sdk_ms=(n-1)*50, service_error=None),
           '控制服务启动或闭合回执不符')
    return path


def _commits(manifest, frames):
    """Only a proven held NAV handoff can alter the C1 receipt context.

    The ROS endpoint stays bound to the launch identity for the entire run.
    Never adopt a route number from a receipt or the last visible frame.
    """
    if manifest['condition']['category'] != 'S08':
        _check(not any('route_transition' in f for f in frames), '非改路条件出现路线移交')
        return {}
    from .route_chain import trace
    return {r['ms']:r['context'] for r in trace(frames, manifest)}


def _service(frame, context, stamp, seq, path, pid, bounds):
    p = frame['p2']
    ctrl = p['control']
    diag = ctrl['diagnostics']
    receipt = ctrl['receipt']
    wall = frame['resources']['wall_ns']
    _check(_digest(p['context']) == _digest(context) == _digest(receipt['header']['context'])
           and receipt['accepted'] is True
           and _match(receipt['header'], context=context, instance=context['task'],
                      source='c1', sequence=seq, stamp_ms=stamp)
           and _match(diag, request_seq=seq, service=path, controller_pid=pid, wire_version=3, fault='',
                      origin='c1_simulation_adapter', ros_domain=156)
           and _int(wall) and bounds['arm_done_ns'] <= wall <= bounds['read_before_ns']
           and _int(diag['processing_ns'], 1) and _int(diag['round_trip_ns'], 1)
           and diag['processing_ns'] <= diag['round_trip_ns'] <= wall - bounds['arm_done_ns'],
           f'{stamp} ms 控制服务回执或规划窗口不符')


def _dispatch_order(entries, i, last_archive, archive):
    # MeasuredDiagnostics._apply holds one lock. It finishes BOTH timers,
    # rearms the same slot for i+WINDOW, then appends to S's diagnostics.
    # SDK execution can run ahead of the archive; only the receiver is serial.
    step = entries[i]
    stamps = [last_archive, step['received_ns']]
    for role in ROLES:
        stamps.extend((step[role]['read_before_ns'], step[role]['disarm_after_ns']))
    if i + WINDOW < len(entries):
        future = entries[i + WINDOW]
        for role in ROLES:
            stamps.extend((future[role]['arm_ns'], future[role]['arm_done_ns']))
    stamps.append(archive)
    _check(all(_int(t, 1) for t in stamps) and all(a < b for a, b in zip(stamps, stamps[1:])),
           f'{50*i} ms 调度接收、解除、重装或归档时序冲突')


def _verify(run, frames, diagnostic, counts):
    root = run.path.parents[1]
    token = run.run_id
    session = root / 'sessions' / token
    _check(re.fullmatch('[0-9a-f]{32}', token) and run.path.name == token
           and not session.is_symlink() and not run.path.is_symlink(), '无效运行路径')
    sha = {}
    cfg = _load(root/'native-profile/sys/local_service.config', sha)
    data = {role:_load(session/(role+'-deadlines.json'), sha) for role in (*ROLES, 'dispatch')}
    dispatch = data['dispatch']
    _config(cfg, dispatch, sha['local_service.config'])
    from .scheduler import enabled, verify as validate_window
    if enabled(run.manifest['condition']):
        for key in ('freeze-request','freeze-window','freeze-return'):
            _load(session/(key+'.json'),sha)
        validate_window(session,frames,dispatch,token)
    else:
        _check('clock_pause' not in dispatch,'出现非计划的协调器暂停')
    interval = _load(session/'interval.json', sha)
    ready = _load(session/'service-ready.json', sha)
    resume = _load(session/'resume.json', sha)
    stopped = _load(session/'control-stop.json', sha)
    members = _load(run.path/'sdk-members.json', sha)
    n = len(frames)
    _check(len(diagnostic) == n and all(v['token'] == token and len(v['steps']) == n
                                      for v in data.values()), '原生与双层计时步数或身份失配')
    service = _header(run, counts, n, dispatch, members, data, ready, stopped)
    start, before, end = interval['start_ns'], resume['before_resume_ns'], interval['end_ns']
    _check(resume['token'] == token and all(_int(x, 1) for x in
           (start, ready['start_ns'], ready['end_ns'], before, end))
           and start <= ready['start_ns'] <= ready['end_ns'] < before < end, '派发区间失配')
    commits = _commits(run.manifest, frames)
    context = run.manifest['p2_context']
    flags = {r:[] for r in ROLES}
    first_arm = ready['end_ns']
    entries = dispatch['steps']
    minimum = {r:{'inner_ns':INNER, 'outer_ns':OUTER} for r in ROLES}
    last_archive = last_inner = before
    arms = set()
    for i, (frame, sample, step) in enumerate(zip(frames, diagnostic, entries)):
        ms = 50*i
        _check(_match(frame, sim_ms=ms, sdk_ms=ms)
               and all(_match(v['steps'][i], seq=i+1, sdk_ms=ms) for v in data.values()),
               f'{ms} ms 调度序号或时刻不符')
        expired = {name:data[r]['steps'][i]['timer']['timeout'] for r,name in ROLES.items()}
        elapsed, archive = _packet(sample, step, ms, i == n-1, expired)
        received = step['received_ns']
        _dispatch_order(entries, i, last_archive, archive)
        _check(archive < end, f'{ms} ms 调度归档超出区间')
        for role, name in ROLES.items():
            entry = data[role]['steps'][i]
            inner, outer = entry['timer'], step[role]
            _check(outer['arm_ns'] not in arms, f'{ms} ms {role} 外层计时回执重复')
            arms.add(outer['arm_ns'])
            limits = minimum[role]
            limits['inner_ns'] = min(limits['inner_ns'], _timer(inner, INNER))
            limits['outer_ns'] = min(limits['outer_ns'], _timer(outer, OUTER))
            # The initial slots were armed serially before resume. Subsequent
            # arms were checked at the earlier receiver step in _dispatch_order.
            if i < WINDOW:
                _check(first_arm <= outer['arm_ns'], f'{ms} ms {role} 初始预置倒序')
                first_arm = outer['arm_done_ns']
            upper = before if i < WINDOW else data[role]['steps'][i-1]['timer']['arm_ns']
            _check(outer['arm_done_ns'] < upper
                   and received-outer['arm_ns'] < OUTER-MARGIN,
                   f'{ms} ms {role} 外层未覆盖调度边界')
            _check(entry['completed'] is True and last_inner <= inner['arm_ns']
                   and inner['disarm_after_ns'] <= min(archive, received)
                   and (inner['timeout'] is True or inner['disarm_after_ns'] <= inner['deadline_ns'])
                   and inner['disarm_after_ns'] - inner['arm_ns'] < (elapsed[name]+1)*1_000_000,
                   f'{ms} ms {role} SDK 回调时钟与原生证据冲突')
            flags[role].append(inner['timeout'])
            last_inner = inner['disarm_after_ns']
        context = commits.get(ms, context)
        _service(frame, context, ms, i+1, service, members['control']['pid'],
                 data['planning']['steps'][i]['timer'])
        last_archive = archive
    for role, series in flags.items():
        _check(len(series) == n and sum(series) == counts[role]['time_out'],
               '独立逐拍到期与原生累计差分不符 '+role)
    return dict(flags=flags,
                summary=dict(run_id=token, steps=n, source='linux_timerfd_sdk_and_dispatch_v2',
                             route_commits_ms=list(commits),
                             expirations_ms={r:[i*50 for i,v in enumerate(flags[r]) if v] for r in ROLES},
                             inner_ns=INNER, outer_ns=OUTER, margin_ns=MARGIN,
                             minimum_remaining=minimum, sha256=sha, counts_sha256=_digest(counts)))


def verify(run, frames, diagnostic, counts):
    """Only emit flags after both timers, native counts and all receipts agree."""
    try:
        return _verify(run, frames, diagnostic, counts)
    except (KeyError, IndexError, AttributeError, OSError, TypeError, ArithmeticError,
            RecursionError) as exc:
        raise ValueError('时限证据缺失或损坏 '+str(exc)) from exc
