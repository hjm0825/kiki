"""Closed observation windows for the four original fault-vehicle conditions."""
from collections import Counter
import math
from .scenarios import SPEC, STEP, digest, header
from .traffic_window import _near, _require, _settings, _finite, _execution_frame
from .drive_channel import bound, LEAD
from .drive_evidence import Evidence
from .sequence_follow import _feedback, _decision
from .queue_window import _policy
from . import queue_actors, drive_clearance, drive_projection

_BAD=(ValueError,TypeError,AttributeError,IndexError,KeyError,ArithmeticError)


def endpoint(case,ms,f,d,ctl,starts,*,stationary):
    """End a complete observation, never an early success or generic stop."""
    try:
        if type(ms) is not int or ms!=90000 or not bound(case):
            return False
        permit=d['permission']
        ctx=permit['context']
        p=d['product']
        lp,ld=p['lp'],p['ld']
        receipt=ctl['receipt']
        traj=d['trajectory']
        ok=(queue_actors.endpoint(case,ms,f,ctx,starts) and permit['phase']=='running'
            and f['collision'] is False and f['sweep_unknown'] is False and f['road_contact'] is None
            and min(f['clearance'],f['swept_clearance_lower_m'])>=.1 and f['swept_road_lower_m']>0
            and ld['source_ns']==lp['source_ns']==ms*1000000
            and ld['valid'] is lp['accepted'] is receipt['accepted'] is True
            and receipt['grant']==permit['grant'] and receipt['stopped'] is stationary
            and receipt['header']==header(ctx,'c1',ms,ms//STEP+1)
            and traj['grant']==permit['grant'] and traj['points']
            and p['guard']['valid'] is True and not p['guard']['emergency'])
        if not ok:
            return False
        lead,=[o for o in f['objects'] if o['id']==LEAD]
        if stationary:
            return bool(f['speed']==0 and ctl['brake']>0 and ctl['throttle']==ctl['target_speed']==0
                        and traj['behavior']=='stop' and traj['reason'] and traj['reason']!='goal_hold'
                        and lead['speed']==0 and f['actor_drive']['reading']['connected'] is False
                        and p['actor_drive']['mapped'] is True and lp['target']==str(LEAD)
                        and f'lead_stop:{LEAD}:disabled' in lp['diagnostics'])
        from adapter.editable_world import ego_box
        body=ego_box(queue_actors._pose(f),SPEC['envelope_m'])
        return bool(permit['move'] and traj['behavior']=='follow' and 0<f['speed']<=1.5
                    and lead['speed']==0 and all(398.5<=y<=401.5 and x>lead['x']+lead['length']/2.
                    for x,y in body))
    except _BAD:
        return False


def verify_route(case,reply,frames,ctx):
    """Both physical lanes exist even when borrow permission is absent."""
    from .follow_route import segments, project
    route,summary=reply['route'],reply['summary']
    ttl=route['header']['expires_ms']
    borrow=case['condition']['params']['borrow']
    _require(bound(case) and reply['check']['ok'] is True and reply['now_ms']==0 and summary['digest']
             and type(ttl) is int and ttl>frames[-1]['sim_ms']
             and digest(route['header'])==digest(header(ctx,'gp',0,1,ttl))
             and route['edges']==['pilot_follow'] and _near(summary['distance_m'],180.)
             and len(route['samples'])==901 and _near(route['samples'][-1]['s'],180.) and all(
             _near(s['s'],i*.2) and s['edge']=='pilot_follow' and _near(s['left'],4.5) and _near(s['right'],1.5)
             and _near(s['speed_limit'],1.5) and s['borrow_left'] is borrow and s['borrow_right'] is False
             and _near(s['pose']['x'],160.+s['s']) and _near(s['pose']['y'],400.)
             and _near(s['pose']['yaw'],0.) for i,s in enumerate(route['samples'])),
             '故障场景全段地图、权限、长度或 GP 实收错误')
    path=segments(route)
    for f in frames:
        p=f['p2']
        state=p['product']['gp']
        ms=f['sim_ms']
        _require(p['gp']['ok'] is True and p['gp']['edges']==route['edges']
                 and p['gp']['route_rev']==ctx['route'] and state['source_ms']==0
                 and state['instance']==ctx['task'] and state['state']=='planned'
                 and state['output']==summary,f'{ms} ms GP 版本不符')
        if not ms:
            continue
        node=p['decision']['product']
        feed,ld,lp=node['feedback'],node['ld'],node['lp']
        refs=[t for t in feed['tracks'] if t['source']=='gp']
        index,station,_=project(path,f)
        _require(feed['route_digest']==summary['digest'] and len(refs)==2
                 and {x['track'] for x in refs}=={'business','health'}
                 and all(x['reference']==summary['digest'] and x['cause']==summary['request_id']
                         and x['deadline_ns']==ttl*1000000 for x in refs)
                 and ld['route_index']==index and _near(station,ld['station']) and _near(station,lp['station']),
                 f'{ms} ms GP 反馈或路线投影和原件不符')


def _rights(case,ctx,f,t):
    packet=f['p2']['input']
    scene=packet['scene']
    allowed=case['condition']['params']['borrow']
    zones=[] if allowed else [dict(id='no_borrow',kind='limit',first_s=0.,last_s=1000000.,
                                   no_borrow=True,no_reverse=False)]
    _require(scene['overtake'] is scene['left_opposing'] is scene['allow_opposing'] is False
             and scene['forbid_avoid'] is False and scene['lane_left']==scene['lane_right']==1.5
             and scene['speed_limit']==1.5 and scene['input_events']==['execution_speed_limit:pilot_follow:1.5']
             and digest(scene['zones'])==digest(zones) and not scene['signals'] and not scene['permit_inbox']
             and not scene['dock'] and not scene['dock_edges'] and not scene.get('weather_bands')
             and not scene.get('occlusion') and not scene.get('reroute') and not packet['events']
             and digest(scene.get('road_policy'))==digest(_policy(case,ctx) if allowed else None)
             and f['world']['permits']==dict(visits={},sends=[],replies=[],last_send=None,last_reply=None),
             f'{t} ms 权限、限速、额外输入或脚本信息不符')
    if not t:return
    d=f['p2']['decision']
    ld,lp=d['product']['ld'],d['product']['lp']
    limit=d['constraints']
    _require(ld['valid'] is True and ld['left'] is allowed and ld['avoid'] is True
             and ld['right'] is ld['overtake'] is ld['reverse'] is ld['stop'] is False
             and ld['speed_limit']==limit['speed_limit']==1.5 and ld['headway_s']==1.5
             and _near(ld['margin_m'],.1) and _near(ld['station'],f['x']-160.)
             and ld['source_ns']==lp['source_ns']==t*1000000
             and ld['deadline_ns']==lp['expires_ns']==(t+100)*1000000
             and digest(limit['header'])==digest(header(ctx,'ld',t,t//STEP+1))
             and limit['stop'] is False and 'stop_before_s' not in limit and not scene['departures'],
             f'{t} ms 当前有效的道路权限、限制或规划时限与原件不符')
    visits=[] if allowed else [dict(accepted_instance='',accepted_sequence=0,arrived_ns=STEP*1000000,
        complete=False,decision='',granted=False,inside=True,remaining_ns=0,request='no_borrow/1/2',
        stop_id='',timing=False,visit=1,zone='no_borrow')]
    events=['entered:no_borrow/1/2','began:no_borrow:limit'] if not allowed and t==STEP else []
    rules=[] if allowed else [dict(id='no_borrow',kind='limit',source='limit',reason='limit',
        release='leave_region',start=0.,end=1000000.,limit_mps=None,stop=False,stop_s=None,
        revision=ctx['scene'],since_ns=t*1000000,expires_ns=(t+100)*1000000)]
    _require(digest(d['product']['constraints'])==digest(rules)
             and digest(ld['visits'])==digest(visits) and ld['events']==events
             and ld['state']==(0 if allowed else 1)
             and ld['reason']==limit['reason']==('clear' if allowed else 'no_borrow:limit'),
             f'{t} ms 原禁借区、访问、限制或权限发生变化')
    raw=[{k:v for k,v in x.items() if k!='kind'} for x in packet['observations']['objects']]
    _require(digest(limit['objects'])==digest(raw),f'{t} ms LD 动态对象、尺寸或速度不符')


def _ledger(case,ctx,source,trigger,permits):
    expected=list(source.records)
    if case['condition']['params']['borrow']:
        expected.insert(0,dict(id='borrowing_permission/road/50',op='borrowing_permission',source_ms=STEP,
            status='applied',reason='ld_rule_accepted',evidence=dict(source_ns=STEP*1000000,
            requested=_policy(case,ctx),actual=dict(left=True,right=False,overtake=False,avoid=True))))
    if trigger is not None:
        _require(trigger['slot']==case['slot'] and trigger['cid']==case['cid']
                 and trigger['case_sha256']==case['case_sha256'] and trigger['program_sha256']==digest(case['program'])
                 and trigger['verified_frames']==1801 and trigger['last_ms']==case['timeout_ms']
                 and trigger['dispatch_ms']==0 and trigger['interruption'] is None
                 and trigger['required_external_evidence']==case['requirements']==case['external_ops']
                 and all(not trigger[k] for k in ('incident','reroute','untriggered','incomplete_actions',
                         'errors','missing_external_ops','rejected','unconfirmed','permit_sends','permit_replies'))
                 and digest(trigger['receipts'])==digest(expected),'故障操作、借道或算法实收记录不完整')
    if permits is not None:
        _require(digest(permits)==digest(dict(sends=[],received=[],pending=[],receipts=expected,
                 replies_pending=0,publications_pending=0)),'实收回读台账不符')
    return expected


def _review(f,t,allowed,valid,used,since):
    """Reconcile evidence of a halt, first rejection and actual candidate scores."""
    if not t:
        return None,None
    lp=f['p2']['decision']['product']['lp']
    diag=lp['diagnostics']
    current=[s for s in diag if s.startswith(('lead_stop:','standstill_ms:','wait_reason_unverified:'))]
    reasons=[s for s in diag if s.startswith(('disabled_access:','disabled_blocked:'))]
    lead,=[o for o in f['objects'] if o['id']==LEAD]
    selected=lp['target']==str(LEAD)
    halted=selected and lead['speed']==0
    since=(t if since is None else since) if halted else None
    expected=[]
    if halted:
        cause='disabled' if valid else 'unknown'
        expected=[f'lead_stop:{LEAD}:{cause}',f'standstill_ms:{t-since}/5000']
        if not valid and t-since>=5000:
            expected.append(f'wait_reason_unverified:{LEAD}')
    _require((not selected and not any(s.startswith(f'lead_stop:{LEAD}:') for s in current)
              or selected and current==expected) and used is (halted and valid),
             f'{t} ms 停车目标、实际停时或 LP 停因不符')
    blocked=None
    facts=[]
    if used:
        facts=[f'disabled_access:{LEAD}:avoid=1:left={int(allowed)}:right=0']
        if lp['intent']!='AVOID':
            entries=lp['scores']
            _require(entries and entries[0]['id'].startswith(f'parked:{LEAD}/')
                     and entries[0]['selected'] is False and entries[0]['rejection'],
                     f'{t} ms 缺本次同一目标的绕行候选及实际拒因')
            blocked=entries[0]['rejection']
            facts.append(f'disabled_blocked:{LEAD}:{blocked}')
        else:
            _require(allowed and any(s['selected'] is True and s['side']==1 and not s['rejection']
                                    for s in lp['scores']), f'{t} ms 绕行无授权或未选左侧候选')
    _require(reasons==facts and lp['intent']!='OVERTAKE' and lp['pass'] in ('NONE','ABANDONED'),
             f'{t} ms 停障借道、超车或首项拒因与候选明细冲突')
    return since,blocked


def _lane(pose):
    """The whole borrowed road envelope, for authorized avoidance and return only."""
    from adapter.editable_world import ego_box
    from adapter.adapter_core import Pose2D
    p=Pose2D(pose['x'],pose['y'],pose['yaw'])
    return (_finite(p.x,p.y,p.yaw) and abs(p.yaw)<math.pi/2 and all(
            150.<=x<=350. and 398.5<=y<=404.5 for x,y in ego_box(p,SPEC['envelope_m'])))


def _passing(f,d,ctl,ctx,t,stop):
    """Moving left detour, then guidance back onto the reference."""
    tr=d['trajectory']
    lp,guard=d['product']['lp'],d['product']['guard']
    perm=d['permission']
    receipt=ctl['receipt']
    _require(perm['phase']=='running' and perm['move'] is True and d['validation']['ok'] is True
             and d['settled'] is False and tr['grant']==receipt['grant']==perm['grant']==2
             and receipt['accepted'] is True and receipt['stopped'] is stop and receipt['at_goal'] is False
             and guard['valid'] is True and guard['stop'] is guard['emergency'] is False
             and digest(tr['header'])==digest(header(ctx,'lp',t,t//STEP+1))
             and lp['accepted'] is True and lp['request_stop'] is lp['replan'] is False
             and lp['status']==2 and lp['safety'] in ('NORMAL','LIMITED')
             and lp['intent'] in ('AVOID','KEEP','FOLLOW') and lp['pass'] in ('NONE','ABANDONED')
             and lp['reason']==tr['reason'] and tr['behavior'] in ('avoid_left','follow')
             and (tr['behavior']=='avoid_left') is (lp['intent']=='AVOID')
             and ctl['state']=='tracking' and _finite(ctl['target_speed'],ctl['steer'],ctl['brake'],ctl['throttle'])
             and 0<ctl['target_speed']<=1.2+1.e-8 and 0<=ctl['throttle']<=.15
             and 0<=ctl['brake']<=1 and not (ctl['throttle'] and ctl['brake']) and abs(ctl['steer'])<=1
             and _finite(lp['behavior_cap_mps']) and 0<lp['behavior_cap_mps']<=min(guard['cap'],1.2)+1.e-8
             and all(_finite(pt['speed']) and 0<=pt['speed']<=lp['behavior_cap_mps']+1.e-8 for pt in tr['points']),
             f'{t} ms 绕行或回归的权限、限速、轨迹或控制实收不符')
    return False

def applied_pair(previous, current):
    """The received command and its actual application, including timing and values."""
    from .receipt_audit import _same
    try:
        t=previous['sim_ms']
        command=previous['p2']['control']
        return (type(t) is int and current['sim_ms']==t+STEP and command['receipt']['accepted'] is True
                and not previous['p2']['protection'] and _same(current['control'],source_ms=t,accepted=True,
                    **{k:command[k] for k in ('throttle','brake','steer','reason')}))
    except _BAD:
        return False


def _side_conflict(f,t,ctx):
    """Count a rejection only with matching live side observations and the scored left path."""
    p=f['p2']
    d=p['decision']
    lp=d['product']['lp']
    side=str(LEAD+2)
    reason=f'swept_conflict:{ctx["ego"]}:{side}'
    claims=[s for s in lp['scores'] if s['rejection']==reason]
    if not claims:
        return False
    seen=[x for x in p['input']['observations']['objects'] if x['id']==side]
    limits=[x for x in d['constraints']['objects'] if x['id']==side]
    objects=[x for x in f['objects'] if x['id']==LEAD+2]
    _require(len(seen)==len(limits)==len(objects)==1 and seen[0]['kind']=='vehicle'
             and seen[0]['dynamic'] is True and objects[0]['source_ms']==t
             and digest(limits[0])==digest({k:v for k,v in seen[0].items() if k!='kind'})
             and 'observed_velocity_model:'+side in lp['diagnostics']
             and lp['target']==str(LEAD) and d['product']['ld']['left'] is True
             and all(x['id'].startswith(f'parked:{LEAD}/') and x['side']==1
                     and x['selected'] is False for x in claims),
             f'{t} ms 侧车拒因缺同拍动目标、LD、预测或左绕候选证据')
    return True


def _checks(case,frames,ctx,source,geometry):
    from .follow_plan import inside
    allowed=case['condition']['params']['borrow']
    since=stationary=previous=first_plan=prior_rejection=None
    reject=Counter()
    changes=[]
    metrics=Counter()
    onsets={}
    side_conflict=occupied_conflict=first_follow=None
    for i,f in enumerate(frames):
        t=i*STEP
        data=f['p2']
        d,ctl=data['decision'],data['control']
        _require(type(f['sim_ms']) is int and f['sim_ms']==data['input']['now_ms']==d['now_ms']==t
                 and f['failed']=='' and f['arrived'] is False and f['road_contact'] is None
                 and f['collision'] is f['sweep_unknown'] is False
                 and _finite(f['swept_clearance_lower_m'],f['clearance'],f['swept_road_lower_m'],f['speed'])
                 and min(f['swept_clearance_lower_m'],f['clearance'])>=.1 and f['swept_road_lower_m']>0
                 and data['case_id']==case['case_id'] and data['fault'] is None and not data['protection']
                 and digest(data['context'])==digest(ctx) and f['traffic_changes']==[]
                 and f['task_start_ms']==0 and 0<=f['speed']<=1.5 and _lane(f),
                 f'{t} ms 驱动来源、帧时钟、车身轮廓或安全记录不符')
        _rights(case,ctx,f,t)
        valid,used=source.step(f,t)
        since,blocked=_review(f,t,allowed,valid,used,since)
        if f['speed']>.005:
            stationary=None
        elif stationary is None:
            stationary=t
        duration=t-stationary if stationary is not None else 0
        _require(type(ctl['diagnostics']['stationary_ms']) is int
                 and ctl['diagnostics']['stationary_ms']==duration, f'{t} ms 实测停稳计时不符')
        if blocked!=prior_rejection:
            changes.append([t,blocked])
            prior_rejection=blocked
        if blocked:
            reject[blocked]+=1
            onsets.setdefault(blocked,t)
        if t:
            lp=d['product']['lp']
            _require(lp['observation_sequence']==i+1 and type(lp['observation_sequence']) is int
                     and 'lp_instance' not in d['product'],f'{t} ms LP 实例或感知序号不符')
            _require(applied_pair(previous,f),f'{t} ms 下一拍施加的控制来源、时刻或数值不符')
            if lp['intent']=='FOLLOW' and lp['target']==str(LEAD) and first_follow is None:
                first_follow=t
            if used and _side_conflict(f,t,ctx):
                if side_conflict is None:
                    side_conflict=t
                if occupied_conflict is None and drive_clearance.stationary_obstruction(f,t) is True:
                    occupied_conflict=t
            if lp['intent']=='AVOID' and first_plan is None:
                _require(allowed and used,f'{t} ms 尚无同 ID 故障停因和借道许可就已开始绕行')
                first_plan=drive_projection.inspect(f)
            metrics['applied_pairs']+=1
            metrics['disabled_samples']+=int(used)
            metrics['avoid_samples']+=int(lp['intent']=='AVOID')
            metrics['follow_samples']+=int(lp['intent']=='FOLLOW')
            metrics['following_stop_frames']+=int(d['product']['feedback']['progress']=='following_stop')
            metrics['limited_frames']+=int(lp['safety']=='LIMITED')
        _require(inside(f) or allowed and first_plan is not None and first_plan['plan_ms']<t,
                 f'{t} ms 无有效提前绕行计划却已越线')
        if first_plan is None:
            hold=_decision(f,d,ctl,ctx,t,LEAD,duration>=1000,False,queue='Q22.14',drive_borrow=allowed)
        else:
            hold=_passing(f,d,ctl,ctx,t,duration>=1000)
        _execution_frame(f,previous,ctx,t,holding=hold,queue='Q22.14',drive_case=case,
                         boundary=_lane if first_plan is not None else None)
        _feedback(f,previous,hold,ctx)
        if t:
            metrics['hold_frames']+=int(hold)
            metrics['tracker_frames']+=int(not hold)
        previous=f
    _require(metrics['applied_pairs']==len(frames)-1 and metrics['disabled_samples']>0
             and metrics['follow_samples']>0,'缺原跟车、故障停因或相邻实测控制对')
    cleared=geometry['side_section_clear_ms']
    released=geometry['side_displaced_ms']
    after=[row for row in changes if cleared is not None and row[0]>=cleared]
    return dict(metrics,borrow_left=allowed,borrow_right=False,overtake=False,
                first_avoid_plan=first_plan,rejection_counts=dict(reject),first_rejections_ms=onsets,
                rejection_changes=changes,changes_after_side_clear=after,
                plan_before_side_displacement=bool(first_plan and released is not None
                                                   and first_plan['plan_ms']<released),
                lead_received_ms=first_follow,first_side_conflict_ms=side_conflict,
                occupied_side_conflict_ms=occupied_conflict)


def audit(case,frames,outcome,trigger=None,permits=None,*,on_violation=None):
    """Evidence source, delivery, permissions, C1 controls, physical safety and complete window."""
    _require(bound(case) and case['timeout_ms']==90000,'故障占道必须绑定原始四个核心组')
    # Preserve independently measured safety violations even when a later
    # permit, trajectory, or installation field is absent or malformed.
    geometry=drive_clearance.audit(case,frames,inspect_prefix=True)
    if on_violation is not None:
        for item in geometry['violations']:
            on_violation(item['code'],item['ms'])
    _require(len(frames)==1801,'故障占道必须保留完整 90 秒观察窗')
    ctx=frames[0]['p2']['context']
    _settings(case,ctx,frames[0]['p2']['product']['installation'])
    f=frames[-1]
    d,ctl=f['p2']['decision'],f['p2']['control']
    starts={}
    for frame in frames:
        for event in frame['world']['events']:
            starts.setdefault(event['event'],event['trigger_ms'])
    stopped=outcome['status']=='observed_stop'
    _require(outcome['status'] in ('observed_stop','observed_follow') and outcome['measured_stop'] is stopped
             and outcome['reason']==(f'follow:{LEAD}' if stopped else 'follow_window_complete')
             and outcome['arrived'] is outcome['collision'] is False
             and f.get('stationary_window_ms')==(90000 if stopped else None)
             and endpoint(case,90000,f,d,ctl,starts,stationary=stopped),
             '观察终点、故障停因或原始实测状态不符')
    actors=queue_actors.audit(case,frames,ctx,trigger)
    _require(geometry['complete'] and not geometry['violations'] and actors['restart_ms'] is None
             and actors['leader']==str(LEAD) and all(actors[k]==geometry[k] for k in
             ('leader','side','stop_ms','side_start_ms','side_displaced_ms','side_rear_past_lead_front_ms')),
             '实测停驶、侧车首动、道路外廓或区间扫掠未完成')
    source=Evidence(ctx)
    checks=_checks(case,frames,ctx,source,geometry)
    contact=source.summary(actors['stop_ms'])
    receipts=_ledger(case,ctx,source,trigger,permits)
    _require(stopped or geometry['bypass_geometry_clear'] is True and checks['first_avoid_plan'] is not None,
             '移动终点缺少实测绕行、回归及连续扫掠证据')
    return {**actors,**checks,**contact,'kind':'drive','observed_ms':90000,'stopped':stopped,
            'geometry':geometry,'verified_receipt_ids':[r['id'] for r in receipts]}
