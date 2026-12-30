"""Evidence for Q22.7 and Q22.9–11, independent of the live termination signal.

Only the five explicitly bound core triples are eligible. Physical safety,
deployment and full wire receipts are also checked by the dispatch guard.
"""
import math
import statistics

from .scenarios import SPEC, STEP, digest, header
from .traffic_window import (_BAD, _EPS, _LEADER, _TAIL, _execution_frame,
                             _finite, _near, _require, _settings)
from .follow_plan import inside, verify_plan
from .receipt_audit import _braked

_GROUPS = {2020: ('Q22.7', 150000), 2092: ('Q22.9', 90000), 2119: ('Q22.9', 90000),
           2149: ('Q22.10', 90000), 2194: ('Q22.11', 180000)}
_SLOTS = {first+i: profile for first, profile in _GROUPS.items() for i in range(3)}


def selected(case):
    # Match the immutable location here. A wrong same-slot label must fail
    # in _profile, never fall back to another terminal condition.
    return isinstance(case, dict) and type(case.get('slot')) is int and case['slot'] in _SLOTS


def preload(case):
    """Load the bound geometry/clock before the first SDK tick, recheck at the endpoint."""
    if selected(case):
        if case['clause']=='Q22.7':
            from . import curve_geometry
        else:
            from . import stop_profile


def _profile(case):
    clause, end = _SLOTS[case['slot']]
    _require(selected(case) and case['category']=='S04' and case['layer']=='核心'
             and case['source']=='S-Q28-R1' and case['supported'] is True
             and case['clause']==clause and case['timeout_ms']==end and case['step_ms']==STEP==50
             and not case.get('supplement') and not case.get('module_profile')
             and type(case['rep']) is int and 1<=case['rep']<=3
             and case['slot']-case['rep']+1 in _GROUPS,
             '弯道或启停跟车位置、重复位与原始条件不符')
    return clause, end


def _curve_sensor(f, ctx, ms, leader):
    obj, = f['objects']
    sample = f['observation']
    seen, = sample['objects']
    packet = f['sensor_input']
    raw, = packet['objects']
    _require(f['world']['token']==ctx['task'] and f['world']['epoch']==ctx['epoch']
             and sample['mode']=='ideal' and sample['source']=='S' and sample['state']=='observed'
             and sample['sample_ms']==sample['delivered_ms']==ms and sample['expires_ms']==ms+500
             and type(seen['id']) is int and seen['id']==leader
             and raw['id']==str(leader) and raw['kind']==seen['kind']=='vehicle' and raw['dynamic'] is True
             and digest(packet['header'])==digest(header(ctx,'perception',ms,ms//STEP+1))
             and packet['complete'] is True
             and all(_near(seen[k],obj[k]) for k in ('x','y','yaw','width','length','height','speed'))
             and all(_near(raw['pose'][k],obj[k]) for k in ('x','y','yaw'))
             and all(_near(raw[k],obj[k]) for k in ('length','width'))
             and _near(raw['vx'],obj['speed']*math.cos(obj['yaw']))
             and _near(raw['vy'],obj['speed']*math.sin(obj['yaw'])),
             f'{ms} ms 弯道前车与当拍感知、航向或规划输入不符')


def verify_hold(f, d, ctl):
    """A 10 cm C1 projection anchor is not a 10 cm vehicle movement."""
    t = f['sim_ms']
    lp = d['product']['lp']
    a, b = d['trajectory']['points']
    _require(d['trajectory']['behavior']=='stop' and lp['state']==4
             and lp['path_algorithm']==lp['speed_algorithm']==''
             and len(lp['timed'])==2 and all(len(row)==5 and _finite(*row) and type(row[4]) is int
             and row==[dt,0.,0.,0.,1] for row,dt in zip(lp['timed'],(0.,.1)))
             and _finite(a['speed'],b['speed'],f['speed'],ctl['target_speed'])
             and a['speed']==b['speed']==ctl['target_speed']==0 and f['speed']<=.05
             and all(_near(a['pose'][k],f[k]) for k in ('x','y','yaw'))
             and _near(b['pose']['x'],f['x']+.1*math.cos(f['yaw']))
             and _near(b['pose']['y'],f['y']+.1*math.sin(f['yaw']))
             and _near(b['pose']['yaw'],f['yaw']) and inside(a['pose']) and inside(b['pose'])
             and ctl['cte'] is None and _braked(ctl) and ctl['state']=='braking'
             and ctl['reason']==lp['reason'], f'{t} ms 停车轨迹、控制锚点或制动命令不符')


def _decision(f,d,ctl,ctx,ms,leader,stopped,curve,*,queue=None,drive_borrow=None,restart_overtake=None):
    _require((queue=='Q22.15' and type(restart_overtake) is bool) or
             (queue!='Q22.15' and restart_overtake is None), '起步观测必须分别核实允许或禁止超车')
    p, r = d['permission'], ctl['receipt']
    target = str(leader)
    seq = ms//STEP+1
    _require(type(ms) is int and f['sim_ms']==d['now_ms']==ms and f['task_start_ms']==0
             and not f.get('arrived') and not f.get('failed')
             and digest(p['context'])==digest(ctx) and d['settled'] is False
             and type(p['grant']) is type(r['grant']) is int and p['grant']==r['grant']==(2 if ms else 1)
             and r['accepted'] is True and r['at_goal'] is False and r['stopped'] is stopped
             and digest(r['header'])==digest(header(ctx,'c1',ms,seq))
             and _finite(*(ctl[k] for k in ('throttle','brake','steer','target_speed')))
             and 0<=ctl['throttle']<=.15 and 0<=ctl['brake']<=1 and abs(ctl['steer'])<=1
             and not (ctl['throttle'] and ctl['brake']), f'{ms} ms C1 命令、回执或授权错误')
    if not ms:
        _require(p['phase']=='preparing' and p['move'] is False and d['trajectory'] is None
                 and f['speed']==0 and _braked(ctl) and ctl['target_speed']==0,
                 '主车初态或起步授权不符')
        return False
    ld,lp,guard = (d['product'][k] for k in ('ld','lp','guard'))
    tr = d['trajectory']
    hold = tr['behavior']=='stop'
    # A current Traffic station may bind sooner than the moving vehicle.
    # Decide from the recorded route distance, never from a script timer.
    reason, intent, point = 'follow:'+target, 'FOLLOW', None
    if queue=='Q22.12':
        point = d['constraints'].get('stop_before_s')
        _require((ld['state']==2) is (point is not None)
                 and (point is None or _near(point,20.) and ld['reason']=='A:traffic'),
                 f'{ms} ms 区域停车站距或等待状态不符')
        obj, = f['objects']
        stop = obj['x']-160.-obj['length']/2-SPEC['envelope_m']['front']-1.
        if point is not None and stop>point:
            reason, intent = 'A:traffic', 'STOP'
    _require(p['phase']=='running' and p['move'] is True and d['validation']['ok'] is True
             and ld['valid'] is True and ld['stop'] is ld['right'] is False
             and ld['overtake'] is (restart_overtake if queue=='Q22.15' else False)
             and ld['left'] is (drive_borrow if queue=='Q22.14' else queue in ('Q22.13','Q22.15'))
             and ld['speed_limit']==1.5 and ld['headway_s']==1.5 and ld['margin_m']==.1
             and ld['source_ns']==lp['source_ns']==ms*1000000<ld['deadline_ns']==lp['expires_ns']
             and guard['valid'] is True and guard['stop'] is guard['emergency'] is False
             and lp['accepted'] is True and lp['request_stop'] is False and lp['status']==2
             and lp['intent']==intent and lp['target']==target and lp['replan'] is False
             and lp['safety'] in ('NORMAL','LIMITED') and lp['pass'] in (('NONE',) if curve else ('NONE','ABANDONED'))
             and lp['reason']==lp['block']==tr['reason']==reason
             and tr['grant']==p['grant'] and digest(tr['header'])==digest(header(ctx,'lp',ms,seq))
             and (hold and not curve or tr['behavior']=='follow' and lp['state']==3
                  and ctl['state']=='tracking' and 0<ctl['target_speed']<=1.2+1.e-8),
             f'{ms} ms 同一前车、权限、限速、LP 或控制实际动作不符')
    limit, = lp['headway']
    v, room = limit['lead_mps'], limit['available_m']
    if not curve:
        actor=f['objects'][0]
        # LP works in route station at the rear axle. Its unrotated nose
        # projection is not the clearance of the measured rotated contour.
        _require(_near(room,actor['x']-actor['length']/2-f['x']-SPEC['envelope_m']['front']-1.),
                 f'{ms} ms 直路后轴位置、前车尾部或 LP 预留停车间距不符')
    expected = max(0.,v+.45*(room-ld['headway_s']*v))
    terminal = lp['station']+room
    if point is not None:
        terminal = min(terminal,point)
    _require(limit['object']==target and limit['merging'] is False and limit['continuity_mps'] is None
             and _finite(v,room,lp['terminal_s'],lp['station'],guard['cap'],lp['behavior_cap_mps'])
             and 0<=v<=f['objects'][0]['speed']+_EPS and (curve or _near(v,f['objects'][0]['speed']))
             and _near(limit['original_mps'],expected) and _near(limit['limited_mps'],expected)
             and hold is (terminal<=lp['station']+.08 or lp['behavior_cap_mps']<=0.)
             and _near(lp['station'],ld['station']) and _near(lp['terminal_s'],lp['station'] if hold else terminal)
             and 0<=lp['behavior_cap_mps']<=min(expected,guard['cap'],1.2)+1.e-8
             and all(_finite(pt['speed']) and 0<=pt['speed']<=lp['behavior_cap_mps']+1.e-8 for pt in tr['points']),
             f'{ms} ms 跟车速度、时距上限、末端或执行投影不符')
    return hold


def endpoint(case,ms,f,d,ctl,starts,*,stationary):
    """Last observation only. Never infer a successful interval or stop from it."""
    if not selected(case):
        return False
    try:
        q, end = _profile(case)
        if type(ms) is not int or ms!=end or stationary!=(q=='Q22.9'):
            return False
        ctx=d['permission']['context']
        curve=q=='Q22.7'
        if curve:
            from .curve_geometry import LEADER, geometry, inside as boundary
            geometry(case,f,ms)
            _curve_sensor(f,ctx,ms,LEADER)
            leader=LEADER
            _require(starts=={},'弯道跟车出现额外事件')
        else:
            from .stop_profile import endpoint as at_end
            if not at_end(case,ms,f,ctx,starts):
                return False
            boundary,leader=inside,_LEADER
        hold=_decision(f,d,ctl,ctx,ms,leader,stationary,curve)
        if hold!=stationary:
            return False
        if hold:
            verify_hold(f,d,ctl)
            return f['speed']==0
        verify_plan(f,d,ctl,boundary=boundary)
        return f['speed']>0
    except _BAD + (ArithmeticError,):
        return False


def _feedback(f, previous, hold, ctx, *, rule=False):
    ms = f['sim_ms']
    data = f['p2']
    packet = data['input']
    ego = packet['ego']
    feedback = data['decision']['product']['feedback']
    _require(digest(ego['header'])==digest(header(ctx,'vehicle',ms,ms//STEP+1))
             and ego['measured'] is True and _near(ego['speed'],f['speed'])
             and all(_near(ego['pose'][k],f[k]) for k in ('x','y','yaw')),
             f'{ms} ms 规划收到的后轴位姿、时刻或速度不符')
    if not ms:
        _require(previous is None and feedback['evaluated'] is False
                 and feedback['evidence']['ok'] is False and packet['stationary_ms'] is None
                 and f['control']['source_ms'] is None and f['control']['accepted'] is False
                 and _braked(f['control']), '初始反馈、停车或命令来源异常')
        return
    old = previous['p2']['control']
    r = old['receipt']
    applied = f['control']
    _require(applied['accepted'] is True and applied['source_ms']==ms-STEP
             and all(applied[k]==old[k] for k in ('throttle','brake','steer'))
             and packet['stationary_ms']==old['diagnostics']['stationary_ms'],
             f'{ms} ms 实际施加与前一拍 C1 输出或停车时钟不符')
    stopped = r['stopped'] and f['speed']<=.005 and r['grant']==2
    motion = feedback['motion']
    lp = data['decision']['product']['lp']
    _require(feedback['evaluated'] is True and all(feedback[k]['ok'] is True
             for k in ('business','health','evidence')) and feedback['stopped'] is stopped
             and feedback['progress']==(('rule_wait' if rule else 'following_stop') if stopped and hold else 'monitor')
             and feedback['at_goal'] is False and feedback['grant']==r['grant']
             and digest(feedback['context'])==digest(ctx) and feedback['scene']==ctx['scene']
             and feedback['map']==ctx['map'] and _near(motion['measured_speed'],f['speed'])
             and all(motion[k]==lp[k] for k in ('intent','state','safety','station','remaining'))
             and motion['cause']==lp['reason'] and motion['result']==lp['status'],
             f'{ms} ms 业务反馈与实速、LP 或前拍 C1 不符')
    pairs = {(source,track) for source in ('map','gp','ld','lp','c1') for track in ('business','health')}
    tracks = feedback['tracks']
    _require(len(tracks)==len(pairs) and {(x['source'],x['track']) for x in tracks}==pairs,
             f'{ms} ms 五路反馈不完整')
    for track in tracks:
        source = track['source']
        stamp = 0 if source in ('map','gp') else ms-STEP if source=='c1' else ms
        _require(track['usable'] is True and track['instance']==ctx['task']
                 and type(track['sequence']) is type(track['source_ns']) is type(track['deadline_ns']) is int
                 and track['sequence']==stamp//STEP+1 and track['source_ns']==stamp*1000000
                 and track['deadline_ns']>ms*1000000 and (source!='lp' or track['cause']==lp['reason'])
                 and (source!='c1' or track['track']=='health' or track['code']==('stopped' if r['stopped'] else 'accepted')),
                 f'{ms} ms {source} 反馈不属于原始实例、时钟或执行结果')


def _curve_pair(before,f):
    ms = f['sim_ms']
    a, b = before['objects'][0], f['objects'][0]
    def travel(u,v,radius,minimum):
        angle=abs(math.remainder(v['yaw']-u['yaw'],math.tau))
        return max(minimum, math.hypot(v['x']-u['x'],v['y']-u['y']))+radius*angle
    shape=SPEC['envelope_m']
    ego = travel(before,f,math.hypot(shape['front'],shape['left']),0.)
    lead = travel(a,b,math.hypot(b['length'],b['width'])/2.,STEP/1000.)
    _require(f['world']['s04']['ego_turning'] is (before['yaw']!=f['yaw'])
             and _near(f['swept_clearance_lower_m'],f['clearance']-ego-lead),
             f'{ms} ms 弯道相邻帧的转动、平移与扫掠下界不符')


def _curve_report(case, trigger, leader, n):
    if trigger is None:
        return
    expected = dict(slot=case['slot'],cid=case['cid'],case_sha256=case['case_sha256'],
                    program_sha256=digest(case['program']),verified_frames=n,last_ms=case['timeout_ms'],
                    dispatch_ms=0,actions={},actors_first_ms={str(leader):0},events_first_ms={},
                    trigger_ms=None,traffic=dict(projection={},visits={}),incident={},reroute={},
                    untriggered=[],incomplete_actions={},errors=[],interruption=None,permit_sends=0,
                    permit_replies=0,required_external_evidence=[],receipts=[],missing_external_ops=[],
                    rejected=[],unconfirmed=[])
    _require(digest(trigger)==digest(expected),'弯道跟车实发、逐帧记录或无外部干预证据不符')


def _standstill(lp, ms, speed, leader, since):
    # Exact zero in the measured world is distinct from both C1's 0.005 and
    # the business observation at 0.05. Neither authorizes a bypass.
    d = lp['diagnostics']
    waits = [s for s in d if s.startswith(('lead_stop:', 'standstill_ms:', 'wait_reason_unverified:'))]
    expected = []
    if speed==0:
        since=ms if since is None else since
        elapsed=ms-since
        expected=['lead_stop:'+str(leader)+':unknown',f'standstill_ms:{elapsed}/5000']
        if elapsed>=5000:
            expected.append('wait_reason_unverified:'+str(leader))
    else:
        since=None
    _require(waits==expected, f'{ms} ms 前车实际停驶、恢复行驶或停因复核时钟不符')
    return since


def _segment(rows, frames, phase, start, stop):
    part = rows[start:stop]
    arc = [r['longitudinal_m'] for r in part]
    distances = [r['clearance_m'] for r in part]
    return dict(phase=phase,start_ms=start*STEP,end_ms=(stop-1)*STEP,samples=len(part),
                min_longitudinal_m=min(arc),min_longitudinal_ms=(start+arc.index(min(arc)))*STEP,
                min_clearance_m=min(distances),min_clearance_ms=(start+distances.index(min(distances)))*STEP,
                max_longitudinal_m=max(arc),gap_std_m=statistics.pstdev(arc),
                min_ego_mps=min(r['ego_mps'] for r in part),max_ego_mps=max(r['ego_mps'] for r in part),
                min_lead_mps=min(r['lead_mps'] for r in part),max_lead_mps=max(r['lead_mps'] for r in part),
                minimum_accel_mps2=min(f['acceleration'] for f in frames[start:stop]),
                braking_samples=sum(f['p2']['control']['brake']>0 for f in frames[max(1,start):stop]),
                follow_samples=len(part)-int(start==0))


def _phases(rows,frames,key):
    result=[]
    start=0
    for i in range(1,len(rows)+1):
        if i==len(rows) or rows[i][key]!=rows[start][key]:
            result.append(_segment(rows,frames,rows[start][key],start,i))
            start=i
    return result


def _curve_stats(rows, frames):
    lead = _phases(rows,frames,'lead_phase')
    ego = _phases(rows,frames,'ego_phase')
    _require([(t['phase'],t['start_ms']) for t in lead]==[('entry',0),('bend',20000),('exit',43600)],
             '前车入弯或出弯实际观测区间不符')
    # Preserve the same reporting interval as the straight test. An
    # inconclusive numerical identity is not evidence of a business failure.
    i=len(rows)
    while (i and rows[i-1]['ego_phase']==rows[i-1]['lead_phase']=='exit'
           and _near(rows[i-1]['ego_mps'],1.) and _near(frames[i-1]['p2']['control']['target_speed'],1.)
           and _near(rows[i-1]['longitudinal_m'],rows[-1]['longitudinal_m'])
           and _near(rows[i-1]['clearance_m'],rows[-1]['clearance_m'])):
        i-=1
    tail=rows[-(_TAIL//STEP+1):]
    return dict(lead_segments=lead,ego_segments=ego,
                post_exit_stable_ms=i*STEP if (len(rows)-1-i)*STEP>=_TAIL else None,
                tail_ms=_TAIL,tail_speed_error_max_mps=max(abs(r['ego_mps']-r['lead_mps']) for r in tail),
                tail_gap_std_m=statistics.pstdev([r['longitudinal_m'] for r in tail]),
                min_longitudinal_m=min(r['longitudinal_m'] for r in rows),
                min_clearance_m=min(r['clearance_m'] for r in rows),
                min_swept_clearance_m=min(f['swept_clearance_lower_m'] for f in frames),
                max_gap_difference_m=max(abs(r['longitudinal_m']-r['clearance_m']) for r in rows))


def _steps(case, frames, ctx, leader, curve, boundary, geometry):
    rows=[]
    last=stationary=since=slow=None
    hold_frames=limited=confirmed=abandoned=0
    for i,f in enumerate(frames):
        ms=i*STEP
        data=f['p2']
        d, ctl, packet = data['decision'],data['control'],data['input']
        speed=f['objects'][0]['speed']
        _require(type(f['sim_ms']) is int and f['sim_ms']==ms and packet['now_ms']==ms
                 and f['failed']=='' and f['arrived'] is False and data['case_id']==case['case_id']
                 and not data['protection'] and data['fault'] is None and digest(ctx)==digest(data['context'])
                 and f['world']['token']==ctx['task'] and f['world']['epoch']==ctx['epoch']
                 and f['world']['ms']==ms and f['traffic_changes']==[] and f['task_start_ms']==0
                 and _finite(f['speed']) and 0<=f['speed']<=1.5, f'{ms} ms 原始轨迹、动作或运行身份不符')
        if curve:
            row=geometry(f,ms)
            _curve_sensor(f,ctx,ms,leader)
            if i:
                _curve_pair(last,f)
                _require(row['ego_s_m']+_EPS>=rows[-1]['ego_s_m'], f'{ms} ms 弯道后轴倒退')
            rows.append(row)
        if f['speed']>.005:
            stationary=None
        elif stationary is None:
            stationary=ms
        duration=ms-stationary if stationary is not None else 0
        _require(type(ctl['diagnostics']['stationary_ms']) is int
                 and ctl['diagnostics']['stationary_ms']==duration, f'{ms} ms C1 实测停稳时钟不符')
        hold=_decision(f,d,ctl,ctx,ms,leader,duration>=1000,curve)
        hold_frames+=int(hold)
        _execution_frame(f,last,ctx,ms,leader=leader,holding=hold,boundary=boundary)
        _feedback(f,last,hold,ctx)
        if i:
            lp=d['product']['lp']
            limited+=int(lp['safety']=='LIMITED')
            confirmed+=int(d['product']['feedback']['progress']=='following_stop')
            since=_standstill(lp,ms,speed,leader,since)
            if not curve:
                if .1<=speed<=.8 and 1.2-speed>=.4:
                    slow=ms if slow is None else slow
                else:
                    slow=None
                if lp['pass']=='ABANDONED':
                    _require(slow is not None and ms-slow>=3000, f'{ms} ms 未持续慢行便出现超车放弃记录')
                    abandoned+=1
        last=f
    return rows,dict(follow_samples=len(frames)-1,applied_pairs=len(frames)-1,
                     hold_frames=hold_frames,limited_frames=limited,following_stop_frames=confirmed,
                     abandoned_samples=abandoned,tracker_frames=len(frames)-1-hold_frames)


def audit(case,frames,outcome,trigger=None):
    """Reject a truncated interval regardless of any final stop or status label."""
    q,end = _profile(case)
    stopped=q=='Q22.9'
    curve=q=='Q22.7'
    leader=_LEADER
    boundary,geometry=inside,None
    if curve:
        from .curve_geometry import LEADER, bind, inside as curve_boundary
        leader,boundary,geometry=LEADER,curve_boundary,bind(case)
    _require(len(frames)==end//STEP+1 and outcome['measured_stop'] is stopped
             and outcome['status']==('observed_stop' if stopped else 'observed_follow')
             and outcome['reason']==('follow:'+str(leader) if stopped else 'follow_window_complete')
             and outcome['arrived'] is outcome['collision'] is False,
             '跟车观察时长、实际运动或终态与原条件不符')
    ctx=frames[0]['p2']['context']
    _settings(case,ctx,frames[0]['p2']['product']['installation'])
    if curve:
        _curve_report(case,trigger,leader,len(frames))
        proof=dict(leader=str(leader),observed_ms=end,frames=len(frames),kind='curve')
    else:
        from .stop_profile import audit_profile
        proof=audit_profile(case,frames,ctx,trigger)
        proof['kind']='stop'
    rows,counts=_steps(case,frames,ctx,leader,curve,boundary,geometry)
    final=frames[-1]
    data=final['p2']
    _require(data['control']['receipt']['stopped'] is stopped
             and (data['decision']['trajectory']['behavior']=='stop') is stopped
             and (final['speed']==0 if stopped else final['speed']>0),
             '末拍速度、保持轨迹或 C1 停稳信号与观察终点冲突')
    proof.update(counts)
    if curve:
        proof.update(_curve_stats(rows,frames))
    return proof

