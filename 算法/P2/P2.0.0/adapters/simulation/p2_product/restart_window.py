"""Q22.15 observation and evidence. No input is supplied to the planner here."""
from collections import Counter

from . import queue_actors, restart_projection, restart_rights
from .drive_window import applied_pair, _lane
from .follow_plan import inside
from .restart_bound import bound
from .scenarios import STEP, digest, header
from .sequence_follow import _decision, _feedback, _standstill
from .traffic_window import _execution_frame, _finite, _require, _settings

LEAD = (3 << 30) + 1
_END = 90000
_BAD = (ValueError, TypeError, AttributeError, KeyError, IndexError, ArithmeticError)


def endpoint(case, ms, f, d, ctl, starts, *, stationary):
    """SDK last sample, before p2 and target_speed are attached. No verdict."""
    try:
        if (type(ms) is not int or ms != _END or type(stationary) is not bool
                or not bound(case) or starts != {}):
            return False
        p, tr, product = d['permission'], d['trajectory'], d['product']
        ctx, r = p['context'], ctl['receipt']
        ld, lp, guard = product['ld'], product['lp'], product['guard']
        w = f['world']
        lead, = f['objects']
        seq = ms//STEP + 1
        if not (type(f['sim_ms']) is type(w['ms']) is type(d['now_ms']) is int
                and ms == f['sim_ms'] == w['ms'] == d['now_ms'] and f['task_start_ms'] == 0
                and type(f['sdk_ms']) is int and f['sdk_ms'] >= ms
                and type(f['task_start_ms']) is int and type(w['epoch']) is int
                and type(lead['id']) is type(lead['source_ms']) is int
                and not f.get('failed') and not f.get('arrived')
                and w['token'] == ctx['task'] and w['epoch'] == ctx['epoch']
                and w['s04']['cid'] == case['cid'] and w['s04']['rejected'] is None
                and w['events'] == w['results'] == w['ego_contacts'] == w['script_contacts'] == []
                and lead['id'] == LEAD and lead['kind'] == 'vehicle' and lead['source_ms'] == ms
                and digest(w['entities']) == digest(f['objects'])
                and f['collision'] is f['sweep_unknown'] is False and f['road_contact'] is None
                and _finite(f['clearance'], f['swept_clearance_lower_m'], f['swept_road_lower_m'],
                            f['speed'], lead['speed'], ctl['target_speed'], ctl['throttle'], ctl['brake'])
                and min(f['clearance'], f['swept_clearance_lower_m']) >= .1
                and f['swept_road_lower_m'] > 0 and _lane(f) and 0 <= lead['speed'] <= 1.
                and p['phase'] == 'running' and p['move'] is True and d['settled'] is False
                and d['validation']['ok'] is ld['valid'] is lp['accepted'] is guard['valid'] is True
                and guard['emergency'] is guard['stop'] is lp['request_stop'] is False
                and ld['left'] is True and ld['right'] is ld['reverse'] is False
                and ld['overtake'] is case['condition']['params']['overtake']
                and ld['source_ns'] == lp['source_ns'] == ms*1000000
                and ld['deadline_ns'] == lp['expires_ns'] == (ms+100)*1000000
                and lp['observation_sequence'] == seq and ld['speed_limit'] == 1.5
                and type(p['grant']) is type(r['grant']) is type(tr['grant']) is int
                and type(lp['observation_sequence']) is type(ld['source_ns']) is type(lp['source_ns']) is int
                and p['grant'] == r['grant'] == tr['grant'] == 2 and tr['points']
                and digest(tr['header']) == digest(header(ctx, 'lp', ms, seq))
                and digest(r['header']) == digest(header(ctx, 'c1', ms, seq))
                and r['accepted'] is True and r['at_goal'] is False and r['stopped'] is stationary
                and lp['reason'] == tr['reason'] and tr['reason'] and tr['reason'] != 'goal_hold'):
            return False
        if stationary:
            return bool(f['speed'] == 0 and ctl['target_speed'] == ctl['throttle'] == 0
                        and ctl['brake'] > 0 and tr['behavior'] == 'stop'
                        and type(ctl['diagnostics']['stationary_ms']) is int
                        and ctl['diagnostics']['stationary_ms'] >= 1000
                        and (w['s04']['trigger_ms'] is not None or
                             lead['speed'] == 0 and lp['target'] == str(LEAD)
                             and tr['reason'] == f'follow:{LEAD}'
                             and f'wait_reason_unverified:{LEAD}' in lp['diagnostics']))
        return bool(0 < f['speed'] <= 1.5 and tr['behavior'] == 'follow'
                    and 0 < ctl['target_speed'] <= 1.5 and ctl['state'] == 'tracking')
    except _BAD:
        return False


def _ledger(case, first, trigger, permits):
    """One road operation, independently named requirements and LD receipt."""
    ms, op = first['source_ms'], first['op']
    _require(type(ms) is int and ms == STEP and case['external_ops'] == [op],
             '首次生效路权的来源时刻或操作不符')
    records = [dict(id=f'{op}/road/{ms}', op=op, source_ms=ms, status='applied',
                    reason='ld_rule_accepted', evidence=dict(source_ns=first['source_ns'],
                    requested=first['requested'], actual=first['actual']))]
    if trigger is not None:
        _require(trigger['required_external_evidence'] == case['requirements']
                 and trigger['missing_external_ops'] == trigger['rejected'] == trigger['unconfirmed'] == []
                 and digest(trigger['receipts']) == digest(records), '现场实收与单次许可回执不符')
    if permits is not None:
        _require(digest(permits) == digest(dict(sends=[], received=[], pending=[], receipts=records,
                 replies_pending=0, publications_pending=0)), '许可独立台账与原始实收不符')
    return dict(permission_ms=ms, permission_op=op, verified_receipt_ids=[records[0]['id']]
                if trigger is not None and permits is not None else [])


def _final(case, frames, outcome):
    f = frames[-1]
    d, ctl = f['p2']['decision'], f['p2']['control']
    stopped = outcome['status'] == 'observed_stop'
    _require(outcome['status'] in ('observed_stop', 'observed_follow')
             and outcome['measured_stop'] is stopped and outcome['arrived'] is outcome['collision'] is False
             and outcome['reason'] == (d['trajectory']['reason'] if stopped else 'follow_window_complete')
             and f.get('stationary_window_ms') == (_END if stopped else None)
             and endpoint(case, _END, f, d, ctl, {}, stationary=stopped),
             '终点与实收轨迹、观察窗或实测停稳不符')
    return stopped


def _maneuver(f, d, ctl, ctx, t, stopped):
    """Check actual execution only. Departure authority and re-entry are separate."""
    p, tr, r = d['permission'], d['trajectory'], ctl['receipt']
    lp, guard = d['product']['lp'], d['product']['guard']
    hold = tr['behavior'] == 'stop'
    _require(p['phase'] == 'running' and p['move'] is True and d['settled'] is False
             and d['validation']['ok'] is True and lp['accepted'] is guard['valid'] is True
             and lp['request_stop'] is guard['stop'] is guard['emergency'] is False
             and tr['grant'] == r['grant'] == p['grant'] == 2 and r['accepted'] is True
             and r['stopped'] is stopped and r['at_goal'] is False and lp['reason'] == tr['reason']
             and digest(tr['header']) == digest(header(ctx, 'lp', t, t//STEP+1))
             and lp['safety'] in ('NORMAL','LIMITED') and _finite(ctl['target_speed'],ctl['throttle'],
                                                                 ctl['steer'],ctl['brake'])
             and 0 <= ctl['throttle'] <= .15 and 0 <= ctl['brake'] <= 1 and abs(ctl['steer']) <= 1
             and not (ctl['throttle'] and ctl['brake'])
             and (hold or ctl['state'] == 'tracking' and 0 < ctl['target_speed'] <= 1.2+1.e-8),
             f'{t} ms 机动期间轨迹、授权、控制或保护状态不符')
    return hold


def _checks(case, frames, ctx, geometry, trigger, permits):
    overtake = case['condition']['params']['overtake']
    plan = dict(lane_high=case['layout']['lateral'][1])
    since = previous = stationary = first = moving_out = None
    marks, counts = {}, Counter()
    minima = {}
    for index, f in enumerate(frames):
        t = index*STEP
        z = f['p2']
        d, ctl = z['decision'], z['control']
        diag = ctl['diagnostics']
        _require(f['arrived'] is False and f['failed'] == '' and z['fault'] is None
                 and not z['protection'] and not diag['fault'] and f['traffic_changes'] == []
                 and f['world']['ego_contacts'] == [] and f['swept_road_lower_m'] > 0
                 and 'actor_drive' not in f and 'actor_drive' not in z,
                 f'{t} ms 故障、接触、保护、操作或停因来源不符')
        policy = restart_rights.rights(case, ctx, f, t)
        actor, = f['objects']
        actors = {LEAD:actor}
        ego = queue_actors._pose(f)
        queue_actors._sensor(f, ego, actors, ctx, t)
        queue_actors._geometry(plan, f, ego, actors, previous, leader=LEAD)
        for key, field in (('min_clearance','clearance'),('min_swept_clearance','swept_clearance_lower_m')):
            if key not in minima or f[field] < minima[key]:
                minima[key] = f[field]
                marks[key+'_ms'] = t
        if f['speed'] > .005:
            stationary = None
        elif stationary is None:
            stationary = t
        span = t-stationary if stationary is not None else 0
        _require(type(diag['stationary_ms']) is int and diag['stationary_ms'] == span,
                 f'{t} ms C1 实测停稳时钟不符')
        if index:
            _require(applied_pair(previous, f), f'{t} ms 前拍命令与本拍施加的来源或实值不符')
            counts['applied_pairs'] += 1
            if first is None:
                first = policy
            lp = d['product']['lp']
            if lp['target'] == str(LEAD) and lp['intent'] == 'FOLLOW':
                marks.setdefault('lead_received_ms', t)
            if f['speed'] > 0:
                marks.setdefault('start_moving_ms', t)
            if moving_out is None and (not inside(f) or lp['intent'] in ('AVOID','OVERTAKE')
                                       or lp['pass'] not in ('NONE','ABANDONED')):
                moving_out = t
            if moving_out is None:
                since = _standstill(lp, t, actor['speed'], LEAD, since)
                _require(not any(x.startswith('disabled_') for x in lp['diagnostics']),
                         f'{t} ms 无来源故障标签')
                if f'wait_reason_unverified:{LEAD}' in lp['diagnostics']:
                    marks.setdefault('first_review_ms', t)
        if moving_out is None:
            hold = _decision(f, d, ctl, ctx, t, LEAD, span >= 1000, False,
                             queue='Q22.15', restart_overtake=overtake)
        else:
            hold = _maneuver(f, d, ctl, ctx, t, span >= 1000)
        _execution_frame(f, previous, ctx, t, leader=LEAD, holding=hold, queue='Q22.15',
                         restart_overtake=overtake, boundary=_lane if moving_out is not None else None)
        _feedback(f, previous, hold, ctx)
        if index:
            counts['hold_frames' if hold else 'tracker_frames'] += 1
            counts['follow_samples'] += int(lp['intent'] == 'FOLLOW')
            counts['stopped_frames'] += int(ctl['receipt']['stopped'])
            if hold:
                marks.setdefault('first_hold_ms', t)
                if ctl['brake'] > 0 and ctl['throttle'] == 0:
                    marks.setdefault('accepted_brake_ms', t)
                if f['speed'] == 0:
                    marks.setdefault('zero_ms', t)
                if ctl['receipt']['stopped']:
                    marks.setdefault('c1_stop_ms', t)
                if d['product']['feedback']['progress'] == 'following_stop':
                    marks.setdefault('business_stop_ms', t)
            if marks.get('accepted_brake_ms') == t-STEP:
                marks['applied_brake_ms'] = t
        previous = f
    if moving_out is None and not geometry['triggered']:
        _require(marks.get('first_review_ms') is not None and 'lead_received_ms' in marks,
                 '未知停因未见同一目标跟车或定时复核')
    fields = ('lead_received_ms','first_review_ms','start_moving_ms','first_hold_ms',
              'accepted_brake_ms','applied_brake_ms','zero_ms','c1_stop_ms','business_stop_ms')
    return dict(**{k:counts[k] for k in ('applied_pairs','follow_samples','tracker_frames','hold_frames','stopped_frames')},
                **{k:marks.get(k) for k in fields}, **{k+'_m':v for k,v in minima.items()},
                **{k:marks[k] for k in ('min_clearance_ms','min_swept_clearance_ms')},
                **_ledger(case, first, trigger, permits), departure_attempt_ms=moving_out,
                borrow_left=first['borrow_left'], borrow_right=first['borrow_right'], overtake=first['overtake'])


def audit(case, frames, outcome, trigger=None, permits=None, *, on_violation=None):
    """Verify the full observation. Receipt-only callers do not possess side ledgers."""
    try:
        _require(bound(case) and len(frames) == _END//STEP+1, '非原始 Q22.15 完整观察窗')
        ctx = frames[0]['p2']['context']
        _settings(case, ctx, frames[0]['p2']['product']['installation'])
        geometry = restart_projection.audit(case, frames, trigger, allow_partial=True)
        reaction = None
        if geometry['triggered']:
            from .restart_response import response
            reaction = response(case, frames, geometry, on_violation=on_violation)
        stopped = _final(case, frames, outcome)
        checks = _checks(case, frames, ctx, geometry, trigger, permits)
        return dict(**checks, geometry=geometry, response=reaction, leader=str(LEAD),
                    kind='restart', frames=len(frames), observed_ms=_END, stopped=stopped)
    except _BAD as exc:
        raise ValueError(f'Q22.15 全窗核验 · {exc}') from exc
