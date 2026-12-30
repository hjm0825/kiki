"""Q22.12–13. A timed drive cannot inherit a positive verdict from an endpoint.

Bind only the original core triples. The owner of each event, the planner,
the C1 receiver and the measured next step are independent witnesses.
"""
import re

from .scenarios import STEP, context, digest
from .traffic_window import (_BAD, _LEADER, _execution_frame, _finite, _near,
                             _require, _settings)
from .follow_plan import inside, verify_plan
from .sequence_follow import _decision, _feedback, _standstill
from . import queue_actors, queue_permit

_GROUPS = {
    2224: ('Q22.12', 90000, 'ccb96781255a56ae6d21455ea34b2150fa6ace64885cfb07159c0fc4968da61e'),
    2251: ('Q22.13', 120000, 'b4c455fc95feb456aec30c0ad4724342ac919080808eda0dc705c56cad199e13'),
}
_SLOTS = {first+i: first for first in _GROUPS for i in range(3)}


def selected(case):
    return type(case) is dict and type(case.get('slot')) is int and case['slot'] in _SLOTS


def bind(case, ctx):
    _require(selected(case), '未绑定的停因复核位置')
    slot = case['slot']
    first = _SLOTS[slot]
    q, end, expect = _GROUPS[first]
    body = {k:v for k,v in case.items() if k!='case_sha256'}
    stable = {k:v for k,v in body.items() if k not in ('slot','display_id','rep')}
    _require(case['clause']==q and type(case['rep']) is int and slot-first+1==case['rep']
             and case['display_id']==f'P{slot:04d}' and end==case['timeout_ms']
             and case['step_ms']==STEP==50 and case['supported'] is True and case['layer']=='核心'
             and digest(stable)==expect and digest(body)==case['case_sha256'],
             '管制或停因复核的原始条件、实体、重复位或配置已变更')
    _require(type(ctx['composition']) is int and 0<ctx['composition']<2**52
             and re.fullmatch('[0-9a-f]{32}',ctx['task'])
             and digest(ctx)==digest(context(ctx['task'],case,format(ctx['composition'],'013x'))),
             '管制或停因复核的运行、场地、车辆、版本代次不符')
    return q, end


def verify_road(case, route):
    """The map grant, actual GP samples, LD and vehicle footprint are separate."""
    permit = case['clause']=='Q22.13'
    left = 4.5 if permit else 1.5
    rows = route['samples']
    _require(route['edges']==['pilot_follow'] and len(rows)>=2 and _near(rows[0]['s'],0.)
             and _near(rows[-1]['s'],180.) and all(
                 s['edge']=='pilot_follow' and _near(s['left'],left) and _near(s['right'],1.5)
                 and _near(s['speed_limit'],1.5) and s['borrow_left'] is permit and s['borrow_right'] is False
                 and _near(s['pose']['x'],160.+s['s']) and _near(s['pose']['y'],400.)
                 and _near(s['pose']['yaw'],0.) for s in rows),
             'GP 全段与冻结道路、借道方向、限速或横向边界不符')


def _policy(case, ctx):
    return dict(source='Q28-R1/condition.params',condition_sha256=case['cid'],
                case_sha256=case['case_sha256'],map_sha256=case['map_sha256'],
                map=ctx['map'],scene=ctx['scene'],task=ctx['task'],
                borrow=True,overtake=False,left_opposing=False,occupy_opposite=False)


def _inputs(case, f, ctx, ms):
    packet = f['p2']['input']
    scene = packet['scene']
    borrow = case['clause']=='Q22.13'
    _require(scene['overtake'] is scene['left_opposing'] is scene['allow_opposing'] is False
             and scene['forbid_avoid'] is False and scene['lane_left']==scene['lane_right']==1.5
             and scene['speed_limit']==1.5
             and scene['input_events']==['execution_speed_limit:pilot_follow:1.5']
             and scene['tracks']==[dict(id=str(_LEADER),kind='vehicle',occluded=False)]
             and not scene['departures'] and not scene['dock'] and not scene['dock_edges']
             and not scene.get('weather_bands') and not scene.get('occlusion')
             and not scene.get('reroute')
             and digest(scene.get('road_policy'))==digest(_policy(case,ctx) if borrow else None),
             f'{ms} ms 实收目标、停因、路权或额外场景输入不符')
    if borrow:
        _require(not scene['zones'] and not scene['signals'] and not scene['permit_inbox']
                 and f['world']['permits']==dict(visits={},sends=[],replies=[],last_send=None,last_reply=None),
                 f'{ms} ms 未知停因场景出现区域或放行输入')
    if not ms:
        return
    d = f['p2']['decision']
    ld = d['product']['ld']
    limits = d['constraints']
    _require(ld['avoid'] is True and ld['reverse'] is False and ld['left'] is borrow
             and ld['right'] is ld['overtake'] is False and _near(ld['station'],f['x']-160.)
             and _near(ld['speed_limit'],1.5)
             and ld['source_ns']==ms*1000000 and ld['deadline_ns']==(ms+100)*1000000
             and (not borrow or (ld['state']==0 and ld['reason']=='clear' and not ld['visits']
                  and not d['product']['constraints'] and 'stop_before_s' not in limits)),
             f'{ms} ms LD 当拍路权、站距、限速或时效不符')


def _receipt(case, ctx, trigger, permits):
    """The positive left grant must belong to this drive and the first LD sample."""
    record = dict(id='borrowing_permission/road/50',op='borrowing_permission',source_ms=STEP,
                  status='applied',reason='ld_rule_accepted',
                  evidence=dict(source_ns=STEP*1000000,requested=_policy(case,ctx),
                                actual=dict(left=True,right=False,overtake=False,avoid=True)))
    if trigger is not None:
        _require(digest(trigger['receipts'])==digest([record]) and trigger['permit_sends']==0
                 and trigger['permit_replies']==0, '借道授权的实收时间、方向、运行或证据不符')
    if permits is not None:
        _require(digest(permits)==digest(dict(receipts=[record],sends=[],received=[],pending=[],
                                            replies_pending=0,publications_pending=0)),
                 '独立路权回执与本次运行不符')
    return record


def endpoint(case, ms, f, d, ctl, starts):
    """The current SDK step has no archival p2 field yet. Never infer the interval."""
    try:
        if type(ms) is not int or ms!=case['timeout_ms']:
            return False
        ctx = d['permission']['context']
        _, end = bind(case,ctx)
        if (ms!=end or not queue_actors.endpoint(case,ms,f,ctx,starts)
                or not inside(f) or not 0<f['speed']<=1.5 or f['collision']
                or f['road_contact'] is not None or f['sweep_unknown']
                or not _finite(f['clearance'],f['swept_clearance_lower_m'],f['swept_road_lower_m'])
                or min(f['clearance'],f['swept_clearance_lower_m'])<.1 or f['swept_road_lower_m']<=0):
            return False
        if _decision(f,d,ctl,ctx,ms,_LEADER,False,False,queue=case['clause']):
            return False
        verify_plan(f,d,ctl)
        return (d['product']['lp']['intent']=='FOLLOW' and d['product']['ld']['state'] in (0,1)
                and not d['product']['ld']['visits'] and not d['product']['constraints']
                and not f['world']['permits']['sends'] and not f['world']['permits']['replies'])
    except _BAD + (ArithmeticError,):
        return False


def _checks(case, frames, ctx):
    q = case['clause']
    last = stationary = since = review = cleared = None
    counts = dict(applied_pairs=0,hold_frames=0,follow_samples=0,rule_wait_frames=0,
                  following_stop_frames=0,limited_frames=0,tracker_frames=0)
    for i,f in enumerate(frames):
        ms = i*STEP
        data = f['p2']
        d, ctl = data['decision'], data['control']
        _require(type(f['sim_ms']) is int and f['sim_ms']==ms and data['input']['now_ms']==ms
                 and _finite(f['swept_clearance_lower_m'],f['clearance'],f['swept_road_lower_m'])
                 and f['failed']=='' and f['arrived'] is False and f['collision'] is False
                 and f['road_contact'] is None and f['sweep_unknown'] is False
                 and f['swept_clearance_lower_m']>=.1 and f['clearance']>=.1 and f['swept_road_lower_m']>0
                 and data['case_id']==case['case_id'] and data['fault'] is None and not data['protection']
                 and digest(data['context'])==digest(ctx) and f['traffic_changes']==[]
                 and f['task_start_ms']==0 and _finite(f['speed']) and 0<=f['speed']<=1.5 and inside(f),
                 f'{ms} ms 原始时钟、身份、本车道外廓、安全或执行不符')
        _inputs(case,f,ctx,ms)
        if f['speed']>.005:
            stationary = None
        elif stationary is None:
            stationary = ms
        duration = ms-stationary if stationary is not None else 0
        _require(type(ctl['diagnostics']['stationary_ms']) is int
                 and ctl['diagnostics']['stationary_ms']==duration, f'{ms} ms 实测停稳时钟不符')
        hold = _decision(f,d,ctl,ctx,ms,_LEADER,duration>=1000,False,queue=q)
        _execution_frame(f,last,ctx,ms,holding=hold,queue=q)
        rule = bool(ms and d['product']['ld']['state']==2)
        _feedback(f,last,hold,ctx,rule=rule)
        if ms:
            lp = d['product']['lp']
            counts['applied_pairs']+=1
            counts['hold_frames']+=int(hold)
            counts['tracker_frames']+=int(not hold)
            counts['limited_frames']+=int(lp['safety']=='LIMITED')
            counts['follow_samples']+=int(lp['intent']=='FOLLOW')
            progress = d['product']['feedback']['progress']
            counts['rule_wait_frames']+=int(progress=='rule_wait')
            counts['following_stop_frames']+=int(progress=='following_stop')
            prev = since
            since = _standstill(lp,ms,f['objects'][0]['speed'],_LEADER,since)
            if since is not None and ms-since>=5000 and review is None:
                review = ms
            if prev is not None and since is None:
                cleared = ms
        last = f
    _require(counts['applied_pairs']==len(frames)-1 and since is None
             and review is not None and cleared is not None,
             '前车实际停驶计时、复核或首个正速清除未核实')
    return dict(counts,review_ms=review,cleared_ms=cleared,algorithm_cause='unknown',
                cause_input=False,borrow_left=q=='Q22.13',borrow_right=False,overtake=False)


def audit(case, frames, outcome, trigger=None, permits=None):
    """Run this on the recorded frames. Do not manufacture an LD or C1 receipt."""
    ctx = frames[0]['p2']['context']
    q,end = bind(case,ctx)
    _require(len(frames)==end//STEP+1 and outcome['status']=='observed_follow'
             and outcome['reason']=='follow_window_complete' and outcome['measured_stop'] is False
             and outcome['arrived'] is outcome['collision'] is False and frames[-1]['speed']>0
             and frames[-1]['p2']['control']['receipt']['stopped'] is False
             and frames[-1]['p2']['decision']['trajectory']['behavior']=='follow',
             '管制或停因复核缺少完整观察时长、终点运动或原判')
    _settings(case,ctx,frames[0]['p2']['product']['installation'])
    if trigger is not None:
        _require(trigger['slot']==case['slot'] and trigger['cid']==case['cid']
                 and trigger['case_sha256']==case['case_sha256']
                 and trigger['program_sha256']==digest(case['program'])
                 and trigger['verified_frames']==len(frames) and trigger['last_ms']==end
                 and trigger['dispatch_ms']==0 and trigger['interruption'] is None
                 and trigger['required_external_evidence']==case['requirements']==case['external_ops']
                 and all(not trigger[k] for k in ('incident','reroute','untriggered','incomplete_actions',
                                                  'errors','missing_external_ops','rejected','unconfirmed')),
                 '原始脚本、等待复核或路权实收不完整')
    proof = queue_actors.audit(case,frames,ctx,trigger)
    check = _checks(case,frames,ctx)
    _require(proof['leader']==str(_LEADER) and proof['stop_ms']+5000==check['review_ms']
             and proof['restart_ms']==check['cleared_ms'], 'LP 与同目标实测停驶、恢复时刻不符')
    permit = queue_permit.audit(case,frames,trigger,permits) if q=='Q22.12' else None
    road = _receipt(case,ctx,trigger,permits) if q=='Q22.13' else None
    return {**proof,**check,'kind':'queue','observed_ms':end,'frames':len(frames),
            'permit':permit,'road_receipt':road,'script_cause':'traffic' if permit else 'unknown'}
