"""Gate a fresh SDK reset on the previous closed simulation. No grading or replay."""
import json
import math
import re

from . import receipt_audit
from collections import Counter
from .catalog import Catalog, RECORD_FILES, check_route, secure, digest, stamp
from .coordinator_counts import _read as read
from .scenarios import STEP

SAFETY = frozenset({'collision','road_boundary','motion_without_grant','safety_clearance',
                    'sweep_unproven','speed_limit','unauthorized_entry','unknown_protection'})
_CONTROL = frozenset({'missing_control_receipt','control_identity_or_time','invalid_actuators',
                      'control_instance_mismatch','control_instance_unavailable','control_rejected'})
_STATUSES = frozenset({'arrived','cancelled','fault','rejected','observed_stop','held','failed','observed_follow'})


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _same(actual, **expected):
    return all(k in actual and type(actual[k]) is type(v) and actual[k] == v for k,v in expected.items())


def _finite(x):
    return type(x) in (float,int) and math.isfinite(x)


def _blocked(reason):
    return not isinstance(reason,str) or reason in SAFETY or reason in _CONTROL or reason.startswith('control_rejected:')


def closed(result):
    """Existing end-of-recording checks, including the last supported position."""
    _check(result['status'] == 'complete' and _same(result['audit'], status='verified', gaps=[]),
           '未完整录制，保留缺证并停派')
    outcome = result['outcome']
    _check(outcome.get('collision') is False and outcome.get('reason') not in SAFETY, '安全异常或碰撞回读缺证，停派')


def _ending(outcome):
    status = outcome['status']
    _check(status in _STATUSES and not _blocked(outcome['reason']) and
           bool(outcome['reason'].strip()) and outcome['collision'] is False and outcome['arrived'] is (status == 'arrived') and
           outcome['measured_stop'] is (status != 'observed_follow') and
           (status != 'observed_follow' or outcome['reason']=='follow_window_complete'), '上一运行终态未知、控制异常或未证实停稳')


def _motion_permission(p, pauses, ms):
    """Match the recorded guard, outage and pause prohibitions used by the safety metrics."""
    d, cmd, packet = p['decision'], p['control'], p['input']
    events, answers = packet['events'], d['event_results']
    _check(type(events) is list and type(answers) is list and len(events)==len(answers),
           f'{ms} ms 控制事件和应答不齐')
    for event,ack in zip(events,answers):
        _check(type(ack['ok']) is bool and isinstance(ack['reason'],str),
               f'{ms} ms 操作应答缺失或无效')
        if not ack['ok']:
            continue
        key = (event['header']['source'],event['cause'])
        if event['command']=='pause':
            pauses.add(key)
        elif event['command']=='resume':
            pauses.discard(key)
        elif event['command']=='cancel':
            pauses.add(None)
    product = d.get('product') or {}
    guard, loss, ld = (product.get(k) or {} for k in ('guard','outage','ld'))
    trajectory = d.get('trajectory') or {}
    move = d['permission']['move']
    _check(type(d['pauses']) is list and (not move or
           (ld.get('valid') is True and _finite(ld.get('speed_limit')) and ld['speed_limit']>=0 and
            _same(ld,source_ns=ms*1000000) and
            guard.get('valid') is True and guard.get('stop') is False and guard.get('emergency') is False)),
           f'{ms} ms 未取得有效 LD 或保护状态')
    protected = bool(pauses or d['pauses'] or guard.get('stop') is True or (loss and loss.get('released') is not True) or
                     packet['observations'].get('complete') is not True)
    forward = cmd['throttle']>0 or cmd.get('target_speed',0)>0
    _check(type(move) is bool and not (move and protected) and not (trajectory and not move) and
           not (forward and (not move or protected or ld.get('speed_limit')==0 or trajectory.get('behavior')=='stop')),
           f'{ms} ms 停车约束、暂停或撤权后仍允许前进')


def _safe_samples(frames, case, outcome):
    """Recheck the physical safety envelope, not just the final command."""
    limit = min(e['speed_limit'] for e in case['graph']['edges'])
    _check(_finite(limit) and limit>0 and len(frames)>0, '上一运行没有可核对的速度上限或实测帧')
    pauses = set()
    previous = None
    for i,f in enumerate(frames):
        ms = i*STEP
        _check(_same(f, sim_ms=ms, collision=False, sweep_unknown=False, road_contact=None) and
               all(_finite(f[k]) and f[k]>=0 for k in ('road_margin','swept_road_lower_m','speed')) and
               all(f[k] is None or _finite(f[k]) and f[k]>=.1 for k in ('clearance','swept_clearance_lower_m')) and
               f['speed']<=limit+1e-9, f'{ms} ms 碰撞、扫掠、实测限速或路界证据异常')
        # The SDK sends no Planner.step(..., fault=...) injections. An ordinary
        # S09 business action does not authorize an independent guard takeover.
        p = f['p2']
        world, ctx, actors = f['world'], p['context'], f['objects']
        _check(_same(world,ms=ms,token=ctx['task'],epoch=ctx['epoch'],ego_contacts=[]) and
               type(actors) is list and digest(world['entities'])==digest(actors) and
               all((f[k] is not None)==bool(actors) for k in ('clearance','swept_clearance_lower_m')),
               f'{ms} ms 世界、对象、主车接触或净距记录不符')
        _motion_permission(p,pauses,ms)
        u, cmd = p['decision']['permission'], p['control']
        receipt, diag = cmd['receipt'], cmd['diagnostics']
        old_receipt = previous['receipt'] if previous else None
        stationary = previous['diagnostics']['stationary_ms'] if previous else None
        _check(digest(p['input']['receipt']) == digest(f['execution_receipt']) == digest(old_receipt)
               and _same(p['input'],stationary_ms=stationary), f'{ms} ms 前一拍实收或停稳时长有误')
        previous = cmd
        _check(not _blocked(f['failed']) and p['protection']=='' and p['fault'] is None and
               p['decision'].get('origin')!='independent_guard' and
               receipt['accepted'] is True and type(receipt['stopped']) is bool and
               diag['fault']=='' and type(u['grant']) is int and
               digest(receipt['header']['context']) == digest(p['context']) == digest(u['context']),
               f'{ms} ms 控制拒绝、执行保护或身份冲突')
    final = frames[-1]
    _endpoint(case,final,outcome)
    _check(final['arrived'] is outcome['arrived'] and
           final['failed'] == (outcome['reason'] if outcome['status']=='failed' else ''),
           '末拍与原始终态冲突')


def _endpoint(case,final,outcome):
    d, cmd = (final['p2'][key] for key in ('decision','control'))
    status, reason = outcome['status'], outcome['reason']
    permit, traj = d['permission'], d.get('trajectory') or {}
    if status == 'observed_follow':
        # _receipt_gate checks the complete bound observation window and trigger report.
        _check(cmd['receipt']['stopped'] is False and permit['phase']=='running' and
               traj.get('behavior')=='follow', '移动终点不是有据的定时跟车')
        return
    _check(cmd['receipt']['stopped'] is True and cmd['brake']>0 and cmd['throttle']==0 and
           cmd['target_speed']==0 and (not traj or traj.get('behavior')=='stop'),
           '停稳终点仍有驱动请求或未制动')
    if status=='observed_stop':
        _check(permit['phase']=='running' and traj.get('reason')==reason and
               reason!='goal_hold', '观察终点无对应停车轨迹或原因')
    elif status=='failed':
        if reason=='observation_timeout':
            _check(final['sim_ms']==case['timeout_ms'], '观察超时与实测时刻不符')
        else:
            _check(permit['phase'] in ('fault','rejected') and
                   (permit['reason'] or 'unexpected_fault')==reason, '失败原判与实收阶段或原因不符')
    else:
        _check(_same(permit,phase=status,reason=reason), '终态与实收授权阶段或原因不符')


def _receipt_gate(run, frames, trigger, permits=None):
    """All proof failures stop dispatch. A business failure by itself is not a proof failure."""
    m, outcome = run.manifest, run.outcome
    from .route_chain import trace
    trace(frames, m)
    from .sequence_follow import selected
    # A failed or stationary label cannot bypass a required observation window.
    from .drive_channel import selected as drive_selected
    from .queue_window import selected as queue_selected
    from .restart_bound import selected as restart_selected
    if restart_selected(m['condition']) or m['condition'].get('clause')=='Q22.15':
        from .restart_window import audit
        _check(bool(trigger and permits), '前车重启缺触发或许可原件')
        audit(m['condition'],frames,outcome,trigger,permits)
    elif (outcome['status'] == 'observed_follow' or selected(m['condition'])
            or queue_selected(m['condition']) or drive_selected(m['condition'])):
        from .traffic_window import verify_follow
        verify_follow(m['condition'],frames,outcome,trigger)
    # This recomputes each current C1 measurement, first rejection, lease, 50 ms
    # continuity, and at least 1 s at <= 0.005 m/s for all stopped endpoints.
    receipt_audit.verify_continuation(run,frames)


def _bind(run, result, manifest, trigger):
    m, token = run.manifest, manifest['request_id']
    n = result['frames']
    _check(type(n) is int and n>0 and run.run_id==token and run.status=='complete' and not run.sdk_error and
           _same(m, request_id=token, run_id=token, status='complete', record=True, recording='locked',
                 frame_count=n, step_ms=STEP, last_ms=(n-1)*STEP) and
           digest(run.outcome)==digest(result['outcome'])==digest(m['outcome']) and
           'deployment' in m and 'deployment' in manifest and
           all(digest(m[k])==digest(manifest[k]) for k in ('condition','binding','p2_context','deployment')),
           '上一运行的身份、版本或录制终态已改变')
    case = manifest['condition']
    _check(_same(trigger,slot=case['slot'],cid=case['cid'],case_sha256=case['case_sha256'],
                 program_sha256=digest(case['program']),verified_frames=n,last_ms=(n-1)*STEP,
                 dispatch_ms=0,interruption=None,errors=[],incomplete_actions={},unconfirmed=[]) and
           digest(trigger['required_external_evidence'])==digest(case['requirements']) and
           not any((trigger[k] or {}).get('unconfirmed') for k in ('reroute','incident')) and
           not any((trigger.get(k) or {}).get('conflicts') for k in ('reroute','incident')),
           '场景输入、回读时刻或原始动作存在冲突')
    events = run.events
    _check(_same(m,event_count=len(events)) and
           all(not e.get('missing') and isinstance(e['action'],str) and e['action']!='control_failure'
               for e in events), '事件缺失或存在历史控制故障')


def _prefix(raw, plan, issued, next_case):
    """The coordinator's final counters only exist after exit. Verify the live prefix here."""
    from .coordinator_counts import _unique
    lines = raw.splitlines()
    cases = plan['cases']
    _check(all(type(c['supported']) is bool and type(c['slot']) is int for c in cases) and
           len({c['slot'] for c in cases})==len(cases), '冻结位置或支持状态不唯一')
    supported = [c for c in cases if c['supported']]
    _check(raw.endswith(b'\n') and 0<len(lines)==len(issued)<len(supported) and
           digest(supported[len(lines)])==digest(next_case), '派发行数、结尾或下一位置不符')
    seen = set()
    for line,event,case in zip(lines,issued,supported):
        actual = json.loads(line,object_pairs_hook=_unique)
        token = event['run_id']
        expected = dict(case_id=case['case_id'],slot=case['slot'],cid=case['cid'],repeat=case['rep'],run_id=token)
        _check(isinstance(token,str) and re.fullmatch('[0-9a-f]{32}',token) and token not in seen and
               digest(actual)==digest(event)==digest(expected), '派发顺序、重复位或运行身份不符')
        seen.add(token)


def _trigger_evidence(frames,trigger,permits):
    """Replay the world counters independently. Missing events are separate from failed deliveries."""
    actors, starts, actions = {}, {}, Counter()
    sent, replies = [], 0
    for f in frames:
        ms, world = f['sim_ms'], f['world']
        for obj in world['entities']:
            actors.setdefault(str(obj['id']),ms)
        for item in world['results']:
            _check(not item['error'], f'{ms} ms 实际场景动作失败')
            if item['effective_ms']==ms:
                actions[item['origin']]+=1
        for item in world['events']:
            starts.setdefault(item['event'],item['trigger_ms'])
        sent.extend(world['permits']['sends'])
        replies+=len(world['permits']['replies'])
    _check(_same(trigger,permit_sends=len(sent),permit_replies=replies) and
           all(digest(trigger[k])==digest(value) for k,value in (
               ('actions',dict(actions)),('actors_first_ms',actors),('events_first_ms',starts))) and
           digest(permits['sends'])==digest(sent) and _same(permits,pending=[],replies_pending=0,
           publications_pending=0) and type(permits['received']) is type(permits['receipts']) is list,
           '场景触发、世界计数或许可收发未闭合')


def _obligations(case,frames,outcome,trigger,permits):
    from .assessment import evaluate_function
    proof=evaluate_function(case,frames,trigger,outcome,permits,strict=True)
    for issue in proof['findings']:
        _check(issue['kind'] not in ('安全违规','不支持'), '专项安全或适用性异常 '+issue['reason'])
    for ms in proof['prohibited_ms']:
        _check(type(ms) is int and 0<=ms<=frames[-1]['sim_ms'] and ms%STEP==0, '禁行时间不属于本次实录')
        c=frames[ms//STEP]['p2']['control']
        _check(c['throttle']==0 and c['target_speed']==0, f'{ms} ms 专项禁行期间仍请求驱动')


def _verify_record(state, plan, event, manifest, result):
    from .assessment import service_proof
    token = manifest['request_id']
    closed(result)
    _ending(result['outcome'])
    case = manifest['condition']
    row = dict(case_id=case['case_id'],slot=case['slot'],cid=case['cid'],repeat=case['rep'],run_id=token)
    _check('deployment' in plan['versions'] and 'deployment' in manifest, '当前批次缺少部署回执')
    _check(digest(event)==digest(row) and digest(read(secure(state/'freeze.json',state)))==digest(plan) and
           digest(plan['versions']['deployment'])==digest(manifest['deployment']) and
           sum(digest(c)==digest(case) for c in plan['cases'])==1 and
           read(secure(state/'active.json',state))['token'] is None, '上次派发、运行状态或冻结条件不一致')
    catalog=Catalog(state)
    run=catalog.get(token)
    check_route(run,read(secure(run.path/'route.json',run.path))['reply'])
    _check(_same(run.audit(),status='verified',gaps=[]),'原始块、诊断或索引核验不完整')
    _check(run.path==state/'runs'/token and run.path.resolve()==run.path and
           digest(read(secure(run.path/'audit.json',run.path)))==digest(result), '上一运行的归档核验原件已改变')
    trigger = read(secure(run.path/'trigger.json',run.path))
    _bind(run,result,manifest,trigger)
    frames = list(run.frames())
    _check(len(frames)==result['frames'], '原始帧数改变')
    _safe_samples(frames,case,run.outcome)
    service_proof(catalog,run,frames)
    permits=read(secure(run.path/'permits.json',run.path))
    _trigger_evidence(frames,trigger,permits)
    _receipt_gate(run,frames,trigger,permits)
    _obligations(case,frames,run.outcome,trigger,permits)


def _signature(state,token):
    """Track all closed inputs by inode, size, mtime and ctime. Never decompress an older run twice."""
    folder,session = state/'runs'/token, state/'sessions'/token
    sidecar, = (session/'data/scenario/scene').glob('*.t100.json')
    paths=[folder/key for key in (*RECORD_FILES,'audit.json','permits.json')]
    paths.extend(session/key for key in ('control-reset.json','planning-reset.json','control-stop.json',
        'service-ready.json','interval.json','resume.json','control-deadlines.json','planning-deadlines.json',
        'dispatch-deadlines.json','planning-archive-writes.json'))
    paths.append(sidecar)
    _check(all(path.resolve()==path for path in paths) and
           not any((folder/('history.db'+suffix)).exists() for suffix in ('-wal','-journal')),
           '已闭合档案路径或事务状态异常')
    return tuple((str(path),stamp(secure(path,state))) for path in paths)


def _intact(state,issued,verified):
    _check(list(verified)==[row['run_id'] for row in issued] and
           all(_signature(state,token)==saved for token,saved in verified.items()),
           '已核对派发前缀的实录或 Reset 证据变化')


def recheck(state,plan,issued,next_case,verified):
    """Cheap final check after materialization, immediately before appending the new dispatch."""
    _prefix(secure(state/'dispatch.jsonl',state).read_bytes(),plan,issued,next_case)
    _check(digest(read(secure(state/'freeze.json',state)))==digest(plan) and
           read(secure(state/'active.json',state))['token'] is None,'派发前冻结或运行标识发生变化')
    _intact(state,issued,verified)


def verify_previous(state, plan, issued, manifest, result, next_case, verified):
    """Run only immediately before another supported position in the same campaign."""
    try:
        log = secure(state/'dispatch.jsonl',state)
        before = log.read_bytes()
        _prefix(before,plan,issued,next_case)
        _intact(state,issued[:-1],verified)
        token=issued[-1]['run_id']
        saved=_signature(state,token)
        _verify_record(state,plan,issued[-1],manifest,result)
        _check(saved==_signature(state,token), '复核期间归档原件发生变化')
        _check(log.read_bytes()==before, '核对期间派发记录改变')
        verified[token]=saved
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, OSError, ArithmeticError) as exc:
        token, slot = manifest['request_id'], next_case['slot']
        raise ValueError(f'上一运行 {token} 未满足续派条件，停派位置 {slot}，保留原判。{exc}') from exc
