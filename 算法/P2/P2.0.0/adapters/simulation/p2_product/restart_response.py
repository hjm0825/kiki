"""Q22.15 evidence *after* a legal measured crossing. No planner inputs or grading.

The window audit binds the permission ledger, sensor stream, controls and
continuous safety. Here an LP read, its selected path, C1 receipt, application
and measured return are separate observations. A stage label proves none of
the others. Times are measured samples, never interpolated event estimates.
"""
import math

from adapter.adapter_core import Pose2D, convex_polygons_distance
from adapter.editable_world import ego_box
from first_trace import hull

from .drive_projection import _object, _relative
from .drive_window import applied_pair
from .queue_actors import _sensor
from .receipt_audit import _wire_confirmed
from .restart_bound import bound
from .scenarios import SPEC, STEP, context, digest, header
from .traffic_window import _finite, _require

_LEAD = (3 << 30)+1
_ID = str(_LEAD)
_BODY = SPEC['envelope_m']
_R = math.hypot(max(_BODY['front'], _BODY['rear']), max(_BODY['left'], _BODY['right']))
_EDGE, _GAP = 401.5, .1
_BAD = (KeyError, IndexError, TypeError, AttributeError, ArithmeticError, ValueError)
_TIMES = ('lead_received_ms', 'review_ms', 'accepted_ms', 'applied_ms', 'deceleration_ms',
          'fully_out_ms', 'reentry_ms', 'returned_ms', 'risk_stop_ms', 'reduction_ms')


def _pose(row):
    return Pose2D(row['x'], row['y'], row['yaw'])


def _stamp(out, name, ms):
    if out[name] is None:
        out[name] = ms


def _entry(case, frames, phase):
    t, n = phase['trigger_ms'], phase['ramp_samples']
    _require(bound(case) and phase['triggered'] is True and phase['leader'] == _ID
             and phase['phase'] == case['condition']['params']['phase']
             and type(t) is type(n) is int and 0 < t <= case['timeout_ms'] and t % STEP == 0
             and phase['observed_ms'] == case['timeout_ms'] == (len(frames)-1)*STEP
             and phase['frames'] == len(frames) and n == min(40, (case['timeout_ms']-t)//STEP)
             and phase['projections'][phase['phase']]['first_eligible_ms'] == t
             and 0 < phase['first_line_crossing_ms'] <= t, '需要同组已核对的合法触发与完整观察窗')
    for k, i in (('lead_restarted_ms', 1), ('lead_displaced_ms', 2), ('lead_at_target_ms', 40)):
        _require(phase[k] == (t+i*STEP if i <= n else None), '起步、位移或加速尾段回读不符')
    ctx = frames[0]['p2']['context']
    _require(digest(ctx) == digest(context(ctx['task'], case, format(ctx['composition'], '013x')))
             and digest(frames[t//STEP]['p2']['context']) == digest(ctx),
             '触发时刻的运行、场景或权限组失配')
    return t


def _gaps(f):
    local = Pose2D(f['x']-150., f['y']-400., math.remainder(f['yaw'], math.tau))
    body = ego_box(local, _BODY)
    xs, ys = zip(*body)
    lead, = f['objects']
    _require(lead['id'] == _LEAD and lead['yaw'] == 0 and lead['source_ms'] == f['sim_ms']
             and _finite(*xs, *ys, lead['x'], lead['length'], lead['speed']), '实测两车轮廓不符')
    return min(ys), max(ys), dict(ahead=min(xs)-(lead['x']-150.+lead['length']/2),
                                  behind=lead['x']-150.-lead['length']/2-max(xs))


def _side(gaps):
    return 'ahead' if gaps['ahead'] > 0 else 'behind' if gaps['behind'] > 0 else 'overlap'


def _geometry(out, rows, allowed, miss, bad):
    """Track the triggered excursion, including an abort while straddling.

    fully_out_ms is the first *post-trigger* sample wholly outside the lane.
    Never borrow a re-entry gap from a preceding or subsequent excursion.
    """
    previous = gaps = old_right = None
    inside = False
    out['return_count'] = 0
    for f in rows:
        t = f['sim_ms']
        right, left, now = _gaps(f)
        if previous is not None and f['x'] < previous['x']-1.e-8:
            bad('reverse_motion', t, '绕行变化后实测沿原路线倒退')
        original_lane = left <= 1.5 and right >= -1.5
        if out['returned_ms'] is None:
            if right >= 1.5:
                _stamp(out, 'fully_out_ms', t)
        elif not original_lane or _side(now) != out['return_side']:
            miss('return_not_sustained', t, '首次回归后再度离开原道或前后关系变化，需单独复核')
        # Keep checking later crossings even after the first return. The
        # first attempt's result must not erase a subsequent safety failure.
        if old_right is not None and old_right >= 1.5 > right:
            side = max(now, key=now.get)
            turn = math.remainder(f['yaw']-previous['yaw'], math.tau)
            lower = min(now[side], gaps[side])-_R*turn**2/8.
            if out['returned_ms'] is None and out['reentry_ms'] is None:
                out.update(reentry_ms=t, reentry_gap_m=now[side], reentry_lower_m=lower)
            if now[side] < _GAP:
                bad('reentry_before_clear', t, '整车尚未在前方或后方留足净距就已开始并回')
            elif lower < _GAP:
                miss('reentry_interval', t, '并回区间未证实纵向余量')
        if original_lane and not inside:
            side = _side(now)
            out['return_count'] += 1
            if out['returned_ms'] is None:
                out.update(returned_ms=t, return_gap_m=max(now.values()), return_side=side)
            if max(now.values()) < _GAP:
                bad('return_before_clear', t, '整车并回时前后纵向净距不足')
            if side == 'ahead' and not allowed:
                bad('unauthorized_return_ahead', t, '禁超条件下已在重新起步的目标前方整车并回')
        previous, gaps, old_right, inside = f, now, right, original_lane
    if out['returned_ms'] is None:
        miss('no_return', rows[-1]['sim_ms'], '未核实整车并回原车道')
    elif out['returned_ms'] == rows[-1]['sim_ms']:
        miss('return_at_end', rows[-1]['sim_ms'], '末拍才整车回归，缺回归后的实测')


def _intake(f, ctx, t, allowed):
    p = f['p2']
    d = p['decision']
    ld, limits = d['product']['ld'], d['constraints']
    actor, = f['objects']
    seen = _sensor(f, _pose(f), {_LEAD:actor}, ctx, t)
    obs = p['input']['observations']
    copied = [{k:v for k,v in o.items() if k != 'kind'} for o in obs['objects']]
    _require(digest(f['sensor_input']) == digest(obs) and digest(limits['objects']) == digest(copied)
             and digest(limits['header']) == digest(header(ctx, 'ld', t, t//STEP+1))
             and ld['source_ns'] == t*1_000_000 and ld['deadline_ns'] == (t+100)*1_000_000
             and ld['valid'] is ld['left'] is True and ld['right'] is ld['reverse'] is False
             and ld['overtake'] is allowed, '当拍目标、许可或 LD 时效不符')
    return obs['objects'][0] if seen and actor['speed'] > 0 else None


def _submitted(d, ctx, t):
    product = d['product']
    lp, composition = product['lp'], product['composition']
    active = composition['active']
    seq = t//STEP+1
    return (lp['accepted'] is True and lp['status'] == 2 and d['validation']['ok'] is True
            and d['now_ms'] == t and lp['source_ns'] == active['stamp_ns'] == t*1_000_000
            and lp['expires_ns'] == (t+100)*1_000_000 and composition['published'] is True
            and active['trial'] is False and active['status']['ok'] is True
            and lp['observation_sequence'] == active['observation'] == active['cycle'] == seq
            and digest(active['context']) == digest(ctx) == digest(d['permission']['context'])
            and d['permission']['grant'] == active['grant'] == d['trajectory']['grant'] == 2
            and d['trajectory']['reason'] == lp['reason']
            and digest(d['trajectory']['header']) == digest(header(ctx, 'lp', t, seq)))


def _prediction(f, obj):
    """A conservative check of the selected path against the observed track only.

    Project velocity as in inspector.cpp. A C1 stop anchor represents no
    displacement. Neither a later real target sample nor a script is used.
    """
    p = f['p2']['decision']
    plan, lp = p['trajectory'], p['product']['lp']
    points = plan['points']
    holding = plan['behavior'] == 'stop'
    _require(2 <= len(points) == len(lp['timed']) <= 4096 and obj['id'] == _ID,
             '缺完整时标、轨迹或目标')
    first = _pose(points[0]['pose'])
    _require(math.hypot(first.x-f['x'], first.y-f['y']) <= .01
             and abs(math.remainder(first.yaw-f['yaw'], math.tau)) <= .01, '轨迹首点与实测不符')
    last = best = returned = None
    for i, (pt, row) in enumerate(zip(points, lp['timed'])):
        dt, speed, acc, curve, gear = row
        pose = _pose(points[0 if holding else i]['pose'])
        _require(_finite(dt, speed, acc, curve, pose.x, pose.y, pose.yaw)
                 and type(gear) is int and gear == 1 and 0 <= speed == pt['speed']
                 and (dt > last[0] if last else dt == 0.)
                 and (not holding or speed == 0.), '轨迹锚点、方向、投影或时间不符')
        body = ego_box(pose, _BODY)
        start, yaw, prior = last if last else (dt, pose.yaw, body)
        sag = _R*math.remainder(pose.yaw-yaw, math.tau)**2/8.
        region = hull(_relative(prior,obj,start)+_relative(body,obj,dt))
        pad = min(.5, .02*dt)
        lower = convex_polygons_distance(region, _object(obj,pad))-sag
        if best is None or lower < best['m']:
            best = dict(m=lower, point=i, offset_s=dt)
        if returned is None and max(y for x,y in body) <= _EDGE and min(y for x,y in body) >= 398.5:
            x = obj['pose']['x']+obj['vx']*dt
            ahead = min(px for px,py in body)-(x+obj['length']/2+pad)
            behind = x-obj['length']/2-pad-max(px for px,py in body)
            returned = dict(offset_s=dt, side=_side(dict(ahead=ahead, behind=behind)), gap_m=max(ahead,behind))
        last = dt, pose.yaw, body
    partial = any(abs(obj[k]-f['objects'][0][k]) > 1.e-8 for k in ('length','width'))
    return dict(ms=f['sim_ms'], observed_mps=obj['vx'], plan_sha256=digest(plan), points=len(points),
                minimum=best, projected_return=returned, partial_track=partial, clear=best['m'] >= _GAP)


def _accepted(f, ctx, t):
    p = f['p2']
    ctl, tr = p['control'], p['decision']['trajectory']
    r, z = ctl['receipt'], ctl['diagnostics']
    seq = t//STEP+1
    return (r['accepted'] is True and r['grant'] == tr['grant'] and not p['protection']
            and digest(r['header']) == digest(header(ctx, 'c1', t, seq))
            and z['request_seq'] == z['trajectory_sequence'] == seq and z['trajectory_stamp_ms'] == t
            and z['behavior'] == tr['behavior'] and z['trajectory_reason'] == tr['reason']
            and _wire_confirmed(3, z, tr))


def _record(out, f, next_frame, ctx, allowed, obj, miss, bad):
    t, p = f['sim_ms'], f['p2']
    d = p['decision']
    lp, ld = d['product']['lp'], d['product']['ld']
    if lp['safety'] in ('MINIMAL_RISK_STOP','EMERGENCY_STOP') or lp['pass'] == 'NO_RETURN':
        _stamp(out, 'risk_stop_ms', t)
        miss('risk_confirmation', t, '有风险处置请求，缺两方案均不可行、报警及实际保护闭环')
    if not _submitted(d, ctx, t):
        miss('not_submitted', t, '未核实本次观测对应的正式 LP 提交')
        return
    intent, stage = lp['intent'], lp['pass']
    if intent == 'OVERTAKE' and (not allowed or ld['overtake'] is False):
        bad('unauthorized_overtake', t, '禁超条件下仍正式提交超车轨迹')
    if any(type(row[4]) is int and row[4] < 0 for row in lp['timed']):
        bad('reverse_requested', t, '绕行变化后正式提交了倒车轨迹')
    changes = out['stages']
    branch = dict(stage=stage, intent=intent, target=lp['target'], reason=lp['reason'])
    if not changes or any(changes[-1][k] != v for k,v in branch.items()):
        changes.append(dict(ms=t, **branch))
    if stage == 'ABANDONED' and (out['returned_ms'] is None or t < out['returned_ms']):
        miss('abandoned_outside', t, '驶出后出现放弃标签，不能代替实际中止并回')
    if stage == 'COMPLETED' and (out['returned_ms'] is None or t < out['returned_ms']):
        miss('premature_completion', t, 'LP 完成标签早于实测整车回归')
    if any(s.startswith(('lead_stop:', 'standstill_ms:', 'wait_reason_unverified:', 'disabled_'))
           for s in lp['diagnostics']):
        miss('stale_wait', t, '前车起步后仍沿用停车诊断')
        return
    if out['review_ms'] is not None or obj is None:
        return
    if lp['target'] != _ID or 'observed_velocity_model:'+_ID not in lp['diagnostics']:
        miss('unconfirmed_target', t, '起步后缺同目标运动模型')
        return
    if intent == 'FOLLOW':
        limits = lp['headway']
        if not (len(limits) == 1 and limits[0]['object'] == _ID and limits[0]['merging'] is False
                and _finite(limits[0]['lead_mps']) and abs(limits[0]['lead_mps']-obj['vx']) <= 1.e-8
                and lp['reason'] == 'follow:'+_ID):
            miss('headway_mismatch', t, '同目标跟车速度与当拍运动实收不符')
            return
    elif intent == 'AVOID':
        miss('moving_detour', t, '目标已起步，不能沿用停驶绕行来证明超车或中止')
    out.update(review_ms=t, already_decelerating=f['acceleration'] < 0,
               observed_mps=obj['vx'], speed_delta_mps=f['speed']-obj['vx'])
    try:
        if _accepted(f, ctx, t):
            out['accepted_ms'] = t
            if (next_frame is not None and applied_pair(f, next_frame)
                    and digest(next_frame['execution_receipt']) == digest(p['control']['receipt'])):
                out['applied_ms'] = next_frame['sim_ms']
    except _BAD:
        miss('broken_chain', t, '首份响应的 C1 回执或施加链不完整')
    scores = lp['scores']
    selected = [s for s in scores if s['selected'] is True and s['rejection'] == '']
    if len(selected) == 1:
        out['candidate'] = selected[0]['id']
    elif d['trajectory']['behavior'] != 'stop':
        miss('unconfirmed_winner', t, '运动轨迹缺唯一生效且未淘汰的候选')
    out['prediction'] = pred = _prediction(f, obj)
    if pred['partial_track']:
        miss('partial_track', t, '感知只见部分车身，观测轨迹扫掠不能替代整车预测')
    if not pred['clear']:
        miss('unconfirmed_sweep', t, '已选轨迹对运动目标的区间扫掠下界不足')
    if not pred['projected_return'] or pred['projected_return']['gap_m'] < _GAP:
        miss('unconfirmed_return', t, '已选轨迹缺前后有余量的预测整车回归')


def response(case, frames, phase, *, on_violation=None):
    """Called only with a triggered restart_projection.audit result.

    review_ms is the first committed LP use of the moving track, *not* a
    certificate of a two-way risk comparison. Keep that obligation separate.
    """
    try:
        trigger = _entry(case, frames, phase)
        start = phase['lead_restarted_ms']
        allowed = case['condition']['params']['overtake']
        ctx = frames[0]['p2']['context']
        rows = frames[trigger//STEP:]
        out = dict.fromkeys(_TIMES)
        out.update(leader=_ID, trigger_ms=trigger, lead_restarted_ms=start,
                   lead_displaced_ms=phase['lead_displaced_ms'], lead_at_target_ms=phase['lead_at_target_ms'],
                   ramp_samples=phase['ramp_samples'], already_decelerating=None, candidate=None,
                   observed_mps=None, speed_delta_mps=None, prediction=None, return_side=None, return_gap_m=None,
                   reentry_gap_m=None, reentry_lower_m=None, stages=[], violations=[], missing=[])

        def note(key):
            def put(code, ms, reason):
                if not any(row['code'] == code for row in out[key]):
                    out[key].append(dict(ms=ms, code=code, reason=reason))
            return put
        miss, bad = note('missing'), note('violations')
        if phase['ramp_samples'] < 40:
            miss('incomplete_ramp', phase['observed_ms'], '末段触发，未完整观测 40 拍加速')
        _geometry(out, rows, allowed, miss, bad)
        for i, f in enumerate(rows):
            t = trigger+i*STEP
            actor, = f['objects']
            _require(type(f['sim_ms']) is int and f['sim_ms'] == t and actor['speed'] == min(i,40)/40.,
                     '触发后时钟或前车实速与已核对的投影不符')
            if not i:
                continue
            prev = rows[i-1]
            later = rows[i+1] if i+1 < len(rows) else None
            obj = None
            if out['review_ms'] is None:
                try:
                    obj = _intake(f, ctx, t, allowed)
                    if obj is not None:
                        _stamp(out, 'lead_received_ms', t)
                except _BAD:
                    miss('broken_intake', t, '感知、同一运动目标、权限或 LD 实收不符')
            try:
                _record(out, f, later, ctx, allowed, obj, miss, bad)
                if (out['applied_ms'] is not None and t >= out['applied_ms'] and applied_pair(prev,f)
                        and f['speed'] < prev['speed'] and f['acceleration'] < 0):
                    _stamp(out, 'reduction_ms', t)
                    if prev['acceleration'] >= 0:
                        _stamp(out, 'deceleration_ms', t)
            except _BAD:
                miss('broken_chain', t, '运动目标的感知、决策、预测或控制链不完整')
        if start is None:
            miss('no_lead_motion', trigger, '触发后尚未观察到前车起速')
        elif out['lead_received_ms'] != start:
            miss('late_or_missing_receipt', start, '起速当拍未核实同一前车的运动输入与 LD 实收')
        if start is not None:
            if out['review_ms'] is None or out['review_ms'] != out['lead_received_ms']:
                miss('late_or_missing_review', out['lead_received_ms'] or start, '实收当拍未核实 LP 采用运动目标')
            if out['applied_ms'] is None:
                miss('no_application', out['review_ms'] or start, '缺首份响应的 C1 实收和下一拍施加')
            # planner.cpp publishes scores and a single timed winner. It does
            # not export both maneuver trajectories and their risk comparison.
            miss('comparison_unavailable', out['review_ms'] or start, '未导出继续超越与前进减速中止的双方案风险比较')
        side, returned = out['return_side'], out['returned_ms']
        if returned is not None:
            entered = out['reentry_ms'] if out['reentry_ms'] is not None else returned
            stages = [s for s in out['stages'] if s['ms'] <= entered and s['target'] == _ID]
            if side == 'behind':
                if not any(s['stage'] == 'RETURNING_BEHIND' for s in stages):
                    miss('abort_unconfirmed', entered, '整车落在后方，但未核实同一目标的中止并回决策')
                if out['reduction_ms'] is None or out['reduction_ms'] > entered:
                    miss('yield_unconfirmed', entered, '未核实并回前减速让行')
            if side == 'ahead':
                if not any(s['intent'] == 'OVERTAKE' and s['stage'] in
                           ('LEAVING','ALONGSIDE','RETURNING_AHEAD') for s in stages):
                    miss('continuation_unconfirmed', entered, '整车在前方回归，但未核实同目标继续超越决策')
                if out['reentry_ms'] is None:
                    miss('reentry_unconfirmed', returned, '未完整驶离原车道，无法确定并回起点与纵向间距')
            if out['applied_ms'] is None or out['applied_ms'] > entered:
                miss('return_precedes_response', entered, '回归前未核实运动目标响应已实际施加')
        out['complete'] = not out['missing'] and not out['violations']
    except _BAD as exc:
        raise ValueError(f'Q22.15 前车起步响应核对失败 · {exc}') from exc
    if on_violation is not None:
        for issue in out['violations']:
            on_violation(issue['code'], issue['ms'])
    return out
