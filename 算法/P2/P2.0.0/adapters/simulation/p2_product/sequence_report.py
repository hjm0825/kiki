"""Measured Q22.7 / Q22.9–11 findings, separate from the permission to reset."""
from .traffic_window import _TAIL, _near, verify_follow
from .scenarios import STEP


def _curve(a, proof):
    a.start(STEP, '同一弯道前车首次感知并经 LD 接收')
    a.response(a.by_ms[STEP], '对应目标跟车轨迹经 C1 实收')
    a.events['leader_curve_out_ms']=proof['lead_segments'][-1]['start_ms']
    if [s['phase'] for s in proof['ego_segments']]!=['entry','bend','exit']:
        a.absent('未取得主车弯前、弯中和出弯后连续跟车',a.end)
    if not any(r.v>.05 for r in a.frames):
        a.fail('未观测到主车实际运动',a.end)
    if a.stops:
        a.miss('弯道跟车期间持续停稳，需复核停因',a.stops[0]['confirmed'])
    if proof['post_exit_stable_ms'] is None:
        a.miss('出弯后未证实末十秒同速、弧长与轮廓净距稳定',a.end)


def _braking(a, cycle):
    first=cycle['brake_ms']
    until=cycle['restart_ms'] or cycle['until_exclusive_ms']
    before=a.by_ms[first-STEP]
    # Match the first reduction that C1 actually accepted for this leader.
    # A pre-existing brake or speed noise alone is not a new physical onset.
    commands=[a.by_ms[t] for t in range(first,until,STEP)
              if a.by_ms[t].control['target_speed']<before.control['target_speed']
              and a.by_ms[t].stopping and a.by_ms[t].planned and a.by_ms[t].ack]
    response=commands[0] if commands else None
    onset=next((row.t for row in commands if row.t+STEP<until
                and row.f['acceleration']>=0
                and a.by_ms[row.t+STEP].f['control']['source_ms']==row.t
                and a.by_ms[row.t+STEP].f['acceleration']<0 and a.by_ms[row.t+STEP].v<row.v),None)
    cycle.update(preexisting_braking=before.stopping,preexisting_deceleration=before.f['acceleration']<0,
                 first_command_ms=response.t if response else None,applied_brake_source_ms=onset,
                 decision_lag_ms=response.t-first if response else None,
                 measured_brake_ms=onset+STEP if onset is not None else None,
                 measured_lag_ms=onset+STEP-first if onset is not None else None)
    a.start(first,'同目标前车首次实测减速与当拍有效感知')
    if response is None:
        a.miss('前车制动后未证实对应的跟车减速决策及 C1 制动接受',first)
    elif cycle['cycle']==1:
        a.response(response,'对应目标 LP 降速和 C1 制动命令实收')
    if onset is None:
        a.miss('未证实本轮新的实际减速起点，保留既有制动及逐拍速度',first)


def _recovery_tail(a, cycle):
    """Report the post-cruise interval. A drive command alone cannot prove stability."""
    start = cycle['restored_ms']
    end = cycle['until_exclusive_ms']-STEP
    rows = [a.by_ms[t] for t in range(start, end+STEP, STEP)]
    last = rows[-1].f['clearance']
    converged = None
    for row in reversed(rows):
        speed = row.f['objects'][0]['speed']
        if not (row.ack and row.planned and row.lp.get('intent')=='FOLLOW'
                and _near(row.v,speed) and _near(row.control['target_speed'],speed)
                and _near(row.f['clearance'],last)):
            break
        converged = row.t
    duration = end-converged if converged is not None else None
    cycle.update(cruise_observed_ms=end-start,
                 cruise_speed_error_max_mps=max(abs(row.v-row.f['objects'][0]['speed']) for row in rows),
                 cruise_gap_range_m=max(row.f['clearance'] for row in rows)-min(row.f['clearance'] for row in rows),
                 same_speed_duration_ms=duration,
                 stable_since_ms=converged if duration is not None and duration>=_TAIL else None)


def _stops(a, proof):
    a.events['leader_stops']=[]
    a.events['distance_trigger_ms']=proof['distance_trigger_ms']
    rolling=[]
    for cycle in proof['cycles']:
        _braking(a,cycle)
        stop,restart,limit=(cycle[k] for k in ('stop_ms','restart_ms','until_exclusive_ms'))
        event=dict(ms=stop)
        a.events['leader_stops'].append(event)
        last=restart or limit
        rows=[a.by_ms[t] for t in range(stop,last,STEP)]
        held=[r.t for r in rows if r.d['trajectory']['behavior']=='stop']
        confirmed=[r.t for r in rows if r.product['feedback']['progress']=='following_stop']
        first_zero=cycle['ego_zero_ms']
        premature=next((r.t for r in rows if first_zero is not None and r.t>=first_zero
                        and (r.drive or r.control['target_speed']>0)),None)
        cycle.update(hold_ms=held[0] if held else None,hold_samples=len(held),
                     feedback_stop_ms=confirmed[0] if confirmed else None,
                     first_drive_after_zero_ms=premature)
        if cycle['early_motion_ms']:
            a.bad('前车未重新起步，后车从静止恢复运动',cycle['early_motion_ms'][0])
        if premature is not None:
            a.fail('前车静止期间跟停后再次下达驱动或正目标速度',premature)
        if cycle['post_zero_travel_m'] is not None and cycle['post_zero_travel_m']>0:
            a.fail('前车停驶期间，后车精确停住后仍发生位移',first_zero)
        if restart is None:
            if not held or not confirmed or cycle['c1_stop_ms'] is None or cycle['ego_stop_ms'] is None:
                a.fail('持续停驶未核实跟停、保持轨迹与控制停稳',stop)
            elif held[-1]!=a.end or rows[-1].v!=0.:
                a.fail('观察结束前未持续保持停稳',a.end)
            continue
        event['resume']=restart
        # Report an actual restart delay only for a prior measured stop.
        # Moving and decelerating is a separate case, never a zero delay.
        if cycle['ego_at_restart_stopped'] and cycle['ego_at_restart_mps']==0:
            mode='stationary'
        elif cycle['ego_at_restart_accel_mps2']<0:
            mode='decelerating'
        else:
            mode='moving' if cycle['ego_at_restart_mps']>0 else 'unconfirmed'
        cycle['restart_state']=mode
        resumed=next((a.by_ms[t] for t in range(restart+STEP,limit,STEP)
                      if a.by_ms[t].v>.05 and a.by_ms[t-STEP].planned and a.by_ms[t-STEP].drive
                      and a.by_ms[t].f['control']['source_ms']==t-STEP
                      and a.by_ms[t-STEP].control['target_speed']>0
                      and a.by_ms[t].v>a.by_ms[t-STEP].v),None)
        _recovery_tail(a,cycle)
        cycle['recovered_ms']=resumed.t if resumed else None
        rolling.append(resumed is not None)
        a.events.setdefault('recoveries',[]).append(dict(reason='前车实测重新起步',clear_ms=restart,
                                                         actual_ms=cycle['recovered_ms']))
        if mode=='stationary' and (not confirmed or not held):
            a.miss('本轮实测停住，但未取得保持轨迹和跟停反馈',restart)
        if not resumed:
            a.fail('本轮前车恢复行驶后未核实主车有效加速复行',restart)
    if a.result['recovery']:
        if not (rolling and len(rolling)==len(proof['cycles']) and all(rolling)):
            a.result['recovered']=False
        elif proof['cycles'][-1]['stable_since_ms'] is None:
            a.miss('末次复行后没有足够的同速、同目标和净距稳定记录',a.end)
        else:
            a.result['recovered']=True


def assess(a):
    proof=verify_follow(a.case,[r.f for r in a.frames],a.outcome,a.trigger)
    a.events.update(timed_follow=proof,leader=proof['leader'],follow_samples=proof['follow_samples'],
                    lead_received_ms=STEP)
    if proof['kind']=='curve':
        _curve(a,proof)
    else:
        _stops(a,proof)

