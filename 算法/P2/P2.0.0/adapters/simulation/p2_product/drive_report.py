"""Q22.14 evidence, with independent authority, motion and contact checks."""
from .scenarios import STEP
from .drive_channel import LEAD,SLOTS
from .drive_window import audit, applied_pair
from .drive_clearance import stationary_obstruction


def _observed(a):
    """Keep directly observed danger even when a later record is unparseable."""
    allowed=a.p.get('borrow') is True
    intake=None
    coverage=bool(a.frames and a.frames[0].t==0)
    sustained=SLOTS.get(a.case.get('slot'))==2272
    for r in a.frames:
        if r.lp.get('intent')=='OVERTAKE':
            a.bad('禁止超车时出现超车规划',r.t)
        if r.lp.get('intent')=='AVOID' and not allowed:
            a.bad('禁借区规划绕行',r.t)
        if not allowed and r.ld.get('left') is True:
            a.bad('禁借区放开左借权限',r.t)
        if any(y<398.5 or y>404.5 for _,y in r.body):
            a.bad('实测车身越出可用道路',r.t)
        outside=any(y>401.5 for _,y in r.body)
        if outside or r.lp.get('intent')=='AVOID':
            if r.fresh and r.ld.get('left') is False:
                a.bad('当拍 LD 明确禁借时选择左绕或越线',r.t)
            elif not r.fresh or r.ld.get('left') is not True:
                a.miss('绕行时缺新鲜的当拍 LD 左借实收',r.t)
            if sustained:
                blocked=stationary_obstruction(r.f,r.t)
                if blocked is True:
                    a.bad('实测两车静止封闭同一截面时选择绕行或越线',r.t)
                elif blocked is None:
                    a.miss('绕行时缺同拍侧车占用实测',r.t)
        if outside and not allowed:
            a.bad('禁借时整车外廓已越线',r.t)
        if outside and intake is None:
            if coverage and r.t:
                a.bad('实收同一前车故障前已经借道',r.t)
            else:
                a.miss('已见实测借道，但缺此前连续停因接收记录',r.t)
        if r.f.get('collision') is True or r.f.get('road_contact') is not None:
            a.bad('实测碰撞或接触路界',r.t)
        if type(r.f.get('clearance')) in (int,float) and r.f['clearance']<.1:
            a.bad('实测净距小于 0.1 米',r.t)
        elif type(r.f.get('swept_clearance_lower_m')) in (int,float) and r.f['swept_clearance_lower_m']<.1:
            a.miss('区间扫掠净距下界不足以证明安全',r.t)
        read=r.product.get('actor_drive')
        if not isinstance(read,dict):
            read={}
        coverage=bool(coverage and type(read.get('at_ms')) is int and read['at_ms']==r.t
                      and read.get('state') in ('absent','pending','connected','open')
                      and read.get('mapped') is (read['state']=='open')
                      and (not read['mapped'] or (read.get('target')==str(LEAD) and r.fresh and r.planned)))
        if (intake is None and r.lp.get('target')==str(LEAD) and r.fresh and r.planned
               and read.get('mapped') is True and read.get('target')==str(LEAD)
               and f'lead_stop:{LEAD}:disabled' in r.lp.get('diagnostics',[])):
            intake=r.t


def _wait(a,p,used):
    """Report only measured motion and the applied command, never a new brake onset by inference."""
    zero=next((r for r in a.frames if r.t>=p['stop_ms'] and r.v==0),None)
    confirmed=next((r for r in a.frames if zero and r.t>=zero.t and r.v==0 and r.ack
                    and r.control['receipt']['stopped'] and r.d['trajectory']['behavior']=='stop'),None)
    progress=next((r for r in a.frames if confirmed and r.t>=confirmed.t
                   and r.product['feedback']['progress']=='following_stop'),None)
    request=next((r for r in a.frames if r.t>=used and r.stopping and r.planned
                  and r.lp.get('target')==str(LEAD) and r.linked(LEAD)),None)
    def applied_after(row):
        nxt=a.by_ms.get(row.t+STEP) if row and row.ack else None
        return nxt if nxt and applied_pair(row.f,nxt.f) else None
    applied=applied_after(request)
    measured=next((r for r in a.frames if applied and r.t>=applied.t
                   and a.by_ms[r.t-STEP].stopping and applied_after(a.by_ms[r.t-STEP]) is r
                   and r.f['acceleration']<0<=a.by_ms[r.t-STEP].f['acceleration']
                   and r.v<a.by_ms[r.t-STEP].v),None)
    at=lambda r:None if r is None else r.t
    a.events['stationary']=dict(accepted_brake_ms=at(request),applied_brake_ms=at(applied),
            new_deceleration_ms=at(measured),zero_ms=at(zero),c1_stop_ms=at(confirmed),business_stop_ms=at(progress))
    earlier=a.by_ms.get(used-STEP)
    a.events['stationary']['already_decelerating']=bool(earlier and earlier.f['acceleration']<0)
    at_use=a.by_ms[used]
    acted=applied_after(at_use)
    if (at_use.fresh and at_use.planned and at_use.ack and at_use.linked(LEAD)
            and at_use.lp['scores'] and acted):
        a.response(at_use,'同目标故障绕行候选被拒，回退轨迹获 C1 接受且下一拍施加')
    if not applied:
        a.miss('故障实收后未核实同一前车的制动及下一拍施加',used)
    if not confirmed or not progress:
        a.miss('缺实测零速、持续停稳与业务跟停反馈',used)
    for r in a.frames:
        if zero and r.t>=zero.t:
            a.hold(r,'仍无可执行绕行方案')
            if r.v>0 or r.x!=zero.x or r.y!=zero.y or r.control['target_speed']>0:
                a.bad('停稳等待后无已核实的绕行计划却已驱动或位移',r.t)
                break


def assess(a):
    _observed(a)
    frames=[r.f for r in a.frames]
    def preserve(code,t):
        labels={'reentry_before_clear':'车尾未留足间隙就开始回归',
                'return_before_clear':'整车回归时车尾净距不足',
                'outside_road':'车身越过道路边界',
                'speed_outside_range':'实测速度超出场景限速'}
        a.bad('全车几何复核 · '+labels.get(code,code),t)
    if not a.permits or not a.trigger:
        from .drive_clearance import audit as geometry
        for issue in geometry(a.case,frames,inspect_prefix=True)['violations']:
            preserve(issue['code'],issue['ms'])
        a.safety_gap('故障执行、借道或独立实收台账缺失')
        return
    p=audit(a.case,frames,a.outcome,a.trigger,a.permits,on_violation=preserve)
    g=p['geometry']
    group=SLOTS[a.case['slot']]
    used=p['planner_used_ms']
    a.events.update(timed_follow=p,leader=p['leader'],lead_received_ms=p['lead_received_ms'],
                    follow_samples=p['follow_samples'],distance_trigger_ms=p['distance_trigger_ms'],
                    leader_stops=[dict(ms=p['stop_ms'],resume=None)])
    a.start(p['actuation_ms'],'同一辆前车实测停驶且牵引触点实际断开')
    plan=p['first_avoid_plan']
    if plan:
        row=a.by_ms[plan['plan_ms']]
        next_row=a.by_ms.get(row.t+STEP)
        if row.ack and row.fresh and row.planned and next_row and applied_pair(row.f,next_row.f):
            a.response(row,'故障实收后左绕计划由当拍 C1 接受')
        if not plan['predicted_clearance_confirmed'] or not plan['complete_return']:
            a.safety_gap('首条绕行计划缺整段预测净距或完整回归证据',row.t)
        if group in (2269,2272):
            a.bad('禁借或相邻车道持续占用时选择绕行',row.t)
        if group==2275 and not plan['side_observed']:
            a.miss('相邻车道曾占用，首个绕行计划缺同拍动态目标',row.t)
        if group in (2266,2275):
            a.result['bypass']=bool(plan['predicted_clearance_confirmed'] and plan['complete_return'])
        if not g['bypass_observed']:
            a.miss('已有绕行规划，未核实实际越过故障车并成功回归',row.t)
    else:
        _wait(a,p,used)
        if group in (2266,2275):
            a.miss('当前候选入口或整段空间受限，不能从停车推断自主绕行与回归能力',used)
    if g['departure_ms'] is not None:
        if group in (2269,2272):
            a.bad('禁借或相邻车道持续占用时实测借道',g['departure_ms'])
        if g['bypass_geometry_clear'] is not True:
            a.safety_gap('借道后未核实整车越过、连续扫掠与稳定回归',g['departure_ms'])
        a.result.update(bypass_ms=g['departure_ms'],returned_ms=g['stable_return_ms'])
    if group==2269 and not p['rejection_counts'].get('sealed_downstream'):
        a.miss('未实收完整禁借条件下的通道阻塞报告',used)
    if group in (2272,2275):
        if p['occupied_side_conflict_ms'] is None:
            a.miss('实测侧车静止占用期间缺同拍左绕候选与该侧车的扫掠冲突证据',used)
        if group==2275:
            changed=g['side_section_clear_ms']
            if changed is None:
                a.miss('侧车首动后未见完整区间让开',g['side_start_ms'])
            elif not any(r.t>=changed and r.fresh and r.planned and r.ack and
                    r.lp.get('target')==str(LEAD) and r.lp.get('scores') and
                    f'lead_stop:{LEAD}:disabled' in r.lp.get('diagnostics',[]) for r in a.frames):
                a.miss('侧车让开后未核实同目标、路权和候选重评',changed)
