"""Q22.12, first-lead release only. Read observations without invoking the simulator.

The enclosing queue audit checks the complete condition, deployment, actor,
sensor, braking profile and C1 command/application chain. Here the signed
geometry, S visit, LD visit, permission and actual movement are distinct.
"""
from math import isfinite

from .scenarios import STEP, digest, header

_CID = 'a8384bb9c63e42a5f075eb773fcb0e13c92518d1ba9ee22422e6bdb7d0653001'
_ELEMENTS = 'e3f963ce13bdbe99381aa42e02f61e3ce351946267b9823c57a9c54015c7aea2'
_LEAD = 3221225494
_WAIT = 'matching_current_authorization'
_SIZE = 90000 // STEP + 1
_NS = 1000000
_ZONE = dict(id='A', kind='traffic', first_s=10., last_s=40., enabled=True,
             required=True, stops=[dict(id='stop', s=20.)])


def _require(ok, t, why):
    if not ok:
        raise ValueError(f'{t} ms Q22.12 {why}')


def _same(a, b):
    # Do not accept True as sequence 1 or a floating point clock.
    try:
        return a == b and digest(a) == digest(b)
    except (TypeError, ValueError):
        return False


def _finite(*values):
    return all(type(v) in (int, float) and isfinite(v) for v in values)


def _bind(case, frames):
    rep = case['rep']
    _require(type(rep) is type(case['slot']) is int and 1 <= rep <= 3
             and case['slot'] == 2223+rep and case['clause'] == 'Q22.12'
             and case['category'] == 'S04' and case['layer'] == '核心'
             and case['cid'] == digest(case['condition']) == _CID
             and case['case_id'] == case['condition']['id']
             and digest(case['program']['elements']) == _ELEMENTS
             and case['positions']['start']['pose'] == [160., 400., 0.]
             and case['positions']['goal']['pose'] == [340., 400., 0.]
             and case['step_ms'] == STEP == 50 and case['timeout_ms'] == 90000,
             0, '不是本组先放前车的原始条件、入口或停车点')
    _require(len(frames) == _SIZE, len(frames)*STEP, '许可观察窗不完整')
    ctx = frames[0]['p2']['context']
    _require(ctx['ego'] == 'Ego_001' and ctx['scene'] == int(case['case_sha256'][:13], 16)
             and ctx['map'] == int(case['bundle_id'][:13], 16), 0, '地图、场景或车辆身份不符')
    return ctx


def _one(rows, t, why):
    _require(len(rows) == 1, t, why)
    return rows[0]


def _action(f, name, key, command, *, permit=False):
    t = f['sim_ms']
    trace = _one([e for e in f['world']['events'] if e['event'] == name], t, name+' 实际动作缺失或重复')
    expected = dict(command=command, status='done', requested_ms=t, sent_ms=t,
                    effective_ms=None if permit else t, observed_ms=None,
                    completed_ms=t, error=None, waiting_for=None)
    if permit:
        expected['send_count'] = 1
    _require(_same(trace, dict(event=name, occurrence=1, trigger_ms=t, xy=[f['x'], f['y']],
                               time_drift_ms=None, position_drift_m=None, actions={key:expected})),
             t, name+' 触发、请求、发送或完成记录不一致')


def _chronology(frames):
    """Derive each time from its own record before comparing the intervals."""
    stamps = {}
    before = None
    for i, f in enumerate(frames):
        t = i*STEP
        w = f['world']
        _require(type(f['sim_ms']) is type(w['ms']) is int and f['sim_ms'] == w['ms'] == t,
                 t, '许可或实体时钟不连续')
        lead = _one(w['entities'], t, '前车实体不唯一')
        v = lead['speed']
        _require(lead['id'] == _LEAD and lead['script_id'] == 22 and lead['kind'] == 'vehicle'
                 and lead['source_ms'] == t and lead['created_ms'] == 0
                 and _finite(v) and v >= 0 and f['objects'] == w['entities'], t, '前车实速、代次或编号错误')
        if before is not None and (before == 0) != (v == 0):
            key = 'lead_stop_ms' if v == 0 else 'lead_restart_ms'
            _require(key not in stamps, t, '前车出现额外启停')
            stamps[key] = t
        before = v
        for key, rows in (('sent_ms', w['permits']['sends']), ('reply_ms', w['permits']['replies']),
                          ('lead_release_ms', [z for z in w['results'] if z['event'] == 'resume_22/1/go']),
                          ('permission_ms', [z for z in w['events'] if z['event'] == 'permission']),
                          ('resume_ms', [z for z in w['events'] if z['event'] == 'resume_22'])):
            if rows:
                _require(key not in stamps and len(rows) == 1, t, '重复放行、发送或回显 '+key)
                stamps[key] = t
    _require(len(stamps) == 7, frames[-1]['sim_ms'], '缺前车实际停车、起步、放行、许可或回显')
    stop, go, sent = (stamps[k] for k in ('lead_stop_ms', 'lead_release_ms', 'sent_ms'))
    end = _one([e for e in frames[stop//STEP]['world']['events'] if e['event'] == 'brake_22_32'],
               stop, '前车实停缺少制动末段原件')
    last = end['actions']['v8']
    _require(last['status'] == 'done' and last['completed_ms'] == last['effective_ms'] == stop
             and last['command']['speed'] == 0, stop, '制动完成时刻与前车实停不符')
    _require(go == stamps['lead_restart_ms'] == stamps['resume_ms'] == stop + 15000,
             go, '前车放行及实速恢复不符合实停后 15 秒')
    _require(stamps['permission_ms'] == sent == go + 5000, sent, '实发许可与两次放行间隔不符')
    _require(stamps['reply_ms'] == sent + STEP, stamps['reply_ms'], '回显未在接收后的下一拍交付')
    frame = frames[go//STEP]
    cmd = dict(op='script', kind='vehicle', id=22, speed=1.)
    _action(frame, 'resume_22', 'go', cmd)
    result = _one(frame['world']['results'], go, '放行回执不唯一')
    _require(result['origin'] == 'event' and result['event'] == 'resume_22/1/go' and not result['error']
             and result['effective_ms'] == result['dispatch_ms'] == result['trigger_ms'] == go
             and result['scene_epoch'] == frame['world']['epoch'] and _same(result['command'], cmd)
             and frame['objects'][0]['speed'] == 1., go, '前车放行指令或实际回读不符')
    return stamps


def _delivery(case, frames, ctx, stamps):
    sent, echoed = stamps['sent_ms'], stamps['reply_ms']
    f = frames[sent//STEP]
    item, = f['world']['permits']['sends']
    response, = frames[echoed//STEP]['world']['permits']['replies']
    metadata = dict(request=case['case_id'], vehicle=ctx['ego'], visit=1)
    _action(f, 'permission', 'send', dict(op='permit', target='A', mode='once', metadata=metadata), permit=True)
    # Independent PointStamped reconstruction. S wire stamps have a 1 s origin.
    second, remainder = divmod(sent+1000, 1000)
    wire = dict(header=dict(frame_id='map', stamp=dict(sec=second, nanosec=remainder*_NS)),
                point=dict(x=22., y=0., z=0.))
    owner = f['world']['permits']['visits']['A']
    _require(_same(item, dict(seq=1, action='permission/1/send', target='A', visit=owner, sent_ms=sent,
                              raw=wire, metadata=metadata, replay_seq=None, ordinal=1)),
             sent, '许可发送原文、时戳、车辆、序号或访问错误')
    tick = response['monotonic_ns']
    _require(type(tick) is int and tick > 0 and _same(response, dict(
        observed_ms=sent, monotonic_ns=tick, frame_ms=echoed, phase='before',
        raw=wire, seq=1, candidates=[1])), echoed, '回显与许可原文、序号或接受时刻不符')
    return item, response


def _ledger(case, stamps, item, response, signal, visit, trigger, permits):
    t = stamps['sent_ms']
    receipt = dict(id='traffic_permit/1', op='traffic_permit', source_ms=t, status='applied',
                   reason='current_visit_accepted',
                   evidence=dict(sent_ms=t, wire=item['raw'], signal=signal, sequence=1))
    if trigger is not None:
        starts = trigger['events_first_ms']
        _require(trigger['case_sha256'] == case['case_sha256'] and trigger['slot'] == case['slot']
                 and trigger['cid'] == case['cid'] and trigger['program_sha256'] == digest(case['program'])
                 and starts['permission'] == t and starts['resume_22'] == stamps['lead_release_ms']
                 and _same(trigger['permit_sends'], 1) and _same(trigger['permit_replies'], 1)
                 and _same(trigger['receipts'], [receipt]) and trigger['missing_external_ops'] == []
                 and trigger['unconfirmed'] == trigger['rejected'] == [], t, '场景触发与许可回执台账不一致')
    if permits is not None:
        received = dict(seq=1, visit=visit, raw=item['raw'], observed_ms=t, monotonic_ns=response['monotonic_ns'])
        _require(_same(permits, dict(sends=[item], received=[received], pending=[], receipts=[receipt],
                                     replies_pending=0, publications_pending=0)),
                 t, '原始许可台账与发送、LD 实收、回显或未完成项不符')


def _restriction(d, ctx, t, v, granted):
    product, limits = d['product'], d['constraints']
    rules = product['constraints']
    a = [r for r in rules if r['kind'] == 'traffic' or r['id'] == 'A']
    ld = product['ld']
    _require(ld['valid'] is True and ld['source_ns'] == t*_NS < ld['deadline_ns']
             and limits['header']['context'] == ctx and limits['header']['stamp_ms'] == t
             and limits['header']['expires_ms']*_NS == ld['deadline_ns']
             and limits['stop'] is ld['stop'] and limits['reason'] == ld['reason'],
             t, 'LD 约束来源、时间或汇总不一致')
    boundaries = [r['stop_s'] for r in rules if r['stop_s'] is not None]
    _require(_finite(ld['station'], ld['speed_limit'], *boundaries)
             and limits.get('stop_before_s') == min(boundaries, default=None)
             and all(type(r['stop']) is bool for r in rules)
             and ld['stop'] is (any(r['stop'] for r in rules) or ld['speed_limit'] == 0
                               or any(s <= ld['station']+.02 for s in boundaries)),
             t, 'LD 汇总停车或最早停车点与各项限制不符')
    if v is None:
        _require(not a, t, '未登记访问但仍有区域 A 约束')
        return
    r = _one(a, t, '缺少唯一的区域 A 约束')
    # The no-reverse restriction remains after permission. Only A's stop
    # obligation changes. A global stop from another source must be retained.
    _require(r['id'] == 'A' and r['kind'] == r['source'] == r['reason'] == 'traffic'
             and r['start'] == 10 and r['end'] == 40 and r['stop'] is False
             and r['revision'] == ctx['scene'] and r['since_ns'] == t*_NS
             and r['expires_ns'] == ld['deadline_ns']
             and r['release'] == ('leave_region' if granted else _WAIT)
             and r['stop_s'] == (None if granted else 20.)
             and v['decision'] == ('rule_satisfied' if granted else _WAIT)
             and v['stop_id'] == 'stop', t, '许可对应的停车约束缺失、提前解除或未当拍解除')


def _remaining(f):
    d = f['p2']['decision']
    p = d['product']
    others = [dict(id=r['id'], reason=r['reason'], release=r['release'], stop=r['stop'], stop_s=r['stop_s'])
              for r in p['constraints'] if r['id'] != 'A' and (r['stop'] or r['stop_s'] is not None)]
    return dict(ld_stops=others, ld_stop=p['ld']['stop'], nav_move=d['permission']['move'],
                lp_intent=p['lp']['intent'], lp_reason=p['lp']['reason'], lp_stop=p['lp']['request_stop'],
                guard_stop=p['guard']['stop'], trajectory=d['trajectory']['behavior'])


def _check_motion(f, t):
    d, ctl = f['p2']['decision'], f['p2']['control']
    p, r = d['permission'], ctl['receipt']
    remain = _remaining(f)
    _require(p['move'] is True and p['phase'] == 'running' and r['accepted'] is True
             and r['grant'] == p['grant'] and r['header']['stamp_ms'] == t
             and r['header']['context'] == p['context'] and not f['p2']['protection']
             and not remain['ld_stop'] and not remain['lp_stop'] and not remain['guard_stop']
             and remain['trajectory'] != 'stop', t, '恢复时仍有停因或未获得本次有效执行回执')


def _motion(frames, times, out):
    sent, crossed = times['sent_ms'], out['crossing_ms']
    f = frames[sent//STEP]
    zero = f['speed'] == 0
    after = frames[sent//STEP+1:]
    moved = next((row for row in after if row['speed'] > 0), None) if zero else None
    resumed = next((row['sim_ms'] for row in after if row['speed'] > .05), None) if f['speed'] <= .05 else None
    issued = next((row for row in frames[sent//STEP:] if row['p2']['control']['throttle'] > 0), None)
    _require(not zero or moved is not None and issued is not None, sent, '许可后没有实际起步或驱动请求')
    def cleared(row):
        r = _remaining(row)
        return (not r['ld_stop'] and r['nav_move'] and not r['lp_stop'] and not r['guard_stop']
                and r['trajectory'] != 'stop')
    clear = next((row['sim_ms'] for row in frames[sent//STEP:] if cleared(row)), None)
    _require(clear is not None and clear < crossed, sent, '没有实测越线前全部停因解除的证据')
    if moved:
        start, drive = moved['sim_ms'], issued['sim_ms']
        applied = frames[drive//STEP+1]['control'] if drive < start else {}
        ctl = issued['p2']['control']
        _require(sent <= clear <= drive < start <= crossed and applied.get('accepted') is True
                 and applied['source_ms'] == drive and applied['throttle'] == ctl['throttle']
                 and applied['brake'] == ctl['brake'] == 0 and ctl['target_speed'] > 0
                 and moved['x'] > f['x'], start, '起步实速、位移、前拍控制或施加不符')
        _check_motion(issued, drive)
        _check_motion(moved, start)
    _check_motion(frames[crossed//STEP], crossed)
    out.update(motion_clear_ms=clear, actual_start_ms=moved['sim_ms'] if moved else None, speed_resume_ms=resumed,
               already_moving_at_release=not zero, release_x_m=f['x'],
               first_drive_ms=issued['sim_ms'] if issued else None,
               start_delay_ms=moved['sim_ms']-sent if moved else None,
               before_release=_remaining(frames[sent//STEP-1]), on_release=_remaining(f))
    out['speed_samples'] = {
        k:dict(ms=t, ego_mps=frames[t//STEP]['speed'], lead_mps=frames[t//STEP]['objects'][0]['speed'],
               ego_x_m=frames[t//STEP]['x'], lead_x_m=frames[t//STEP]['objects'][0]['x'])
        for k in ('entered_ms','lead_stop_ms','lead_release_ms','sent_ms','accepted_ms','released_ms',
                  'reply_ms','motion_clear_ms','first_drive_ms','actual_start_ms','speed_resume_ms','crossing_ms','exit_ms')
        if (t:=out.get(k)) is not None
    }


def audit(case, frames, trigger=None, permits=None):
    """Verify the full sealed observation. Never infer reception from a send or a reply."""
    t = 0
    try:
        ctx = _bind(case, frames)
        times = _chronology(frames)
        sent = times['sent_ms']
        t = sent
        item, response = _delivery(case, frames, ctx, times)
        out = dict(times, stop_x_m=180., stop_s_m=20., zone='A', zone_number=22, stop_id='stop',
                   entry='entry', visit=1, max_unreleased_x_m=frames[0]['x'])
        owner = dict(visit=0, inside=False, zone=22)
        accepted = signal = request = None
        for f in frames:
            t = f['sim_ms']
            w, p2 = f['world'], f['p2']
            packet, d = p2['input'], p2['decision']
            x, y, speed = f['x'], f['y'], f['speed']
            ego = packet['ego']
            _require(_finite(x, y, speed) and 0 <= speed <= 1.5 and 398.5 <= y < 401.5
                     and p2['context'] == d['permission']['context'] == ctx
                     and w['token'] == ctx['task'] and w['epoch'] == ctx['epoch']
                     and packet['now_ms'] == t and ego['measured'] is True and ego['speed'] == speed
                     and ego['pose']['x'] == x and ego['pose']['y'] == y
                     and ego['header'] == header(ctx, 'vehicle', t, t//STEP+1),
                     t, '后轴实测、规划实收、时刻或身份不符')
            # S polygon is half-open at x=200. LD uses the closed route interval.
            inside = 170 <= x < 200
            if inside and not owner['inside']:
                _require(t and owner['visit'] == 0 and frames[t//STEP-1]['x'] < 170, t, '未穿过指定入口或重复到区')
                owner = dict(visit=1, inside=True, zone=22, entered_ms=t, entry='entry',
                             entry_candidates=['entry'], configured_point='stop', stop='stop')
                out['entered_ms'] = t
            elif not inside and owner['inside']:
                _require(x >= 200, t, '主车未从前方驶离')
                owner = dict(owner, inside=False, exited_ms=t)
                out['exit_ms'] = t
            # The current pose precedes any command made during this tick.
            if t <= sent:
                _require(x <= 180., t, '获本访问有效许可前后轴越过停车点')
                out['max_unreleased_x_m'] = max(out['max_unreleased_x_m'], x)
            if x > 180. and 'crossing_ms' not in out:
                _require(inside and accepted is not None and t > out['released_ms'] and speed > 0,
                         t, '后轴越线未核实本次有效放行和实速')
                out['crossing_ms'] = t
            expected = dict(visits={'A':owner}, sends=[item] if t == sent else [],
                            replies=[response] if t == times['reply_ms'] else [],
                            last_send=item if t >= sent else None,
                            last_reply=response if t >= times['reply_ms'] else None)
            _require(_same(w['permits'], expected), t, '实测到区、访问身份、原始发送或回显记录不一致')
            scene = packet['scene']
            zones = [z for z in scene['zones'] if z['id'] == 'A' or z['kind'] == 'traffic']
            _require(_same(zones, [_ZONE]), t, '送入规划的管制区、入口或停车点不符')
            inbox = []
            if t == sent:
                _require(inside and request is not None and out['entered_ms'] < t, t, '发送前缺本访问 LD 请求')
                inbox = [dict(sequence=1, sent_ms=t, reason='delivered')]
                h = header(ctx, 'traffic', t, 1, ttl=case['timeout_ms']-t)
                h['instance'] = 'S.Traffic/'+ctx['task']
                expected_signal = dict(header=h, zone='A', request=request, visit=out['ld_visit'],
                                       granted=True, continuous=False, quality_ok=False)
                _require(_same(scene['signals'], [expected_signal]), t, '实际输入信号与本访问请求不匹配')
                signal, = scene['signals']
            else:
                _require(scene['signals'] == [], t, '出现额外或过期放行信号')
                if t == times['reply_ms']:
                    inbox = [dict(sequence=1, sent_ms=sent, reason='already_received')]
            _require(_same(scene['permit_inbox'], inbox), t, '许可接收明细与实际发送不一致')
            product = d['product']
            ld = product.get('ld') or {}
            if t == 0:
                _require(not ld.get('visits') and not product['constraints'], t, '首拍出现历史访问')
                continue
            visits = [v for v in ld['visits'] if v['zone'] == 'A']
            _require(len(visits) <= 1 and abs(ld['station']-(x-160.)) <= 1e-7
                     and not any(e.endswith('traffic:A') and e.startswith(('rejected_', 'outdated_', 'denied_'))
                                 for e in ld['events']), t, 'LD 里程、访问数量或许可拒绝不一致')
            v = visits[0] if visits else None
            here = 170 <= x <= 200
            if here:
                _require(v and v['inside'] is True and type(v['visit']) is int and v['visit'] > 0
                         and v['arrived_ns'] == out['entered_ms']*_NS, t, 'LD 当前访问与后轴到区不符')
                if t == out['entered_ms']:
                    request = v['request']
                    _require(request == f"A/{v['visit']}/{t//STEP+1}" and 'entered:'+request in ld['events'],
                             t, 'LD 初次到区请求无法绑定')
                    out.update(request=request, ld_visit=v['visit'])
                _require(v['request'] == request and v['visit'] == out['ld_visit'], t, 'LD 访问中途被替换')
            else:
                _require(v is None or x < 170 and v['inside'] is False and not v['request'] and not v['visit'],
                         t, '提前受理或离区后仍沿用许可')
            if 'exit_ms' in out and 'ld_exit_ms' not in out and x > 200:
                _require(v is None and 'ended:A:traffic' in ld['events'], t, '驶离后缺 LD 当前访问结束事件')
                out['ld_exit_ms'] = t
            granted = here and t >= sent
            if v is not None:
                _require(v['granted'] is granted and _same(v['accepted_sequence'], int(granted))
                         and v['accepted_instance'] == ('S.Traffic/'+ctx['task'] if granted else ''),
                         t, 'LD 实收状态、序号或来源不符')
            _restriction(d, ctx, t, v, granted)
            if granted and accepted is None:
                accepted = v
                out.update(accepted_ms=ld['source_ns']//_NS, released_ms=t)
        _require(accepted and signal and out.get('crossing_ms') and out.get('exit_ms')
                 and out.get('ld_exit_ms') and out['crossing_ms'] < out['exit_ms'] <= out['ld_exit_ms'], t, '本次许可、实际越线或驶离缺证')
        t = sent
        _ledger(case, times, item, response, signal, accepted, trigger, permits)
        _motion(frames, times, out)
        return out
    except (KeyError, IndexError, TypeError, AttributeError, ArithmeticError) as error:
        raise ValueError(f'{t} ms Q22.12 许可证据字段损坏 {error}') from error
