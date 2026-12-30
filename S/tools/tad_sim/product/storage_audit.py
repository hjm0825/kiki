"""Engineering-only storage chronology for a previously verified, closed SDK run.

No writer, replay, playback lock, scoring or lease adjustment. The caller owns the
same read guard and whole-archive verification as module_evidence._read.
"""
from collections import Counter
from contextlib import closing
from hashlib import sha256
import math
import re
import sqlite3

from .queue_bound import reconstruct
from p2_product import coordinator_counts, deadline_audit as timing
from p2_product.deadline_audit import _check, _digest, _int, _match

_STEP = 50
_HEX = r'[0-9a-f]{64}'
_KEYS = {'sdk_ms', 'before_ns', 'after_ns', 'blocked_before', 'blocked_after',
         'blocked_us_before', 'blocked_us_after'}


def _counts(queue, items, size):
    limits = ('received', 'committed', 'peak_items', 'peak_bytes', 'blocked',
              'blocked_us', 'max_enqueue_us', 'drain_us')
    _check(_match(queue, version='ordered-full-v1', max_items=items, max_bytes=size)
           and all(_int(queue[k]) for k in limits)
           and 0 < queue['received'] == queue['committed']
           and 0 < queue['peak_items'] <= min(items, queue['received'])
           and 0 < queue['peak_bytes'] <= size
           and queue['blocked'] <= queue['received']
           and queue['blocked_us'] <= queue['max_enqueue_us'] * queue['blocked'],
           '录制队列容量、等待或收尾计数不符')


def _queues(m, audit):
    sdk, diag = (audit['queues'][role] for role in ('sdk', 'diagnostics'))
    _counts(sdk, 512, 256 * 1024**2)
    _counts(diag, 2048, 32 * 1024**2)
    n = m['frame_count']
    _check(_digest(sdk) == _digest(m['write_queue']) and _int(m['event_count'])
           and sdk['received'] == n + m['event_count']
           and _match(m, live_publication='ordered-display-v1', events_complete=True)
           and _match(sdk, live_frames=n) and _int(sdk['live_max_us'])
           and re.fullmatch(_HEX, sdk['live_last_sha256'])
           and re.fullmatch(_HEX, diag['packets_sha256'])
           and diag['received'] >= n, '两路回执与实录帧、事件或实况不符')
    return sdk, diag


def _waits(steps, planning, sdk, events):
    """One append makes one send. No exact start/end was logged for event sends."""
    _check(len(steps) == len(planning) == sdk['live_frames'] and
           sdk['received'] == len(steps) + sum(events.values()), '帧、事件和入队跟踪数量不符')
    total = elapsed = blocked = wait_us = maximum = 0
    between, spans, crossed = [], [], []
    for i, row in enumerate(steps):
        ms = i * _STEP
        timer = planning[i]['timer']
        before, after = row['before_ns'], row['after_ns']
        deadline = timer['deadline_ns']
        _check(set(row) == _KEYS and all(_int(v) for v in row.values())
               and row['sdk_ms'] == ms and _match(planning[i], sdk_ms=ms, seq=i+1)
               and timer['arm_done_ns'] <= before < after <= timer['read_before_ns'],
               f'{ms} ms 帧追加时刻、字段或序号不符')
        maximum = max(maximum, after - before)
        outside = row['blocked_before'] - total
        other_us = row['blocked_us_before'] - elapsed
        delta = row['blocked_after'] - row['blocked_before']
        us = row['blocked_us_after'] - row['blocked_us_before']
        _check(0 <= outside <= events.get(ms, 0)
               and 0 <= other_us <= outside * sdk['max_enqueue_us']
               and other_us * 1000 <= before - timer['arm_done_ns']
               and delta in (0, 1) and 0 <= us <= delta * sdk['max_enqueue_us']
               and us * 1000 <= after - before, f'{ms} ms 累计等待倒退、越界或没有对应的写入')
        if outside:
            between.append(dict(before_frame_ms=ms, count=outside, wait_us=other_us))
        # A floored duration is a lower bound. If the sole wait cannot fit
        # wholly on either side, it necessarily contained the deadline.
        over = before < deadline < after
        if over:
            _check(timer['timeout'] is True, '追加跨越截止点但计时器未到期')
        certain = over and delta == 1 and us * 1000 > max(deadline - before, after - deadline)
        if certain:
            crossed.append(ms)
        if delta or timer['timeout']:
            spans.append(dict(ms=ms, count=delta, wait_us=us, append_ns=after-before,
                              deadline_offset_ns=deadline-before, append_straddles=over,
                              wait_proven=bool(certain), planning_expired=timer['timeout']))
        total, elapsed = row['blocked_after'], row['blocked_us_after']
        blocked += delta
        wait_us += us
    _check(total == sdk['blocked'] and elapsed == sdk['blocked_us'], '等待终值与原始队列回执不符')
    return dict(append_count=blocked, append_wait_us=wait_us, max_append_ns=maximum,
                between_count=total-blocked, between_wait_us=elapsed-wait_us,
                between=between, spans=spans, proven_crossings_ms=crossed)


def _events(db, path, n, expected):
    import evidence_blocks as blocks
    counts, failures = Counter(), []
    # Block IDs order the two independent streams. Within the SDK stream
    # every event must precede its own frame, including zero-time events.
    seq = tick = 0
    for block, t, event, stamp, frame in db.execute(
            "SELECT b.id,b.t,e.seq,e.t,f.t FROM blocks b LEFT JOIN events e ON e.block=b.id "
            "LEFT JOIN frames f ON f.block=b.id WHERE b.stream='sdk' ORDER BY b.id"):
        _check(tick < n and tick * _STEP == t, 'SDK 事件或帧顺序不符')
        if event is None:
            _check(frame == t, '缺少已提交的帧索引')
            tick += 1
            continue
        seq += 1
        data, gaps = blocks.read(path, db, block, t)
        item = data['event']
        _check(frame is None and event == seq and stamp == t and not gaps and _match(item, sim_ms=tick*_STEP)
               and isinstance(item['action'], str) and item['action'], '事件索引、原件或来源不符')
        counts[int(t)] += 1
        if item['action'] == 'control_failure':
            failures.append((int(t), item['params']['reason']))
    lengths = db.execute("SELECT (SELECT count(*) FROM frames),(SELECT count(*) FROM events)").fetchone()
    _check(lengths == (tick, seq) == (n, expected) and len(failures) <= 1, 'SDK 事件或帧计数不符')
    return counts, failures


def _diagnostics(db, path, receipt):
    """Read only the small diagnostic stream, including all untimed receipts."""
    import evidence_blocks as blocks
    samples, finished = [], False
    stream = sha256()
    count = 0
    for block, t, source, stamp, quality in db.execute(
            "SELECT b.id,b.t,c.source,c.sample_ms,c.quality FROM blocks b "
            "LEFT JOIN channels c ON c.block=b.id AND c.name='diagnostics' "
            "WHERE b.stream='diagnostics' ORDER BY b.id"):
        data, gaps = blocks.read(path, db, block, t)
        value = data['diagnostics']
        packet = value['packet']
        _check(not gaps and not finished and source == 'coordinator'
               and _int(value['monotonic_ns'], 1), '诊断序列缺失或终态后仍追加')
        if t == -1:
            _check(stamp is None and quality == 'untimed', '无时刻诊断包的来源不符')
        else:
            _check(stamp == t and quality == 'recorded', '调度时刻和诊断通道不符')
            samples.append(dict(value=value, sim_ms=t, sample_ms=stamp, source=source,
                                quality=quality, gaps=gaps))
        if packet.get('end') is True:
            _check(t == -1 and packet['error'] == '', '诊断未正常收尾')
            finished = True
        else:
            stream.update(blocks.encode([packet, stamp, value['monotonic_ns']]) + b'\n')
            count += 1
    _check(finished and count == receipt['committed'] and stream.hexdigest() == receipt['packets_sha256'],
           '诊断回执、原始顺序或摘要不符')
    return samples


def _clocks(data, samples, counts, start, ready, resume, end):
    """Check SDK callbacks and independent enclosing transport timers, not C1 acceptance."""
    n = counts['frames']
    entries = data['dispatch']['steps']
    _check(len(samples) == n and all(len(doc['steps']) == n for doc in data.values())
           and all(_int(t, 1) for t in (start, ready['start_ns'], ready['end_ns'], resume, end))
           and start <= ready['start_ns'] <= ready['end_ns'] < resume < end,
           '调度、控制、规划、入队帧数或时间范围不符')
    last_archive = last_inner = resume
    first_arm = ready['end_ns']
    expirations = {k: [] for k in timing.ROLES}
    maxima = {k: 0 for k in timing.ROLES}
    arms = set()
    for i, step in enumerate(entries):
        ms = i * _STEP
        _check(all(_match(data[k]['steps'][i], seq=i+1, sdk_ms=ms)
                   for k in (*timing.ROLES, 'dispatch')), f'{ms} ms 调度顺序或时刻不符')
        expired = {name:data[k]['steps'][i]['timer']['timeout'] for k,name in timing.ROLES.items()}
        native, archive = timing._packet(samples[i], step, ms, i == n-1, expired)
        timing._dispatch_order(entries, i, last_archive, archive)
        _check(archive < end, '调度归档超出实测区间')
        for role, name in timing.ROLES.items():
            entry = data[role]['steps'][i]
            inner, outer = entry['timer'], step[role]
            timing._timer(inner, timing.INNER)
            timing._timer(outer, timing.OUTER)
            _check(outer['arm_ns'] not in arms, '外层计时器重复')
            arms.add(outer['arm_ns'])
            if i < timing.WINDOW:
                _check(first_arm <= outer['arm_ns'], '预装时限倒序')
                first_arm = outer['arm_done_ns']
            upper = resume if i < timing.WINDOW else data[role]['steps'][i-1]['timer']['arm_ns']
            _check(outer['arm_done_ns'] < upper and
                   step['received_ns'] - outer['arm_ns'] < timing.OUTER - timing.MARGIN
                   and entry['completed'] is True and last_inner <= inner['arm_ns']
                   and inner['disarm_after_ns'] <= min(archive, step['received_ns'])
                   and (inner['timeout'] or inner['disarm_after_ns'] <= inner['deadline_ns'])
                   and inner['disarm_after_ns'] - inner['arm_ns'] < (native[name] + 1) * 1_000_000,
                   f'{ms} ms {role} 时限证据未闭合')
            if inner['timeout']:
                expirations[role].append(ms)
            maxima[role] = max(maxima[role], native[name])
            last_inner = inner['disarm_after_ns']
        last_archive = archive
    _check(all(len(v) == counts[k]['time_out'] for k, v in expirations.items()),
           '独立 timerfd 到期与协调器原生累计差分不符')
    return dict(expirations_ms=expirations, native_max_ms=maxima,
                inner_ns=timing.INNER, outer_ns=timing.OUTER, margin_ns=timing.MARGIN)


def _receipt(frame, ms, context, members, service, timer, before):
    p = frame['p2']
    control = p['control']
    receipt, diag = control['receipt'], control['diagnostics']
    header = receipt['header']
    lease = diag['lease_receive_s']
    gap = diag['lease_gap_s']
    seq = ms//_STEP + 1
    _check(_match(frame, sdk_ms=ms, sim_ms=ms) and p['origin'] == 'S/TAD Sim SDK + T100 simulation'
           and _digest(p['context']) == _digest(context) == _digest(header['context'])
           and _match(header, source='c1', instance=context['task'], stamp_ms=ms, sequence=seq,
                      version=1, expires_ms=ms+100)
           and _match(diag, origin='c1_simulation_adapter', request_seq=seq, measurement_sequence=seq,
                      measurement_stamp_ms=ms, controller_pid=members['control']['pid'],
                      ros_domain=156, service=service, wire_version=3)
           and _digest(diag['controller']) == _digest(members['control']['identity'])
           and _int(p['planner_pid'], 2) and p['planner_pid'] not in {m['pid'] for m in members.values()}
           and type(receipt['accepted']) is bool and type(receipt['stopped']) is bool
           and all(type(diag[k]) is bool for k in ('lease_received','lease_enabled','lease_closed','tracker_executed'))
           and not (diag['lease_enabled'] and diag['lease_closed'])
           and not (diag['tracker_executed'] and not receipt['accepted'])
           and isinstance(diag['lease_reason'], str) and diag['lease_reason']
           and isinstance(diag['authority_phase'], str) and diag['authority_phase']
           and isinstance(control['reason'], str) and control['reason'].strip()
           and _int(diag['stationary_ms']) and _int(frame['resources']['wall_ns'])
           and type(lease) in (int, float) and math.isfinite(lease)
           and timer['arm_done_ns'] <= lease*1e9 <= frame['resources']['wall_ns'] <= before
           and ((ms == 0 and gap is None) or
                (ms > 0 and type(gap) in (int, float) and math.isfinite(gap) and gap > 0)),
           f'{ms} ms 实际控制接收、授权或回执时序不符')
    if control['reason'] == 'c1_lease_expired_or_withheld':
        _check(not receipt['accepted'] and not diag['lease_enabled'] and diag['lease_received']
               and diag['authority_phase'] == 'running', '租约拒绝与授权或实际执行回执冲突')
    return dict(ms=ms, planner_pid=p['planner_pid'], accepted=receipt['accepted'],
                stopped=receipt['stopped'], reason=control['reason'],
                **{k:diag[k] for k in ('authority_phase', 'lease_receive_s', 'lease_gap_s',
                                      'lease_received', 'lease_reason', 'lease_enabled', 'lease_closed',
                                      'tracker_executed', 'stationary_ms')})


def _controls(db, run, data, service, members, failures, waits, tracker):
    """Only selected raw samples; an unobserved rejection cannot be ruled out from clocks."""
    import evidence_blocks as blocks
    last = run.manifest['last_ms']
    first = tracker['first_rejected'] if tracker is not None else None
    centers = set(waits['proven_crossings_ms'][:8]) | {ms for ms, _ in failures}
    if first is not None:
        _check(_int(first['ms']) and first['ms'] % _STEP == 0 and first['ms'] <= last,
               '首次拒绝时刻不在本次实录内')
        centers.add(first['ms'])
    points = {0, min(_STEP, last), last}
    points.update(t for ms in centers for t in (ms-_STEP, ms, ms+_STEP) if 0 <= t <= last)

    def read(ms):
        block, = db.execute("SELECT block FROM frames WHERE t=?", (ms,)).fetchone()
        raw, gaps = blocks.read(run.path, db, block, ms, {'motion'})
        _check(not gaps, '控制回执原始通道缺失')
        i = ms//_STEP
        point = _receipt(raw['motion'], ms, run.manifest['p2_context'], members, service,
                         data['planning']['steps'][i]['timer'], data['writes']['steps'][i]['before_ns'])
        return point, raw['motion']

    from .storage_leases import review
    samples = {ms:read(ms)[0] for ms in sorted(points | {t-_STEP for t in points if t})}
    controls = _compare(samples, points, failures, tracker, members, last)
    controls['leases'] = review(run.run_id, service, members, data, waits, controls, read)
    return controls


def _compare(samples, points, failures, tracker, members, last):
    first = tracker['first_rejected'] if tracker is not None else None
    _check(len({s['planner_pid'] for s in samples.values()}) == 1, '抽查时规划进程发生变化')
    for ms in points - {0}:
        row, prev = samples[ms], samples[ms-_STEP]
        _check(row['lease_gap_s'] == row['lease_receive_s'] - prev['lease_receive_s'],
               f'{ms} ms 前后两拍的租约接收间隔不符')
    for ms, reason in failures:
        if reason.startswith('control_rejected:'):
            row = samples[ms]
            _check(row['accepted'] is False and reason == 'control_rejected:' + row['reason'],
                   '控制拒绝事件与实收回执不符')
    if tracker is not None:
        n = last//_STEP+1
        accepted = tracker['accepted_frames']
        _check(_match(tracker, frames=n, planner_pid=samples[0]['planner_pid'],
                      controller_pid=members['control']['pid']) and _int(accepted) and accepted <= n
               and _int(tracker['tracker_frames']) and tracker['tracker_frames'] <= accepted
               and tracker['parameters_sha256'] == members['control']['identity']['engineering_edit']['parameters_sha256']
               and (first is None) == (accepted == n)
               and sum(not v['accepted'] for v in samples.values()) <= n-accepted
               and sum(v['accepted'] for v in samples.values()) <= accepted
               and sum(v['tracker_executed'] for v in samples.values()) <= tracker['tracker_frames']
               and all(v['accepted'] or first is not None and v['ms'] >= first['ms']
                       for v in samples.values()), '与已核实的逐拍控制回读冲突')
        if first is not None:
            row = samples[first['ms']]
            _check(row['accepted'] is False and _match(first, reason=row['reason'], lease_gap_s=row['lease_gap_s']),
                   '首次拒绝原因或租约间隔与原始帧不一致')
    return dict(sampled_ms=sorted(points), samples=[samples[t] for t in sorted(points)],
                first_rejected=first, full_readback=tracker is not None,
                rejected_frames=None if tracker is None else n-accepted)


def _source(run, loaded, members, audit, frozen, origin, stop):
    m = run.manifest
    meta = m['snapshot']['p2_product']
    n = m['frame_count']
    _check(_int(n, 1) and n <= 3601 and _match(m, mode='formal', record=True, recording='locked', schema=2)
           and _match(meta, acceptance=False, ego='Ego_001', version='P2.0.0', controller_version='C1.0.0')
           and _match(loaded, run_id=run.run_id, acceptance=False, frames=n)
           and _int(meta['slot'], 1) and _int(meta['repeat'], 1) and re.fullmatch(_HEX, meta['condition_hash'])
           and re.fullmatch(_HEX, meta['build']) and _match(m['condition'], slot=meta['slot'],
                      rep=meta['repeat'], cid=meta['condition_hash'], case_id=meta['case_id'])
           and _match(frozen, acceptance=False, step_ms=_STEP)
           and len(frozen['cases']) == 1 and _digest(m['condition']) == _digest(frozen['cases'][0])
           and _match(origin, run_id=run.run_id, case_id=meta['case_id'], slot=meta['slot'],
                      repeat=meta['repeat'], cid=meta['condition_hash'])
           and _digest(members) == _digest(loaded['members']) and set(members) == set(timing.ROLES)
           and _match(audit, status='complete', frames=n) and not audit.get('error')
           and audit['audit']['status'] == 'verified' and audit['audit']['gaps'] == []
           and _digest(audit['control_sdk']) == _digest(stop)
           and type(m['outcome']['collision']) is bool
           and _digest(m['outcome']) == _digest(audit['outcome']) == _digest(run.outcome),
           '必须使用同一工程单车实录、控制回读和已闭合双流')
    for role, member in members.items():
        _check(_match(member, token=run.run_id) and _digest(member['identity']) == _digest(frozen['versions'][role]) ==
               _digest(m['binding'][role]['identity'])
               and re.fullmatch(run.run_id + '/' + str(member['pid']) + '/[1-9][0-9]*', member['runtime_instance'])
               and re.fullmatch(_HEX, member['manifest_digest'])
               and member['manifest_digest'] == members['planning']['manifest_digest']
               and member['manifest_digest'] == loaded['proof']['input_digest'],
               '模块身份、进程代次或输入凭证不符')
    _check(meta['build'] == members['planning']['identity']['build_sha256'], '规划构建摘要不符')


def _read(run, loaded):
    from p2_product.scenarios import S
    ident = run.run_id
    path, root = run.path, run.path.parents[1]
    proof = loaded['proof']
    _check(re.fullmatch('[0-9a-f]{32}', ident) and path == root/'runs'/ident
           and root.parent == (S/'runs').resolve(strict=True)
           and root.name == proof['campaign'] and re.fullmatch('p2-product-probe-[a-zA-Z0-9_-]+', root.name),
           '仅支持已核对的本机独立工程实录')
    session = root/'sessions'/ident
    native = root/coordinator_counts.LOG
    config = root/'native-profile/sys/local_service.config'
    files = [root/'active.json', root/'freeze.json', root/'dispatch.jsonl', config,
             *[session/(k+'.json') for k in ('interval', 'resume', 'service-ready', 'control-stop',
                 'planning-reset', 'control-reset', 'planning-archive-writes',
                 'planning-deadlines', 'control-deadlines', 'dispatch-deadlines')],
             *[path/k for k in ('manifest.json', 'sdk-members.json', 'audit.json', 'sdk-execution.json',
                                'history.db', 'sdk.blocks', 'diagnostics.blocks')]]

    def fingerprints():
        result = []
        log = native.resolve(strict=True)
        wal = path/'history.db-wal'
        _check(log.parent == native.parent and not wal.is_symlink()
               and not wal.exists() and not (path/'history.db-journal').exists(), '日志路径异常或数据库未封闭')
        for f in [*files, log]:
            _check(f.resolve(strict=True) == f and f.is_file(), '原始档案出现链接或异常文件')
            st = f.stat()
            result.append((f, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
        return result

    before = fingerprints()
    hashes = {}
    def read(file):
        return timing._load(file, hashes)
    _check(read(root/'active.json')['token'] is None, '运行尚未结束')
    frozen = read(root/'freeze.json')
    origin = read(root/'dispatch.jsonl')
    m = read(path/'manifest.json')
    audit, members = read(path/'audit.json'), read(path/'sdk-members.json')
    interval, resume = read(session/'interval.json'), read(session/'resume.json')
    ready, stop = read(session/'service-ready.json'), read(session/'control-stop.json')
    _check(hashes['freeze.json'] == proof['freeze'] and _digest(m) == _digest(run.manifest)
           and resume['token'] == ident and all(_digest(read(session/(k+'-reset.json'))) == _digest(v)
                                                for k,v in members.items() if k in timing.ROLES),
           '运行身份、冻结版本或复位回执改变')
    _source(run, loaded, members, audit, frozen, origin, stop)
    _check(all(proof['resets'][k] == hashes[k+'-reset.json'] for k in timing.ROLES)
           and _digest(proof['control_stop']) == _digest(stop)
           and _match(proof['service'], **ready)
           and _match(proof['service'], before_resume_ns=resume['before_resume_ns']),
           '控制接入或复位凭证与载入核验不一致')
    execution = read(path/'sdk-execution.json')
    _check(_match(execution, sdk='v1.0.0', task_start_ms=0, first_sdk_ms=0,
                  steps=m['frame_count'], last_sdk_ms=m['last_ms'])
           and _digest(execution['native_reset']['loaded_inputs']) == _digest(m['loaded_inputs']),
           'SDK 初始条件或结束时刻不一致')
    # The parent already streamed the full SDK archive. Check the small inputs
    # used here and the immutable index. Re-read only selected SDK blocks below.
    for name in ('manifest.json','sdk-members.json','sdk-execution.json','audit.json','history.db','diagnostics.blocks'):
        if name not in hashes:
            checksum = sha256()
            with (path/name).open('rb') as stream:
                for chunk in iter(lambda: stream.read(1 << 20), b''):
                    checksum.update(chunk)
            hashes[name] = checksum.hexdigest()
        _check(hashes[name] == proof['archive'][name], '与已核实原件摘要不符 '+name)
    _check(re.fullmatch(_HEX, proof['archive']['sdk.blocks']), '缺少原始 SDK 块摘要')
    sdk, diag = _queues(m, audit)
    data = {k:read(session/(k+'-deadlines.json')) for k in (*timing.ROLES, 'dispatch')}
    data['writes'] = read(session/'planning-archive-writes.json')
    _check(all(doc['token'] == ident for doc in data.values())
           and _match(data['writes'], clock='monotonic_ns') and 'clock_pause' not in data['dispatch'],
           '运行号、计时源不符或含独立暂停窗口')
    cfg = read(config)
    timing._config(cfg, data['dispatch'], hashes[config.name])
    row = dict(origin, frames=m['frame_count'])
    report = coordinator_counts.summarize(root, [row])
    _check(report['stable_instances'] is True and len(report['runs']) == 1,
           '原生调度计数或模块实例不符')
    counts, = report['runs']
    hashes[report['log']] = report['sha256']
    service = timing._header(run, counts, row['frames'], data['dispatch'], members, data, ready, stop)
    url = (path/'history.db').as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(url, uri=True)) as db:
        events, failures = _events(db, path, row['frames'], m['event_count'])
        samples = _diagnostics(db, path, diag)
        clocks = _clocks(data, samples, counts, interval['start_ns'], ready,
                         resume['before_resume_ns'], interval['end_ns'])
        waits = _waits(data['writes']['steps'], data['planning']['steps'], sdk, events)
        backlog = reconstruct(db, data['writes']['steps'], data['dispatch']['steps'], sdk, diag, waits)
        clocks['source'] = data['dispatch']['clock']
        controls = _controls(db, run, data, service, members, failures, waits, proof.get('tracker_readback'))
    _check(fingerprints() == before, '计时复核期间原件变化')
    return dict(scope='engineering_storage_only', acceptance=False, run_id=ident, frames=row['frames'],
                campaign=root.name, outcome=m['outcome'], sdk_queue=sdk, diagnostics_queue=diag,
                counts=counts, clocks=clocks, waits=waits, backlog=backlog, control=controls, sha256=hashes,
                sdk_blocks_sha256=proof['archive']['sdk.blocks'])


def inspect_run(run, loaded):
    """Use inside module_evidence's existing read guard. Failure affects this panel only."""
    try:
        return _read(run, loaded)
    except (KeyError, TypeError, IndexError, AttributeError, ArithmeticError, RuntimeError,
            OSError, ImportError, sqlite3.Error) as exc:
        raise ValueError('归档计时原件缺失或异常，无法复核') from exc
