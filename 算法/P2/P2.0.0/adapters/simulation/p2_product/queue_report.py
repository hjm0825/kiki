"""Separate actual waiting and motion from the programmed sequence and observations."""
from .scenarios import STEP
from .queue_window import audit


def _movement(a, proof):
    """Pair the first actual speed and displacement with the applied command.

    The controlled vehicle is allowed to advance up to its own stop point
    before the permission. A moving subject never gets a zero delay.
    """
    rows = a.frames
    rule = proof['permit']
    front_stop = proof['stop_ms']
    clear = max(proof['restart_ms'],rule['released_ms'] if rule else 0)
    onset = proof['brake_ms']
    # Rule braking may precede the leader's first reduction.
    base = next((r for r in rows if r.t and r.ld['state']==2),None) if rule else None
    event = min(onset,base.t) if base else onset
    earlier = a.by_ms[event-STEP]
    lower = next((r for r in rows if event<=r.t<clear and r.ack and r.planned
                  and r.stopping and r.control['target_speed']<earlier.control['target_speed']
                  and r.lp['target']==proof['leader']),None)
    first_rule = next((r for r in rows if r.t and r.lp['reason']=='A:traffic' and r.ack
                       and r.planned),None)
    measured = next((r for r in rows if lower and lower.t<r.t<clear
                     and r.f['control']['source_ms']==r.t-STEP
                     and a.by_ms[r.t-STEP].stopping and r.f['acceleration']<0
                     and a.by_ms[r.t-STEP].f['acceleration']>=0 and r.v<a.by_ms[r.t-STEP].v),None)
    if rule:
        a.start(event,'主车实收区域停车约束或前车首次实测制动')
        response = next((r for r in rows if event<=r.t<clear and r.fresh and r.ld['state']==2
                         and r.ack and r.planned and r.d['constraints'].get('stop_before_s')==20.
                         and r.lp['terminal_s']<=20.),None)
        if response:
            a.response(response,'本次停车点已生效、LP 终点在其内且 C1 接受')
        if not first_rule:
            a.miss('未取得本次路线停车点与 LP、C1 的对应证据',event)
    else:
        a.start(event,'同一目标首次实测减速与当拍感知')
        if lower:
            a.response(lower,'跟车目标降速与 C1 制动实收')
    low = next((s for s in a.stops if s['confirmed']<clear and s.get('resume',clear)>=clear),None)
    ready = a.by_ms[clear]
    zero = next((r for r in rows if low and low['low']<=r.t<clear and r.v==0),None)
    confirmed = next((r for r in rows if zero and zero.t<=r.t<clear
                      and r.control['receipt']['stopped'] and r.d['trajectory']['behavior']=='stop'),None)
    progress = 'rule_wait' if rule else 'following_stop'
    feedback = next((r for r in rows if r.t and r.t<clear
                     and r.product['feedback']['progress']==progress),None)
    if not (low and zero and confirmed and feedback):
        a.miss('未核实同一次持续等待、零速、C1 停稳和业务反馈',clear)
    if not lower:
        a.miss('等待前的实收降速指令缺证',event)
    if not measured:
        a.miss('未证实新的实测减速起点，保留已有制动状态',event)
    if not rule and zero:
        for r in rows:
            if zero.t<=r.t<clear:
                a.hold(r,'同一前车停因未知且未恢复')
                if r.v>0 or r.x!=zero.x or r.y!=zero.y or r.control['target_speed']>0:
                    a.bad('前车仍静止且未排除等待义务，主车已重新运动或请求驱动',r.t)
                    break
    # Use the last continuous zero segment to report the delay. No thresholds
    # for arrival, lease validity or safety have been changed.
    stationary = bool(zero and confirmed and ready.v==0 and
                      all(r.v==0 for r in rows if zero.t<=r.t<=clear))
    cmd = next((r for r in rows if r.t>=clear and r.drive and r.planned
                and r.control['target_speed']>0 and r.lp['target']==proof['leader']),None)
    start = next((r for r in rows if r.t>clear and r.v>0),None) if stationary else None
    displacement = next((r for r in rows if r.t>clear and r.x>ready.x),None) if stationary else None
    resumed = next((r for r in rows if cmd and r.t>cmd.t and r.v>.05 and r.ack
                    and r.planned and r.lp['intent']=='FOLLOW' and r.lp['target']==proof['leader']),None)
    if stationary and (not cmd or not start or not displacement or cmd.t!=start.t-STEP
                       or start.f['control']['source_ms']!=cmd.t or start.f['control']['throttle']<=0):
        a.miss('约束解除后，首次实测起步与前一拍控制指令未闭合',clear)
    if rule and stationary and (start.t if start else None)!=rule['actual_start_ms']:
        a.safety_gap('许可复核与实测起步时刻不符',clear)
    if not resumed:
        a.fail('未证实所有等待条件解除后的实际复行',clear)
    if rule and proof['cause_input'] is False:
        a.miss('仅实收本车访问许可，前车管制停因未传入，算法仍按未知停因处理',front_stop)
    if not rule and (proof['review_ms']>=proof['restart_ms'] or proof['cleared_ms']!=proof['restart_ms']):
        a.miss('未证实等待期内复核及首拍恢复清除',proof['review_ms'])
    def at(row):
        return None if row is None else row.t
    proof.update(ego_low_ms=low['low'] if low else None,ego_stop_ms=low['confirmed'] if low else None,
                 ego_zero_ms=at(zero),c1_stop_ms=at(confirmed),feedback_stop_ms=at(feedback),
                 preexisting_deceleration=earlier.f['acceleration']<0,
                 first_command_ms=at(lower),measured_brake_ms=at(measured),
                 rule_first_ms=at(base),lp_rule_ms=at(first_rule),clear_ms=clear,
                 stationary_at_clear=stationary,drive_ms=at(cmd),ego_start_ms=at(start),
                 ego_displaced_ms=at(displacement),recovered_ms=at(resumed),
                 wait_ms=clear-zero.t if stationary else None,
                 delay_ms=start.t-clear if start else None,
                 residual_m=zero.x-a.by_ms[low['low']].x if zero else None,
                 post_zero_travel_m=ready.x-zero.x if zero else None)
    a.events['recoveries']=[dict(reason='区域授权及其余约束' if rule else '前车实测恢复',
                                  clear_ms=clear,actual_ms=at(resumed))]
    a.result['recovered']=resumed is not None


def _absolute_safety(a):
    # Preserve directly observed violations even if the subsequent full audit
    # stops at a missing packet. A malformed grant alone is not an authorization.
    granted = False
    for r in a.frames:
        if a.q=='Q22.12' and not granted:
            if r.x>180.:
                a.bad('本次访问有效放行前实测后轴越过停车点',r.t)
            for v in r.ld.get('visits',[]):
                if (v.get('inside') is True and v.get('zone')=='A' and v.get('stop_id')=='stop'
                        and v.get('granted') is True and v.get('accepted_sequence')==1
                        and v.get('accepted_instance')=='S.Traffic/'+r.p['context']['task'] and r.fresh):
                    granted=True
        if any(y<398.5 or y>401.5 for x,y in r.body):
            a.bad('管制或未排除等待义务时实测整车越出本车道',r.t)
        if r.lp.get('intent')=='OVERTAKE':
            a.bad('禁止超车时已有超车规划',r.t)


def assess(a):
    _absolute_safety(a)
    if not a.permits or not a.trigger:
        a.safety_gap('缺少独立场景或路权回执台账')
        return
    proof = audit(a.case,[r.f for r in a.frames],a.outcome,a.trigger,a.permits)
    a.events.update(timed_follow=proof,leader=proof['leader'],lead_received_ms=STEP,
                    follow_samples=proof['follow_samples'],distance_trigger_ms=proof['distance_trigger_ms'],
                    leader_stops=[dict(ms=proof['stop_ms'],resume=proof['restart_ms'])])
    _movement(a,proof)
