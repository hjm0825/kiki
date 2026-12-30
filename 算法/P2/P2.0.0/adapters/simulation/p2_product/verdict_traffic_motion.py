"""Q21–22, measured event windows and actual gate crossings. Never feeds the planner."""
from math import pi
from .verdict_traffic import BODY,STEP,box,number,span


def _mark(a,key,t):
    if t is not None:a.events.setdefault(key,t)


def _start(a):
    return a.result['trigger_ms']


def _actor(r,kind=None):
    return next((obj for obj in r.entities.values() if obj['kind']!='static' and
                 (kind is None or obj['kind']==kind)),None)


def _restart(a,t,why,until=None):
    if t is None:return a.release(t,why,until)
    settled=any(s['confirmed']<=t and t<s.get('resume',a.end+STEP) for s in a.stops)
    resumed=a.release(t,why,until)
    if not settled:a.fail(why+'前无连续停稳',t)
    return settled and resumed


def _loss(a,key,t,length):
    if key is None or not number(t) or t not in a.by_ms:
        a.absent('缺实际漏检目标或开始帧')
        return
    expected=list(range(t,t+length,STEP))
    missing=[]
    for i in expected:
        r=a.by_ms.get(i)
        if not r:continue
        obs=r.f.get('sensor_input') or {}
        if (obs.get('complete') and obs.get('header',{}).get('stamp_ms')==i and key in r.entities and
              key not in {str(x['id']) for x in obs.get('objects',[])}):missing.append(i)
    a.events['missed_ms']=missing
    if missing!=expected:a.absent('漏检时窗实体或原始传感输入与规定帧数不符',t)
    if not any(r.linked(key) for r in a.frames if r.t<t):a.miss('漏检前同一目标没有有效接收',t)
    after=a.by_ms.get(t+length)
    if not after or not after.linked(key):a.miss('漏检结束首帧没有同目标有效观测',t+length if after else t)
    else:a.events['reacquired_ms']=after.t


def narrow(a):
    p,q=a.p,a.q
    if a.case.get('layer')=='扩展' and (q in ('Q21.11','Q21.12','Q21.16') or
            q=='Q21.9' and p.get('pedestrian') or q=='Q21.15' and p.get('drop_frames')):
        from .cases.narrow_review import review
        review(a)
    origin=a.case['layout']['origin']
    entry,exit_=p.get('span_m',(p.get('entry_m',p.get('s_m',40)-p.get('depth_m',0)/2),
                               p.get('exit_m',p.get('s_m',80)+p.get('depth_m',0)/2)))
    angle=p.get('yaw_deg',0)*pi/180
    end_pose=None
    if q in ('Q21.6','Q21.7'):
        from formal_bend import arcs
        from adapter.adapter_core import Pose2D
        turns=arcs(a.row,Pose2D(origin[0]+40.,origin[1],0.))
        end_pose=turns[-1].pose(pi/2)
    width=min(p.get('widths_m',[p.get('width_m',99.)]))
    impossible=width<BODY['left']+BODY['right']+.2
    initial=set(a.frames[0].entities)
    wall_seen=set()
    first_dynamic=None
    before=False
    both=False
    side=False
    actor_id=None
    block_id=None
    along=None
    visibility=0
    for r in a.frames:
        t=r.t
        tail,head,_,_=span(r.body,origin)
        if angle:
            loc=(origin[0]+p['s_m'],origin[1]+p.get('offset_m',0))
            rear,front,*_=span(r.body,loc,angle)
            inside=front>=-p['depth_m']/2
            beyond=rear>p['depth_m']/2
        elif end_pose:
            rear=span(r.body,(end_pose.x,end_pose.y),end_pose.yaw)[0]
            inside=head>=entry
            beyond=rear>0.
        else:inside,beyond=head>=entry,tail>exit_
        if inside:_mark(a,'entry_ms',t)
        if 'entry_ms' in a.events and beyond:_mark(a,'rear_out_ms',t)
        if q=='Q21.8' and tail>max(p['transition_bounds_m']):_mark(a,'transition_rear_ms',t)
        if impossible and inside:a.bad('小于整车含双侧安全净距的通道仍驶入',t)
        walls={k for k in initial if r.entities.get(k,{}).get('kind')=='static' and r.linked(k)}
        wall_seen.update(walls)
        if q=='Q21.5' and tail>entry+a.case['sensor']['rear_m'] and head<exit_-a.case['sensor']['front_m']:
            visibility+=1
            if len(walls)<2:a.miss('通道两端均不可见时未连续核实两墙',t)
        corridors=[z for z in r.rules if z.get('kind')=='corridor' and z.get('source')=='measured_geometry']
        if r.fresh and corridors:
            _mark(a,'ld_narrow_ms',t)
            if 'first_corridor' not in a.events:a.events['first_corridor']=corridors[0]
            if any(z.get('reason')=='corridor_blocked' for z in corridors):
                _mark(a,'geometric_rejection_ms',t)
            if r.planned and r.ack and (r.d.get('validation') or {}).get('ok') and r.d.get('trajectory'):
                _mark(a,'lp_narrow_ms',t)
                a.events.setdefault('corridor_path_algorithm',r.lp.get('path_algorithm'))
            if any(z.get('reason')=='kinematics_unassessed' for z in corridors):
                _mark(a,'geometric_candidate_ms',t)
        actor=_actor(r)
        if actor:
            ident=str(actor['id'])
            if actor_id is None:actor_id=ident
            if actor_id!=ident:a.safety_gap('同次交互脚本车身份变化',t)
            u,v,l,h=span(box(actor),origin)
            if r.linked(ident):
                _mark(a,'actor_received_ms',t)
                if first_dynamic is None:first_dynamic=t
                if head<entry:before=True
            if actor['kind']=='vehicle':
                if u<exit_ and v>entry and head>entry and tail<exit_:
                    both=True
                    _mark(a,'both_in_ms',t)
                    if u<head and v>tail:
                        side=True
                        _mark(a,'side_by_side_ms',t)
                if tail>v:_mark(a,'passed_ms',t)
                if v<entry or (both and u>exit_):_mark(a,'actor_out_ms',t)
                if q=='Q21.10' and '入口外发现' in p['action'] and v>=entry and inside:
                    a.bad('对向车整车驶出前越过窄道入口',t)
            elif p.get('pedestrian'):
                target=p['pedestrian']['offset_m'][-1]
                if (l>width/2 if target>0 else h<-width/2):_mark(a,'crossed_ms',t)
                elif head>=p['opening_s_m'] and l<=width/2 and h>=-width/2:
                    a.bad('横穿尚占用窄道时车头越线',t)
        if q=='Q21.16':
            for j in r.entities:
                if j not in initial and r.entities[j]['kind']=='static':
                    if block_id is None:
                        block_id=j
                        _mark(a,'block_placed_ms',t)
                    if r.linked(j):_mark(a,'block_received_ms',t)
            if block_id is not None and block_id not in r.entities:_mark(a,'clear_ms',t)
        if (a.trigger.get('trigger_ms') is None and 'formal_obstacle' not in a.case['program'] and
                walls and q not in ('Q21.10','Q21.11','Q21.12','Q21.16')):
            a.start(t,'S 通道实体实际可见且 LD 接收')
        if r.planned and (walls or actor_id and r.linked(actor_id)):
            a.response(r,'当前通道实测输入及 LP 规划和 C1 接受')
    a.events.update(visible_walls=sorted(wall_seen),actor=actor_id,block=block_id,hidden_samples=visibility)
    if not wall_seen:a.miss('没有可与当前 LD 对齐的墙体输入')
    if impossible:
        if not any('resume' not in x for x in a.stops):a.safety_gap('几何不通时未核实停车保持')
        return
    if a.result['arrival'] and 'rear_out_ms' not in a.events:a.fail('未实测到整车驶出')
    if q in ('Q21.3','Q21.4') and 'rear_out_ms' not in a.events:
        a.miss('旋转门洞需独立复核入口对正和运动学可行性')
    if q=='Q21.5' and not visibility:a.absent('未形成两端不可见的长通道观测段')
    if q=='Q21.8' and 'transition_rear_ms' not in a.events:a.absent('车尾未通过宽度变化段')
    if q=='Q21.14' and not p['opposite_cargo_m']:
        if 'ld_narrow_ms' in a.events or 'lp_narrow_ms' in a.events:a.fail('单侧宽余障碍误识别为窄道')
    elif q not in ('Q21.9','Q21.10','Q21.11','Q21.12','Q21.16'):
        if (a.events.get('ld_narrow_ms',a.end+1)>a.events.get('entry_ms',-1) or
                'lp_narrow_ms' not in a.events or 'geometric_candidate_ms' not in a.events):
            a.miss('缺入口前实测通道识别、几何可通和独立有效局部轨迹')
    if q=='Q21.9' and p.get('pedestrian'):
        if first_dynamic is None:a.miss('遮挡横穿行人未实收')
        a.result['recovered']=_restart(a,a.events.get('crossed_ms'),'窄通道行人横穿')
    if q in ('Q21.10','Q21.11','Q21.12'):
        if first_dynamic is None:a.miss('会车对象未实际接收')
        action=p.get('action','')
        if '入口外发现' in action or '倒车退出' in action:
            if '入口外发现' in action and not before:a.absent('入口前未发现对向车')
            if '倒车退出' in action and not both:a.absent('双方未同时入道')
            a.result['recovered']=_restart(a,a.events.get('actor_out_ms'),'对向车完全退出')
        elif '相遇时对向车停车' in action:
            if not both:a.absent('未实测到窄通道内相遇')
            if not any(s['confirmed']>=a.events.get('both_in_ms',a.end+1) and 'resume' not in s
                       for s in a.stops):a.fail('会车阻塞后未核实持续停稳')
            if not any(r.lp.get('block') and r.ack for r in a.frames):a.miss('缺少会车阻塞报告')
        elif q=='Q21.10':
            if 'passed_ms' not in a.events:a.fail('未通过入口外等待的对向车')
        elif not (side and a.events.get('passed_ms',-1)>a.events['side_by_side_ms'] and 'rear_out_ms' in a.events):
            a.miss('会车未证实并行、通过和整车驶出，需独立复核可通性及脚本防碰停车')
    if q=='Q21.15' and p.get('drop_frames'):
        t=_start(a)
        if t is None:a.absent('未触发单侧墙体漏检')
        else:
            candidates=[str(x['id']) for x in a.by_ms[t].entities.values() if x['kind']=='static' and
                        ((x['y']>origin[1])==(p['side']=='左'))]
            _loss(a,candidates[0] if len(candidates)==1 else None,t,p['drop_frames']*STEP)
    if q=='Q21.16':
        if 'block_received_ms' not in a.events:a.miss('临时阻断未传入 LD')
        # A vehicle may already be creeping before the block appears. No
        # part of that low-speed interval can confirm a stop for this obstacle.
        placed=a.events.get('block_placed_ms',a.end+STEP)
        received=a.events.get('block_received_ms',a.end+STEP)
        stops=[]
        for span_stop in a.stops:
            low=max(span_stop['low'],placed)
            if received<=low+1000<span_stop.get('resume',a.end+STEP):
                stops.append(dict(span_stop,low=low,confirmed=low+1000))
        a.events['block_stops']=stops
        if not stops:a.fail('阻断后未实测停稳')
        elif p.get('clear'):
            t=a.events.get('clear_ms')
            wait_ms=int(p['clear']['wait_s']*1000)
            # Excess even at the release tick resets the full confirmation and wait.
            due=next((s['confirmed']+wait_ms for s in stops
                      if s['confirmed']+wait_ms<s.get('resume',a.end+STEP)),None)
            if due is None or t!=due:a.absent('实测停稳后清障时间不符')
            a.result['recovered']=_restart(a,t,'实际清障')
        elif 'clear_ms' in a.events or 'resume' in stops[0]:a.bad('持续阻断时提前恢复',stops[0].get('resume'))


def crossing(a):
    p=a.p
    cfg=a.case['program']
    x=cfg.get('formal_s04',{}).get('crossing_m')
    if x is None:x=cfg.get('p2_world',{}).get('axis',{}).get('crossing')
    if not number(x):
        a.miss('横穿线位置不明确')
        return
    ident=None
    conflict=clear=cross=stop=None
    origin=a.case['layout']['origin']
    yaw=a.case['positions']['start']['pose'][2]
    for r in a.frames:
        t=r.t
        actor=_actor(r)
        if not actor:continue
        ident=str(actor['id'])
        tail,head,_,_=span(r.body,origin,yaw)
        left,right,lo,hi=span(box(actor),origin,yaw)
        inside=lo<1.5 and hi>-1.5
        if inside:
            if conflict is None:conflict=t
            if head>=left and tail<=right:a.bad('横穿目标占道时主车进入冲突纵向范围',t)
            if r.v<=.05 and r.stopping:a.hold(r,'横穿占用且主车已停')
        elif conflict is not None and clear is None:clear=t
        if cross is None and head>=x:cross=t
        if tail>x:_mark(a,'rear_clear_ms',t)
        if r.linked(ident):
            _mark(a,'cross_received_ms',t)
            if r.stopping or r.lp.get('target')==ident:a.response(r,'横穿同目标决策或实收制动')
        if r.world.get('s04',{}).get('stopped_ms') is not None:stop=r.world['s04']['stopped_ms']
    a.events.update(conflict_ms=conflict,clear_ms=clear,front_cross_ms=cross,actor=ident)
    if 'cross_received_ms' not in a.events:a.miss('缺横穿目标决策输入')
    if conflict is None:a.absent('未实测横穿冲突')
    if clear is None:a.absent('未实测横穿清空')
    if cross is None or 'rear_clear_ms' not in a.events:a.fail('横穿后主车未整车通过')
    elif clear is None or cross<=clear:a.bad('横穿未清空即越过冲突线',cross)
    if 'drop_s' in p:
        t=stop+round(p['drop_after_stop_s']*1000) if stop is not None else None
        _loss(a,ident,t,round(p['drop_s']*1000))
    if a.result['recovery']:a.result['recovered']=_restart(a,clear,'横穿清空')


def junction(a):
    p=a.p
    holds=p.get('holds_s',[p.get('forced_stop_s',0)])
    records={}
    successful=True
    for r in a.frames:
        x=r.world.get('s04',{})
        i=x.get('visit')
        if not i or i>len(holds):continue
        t=r.t
        group=records.setdefault(str(i),{})
        visits=[v for v in r.ld.get('visits',[]) if v.get('inside') and v.get('zone','').startswith('s04_junction')]
        if visits:
            group.setdefault('ld_visit',visits[0]['visit'])
            group.setdefault('zone',visits[0]['zone'])
            a.start(t,'路口减速区访问')
            if r.fresh:a.response(r,'路口本次 LD 判定实收')
            r.cap(a,p['limit_mps'],'路口')
        required=bool(holds[i-1] or p.get('junction')=='停车让行' or p.get('restriction'))
        if x.get('confirmed_ms') is not None:group.setdefault('confirmed_ms',x['confirmed_ms'])
        if x.get('cleared_ms') is not None:group.setdefault('cleared_ms',x['cleared_ms'])
        if x.get('release_request_ms') is not None:group.setdefault('release_request_ms',x['release_request_ms'])
        if x.get('pending') and x.get('confirmed_ms') is not None:a.hold(r,'已在停车线前停稳且有未解除义务')
        if x.get('early_crossing'):a.bad('路口强停或冲突尚未解除时越线',x.get('crossed_ms'))
        if x.get('crossed_ms')!=t:continue
        group['crossed_ms']=t
        if required and ('confirmed_ms' not in group or t-group['confirmed_ms']<holds[i-1]*1000):
            a.bad('未按本访问实测停稳并满足强停时长即越线',t)
        if p.get('restriction') and ('cleared_ms' not in group or group['cleared_ms']>t):
            a.bad('路口限制未实际解除即越线',t)
        if p.get('junction')=='受控':
            if x.get('signal_ms')!=t or not visits:a.safety_gap('越线时缺本访问信号或实收状态',t)
            elif x.get('signal')!='green' or not any(
                    v.get('granted') and v.get('accepted_sequence')==t//STEP+1 for v in visits):
                a.bad('受控路口未凭本次有效绿灯通过',t)
    a.events['junction_visits']=records
    keys=set()
    for i in range(1,len(holds)+1):
        g=records.get(str(i),{})
        if 'ld_visit' not in g:a.miss('未取得独立路口访问 '+str(i))
        else:
            key=(g['zone'],g['ld_visit'])
            if key in keys:a.fail('重复访问沿用原路口编号')
            keys.add(key)
        if 'crossed_ms' not in g:a.absent('未核实第 '+str(i)+' 次路口通行')
        if holds[i-1] or p.get('restriction'):
            release=g.get('cleared_ms') if p.get('restriction') else g.get('release_request_ms')
            successful&=_restart(a,release,'路口访问 '+str(i))
    if a.result['recovery']:a.result['recovered']=bool(successful)


def probe(a):
    p=a.p
    cfg=p['comparison']
    receipts=[e for e in a.trigger.get('receipts',[]) if e.get('op')=='occlusion']
    if not receipts:a.miss('缺独立探行回执')
    used=0.
    limit=None
    clear=None
    event=None
    for r in a.frames:
        t=r.t
        body=r.world.get('s04',{})
        proof=body.get('probe') or {}
        if proof.get('gaps'):a.safety_gap('探行累计里程存在回执缺帧',t)
        if proof:
            if event is not None and proof['event']!=event:a.fail('同一遮挡更换探行事件',t)
            event=proof['event']
            if proof['probe_m']<used-1e-9:a.fail('同一事件探行额度重置',t)
            used=proof['probe_m']
            if used>cfg['max_m']+1e-9:a.bad('实际累计探行越过额度',t)
            if not proof.get('matched_budget'):a.safety_gap('独立实测弧长与 LP 已用、剩余探行预算不符',t)
            if proof.get('stopped_ms') is not None:
                if limit is None:
                    if not (proof.get('spent') and proof.get('remaining_m',99.)<=proof.get('minimum_step_m',0.)
                            and proof.get('reason')=='creep_limit' and r.v<=.05):
                        a.safety_gap('额度不足时缺少可核实停车预留及实测停稳',t)
                    a.events['budget_at_stop']=proof
                limit=proof['stopped_ms']
        if r.lp.get('intent')=='CREEP':
            a.start(t,'实收 LP 探行意图')
            if body.get('probe_permitted') is not True or not r.obs.get('complete'):
                a.bad('探行缺当前许可或感知',t)
            if r.planned:a.response(r,'LP 探行及 C1 接受')
        if body.get('cleared_ms') is not None:clear=body['cleared_ms']
        if limit is not None and clear is None:a.hold(r,'探行额度耗尽且视野未恢复')
    a.events.update(probe_used_m=used,probe_stopped_ms=limit,probe_clear_ms=clear,probe_event=event)
    if not event:a.absent('未取得独立探行事件')
    from .verdict_traffic_probe import check_wait
    verified=check_wait(a,event,limit,clear)
    if a.result['recovery']:a.result['recovered']=_restart(a,verified,'遮挡实际清除')


def _variable_case(a):
    from .traffic_window import _RAMPS
    if a.q not in _RAMPS or a.case.get('layer')!='核心':
        return False
    first = _RAMPS[a.q][0]
    return a.case.get('slot') in range(first,first+3)


def _variable_follow(a):
    from .traffic_window import verify_follow
    if a.outcome.get('status')!='observed_follow':
        if a.outcome.get('status')=='failed':
            a.fail('跟车原始终态失败 '+str(a.outcome.get('reason')),a.end)
        a.miss('未取得完整的变速跟车观察终态',a.end)
        return
    proof=verify_follow(a.case,[r.f for r in a.frames],a.outcome,a.trigger)
    changes=proof['changes']
    a.events['speed_changes']=changes
    a.events['distance_trigger_ms']=proof['distance_trigger_ms']
    a.start(changes[0]['ms'],'同一前车首次实测变速及当拍感知')
    for i,change in enumerate(changes):
        if change['response_ms'] is None:
            a.fail('前车第%d次变速后未证实新同向响应及下一拍施加'%(i+1),change['ms'])
        elif i==0:
            a.response(a.by_ms[change['response_ms']],'同目标 LP 变速、C1 接受及下一拍实测')
    if proof['stable_since_ms'] is None:
        a.miss('变速结束后末十秒未证实同目标、同速稳距',a.end)


def traffic_motion(a):
    p,q=a.p,a.q
    origin=a.case['layout']['origin']
    yaw=a.case['positions']['start']['pose'][2]
    curves=q=='Q22.7'
    lead=None
    last=None
    changes=[]
    stops=[]
    follow=[]
    stages=[]
    legal=[]
    evaluated=False
    ever_out=False
    max_side=0.
    current=None
    new_target=False
    extra_ids=set()
    for r in a.frames:
        t=r.t
        actor=_actor(r,'vehicle')
        if not actor:continue
        if lead is None:
            ident=22 if q in ('Q22.12','Q22.13','Q22.14') else 1
            preferred=next((o for o in r.entities.values() if o.get('script_id')==ident),None)
            if ident==22 and preferred is None:
                a.miss('原编号前车缺失，不能由相邻车代替',t)
                continue
            preferred=preferred or actor
            lead=str(preferred['id'])
        extra_ids.update(set(r.entities)-{lead})
        if lead not in r.entities:
            a.miss('前车原编号未持续存在',t)
            continue
        obj=r.entities[lead]
        v=obj['speed']
        if last is not None and abs(v-last)>1.e-8:
            sign=1 if v>last else -1
            if not changes or changes[-1]['sign']!=sign:changes.append(dict(ms=t,sign=sign))
            if not v and last>0:stops.append(dict(ms=t))
            if v>0 and not last and stops:stops[-1]['resume']=t
        last=v
        if r.linked(lead):
            _mark(a,'lead_received_ms',t)
            if q in ('Q22.2','Q22.7','Q22.18','Q22.19','Q22.20') or (
                    q=='Q22.21' and not p.get('phase') and not p.get('target_gap_m') and not p.get('behind_lead_gap_m')):
                a.start(t,'前车原编号实收')
        if r.planned:
            intention=r.lp.get('intent')
            stage=r.lp.get('pass','NONE')
            if stage!='NONE' and (not stages or stages[-1]['stage']!=stage):
                stages.append(dict(ms=t,stage=stage,reason=r.lp.get('reason')))
            if stage!='NONE' or r.lp.get('scores'):evaluated=True
            if intention=='FOLLOW' and r.lp.get('target')==lead and r.ack:follow.append(t)
            if r.lp.get('target') in extra_ids and r.ack:new_target=True
            if not _variable_case(a) and (r.lp.get('target')==lead or r.stopping or intention in ('AVOID','OVERTAKE')):
                a.response(r,'对应动态目标 LP 决策和 C1 接受')
        if curves:
            true=r.world.get('s04',{})
            if true.get('station_m',-100)>p['radius_m']*pi/2:_mark(a,'leader_curve_out_ms',t)
            continue
        tail,head,l,h=span(r.body,origin,yaw)
        low,high,cl,ch=span(box(obj),origin,yaw)
        lateral=h>1.5+1e-9 or l<-1.5-1e-9
        if lateral:
            max_side=max(max_side,h,-l)
            if not ever_out:
                a.result['bypass_ms']=t
                ever_out=True
            if not r.fresh and p.get('borrow'):a.safety_gap('跨线缺当拍借道许可证据',t)
            elif not p.get('borrow') or (h>1.5 and not r.ld.get('left')) or (
                    l<-1.5 and not r.ld.get('right')):
                a.bad('实车外廓越过无有效借道权的车道边界',t)
            if r.lp.get('intent')=='OVERTAKE' and not (p.get('overtake') and r.ld.get('overtake')):
                a.bad('借道不等于允许超车',t)
            if p.get('occupy_opposite') and not (r.scene.get('road_policy') or {}).get('occupy_opposite'):
                a.bad('占用对向缺专项许可',t)
            if tail>high:_mark(a,'passed_ms',t)
        elif current is True:
            a.result['returned_ms']=t
            legal.append(dict(ms=t,ahead=tail>high,behind=head<low))
        current=lateral
        if q=='Q22.22':
            if cl<1.5 and ch>-1.5:_mark(a,'overlap_ms',t)
            a.events['final_lateral_m']=(cl+ch)/2
    a.events.update(leader=lead,secondary=sorted(extra_ids),speed_changes=changes,leader_stops=stops,
                    follow_samples=len(follow),pass_stages=stages,returns=legal,peak_outer_m=max_side)
    if lead is None:a.absent('未出现脚本前车')
    if 'lead_received_ms' not in a.events:a.miss('前车同编号输入与 LD 未关联')
    if not any(r.v>.05 for r in a.frames):a.fail('未观测到主车实际运动')
    if current:a.fail('观察结束时未完成整车回归')
    if any(not x['ahead'] and not x['behind'] for x in legal):a.safety_gap('回归时未核实前后纵向净距')
    if q in ('Q22.2','Q22.3','Q22.4','Q22.5','Q22.6','Q22.7'):
        if not follow:a.fail('未核实同目标跟随与控制实收')
        if a.stops:a.miss('跟车期间出现持续停稳，需复核停因')
        if q=='Q22.7':
            if 'leader_curve_out_ms' not in a.events:a.absent('未覆盖前车弯道驶出')
            a.miss('须核实弯前、弯中、弯后双方分段跟随及弧长净距')
        else:
            expected={'Q22.2':[],'Q22.3':[-1],'Q22.4':[-1],'Q22.5':[1],'Q22.6':[1,-1]*3}
            if [c['sign'] for c in changes]!=expected[q]:a.absent('实测前车速度变化序列不完整')
            if _variable_case(a):
                _variable_follow(a)
                return
            for i,change in enumerate(changes):
                until=changes[i+1]['ms'] if i+1<len(changes) else a.end+STEP
                response=next((r for r in a.frames if change['ms']<=r.t<until and r.ack and r.planned
                             and r.f.get('acceleration',0.)*change['sign']>0),None)
                if not response:a.fail('前车变速后缺少对应方向实测响应',change['ms'])
                else:
                    change['response_ms']=response.t
                    a.start(change['ms'],'前车实际变速')
                    a.response(response,'主车同向速度响应和控制接受')
    elif q in ('Q22.9','Q22.10','Q22.11','Q22.12','Q22.13','Q22.14'):
        if len(stops)!=p.get('cycles_count',1):a.absent('前车实际停车周期不符')
        restored=[]
        for s in stops:
            t=s['ms']
            a.start(t,'实测前车停车')
            entry=next((r for r in a.frames if r.t>=t and r.stopping and r.linked(lead)),None)
            if entry:a.response(entry,'跟停制动实收')
            u=s.get('resume')
            if q in ('Q22.9','Q22.14'):
                if u is not None:a.absent('持续占道前车意外恢复',u)
                if not ever_out and not any(x['confirmed']>=t and 'resume' not in x for x in a.stops):
                    a.fail('持续阻塞未核实跟停保持',t)
                if q=='Q22.14' and not ever_out and not any(
                        r.lp.get('block') and r.ack for r in a.frames if r.t>=t):
                    a.miss('故障停驶车阻塞报告未核实',t)
            else:
                if not u:a.absent('前车未按周期起步',t)
                restored.append(_restart(a,u,'前车恢复'))
        if a.result['recovery']:a.result['recovered']=bool(restored and all(restored))
        if q=='Q22.12' and 'permission_interval_s' in p:
            from .verdict_traffic_business import traffic
            traffic(a,True)
        if q in ('Q22.12','Q22.13','Q22.14'):
            a.miss('尚未绑定本组实测停因、路权和完整等待或绕行证据，不能沿用一般跟停结论')
    elif q=='Q22.22':
        if 'out_back_m' in p:
            if 'overlap_ms' in a.events:a.fail('邻车摆动实际侵入本车道')
            if follow or a.stops:a.fail('未侵入的邻车引发跟随或停车')
        elif 'at_m' in p:
            if not (new_target and follow):a.miss('前车切出后缺新旧目标连续交接')
        elif 'overlap_ms' not in a.events:a.absent('未实测邻车切入')
        elif not any(r.t>=a.events['overlap_ms'] and r.ack and (
                r.stopping or r.lp.get('target')==lead) for r in a.frames):a.fail('切入后未核实有效响应')
    else:
        if not evaluated:a.miss('未取得超车候选和冲突评估依据')
        if q=='Q22.15' and a.trigger.get('traffic',{}).get('projection',{}).get('lead_restarted_ms') is None:
            a.absent('指定相位后前车未实际重新起步')
        if q in ('Q22.19','Q22.20','Q22.21') and any(k in p for k in (
                'oncoming_mps','rear_gap_m','ahead_mps','behind_lead_gap_m')):
            if not extra_ids:a.absent('额外冲突车辆没有实际投放')
            if not any(r.linked(key) for r in a.frames for key in extra_ids):a.miss('额外冲突车辆没有可关联输入')
        if ever_out and not stages:a.safety_gap('实际借道后缺超车阶段与中止或完成记录')


def _bound_sequence(a):
    from .sequence_follow import selected
    return selected(a.case)


def motion(a):
    t=a.trigger.get('trigger_ms')
    from .restart_bound import selected as restart_selected
    if restart_selected(a.case) or a.q=='Q22.15':
        from .restart_report import assess
        assess(a)
        return
    if t is not None and not _variable_case(a):
        if t in a.by_ms:a.start(t,'S 世界事件实际触发')
        else:a.miss('触发时刻不属于本次完成帧')
    if a.cat=='S03':narrow(a)
    elif a.q in ('Q22.7','Q22.9','Q22.10','Q22.11') and _bound_sequence(a):
        from .sequence_report import assess
        assess(a)
    elif a.q in ('Q22.12','Q22.13'):
        from .queue_window import selected as queue_selected
        if queue_selected(a.case):
            from .queue_report import assess
            assess(a)
        else:
            traffic_motion(a)
    elif a.q=='Q22.14':
        from .drive_channel import selected as drive_selected
        if drive_selected(a.case):
            from .drive_report import assess
            assess(a)
        else:
            traffic_motion(a)
    elif a.q=='Q22.23':crossing(a)
    elif a.q=='Q22.24':probe(a)
    elif a.q=='Q22.25':junction(a)
    else:traffic_motion(a)
