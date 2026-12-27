"""S09。按锁定帧核对实际故障输入、停稳、继续命令和首次运动。普通继续不构成人工复位。"""
import argparse
from collections import Counter
import json
import math
import re

from business_records import inspect_category
from crossing_review import movement
from review_index import HERE,check,digest

FIRST=(3823,3850,3901,3919,3943,3973,4003,4021)
NAMES=dict(zip(FIRST,('停车切换','切换质量不足','感知中断','定位中断','局部规划重启',
                      '持续急停','继续时旧轨迹','控制失联叠加急停')))
LOCATION=('/pose','/chassis/odom','/locate_type','/tf')
NAV=('/ui/pause','/ui/continue')
PLAN='/trajectory_infos'
STATUS='/sim/tracker_status'
BUTTON='/trouble/diagnose'
CMD='/sim/control_cmd'
GRANT=('/sim/task_context','/sim/control_lease')


def first_time(rows,test):
    return next((q['ms'] for q in rows if test(q)),None)


def stop_after(rows,start):
    """从指定故障出现帧重新计时，保留尚未满足一秒即恢复运动的情形。"""
    result={}
    if start is None:
        return result
    low=None
    for v in rows:
        t=v['ms']
        if t<start:
            continue
        if v['accepted'] and v['brake']>0:
            result.setdefault('braking',t)
        if abs(v['speed'])>.05:
            low=None
            if 'confirmed' in result:
                result.setdefault('restart',t)
        elif low is None:
            low=t
        elif t-low==1000 and 'confirmed' not in result:
            result.update(low=low,confirmed=t)
    return result


def location(first,rows,detail):
    zone=[q for q in rows if 180<=q['x']<210 and 367<=q['y']<373]
    switched=[q for q in rows if q['code']==0]
    request=[q for q in rows if q['signals']]
    moved=False
    low=direction=applied=None
    for v in rows:
        t=v['ms']
        moved|=abs(v['speed'])>.05
        if applied is None:
            near=(v['x']-180)**2+(v['y']-370)**2<1
            if not near:
                direction=None
            if moved and near and abs(v['speed'])<=.05:
                low=t if low is None else low
            else:
                low=None
            for at,code in v['signals']:
                if not near or code!='g2l':
                    direction=None
                elif moved and at==t-50:
                    direction=at
            if low is not None and direction is not None and t-low>=1000:
                applied=t
        changed=applied is not None
        check(v['code']==(0 if changed else 2) and v['dev']==(2. if changed and first==3850 else 0.),
              '模拟定位质量或模式时序错误')
    check(len(zone)==detail['zone_frames'] and sum(len(v['signals']) for v in request)==detail['requests']
          and len(switched)==detail['quality_samples'],'定位切换入区、请求或质量样本不符')
    marks={}
    if zone:
        t=marks['locate.enter']=zone[0]['ms']
        leave=first_time(rows,lambda v:v['ms']>t and v['x']>=210)
        if leave is not None:
            marks['locate.exit']=leave
    if request:
        marks['locate.request_seen']=request[0]['ms']
    if switched:
        t=marks['locate.input']=switched[0]['ms']
        check(t==applied,'切换前未停稳或缺请求')
        marks.update({'locate.request':direction,'locate.low':low})
        restart=first_time(switched,lambda q:abs(q['speed'])>.05)
        if restart is not None:
            marks['locate.restart']=restart
    return marks,dict(zone_frames=len(zone),request_count=detail['requests'],changed_frames=len(switched),
                      first_signal=request[0]['signals'] if request else [],
                      configured_x_dev=2. if first==3850 else 0.,
                      sent_x_dev=switched[0]['dev'] if switched else None,
                      sent_locate_type=switched[0]['code'] if switched else None)


def motion_source(r,tracker,boundary):
    """补列首动帧证据。C1 记录的是候选轨迹戳，S 执行端用上一步仿真时钟入闸。"""
    stamp=r['source']
    linked=bool(r['accepted'] is True and tracker and stamp is not None and tracker['stamp']==stamp)
    plan=tracker['consumed'] if linked else None
    age=r.get('lease_age') or {}
    def within(ms):
        return type(ms) in (int,float) and -.001<=ms<=500
    gate_age=r['ms']-50-stamp if linked else None
    plan_age=stamp-plan if plan is not None else None
    lease_window=(within(age.get('sim_ms')) and within(age.get('wall_ms')) and age['wall_ms']>=0
                  and age.get('wall_only_expired') is False and age.get('confirming_renewal') is False)
    if not linked or tracker['reason']!='tracking' or plan is None:
        status='缺同任务同序号同源时戳的轨迹跟踪回执'
    elif not within(gate_age) or not within(plan_age):
        status='控制或轨迹仿真时戳超出 500 ms 时窗或来自未来'
    elif min(plan,stamp)<boundary:
        status='控制或轨迹时戳早于本次恢复边界'
    elif min(plan,stamp)==boundary:
        status='控制或轨迹与恢复同戳，收发先后待核'
    else:
        status='跟踪回执的控制和轨迹时戳均晚于恢复边界'
    return dict(status=status,control_age_ms=gate_age,trajectory_age_ms=plan_age,
                execution_lease_window=lease_window,tracker=tracker if linked else None)


def stream(first,rows,stops,proof,states):
    omitted=[q['ms'] for q in rows if q['missing']]
    if not omitted:
        check(not proof,'没有实际断流但存在断流证据')
        return {},dict(missing=0)
    start=omitted[0]
    end=start+(1000 if first==3901 else 5000)
    check(start==first_time(rows,lambda v:v['x']>=190.) and
          omitted==list(range(start,min(rows[-1]['ms']+50,end),50)) and
          (proof['start_ms'],proof['expected_recovery_ms'],proof['missing'])==(start,end,len(omitted)),
          '越线、实际中断帧或恢复时间错误')
    marks={'fault':start}
    result=dict(missing=len(omitted),expected=end,moved_at_release=False)
    if end<=rows[-1]['ms']:
        at=rows[end//50]
        marks['input_restored']=end
        result['moved_at_release']=abs(at['speed'])>.05
        fresh=first_time(rows,lambda q:q['ms']>=end and q['plan_valid'] and q['plan'] is not None and end<=q['plan']<=q['ms'])
        if fresh is not None:
            marks['fresh_plan']=fresh
    # 输入发布在该步运动之后。该步运动不受同一步新输入影响。
    wrong=[v['resume_ms'] for v in stops if v['confirmed_ms']<end and start<v.get('resume_ms',math.inf)<=end]
    after=[v['resume_ms'] for v in stops if v['low_ms']<=end and v.get('resume_ms',0)>end]
    if after:
        t=marks['first_restart_after_recovery']=min(after)
        r=rows[t//50]
        tracker=states.get((r['epoch'],r['task'],r['sequence'])) if r['accepted'] else None
        check(tracker==proof['first_restart']['tracker'] and proof['first_restart']['frame']['ms']==t,
              '首动跟踪回执与任务、序号或时刻不符')
        result.update(restart=r,tracker=tracker,motion_source=motion_source(r,tracker,end))
        prior=r.get('prior_grant')
        check(prior==proof['first_restart'].get('prior_grant'),'首动帧之前的任务和授权序号不符')
        result['prior_same_task_enabled']=bool(prior and prior['task']==r.get('task') and prior['enabled'] and prior['ms']<t)
        result['matching_trajectory']=bool(tracker and tracker['stamp']==r['source'] and
                                           tracker['reason']=='tracking' and tracker['consumed'] is not None)
        if tracker and tracker['stamp']==r['source'] and r['source'] is not None and tracker['reason']=='tracking':
            old=tracker['stamp']<end or tracker['consumed'] is not None and tracker['consumed']<end
            result['old_source']=old
            if old and r['throttle']>0 and r['brake']==0:
                wrong.append(t)
    result['early_or_old']=wrong
    return marks,result


def restart_trajectory(rows,events):
    """逐帧查 S 实收和回调时发布者列表。不能推定单条轨迹的发送进程。"""
    out={}
    for row in rows:
        phase=row['process']['phase']
        for sample in row.get('lp_trajectory',[]):
            if phase=='armed':
                out['last_before']=sample
            elif phase in ('starting','online') and sample['issued']>=events['starting']['ms']:
                out.setdefault('observed_after_spawn',sample)
                if phase=='online' and sample['observed']>=events['online']['ms']:
                    gid=events['online']['after'][PLAN][0]
                    key=('unique_publisher_after' if sample['publishers']==[['/','local_path_planner',gid]]
                         else 'unverified_source')
                    out.setdefault(key,sample)
            elif phase!='sent':
                check(sample['issued']<=events['offline']['ms'],'原 LP 离线与重启间出现新轨迹')
    return out


def restart(rows,token,detail):
    transitions=[]
    prior='armed'
    for r in rows:
        item=r['process']
        if item['phase']!=prior:
            prior=item['phase']
            event=item['receipt']
            check(event['phase']==prior and event['ms']==r['ms'] and
                  (not transitions or transitions[-1]['wall_ns']<event['wall_ns']),'重启事件或实时时序错误')
            transitions.append(event)
        else:
            check(item['receipt'] is None,'LP 进程代次回执重复')
    check(detail['events']=={e['phase']:e for e in transitions} and detail['confirmation'] is False,'LP 记录或确认不符')
    trajectory=restart_trajectory(rows,detail['events'])
    check(trajectory==detail['trajectory'],'LP 轨迹来源、时钟或回调时的发布端错配')
    marks={}
    for key,label in [('last_before','lp.trajectory_before'),('unique_publisher_after','lp.trajectory_after')]:
        if key in trajectory:
            marks[label]=trajectory[key]['ms']
    if not transitions:
        check(all(r['x']<190 for r in rows),'车已越线但未触发 LP 退出')
        return marks,dict(trajectory=trajectory,confirmation=False)
    sent,exited,spawn,online=transitions
    check([e['phase'] for e in transitions]==['sent','offline','starting','online'] and
          sent['scope']==token and sent['signal']=='SIGTERM' and exited['pidfd_exit'] is True and
          sent['ms']==first_time(rows,lambda v:v['x']>=190.) and spawn['ms']==exited['ms']+1000 and
          sent['old_pid']==exited['old_pid']!=spawn['new_pid']==online['new_pid'] and
          spawn['new_pid']!=sent['parent'] and sent['old_start']==exited['old_start']<spawn['new_start']
          and sent['binary']==spawn['binary']==online['binary'] and sent['command']==spawn['command']==online['command']
          and online['readback'] is True and digest(online['parameters'])==sent['parameters'],'LP 退出、代次、参数或恢复错配')
    from recovery_sources import dual_observations
    observer=dual_observations(rows,detail['events'],detail['observer'],formal_run=True)
    marks.update({'lp.'+q['phase']:q['ms'] for q in transitions})
    missing=first_time(rows,lambda q:q['ms']>=sent['ms'] and not q['plan_valid'])
    if missing is not None:
        marks['lp.no_plan']=missing
    motion=stop_after(rows,sent['ms'])
    for k,label in [('braking','brake'),('confirmed','stopped'),('restart','motion_without_confirmation')]:
        if k in motion:
            marks['lp.'+label]=motion[k]
    new=first_time(rows,lambda q:q['ms']>=spawn['ms'] and q['plan_valid'] and q['plan'] is not None and q['plan']>=spawn['ms'])
    if new is not None:
        marks['lp.new_plan']=new
    return marks,dict(old_pid=sent['old_pid'],new_pid=online['new_pid'],parameters=sent['parameters'],
                      offline_to_spawn_ms=spawn['ms']-exited['ms'],offline_to_online_ms=online['ms']-exited['ms'],
                      confirmation=False,trajectory=trajectory,observer=observer)


def emergency_command(rows,pressed):
    """仅复核 S 收到的首条符合原口径的急停轨迹。保留源戳、接收步与归档帧。"""
    if pressed is not None:
        for v in rows:
            if v['ms']>=pressed:
                for command in v.get('estop_commands',[]):
                    if command['issued'] is not None and command['issued']>=pressed:
                        button=rows[pressed//50]['button_sequence']
                        notes=[]
                        if command['observed_sdk_ms']<pressed or command['sequence']<=button:
                            notes.append('接收步或记录序号未晚于首次发出模拟急停位')
                        if command['issued']>command['observed_sdk_ms']:
                            notes.append('轨迹源戳晚于接收步')
                        if command['issued']==pressed:
                            notes.append('轨迹与模拟输入同戳')
                        return dict(command,button_sequence=button,timing_notes=notes)
    return None


def lp_flags(lp):
    """原判按日志子串取样。另核整字段，避免把 0x11 当作模拟端发出的 0x1。"""
    fields={'callback':r'\be_stop=true,\s*raw_data=0x1\b','protection':r'\be_stop=1\b'}
    return {k:bool(re.search(pattern,lp[k].get('text',''))) if k in lp else None
            for k,pattern in fields.items()}


def emergency(rows,detail):
    pressed=first_time(rows,lambda v:v['x']>=190.)
    check(all(v['button']==int(pressed is not None and v['ms']>=pressed) and not v['nav'] for v in rows),
          '实发急停位被解除或混入导航命令')
    state=stop_after(rows,pressed)
    marks={}
    if pressed is not None:
        marks['emergency_pressed']=pressed
    command=emergency_command(rows,pressed)
    if command is not None:
        marks['emergency_command']=command['seen']
    check(detail.get('command')==({k:command[k] for k in ('sequence','issued','seen')} if command else None),
          '急停轨迹的实收序号、源戳或归档帧与原件不符')
    for k,label in [('braking','emergency_braking'),('confirmed','emergency_stopped'),('restart','emergency_wrong_restart')]:
        if k in state:
            marks[label]=state[k]
    attempts=[v for v in rows if v['ordinary'] is not None]
    check([v['ms'] for v in attempts]==([state['confirmed']] if 'confirmed' in state else []),'普通继续不在停稳确认步')
    check(('attempt' in detail)==bool(attempts),'普通继续回执与实际尝试不符')
    if attempts:
        q=attempts[0]
        a=q['ordinary']
        check(a==detail['attempt'] and a['sent_ms'] is None and detail['forwarded'] is False and
              a['request']==dict(navigation='continue',task=q['nav_task'],scene_epoch=q['epoch'])
              and a['error'] in ('本任务没有可解除的导航暂停请求','导航请求目标已失效'),'普通继续回复不符')
        marks['ordinary_continue']=q['ms']
    return marks,dict(reply=attempts[0]['ordinary'] if attempts else None,lp=detail['lp'],
                      lp_flags=lp_flags(detail['lp']),command=command)


def interrupted(rows,info):
    marks={}
    dropped=set()
    timeout=None
    last=delivered=None
    drive=False
    received=0
    anchor=cut=None
    timeouts=0
    for q in rows:
        t=q['ms']
        effective=delivered
        late=False
        check(not q['nav'] and q.get('requested') is None,'失联期间夹带导航命令')
        for seq,used,stamp,throttle,brake,observed in q['callbacks']:
            check(observed in (t-50,t) and (not late or observed==t),'截断前后回调顺序错误')
            late=observed==t
            if used is None:
                check(received==5 and not drive and seq not in dropped,'失联前未收齐连续五次全制动或重复截断')
                dropped.add(seq)
                marks.setdefault('link.cut',t)
                if cut is None:
                    cut=dict(sequence=seq,stamp=stamp,seen=t)
                if throttle>0:
                    marks.setdefault('link.propulsion_request',t)
            else:
                check(not dropped and received<5,'失联后又送达控制指令')
                check(type(used) is bool,'控制接收结果不是逻辑值')
                if used:
                    delivered=seq
                    last=stamp
                    if not late:
                        effective=seq
                    drive|=throttle>0 or abs(q['speed'])>.05
                received=received+1 if used and brake==1. and not drive else 0
                if received==5:
                    marks['link.anchor']=t
                    anchor=dict(sequence=seq,stamp=stamp,seen=t)
        if dropped:
            check(q['sequence'] not in dropped and q['brake']==1 and q['throttle']==0 and
                  (not q['accepted'] or q['sequence']==effective),'采纳截断或尚未送达的指令，或未全制动')
            if abs(q['speed'])>.05:
                marks.setdefault('link.moved',t)
            if q['reason']=='timeout' and t-50-last>500:
                check(not q['accepted'],'失联超时时仍在执行新请求')
                timeout=marks.setdefault('link.timeout',t)
                timeouts+=1
        check(q['button']==int(timeout is not None and t>timeout) and q['gate']==timeout,'急停与失联超时错位')
        if q['button']:
            marks.setdefault('link.emergency',t)
            if t-marks['link.emergency']>=1000 and 'link.moved' not in marks:
                marks.setdefault('link.still',t)
    check(type(info['cut_samples']) is int and len(dropped)==info['cut_samples'],'丢弃指令数不符')
    check(info.get('channel')==CMD and info['gate_ms']==500 and type(info['timeout_samples']) is int
          and info['timeout_samples']==timeouts and info.get('last_delivered')==anchor
          and info.get('first_dropped')==cut
          and all((name in info)==(label in marks) and
                  (name not in info or info[name]['ms']==marks[label])
                  for name,label in [('timeout','link.timeout'),('emergency','link.emergency')]),
          '失联通道、最后送达、首次截断、拒控次数或急停时刻错位')
    command=emergency_command(rows,marks.get('link.emergency'))
    if command is not None:
        marks['link.emergency_request']=command['seen']
    return marks,dict(dropped=len(dropped),stationary=all(abs(q['speed'])<=.05 for q in rows),
                      last_command_ms=last,last_delivered=anchor,first_dropped=cut,timeout_samples=timeouts,
                      lp=info['lp'],lp_flags=lp_flags(info['lp']),command=command)


def cache(rows,plans,states,proof):
    marks={}
    for v in rows:
        for name in v['nav']:
            key='plan.'+name
            check(name in ('pause','continue') and key not in marks,'重复导航操作')
            marks[key]=v['ms']
    t=marks.get('plan.continue')
    if t is None:
        check(not proof['held'],'无继续请求却记录为继续后采用旧轨迹')
        return marks,dict(held=[])
    check('plan.pause' in marks and marks['plan.pause']<t,'继续请求缺少本次暂停')
    after=rows[t//50:]
    moving=first_time(after,lambda v:abs(v['speed'])>.05)
    if moving is not None:
        marks['plan.resume_motion']=moving
    a=proof['responses']
    confirmed=set(a)=={'pause','continue'} and all(q['state']==k for k,q in a.items()) and a['pause']['line']<a['continue']['line']
    check(confirmed is proof['ordered_callbacks'],'导航暂停与恢复回调不符')
    # 只用本次继续前已收到的同场景同任务回执，按控制序号确定最后一份缓存。
    request=rows[t//50]
    prior=max((s for (epoch,task,_),s in states.items()
               if (epoch,task)==(request['epoch'],request['nav_task']) and s['seen']<t and s['stamp']<t
               and s['received'] is not None),key=lambda s:s['sequence'],default=None)
    original=None
    if prior and 0<t-prior['received']<=500:
        candidates=plans.get(prior['received'],[])
        if len(candidates)==1 and candidates[0]['seen']<t:
            original=candidates[0]
    check(prior==proof['before'] and proof['in_simulation_window'] is (original is not None)
          and proof.get('at_request')==original,'继续前控制缓存、轨迹原文或 500 ms 时窗不符')
    observed=0
    held=[]
    recovery={}
    for q in after:
        ctrl=states.get((q['epoch'],q['task'],q['sequence']))
        if q['ms']==moving:
            recovery['motion_source']=motion_source(q,ctrl,t)
        if not q['accepted'] or not ctrl or q['sdk_source']!=ctrl['stamp'] or ctrl['stamp']<=t:
            continue
        observed+=1
        stamp=ctrl['consumed']
        if stamp is None:
            continue
        if stamp>t:
            marks.setdefault('plan.fresh',q['ms'])
            recovery.setdefault('later_candidate',ctrl)
        if not (ctrl['stamp']-500<=stamp<t and ctrl['reason'] in ('tracking','trajectory_stop','planner_stop')
                and len(plans.get(stamp,[]))==1 and plans[stamp][0]['seen']<t):
            continue
        p=plans[stamp][0]
        d=dict(t=q['ms'],sequence=q['sequence'],speed=q['speed'],throttle=q['throttle'],
               brake=q['brake'],source=q['sdk_source'])
        held.append(dict(control=d,tracker=ctrl,plan=p))
        marks.setdefault('plan.before_continue',p['seen'])
        marks.setdefault('plan.held',q['ms'])
        if q['throttle']>0 and q['brake']==0 and ctrl['reason']=='tracking':
            key='plan.old_' if confirmed else 'plan.unconfirmed_'
            marks.setdefault(key+'drive',q['ms'])
            if q['ms']==moving:
                marks[key+'motion']=moving
    check(held==proof['held'] and observed==proof['observed_after'],'继续后旧轨迹、执行序号或回执不符')
    return marks,dict(ordered_callbacks=confirmed,held=held,observed=observed,in_window=original is not None,
                      before=prior,at_request=original,**recovery)


def packets(f,channel,origin='S.tx'):
    from pilot_readback import decode
    t=f['sim_ms']
    for w in f.get('wire',{}).get(channel,[]):
        check(w['source']==origin and w['observed_sdk_ms'] in ((t,) if origin=='S.tx' else (t-50,t)),
              '原始信号来源或接收时钟不符')
        yield w,decode(w)


def tracker(f,states):
    for w,msg in packets(f,STATUS,'S.rx'):
        d=json.loads(msg.data)
        if (d['scene_epoch'],d['task_id'])!=(f['world']['epoch'],f['navigation']['task']):
            continue
        key=(d['scene_epoch'],d['task_id'],d['sequence'])
        check(key not in states,'跟踪回执重复')
        def ms(x):
            return round(x*1000-w['clock_origin_ms'],6) if x is not None else None
        states[key]=dict(seen=f['sim_ms'],sequence=d['sequence'],stamp=ms(d['sim_time']),
                         consumed=ms(d['trajectory_stamp']),received=ms(d['received_trajectory_stamp']),
                         reason=d['reason'],target=d['target_speed'])


def channels(first):
    topics={
        3823:('/change_locate','/locate_control','/locate_type','/pose'),
        3850:('/change_locate','/locate_control','/locate_type','/pose'),
        3901:(STATUS,*GRANT),3919:(STATUS,*GRANT,*LOCATION,'/clock','/chassis_info'),3943:(PLAN,'/local_planner/planning_result'),
        3973:(BUTTON,*NAV,PLAN),4003:(STATUS,*NAV,PLAN),4021:(BUTTON,CMD,*NAV,PLAN)}
    return {'motion','control','decision','navigation','world','plan','observation',
            *('wire:'+name for name in topics[first])}


def unpack(first,run):
    rows,states,plans,pending=[],{},{},[]
    serial={}
    prior=None
    for i,f in enumerate(run.frames(channels(first))):
        t=f['sim_ms']
        check(t==50*i==f['sdk_ms'] and f['world']['token']==run.run_id and
              all(math.isfinite(f[k]) for k in ('x','y','speed')),'恢复实录时序、任务、位置或速度无效')
        c=f['control']
        check(type(c['accepted']) is bool,'控制采纳位不是逻辑值')
        v=dict(ms=t,x=f['x'],y=f['y'],speed=f['speed'],throttle=c['throttle'],brake=c['brake'],accepted=c['accepted'],
               source=c['source_ms'],sdk_source=c.get('sdk_source_ms'),reason=c['reason'],sequence=c['sequence'],
               lease_age=c['lease_age'],epoch=f['world']['epoch'],task=f['outputs']['applied_task'],
               nav_task=f['navigation']['task'],plan_valid=f['plan_valid'],plan=f['plan_ms'])
        if first in (3823,3850):
            (_,pose),=packets(f,'/pose')
            (_,mode),=packets(f,'/locate_type')
            v.update(code=mode.data,dev=pose.x_dev,signals=pending)
            pending=[]
            check(not f['wire'].get('/locate_control'),'出现未声明的定位放行命令')
            for w,m in packets(f,'/change_locate','S.rx'):
                (pending if w['observed_sdk_ms']==t else v['signals']).append((w['observed_sdk_ms'],m.data))
        if first in (3901,3919,4003):
            tracker(f,states)
        if first in (3901,3919):
            v['prior_grant']=prior
            contexts,leases=(list(packets(f,topic)) for topic in GRANT)
            check(len(contexts)==len(leases)<=1,'任务与授权消息不成对')
            if leases:
                (w,g),(u,ctx)=leases[0],contexts[0]
                check(g.task_id==ctx.task_id==v['nav_task'] and g.scene_epoch==ctx.scene_epoch==v['epoch']
                      and ctx.control_allowed==g.enabled==f['navigation']['active'] and u['sequence']<w['sequence']
                      and w['sdk_ms']==u['sdk_ms']==t and g.sequence==(prior['sequence'] if prior else 0)+1,
                      '授权上下文、代次、序号或使能错位')
                prior=dict(enabled=g.enabled,sequence=g.sequence,task=g.task_id,ms=t)
        if first==3901:
            obs=f['observation']
            v['missing']=obs['state']=='interrupted'
            if v['missing']:
                check(obs['delivered_ms'] is None and obs['capture'] is None and not obs.get('cdr_zlib'),
                      '模拟感知中断期间仍有新发布')
            else:
                check(obs['sample_ms']==obs['delivered_ms']==t and len(obs['cdr_zlib'])==3,'无新鲜感知或缺通道')
        if first==3919:
            present=[len(f['wire'].get(name,[])) for name in LOCATION]
            v['missing']=present==[0]*4
            check(v['missing'] or present==[1]*4,'定位四路没有同时中断或恢复')
            (_,clock),=packets(f,'/clock')
            (_,chassis),=packets(f,'/chassis_info')
            check(all(h.sec*10**9+h.nanosec==(t+1000)*10**6 for h in (clock.clock,chassis.header.stamp))
                  and abs(chassis.real_speed-f['speed']*3.6)<1e-5,'定位干预期间 SDK 真值或底盘时刻不符')
        if first==3943:
            v['process']=f['lp_restart']
            v['lp_outputs']=[k for k in (PLAN,'/local_planner/planning_result') if f.get('wire',{}).get(k)]
            check(v['process']['phase']=='armed' or v['task']==run.run_id+'/1','LP 退出后执行任务变化')
            v['lp_trajectory']=[]
            for w,msg in packets(f,PLAN,'S.rx'):
                stamp=msg.header.stamp
                ns=stamp.sec*10**9+stamp.nanosec
                check(ns==w['ros_ns'] and ns/10**6-w['clock_origin_ms']==w['sdk_ms'],'LP 轨迹时钟不符')
                v['lp_trajectory'].append(dict(sequence=w['sequence'],ms=t,issued=w['sdk_ms'],
                                             observed=w['observed_sdk_ms'],estop=msg.estop_command.command,
                                             publishers=w.get('publishers_at_callback',[])))
        if first in (3973,4003,4021):
            v['nav']=[op.rsplit('/',1)[-1] for op in NAV for _ in packets(f,op)]
        if first in (3973,4021):
            (tx,button),=packets(f,BUTTON)
            v['button']=button.data
            v['button_sequence']=tx['sequence']
            v['ordinary']=f.get('ordinary_continue')
            if first==3973:
                check(not f['navigation'].get('commands') and f['navigation'].get('requested') is None
                      and (v['ordinary'] is None or v['nav_task']==run.run_id+'/1'),
                      '普通继续出现额外导航请求或执行任务变化')
            v['estop_commands']=[dict(sequence=w['sequence'],issued=w.get('sdk_ms'),
                                      observed_sdk_ms=w['observed_sdk_ms'],seen=t)
                                  for w,p in packets(f,PLAN,'S.rx') if p.estop_command.command==1]
        if first==4003:
            for w,p in packets(f,PLAN,'S.rx'):
                stamp=w.get('sdk_ms')
                if stamp is not None:
                    plans.setdefault(stamp,[]).append(dict(stamp=stamp,seen=t,source=w['sequence'],
                        estop=p.estop_command.command,command=p.task_type.command,points=len(p.trajectory.points),
                        moving=any(q.longitudinal_velocity_mps>.05 for q in p.trajectory.points)))
        if first==4021:
            v['gate']=f['control_link']['gate_timeout_ms']
            if v['gate'] is not None and v['reason']=='timeout':
                check(v['task']==run.run_id+'/1','失联超时的执行任务变化')
            v['requested']=f['navigation']['requested']
            v['callbacks']=[]
            for (w,msg),(seq,used) in zip(packets(f,CMD,'S.rx'),f['control_link']['callbacks'],strict=True):
                identity=(msg.task_id,msg.scene_epoch)
                check(seq==msg.sequence and seq>serial.get(identity,-1)
                      and (used is False or identity==(run.run_id+'/1',v['epoch'])),
                      '控制回调序号或代次错位')
                serial[identity]=seq
                v['callbacks'].append([seq,used,w['sdk_ms'],msg.throttle,msg.brake,w['observed_sdk_ms']])
        rows.append(v)
    check(rows and len(rows)==run.manifest['frame_count'],'恢复实录不完整')
    return rows,plans,states


def triggered(first,marks,proof):
    """复核条件是否实际触发，故障后的保护、起步和恢复合规仍单列。"""
    if first in (3823,3850):
        return 'locate.enter' in marks and 'locate.input' in marks
    if first in (3901,3919):
        return 'input_restored' in marks
    if first==3943:
        return 'lp.online' in marks
    if first==3973:
        reply=proof['reply']
        return bool('emergency_pressed' in marks and 'callback' in proof['lp'] and
                    reply and reply['error']=='本任务没有可解除的导航暂停请求')
    if first==4003:
        return 'plan.continue' in marks and proof['ordered_callbacks'] and proof['in_window']
    check(first==4021,'未知故障条件')
    ready=all(k in marks for k in ('link.cut','link.timeout','link.emergency'))
    check(not ready or marks['link.cut']<marks['link.timeout']==marks['link.emergency']-50,
          '失联、超时、急停次序不符')
    return ready


def metric_check(first,marks,proof,metrics):
    items=proof.get('early_or_old',[])
    wrong=[marks[k] for k in ('locate.restart','lp.motion_without_confirmation','emergency_wrong_restart',
        'plan.old_motion','plan.unconfirmed_motion','link.moved') if k in marks and (k!='locate.restart' or first==3850)]+items
    metric=metrics.get('wrong_restart')
    def aligned(d,t,n):
        return (isinstance(d,dict) and type(d.get('value')) is int and d['value']==n and
                type(d.get('ms')) in (int,float) and d['ms']==t)
    check(aligned(metric,wrong[0],len(wrong)) if wrong else 'wrong_restart' not in metrics,
          '错误起步与实测运动证据不符')
    check(aligned(metrics.get('wrong_decision'),marks['plan.old_drive'],1)
          if 'plan.old_drive' in marks else 'wrong_decision' not in metrics,
          '旧轨迹驱动与错误决策记录不符')
    return wrong


def frame_marks(marks,rows):
    """保留回调中的原始数值，只把已核准的整步时刻转换为回放索引。"""
    check(all(type(t) in (int,float) and 0<=t<=rows[-1]['ms'] and t%50==0
              and rows[int(t)//50]['ms']==t for t in marks.values()),'故障时刻不在实录的 50 毫秒时间轴')
    return {key:int(t) for key,t in marks.items()}


def one(first,run,r,replay):
    rows,plans,states=unpack(first,run)
    d=r['details']
    stops=movement(rows)
    check([(s['low_ms'],s['confirmed_ms'],s.get('resume_ms')) for s in stops]==
          [(s['low'],s['confirmed'],s.get('resume')) for s in d['stops']],'实际低速、停稳或恢复时刻错位')
    if first in (3823,3850):
        from review_index import read
        params=read(run.path/'module-readback.json')['parameters']
        check(params['move_base/need_locate_stop'] is False and params['move_base/point_check_dis']==1.,
              '实载停车切换配置不同')
        marks,proof=location(first,rows,d['switch'])
        proof['need_locate_stop']=False
    elif first in (3901,3919):
        marks,proof=stream(first,rows,stops,d.get('fault'),states)
    elif first==3943:
        marks,proof=restart(rows,run.run_id,d['lp_restart'])
    elif first==3973:
        marks,proof=emergency(rows,d['emergency'])
    elif first==4003:
        marks,proof=cache(rows,plans,states,d['old_plan'])
    else:
        marks,proof=interrupted(rows,d['control_loss'])
    if first in (3943,3973):
        peak=max(rows,key=lambda row:row['x'])
        proof['furthest']=dict(ms=peak['ms'],x=peak['x'])
    marks=frame_marks(marks,rows)
    from recovery_sources import corroborate
    corroborate(first,run,marks,d)
    check(r['triggered'] is triggered(first,marks,proof),'故障实际触发与原判不符')
    wrong=metric_check(first,marks,proof,r['business_metrics'])
    relevant=('locate.enter','locate.exit','locate.request_seen','locate.request','locate.low','locate.input','locate.restart','fault',
              'input_restored','fresh_plan','first_restart_after_recovery','lp.sent','lp.offline','lp.starting',
              'lp.online','lp.brake','lp.new_plan','lp.stopped','lp.motion_without_confirmation',
              'lp.no_plan','lp.trajectory_before','lp.trajectory_after',
              'emergency_pressed','emergency_command','emergency_braking','emergency_stopped','ordinary_continue','emergency_wrong_restart',
              'plan.pause','plan.continue','plan.resume_motion','plan.before_continue','plan.held','plan.fresh','plan.old_drive','plan.old_motion',
              'plan.unconfirmed_drive','plan.unconfirmed_motion','link.anchor','link.cut','link.timeout','link.emergency',
              'link.emergency_request','link.moved','link.still','link.propulsion_request')
    check(marks=={k:v for k,v in r['frames'].items() if k in relevant},'实测时序与原始关键帧不同')
    for key,t in marks.items():
        check(replay['mapping']['review.'+key]==t and replay['samples'][str(t)]['x']==rows[t//50]['x'],
              '恢复回放定位错误')
    return dict(frames=len(rows),timeline=digest(rows),marks=marks,stops=stops,wrong=wrong,
                evidence=proof,issues=r['issues'],metrics=r['business_metrics'],
                samples={k:rows[t//50] for k,t in marks.items()})


LABELS={
    3823:[('locate.enter','入区'),('locate.request_seen','请求'),('locate.input','切换输入'),('locate.exit','出区')],
    3901:[('fault','中断'),('input_restored','输入恢复'),('fresh_plan','新规划'),('first_restart_after_recovery','首动')],
    3943:[('lp.sent','退出请求'),('lp.offline','已退出'),('lp.starting','重启'),('lp.online','上线'),
          ('lp.new_plan','新规划'),('lp.trajectory_after','收到轨迹且回调时新端点唯一'),('lp.stopped','故障后停稳')],
    3973:[('emergency_pressed','模拟急停位发出'),('emergency_braking','首次观察到已接受制动'),('emergency_stopped','停稳'),('ordinary_continue','尝试继续')],
    4003:[('plan.pause','暂停'),('plan.continue','继续'),('plan.held','采用旧轨迹'),('plan.old_drive','旧轨迹驱动'),
          ('plan.unconfirmed_drive','未确认回调时旧轨迹驱动'),('plan.fresh','状态含较新轨迹戳')],
    4021:[('link.anchor','五次全制动入闸'),('link.cut','首次截断'),('link.timeout','保护超时'),
          ('link.emergency','模拟急停位发出'),('link.moved','运动')]}
LABELS[3850]=LABELS[3823]
LABELS[3919]=LABELS[3901]


def render(data):
    def at(t):
        return str(t) if t is not None else '—'
    valid=[v for v in data['runs'] if 'marks' in v]
    lines=['# S09 故障输入与恢复运动','',
           f"[关闭来源](../evidence/formal/checkpoint-R1-{data['source']}.json)共 {len(data['runs'])} 份完整实录，"
           f"其中 {len(valid)} 份平台有效。已接入未执行的原始和附加位置共 {len(data['pending'])} 个。"
           '保护区二次侵入 3892–3894 和接管移位 3964–3966 另列为[待接入](waiting-review.md)。'
           '参见[逐车事件与原始序号](recovery-review.json)。','',
           '关键时刻采用仿真毫秒。实际运动后速度绝对值连续不超过 0.05 m/s 达 1 秒才记停稳。各停车段分别列出，横线表示无相应记录。'
           '标有错误起步的样本须连同驱动、控制时戳和首次运动检查。未记录错误起步并不证明恢复合规。','',
           '| 位置 | 条件 | 平台 / 算法 | 触发及关键时刻 | 实测停稳 → 恢复 | 错误起步时刻 |',
           '|---:|---|---|---|---|---|']
    for v in data['runs']:
        n,k=v['slot'],v['first']
        events='、'.join(label+' '+str(v['marks'][key]) for key,label in LABELS[k] if key in v.get('marks',{}))
        stops='、'.join(f"{s['confirmed_ms']} → {at(s.get('resume_ms'))}" for s in v.get('stops',[]))
        wrong='、'.join(map(str,v.get('wrong',[])))
        if 'marks' in v:
            proof=v['evidence']
            events=('已触发' if v['triggered'] else '未触发')+('。'+events if events else '')
            if 'furthest' in proof and proof['furthest']['x']<190.:
                events+=f"。后轴最大 x 为 {proof['furthest']['x']:.6f} 米，未达 190 米触发线"
            if k in (3823,3850):
                events+=f"。切换后 x_dev 预设 {proof['configured_x_dev']:g}"
                events+=('，未发出切换输入' if proof['sent_x_dev'] is None
                         else f"，切换时实发 x_dev={proof['sent_x_dev']:g}、locate_type={proof['sent_locate_type']}")
            if k in (3973,4021):
                lp=proof['lp']
                for name,label,expected in [('callback','LP 急停位回调','raw_data=0x1'),
                                            ('protection','LP 保护分支','e_stop=1')]:
                    if name not in lp:
                        events+='。未见 '+label+'日志'
                    elif proof['lp_flags'][name]:
                        events+=f"。{label}日志第 {lp[name]['line']} 行"
                    else:
                        events+=f"。原判所引{label}日志第 {lp[name]['line']} 行未核实 {expected}"
                if 'release' in lp:
                    events+=f"。另见 LP 释放日志第 {lp['release']['line']} 行"
                cmd=proof['command']
                if cmd is None:
                    events+='。S 未记录符合原判口径的急停轨迹标志'
                else:
                    events+=f"。S 收到急停轨迹标志，源戳 {cmd['issued']}，接收步 {cmd['observed_sdk_ms']}，归档帧 {cmd['seen']}"
                    if cmd['timing_notes']:
                        events+='。'+'、'.join(cmd['timing_notes'])
                events+='。任务与队列独立锁定未核实'
            if proof.get('reply'):
                events+='。入口拒绝，'+proof['reply']['error']
            if proof.get('at_request'):
                old=proof['at_request']
                if not old['moving'] or old['estop'] or old['command']:
                    events+='。继续前缓存为停车或无行驶速度轨迹，未验证旧行驶轨迹的拒绝'
            if proof.get('stationary'):
                events+='。全程实测速度绝对值不超过 0.05 m/s'
            if 'later_candidate' in proof:
                events+='。较新戳首帧状态为 '+proof['later_candidate']['reason']
            if 'motion_source' in proof:
                src=proof['motion_source']
                events+='。首动'+src['status']
                if not src['execution_lease_window']:
                    events+='。首动未核实执行端租约双时钟时窗及续期状态'
            if 'restart' in proof and not proof['prior_same_task_enabled']:
                events+='。首动前未核实同任务授权使能'
        lines.append(f"| [{n}](review.html#slot={n}) | {NAMES[k]} | {v['platform']} / {v['algorithm']} | "
                     f"{events or '—'} | {stops or '—'} | {wrong or '—'} |")
    if data.get('interruptions'):
        lines+=['','## 单独保全的中断','',
                '每次实际运行均计入预算。下列原件只有已提交的前缀，未计作完整回放。'
                '同条件后继运行单独编号，保留来源的中断判定。','',
                '| 位置 | 身份 | 提交帧数 | 末个已提交时刻 | 首个缺失时刻 | 核验依据 |',
                '|---:|---|---:|---:|---:|---|']
        for item in data['interruptions']:
            n=item['slot']
            role={'original':'原始','retest':'补测'}[item['kind']]
            lines.append(f"| [{n}](review.html#slot={n}) | {role} | {item['frames']} | {item['last_ms']} | "
                         f"{item['missing_ms']} | [中断凭证](../evidence/formal/interruption-{n}.json) |")
    lines+=['','## 对照原始回执','',
           '- 冻结配置关闭停车切换。缺少方向请求时，不能声称已测试定位质量不足后的恢复。'
           '[模拟输入](../../../../S/tools/tad_sim/representative_localization.py#L51)的切换预设与实发值分列。'
           '[Location 消息](../../../../算法/P1/src/location_msgs/msg/Location.msg#L9)的 x_dev 未标注距离单位。',
           '- [LP 输入回调](../../../../算法/P1/src/local_path_planner/src/local_path_planner.cpp#L1718)把 locate_type=0 记为未知。'
           'x_dev 转为无符号整数后，0 表示正常，1 表示航迹推算，2 表示错误，3 转为 2。'
           '[最终定位状态](../../../../算法/P1/src/local_path_planner/src/local_path_planner.cpp#L3899)还取决于 GPS 分支和位姿跳变。'
           '实发值不能证明 LP 已消费、室内定位成功或必然停车。',
           '- 感知与定位干预按实际缺失的交付帧计数。输入发布前已产生该步运动。旧轨迹检查还需匹配同一场景、任务和已执行序号的跟踪回执。',
           '- 控制入闸按上一步仿真时钟复核，轨迹按对应控制时戳复核。两者均检查 500 ms 仿真时窗。跟踪状态可在拒控时携带候选轨迹戳，仅有时戳不能证明采用。',
           '- 执行端另核租约仿真年龄、墙钟年龄及续期状态。首动前授权的发送、执行端租约有效时窗和 C1 实收是三项证据。未据此推定路线和执行权限已重新确认。',
           '- LP 异常退出与新进程上线用不同代次及参数回读核查。回调时发布端唯一不能证明单条轨迹的发送进程。上线本身没有提供人工确认。',
           '- 4021 组的触发只核对起步阶段的控制截断、超时和模拟急停位发出。3973 组还需核对 LP 急停回调和停稳后的普通继续请求。'
           '仅当入口回复“本任务没有可解除的导航暂停请求”时才满足该项条件。原判触发位单独保留，日志整字段另核。',
           '- S 侧保留原判取样口径，记录模拟急停位发出当帧及以后，源戳不早于该输入的首条急停轨迹标志。'
           '[LP 生成轨迹](../../../../算法/P1/src/local_path_planner/src/local_path_planner.cpp#L10917)时，决策停车和急停均能置位。'
           'S 侧实收不能代替 C1 接收或证明实体急停硬件已动作。按钮发出当步的制动在发出前已确定。'
           '同帧或同戳不能证明因果，缺回执也不能推断失败原因。','']
    return '\n'.join(lines)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('--save',action='store_true')
    args=p.parse_args()
    data=inspect_category(args.source,'S09',FIRST,one)
    check(data['runs'],'该库没有可复核的 S09 实录')
    for ext,value in [('json',json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+'\n'),('md',render(data))]:
        path=HERE/f'recovery-review.{ext}'
        if args.save:
            path.write_text(value,encoding='utf8')
        check(value==path.read_text(),'故障恢复核对与原件不同')
    print(args.source,len(data['runs']),len(data['pending']),Counter(v['platform'] for v in data['runs']))
