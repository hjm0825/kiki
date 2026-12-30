"""Read-only chronology of the four P2 engineering speed exercises.

Call with the same closed run, frames, obligations, metrics and receipt_audit
result as assessment.assess_run. This is a diagnostic. It neither apportions
the wait budget nor substitutes for the native, deadline or safety audits.
"""
from . import deployment
from .metrics import _number
from .scenarios import STEP, digest, header
from .speed_exercise import CAUSE, PAUSE, Proof, enabled


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _identical(value, expected):
    # bool is an int subclass, and plain == also accepts floating point IDs.
    # Compare nested copies (e.g. a grant in a receipt header) without coercion.
    if type(value) is not type(expected):
        return False
    if isinstance(expected, dict):
        return value.keys() == expected.keys() and _same(value, **expected)
    if isinstance(expected, list):
        return len(value) == len(expected) and all(_identical(a, b) for a, b in zip(value, expected))
    return value == expected


def _same(record, /, **expected):
    return all(_identical(record[k], v) for k, v in expected.items())


def _archive(run, count, audit):
    from .cases import verify
    from .catalog import read, secure

    m, path, token = run.manifest, run.path, run.run_id
    root = path.parents[1]
    _require(run.status == 'complete' and not run.sdk_error and path.name == token
             and _same(m, status='complete', record=True, request_id=token, run_id=token,
                       frame_count=count, last_ms=(count-1)*STEP, step_ms=STEP)
             and m['p2_context']['task'] == token and _identical(m['outcome'], run.outcome)
             and _same(run.outcome, arrived=True, measured_stop=True, status='arrived', collision=False),
             '工程录制、任务或终态不完整')
    _require(_same(audit, ok=True, issues=[], checked_frames=count, native_frames=count,
                   accepted_frames=count, planner_frames=count, applied_pairs=count-1,
                   guard_frames=0, control_guard_frames=0, route_transitions=0, unconfirmed_frames=0),
             '同次原生、控制或相邻施加核验存在缺失或冲突')
    freeze = read(secure(root/'freeze.json', root))
    case = m['condition']
    verify(case)
    config = enabled(case, freeze['acceptance'], freeze.get('interactive'), len(freeze['cases']))
    _require(config and freeze['supplement'] == config['profile']
             and digest(freeze['cases'][0]) == digest(case)
             and m['snapshot']['p2_product']['acceptance'] is False,
             '不是同一独立工程速度试验')
    sdk = read(secure(path/'sdk-execution.json', path))
    first = sdk['first_sdk_ms']
    _require(type(first) is int and first >= 0 and
             _same(sdk, steps=count, task_start_ms=0, last_sdk_ms=first+(count-1)*STEP),
             'SDK 任务时钟或长度不一致')
    members = read(secure(path/'sdk-members.json', path))
    route = read(secure(path/'route.json', path))
    actual, controller = deployment.read_archive(m, freeze['versions'], members, route)
    setup = route['reply']
    initial = setup['lp_instance']
    proof = Proof(case, actual, initial)
    _worker(initial, setup['lp_process_observed'], proof, -STEP)
    _require(_same(initial, last_trial_instance=0, last_trial_speed='', last_trial_activation_failure='')
             and _number(initial['last_trial_peak_mps']) and initial['last_trial_peak_mps'] == 0,
             '工作进程初始化时仍有旧试算记录')
    control_pid, sdk_pid = members['control']['pid'], members['planning']['pid']
    pids = {control_pid, sdk_pid, initial['parent'], initial['pid']}
    _require(len(pids) == 4 and all(type(pid) is int and pid > 1 for pid in pids),
             '规划、控制、SDK 或 LP 工作进程未独立绑定')
    return proof, controller, control_pid, first


def _worker(info, witness, proof, t):
    _require(_same(info, generation=1, online=True, slot_clock_ms=t, old_pid=-1,
                   stage=1, route=1, commit=1,
                   old_start_ticks=0, restart_ms=-1, exit_ms=-1, exit_status=-1, **{
                       k: proof.worker[k] for k in ('pid', 'parent', 'start_ticks', 'worker_instance')})
             and _same(witness, **proof.witness)
             and _number(info['last_trial_peak_mps'])
             and all(type(info[k]) is int for k in ('plans', 'reply_seq', 'last_active_instance',
                                                    'last_trial_seq', 'last_trial_instance')),
             '工作进程代际、出生时刻或独立观测不符')


def _header(h, ctx, source, t, multiplier=1):
    expected = header(ctx, source, t, (t//STEP+1)*multiplier)
    return _same(h, **expected)


def _pair(previous, current, t):
    prior = previous['p2']['control']
    receipt = prior['receipt']
    request = current['p2']['input']
    applied = current['control']
    for mirror in (current['execution_receipt'], request['receipt']):
        _require(_identical(mirror, receipt),
                 '控制回执和下一拍的执行、规划记录不一致')
    _require(receipt['header']['expires_ms'] > t
             and _same(request, stationary_ms=prior['diagnostics']['stationary_ms'])
             and _same(applied, accepted=True, source_ms=t-STEP,
                       **{k: prior[k] for k in ('throttle', 'brake', 'steer', 'reason')}),
             '上一拍 C1 回执、停稳计时或本拍实际施加来源不符')


def _braking(f, following, t, zero, held):
    c = f['p2']['control']
    stop = c['diagnostics']['stop']
    _require(c['throttle'] == c['target_speed'] == 0 and c['brake'] > 0
             and _number(stop['brake']) and stop['brake'] == c['brake']
             and type(stop['remaining_steps']) is int,
             '撤权后未按实收停车命令制动')
    if t < zero:
        _require(_same(stop, mode='controlled', reason='braking')
                 and t + stop['remaining_steps']*STEP == zero
                 and _number(stop['required_m']) and _number(stop['available_m'])
                 and 0 < stop['required_m'] <= stop['available_m']
                 and f['speed'] > .005 and 0 <= following['speed'] < f['speed'],
                 '受控制动未逐拍收敛至首次实停')
    else:
        mode, reason = ('hard', 'stop_unauthorized') if t == held else ('held', 'zero_speed')
        _require(_same(stop, mode=mode, reason=reason, remaining_steps=0)
                 and c['brake'] == 1 and f['speed'] == following['speed'] == 0,
                 '停稳确认或保持期间实速回弹或制动中断')


def _times(rows):
    def first(start, matches):
        for i in range(start//STEP, len(rows)):
            if matches(rows[i]):
                return i*STEP
        raise ValueError('缺少暂停后的实停、确认、恢复或首次实速证据')

    zero = first(PAUSE, lambda f: f['speed'] == 0)
    stop = first(PAUSE, lambda f: f['p2']['control']['receipt']['stopped'] is True)
    held = first(PAUSE, lambda f: f['p2']['decision']['permission']['phase'] == 'held')
    resume = first(PAUSE, lambda f: f['p2']['decision']['permission']['phase'] == 'running')
    motion = first(resume+STEP, lambda f: f['speed'] > .05)
    _require(PAUSE < zero and stop == zero+1000 and held == stop+STEP and resume == held+STEP
             and motion//STEP+1 < len(rows) and rows[motion//STEP+1]['speed'] > .05,
             '实停、C1 确认、导航保持、首次可恢复拍或复行连续性不符')
    return zero, stop, held, resume, motion


def _composition(product, packet, ctx, seq, t):
    """Proof.step checks the transition. Require typed identities in its copies."""
    comp = product['composition']
    _require(_same(product, commit=1), '路线提交序号不符')
    for key in ('trial', 'attempt', 'active'):
        trace = comp[key]
        if trace is None:
            continue
        _require(_same(trace, context=ctx, vehicle='T100', cycle=seq, observation=seq,
                       stamp_ns=t*1_000_000, trial=key == 'trial')
                 and type(trace['status']['ok']) is bool
                 and type(trace['grant']) is int and type(trace['instance']) is int
                 and (trace['previous_instance'] is None or type(trace['previous_instance']) is int),
                 '试算、求解或采用记录的车型、身份或序号不符')
    if 'handover' in comp:
        change = comp['handover']
        _require(_same(change, candidate=comp['trial'], previous_grant=packet['receipt']['grant'],
                       stationary_ns=packet['stationary_ms']*1_000_000), '试算与交接候选不符')
    if comp['attempt'] is not None:
        _require(_same(product['lp'], accepted=True, observation_sequence=seq, source_ns=t*1_000_000),
                 'LP 未实际接受或观测序号不符')
    if comp['published']:
        _require(_identical(comp['active'], comp['attempt'])
                 and _same(product['feedback'], context=ctx, grant=packet['receipt']['grant']),
                 '采用记录、反馈授权或上下文不符')
    else:
        _require(comp['active'] is None, '没有发布却有采用记录')


def _frame(f, t, ctx, case, installation, source):
    proof, controller, control_pid, first = source
    seq = t//STEP + 1
    p = f['p2']
    d, c, packet = p['decision'], p['control'], p['input']
    perm, product = d['permission'], d['product']
    z, receipt = c['diagnostics'], c['receipt']
    speed = f['speed']
    _require(_same(f, sim_ms=t, sdk_ms=first+t, task_start_ms=0, collision=False)
             and _same(p, case_id=case['case_id'], context=ctx, planner_pid=proof.worker['parent'])
             and _same(packet, now_ms=t) and _same(d, now_ms=t)
             and _same(perm, context=ctx) and _same(p['product'], installation=installation)
             and not p['fault'] and not p['protection'] and not f['failed']
             and d.get('origin') != 'independent_guard'
             and not f.get('incident_request') and not f.get('execution_input')
             and not packet['scene'].get('operation_request')
             and not product.get('outage') and not product.get('interlocks'),
             '工程任务、时钟、进程、实装或保护停因异常')
    obs = packet['observations']
    _require(_same(f['world'], ms=t, token=ctx['task'], epoch=ctx['epoch'], entities=[], results=[])
             and _same(f['observation'], source='S', state='empty', sample_ms=t, objects=[])
             and f['observation']['expires_ms'] > t and _identical(obs, f['sensor_input'])
             and _same(obs, complete=True, objects=[]) and _header(obs['header'], ctx, 'perception', t)
             and _number(speed) and speed >= 0 and _number(packet['ego']['speed'])
             and packet['ego']['speed'] == speed and packet['ego']['measured'] is True
             and _header(packet['ego']['header'], ctx, 'vehicle', t),
             '空场地、实测车速或感知输入不符')
    _worker(product['lp_instance'], product['lp_process_observed'], proof, t)
    deployment.verify_step(packet, d, proof.actual, controller if t else None, proof)
    _composition(product, packet, ctx, seq, t)
    _require(type(perm['grant']) is int and type(perm['move']) is bool
             and _same(receipt, grant=perm['grant'], accepted=True)
             and type(receipt['stopped']) is bool and type(receipt['at_goal']) is bool
             and _header(receipt['header'], ctx, 'c1', t)
             and _same(z, controller_pid=control_pid, measurement_stamp_ms=t, measurement_sequence=seq,
                       request_seq=seq, lease_received=True, lease_reason='accepted',
                       lease_enabled=perm['move'], authority_reason=perm['reason'],
                       authority_phase=perm['phase'])
             and _number(z['speed_mps']) and z['speed_mps'] == speed
             and all(_number(c[k]) for k in ('brake', 'throttle', 'steer', 'target_speed')),
             'C1 实收序号、测量、进程、授权或回执不符')


def _phase(rows, i, times):
    zero, stop, held, resume, motion = times
    t = i*STEP
    f = rows[i]
    p = f['p2']
    d, c, packet = p['decision'], p['control'], p['input']
    perm, product = d['permission'], d['product']
    z, receipt = c['diagnostics'], c['receipt']
    waiting = PAUSE <= t < resume
    action = 'pause' if t == PAUSE else 'resume' if t == resume else None
    if action:
        event, = packet['events']
        result, = d['event_results']
        _require(_same(event, command=action, cause=CAUSE)
                 and _header(event['header'], p['context'], 'supervisor', t, 32)
                 and _same(result, ok=True, reason='revoked' if t == PAUSE else 'resumed'),
                 '监督命令、序号、停因或确认结果不符')
    else:
        _require(packet['events'] == d['event_results'] == [], '额外命令或无来源的回执')
    grant = 1 if not t else 2 if t < PAUSE else 3 if waiting else 5 if i == len(rows)-1 else 4
    phase = ('preparing' if not t else 'held' if t == held else 'stopping' if waiting
             else 'arrived' if i == len(rows)-1 else 'running')
    _require(_same(perm, grant=grant, phase=phase, move=phase == 'running')
             and d['pauses'] == (['supervisor:'+CAUSE] if waiting else []),
             '停因、阶段、撤权或恢复代次不唯一')
    tr = d['trajectory']
    if tr:
        _require(_same(tr, grant=grant) and _header(tr['header'], p['context'], 'lp', t),
                 '执行轨迹授权或时钟不符')
        _require(tr['behavior'] != 'stop' or (t > motion and tr['reason'] == 'goal_hold'),
                 '另有停车轨迹')
    if phase not in ('preparing', 'arrived'):
        ld = product['ld']
        _require(_same(product['guard'], valid=True, stop=False)
                 and _same(ld, valid=True, stop=False) and _number(ld['speed_limit'])
                 and ld['speed_limit'] > 0, '出现额外保护或限停')
    if t == PAUSE:
        _require(f['speed'] > .05 and rows[i-1]['speed'] > .05
                 and rows[i-1]['p2']['control']['diagnostics']['tracker_executed'] is True,
                 '暂停前未证实行驶')
    if PAUSE <= t <= resume:
        _require(_same(z, stationary_ms=max(0, t-zero))
                 and _same(receipt, stopped=t >= stop, at_goal=False),
                 '实停时长与 C1 确认不同步')
    if waiting:
        _require(perm['reason'] == ('pause_confirmed' if t == held else 'stopping_for_pause')
                 and tr is None and product['composition']['active'] is None
                 and z['tracker_executed'] is False, '停车期间原因不符或仍在跟踪')
        _braking(f, rows[i+1], t, zero, held)
    _require(('revoked_trajectory' in z) == (t == resume), '旧轨迹复核缺失或未在恢复拍发生')
    if t == resume:
        old = rows[PAUSE//STEP-1]['p2']['decision']['trajectory']
        _require(_same(old, grant=2, behavior='follow') and old['header']['expires_ms'] <= t
                 and _same(z['revoked_trajectory'], header=old['header'], prior_grant=old['grant'],
                           current_grant=grant, at_ms=t, accepted=False, expired=True, moving=True,
                           reason='lp_sequence_not_increasing'), '撤销的轨迹头未由 C1 明确拒绝')
        prior = packet['receipt']
        _require(perm['reason'] == 'resumed' and f['speed'] == 0
                 and _same(prior, grant=3, stopped=True, accepted=True, at_goal=False)
                 and _header(prior['header'], p['context'], 'c1', held)
                 and _same(packet, stationary_ms=held-zero), '未凭前拍停稳实收恢复授权')
    if resume <= t <= motion:
        _require(tr and _same(tr, grant=4, behavior='follow')
                 and _header(tr['header'], p['context'], 'lp', t)
                 and _same(z, tracker_executed=True, trajectory_sequence=i+1, trajectory_stamp_ms=t)
                 and c['throttle'] > 0 and c['brake'] == 0 and c['target_speed'] > 0
                 and rows[i+1]['speed'] > f['speed'], '复行轨迹、实际施加或响应中断')


def _observe(run, rows, obligations, metrics, audit):
    n = len(rows)
    source = _archive(run, n, audit)
    proof, controller, _, first = source
    case, ctx = run.manifest['condition'], run.manifest['p2_context']
    installation = deployment.installed_identity(proof.actual)
    times = _times(rows)
    zero, stop, held, resume, motion = times
    for i, f in enumerate(rows):
        try:
            _frame(f, i*STEP, ctx, case, installation, source)
            if i:
                _pair(rows[i-1], f, i*STEP)
            _phase(rows, i, times)
        except (KeyError, IndexError, TypeError, AttributeError, ValueError, ArithmeticError) as exc:
            raise ValueError(f'{i*STEP} ms · {exc}') from exc
    events = obligations['events']
    waiting = list(range(PAUSE, resume, STEP))
    _require(_same(obligations, arrival=True, recovery=True, recovered=True, findings=[],
                   prohibited_ms=waiting, trigger_ms=PAUSE, response_ms=PAUSE)
             and _same(events, profile=proof.config['profile'], engineering=True,
                       pause_ms=PAUSE, held_ms=held, resume_ms=resume, measured_resume_ms=motion)
             and _same(metrics, continuous=True, frame_count=n, case_id=case['case_id'])
             and _same(metrics['events'], dispatch=0, command=PAUSE, c1_stopped=stop,
                       resumed=motion, arrived=(n-1)*STEP)
             and metrics['supplementary']['deadline_evidence']['verified'] is True,
             '独立演练、任务时限或事件回读不一致')
    raw = metrics['supplementary']['point_to_point_budget']['raw']['wait']
    final = metrics['metrics']['wait']
    for item in (raw, final):
        _require(_same(item, samples=n-1, ms=(n-1)*STEP, unit='s')
                 and _number(item['value']) and item['value'] == len(waiting)*STEP/1000,
                 '原始等待、指标值和可回查区间不符')
    _require(final['verdict'] in ('缺证', '失败'), '工程停因不能代替等待判据')
    comp = rows[resume//STEP]['p2']['decision']['product']['composition']
    active = comp['active']
    return dict(profile=proof.config['profile'], run_id=run.run_id, clock='sim_ms', first_sdk_ms=first,
                planner_build_sha256=installation['planner']['build_sha256'],
                case_sha256=case['case_sha256'], planner_instance=installation['planner_instance'],
                controller_instance=controller,
                worker_instance=proof.worker['worker_instance'], worker_generation=proof.worker['generation'],
                resume_speed=active['speed_used'], resume_instance=active['instance'],
                handover=(comp.get('handover') or {}).get('outcome'), cause=CAUSE,
                prior_grant=rows[PAUSE//STEP-1]['p2']['decision']['permission']['grant'],
                revoked_grant=rows[PAUSE//STEP]['p2']['decision']['permission']['grant'],
                resume_grant=active['grant'], motion_threshold_mps=.05,
                raw_wait_ms=len(waiting)*STEP, intervals=len(waiting), pause_ms=PAUSE,
                first_zero_ms=zero, first_c1_stopped_ms=stop, nav_held_ms=held,
                first_resume_ms=resume, first_resume_applied_ms=resume+STEP,
                first_motion_over_005_ms=motion, response_ms=motion-resume,
                deceleration_ms=zero-PAUSE, standstill_confirmation_ms=stop-zero,
                receipt_to_held_ms=held-stop, held_to_resume_ms=resume-held)


def observe(run, frames, obligations, metrics, audit):
    """Describe this engineering run only. Never return a replacement metric."""
    try:
        result = _observe(run, frames, obligations, metrics, audit)
    except (KeyError, TypeError, IndexError, AttributeError, ValueError, ArithmeticError,
            OSError, ImportError, RuntimeError) as exc:
        return dict(engineering=True, verified=False, credit_ms=0, reason=str(exc) or type(exc).__name__)
    return dict(result, engineering=True, verified=True, credit_ms=0)
