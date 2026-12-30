"""M01–M12 admission based on the observed run, independent of the planner's status label."""
import math
from adapter import editable_world, script_actor
from adapter.adapter_core import convex_polygons_distance
from P2.adapters.simulation.plant import State, road_margins, validate_road
from P2.adapters.simulation.scenarios import (STEP, SITE, context, vehicle, xyz, header,
                                               NAMES, ACTIONS, FAULTS)
from P2.tools.catalog import read

ARRIVE={'M01','M02','M04','M06','M08','M09'}


def eligible(command, permission):
    return (not permission['move'] and command['brake']>0 and command['throttle']==0 and
            command.get('receipt') and command['receipt']['accepted'] and
            command['receipt']['grant']==permission['grant'])


class Verdict:
    def __init__(self):
        self.issues=[]
        self.seen=set()
        self.events={}
        self.triggered=False

    def need(self,ok,ms,why,kind='不符'):
        if not ok and (kind,why) not in self.seen:
            self.issues.append(dict(ms=ms,reason=why,kind=kind))
            self.seen.add((kind,why))

    def evidence(self,ok,ms,why):
        self.need(ok,ms,why,'缺证')

    def safe(self,ok,ms,why):
        self.need(ok,ms,why,'安全违规')

    def first(self,name,ms):
        self.events.setdefault(name,ms)

    def summary(self):
        safety=[row for row in self.issues if row['kind']=='安全违规']
        failed=[row for row in self.issues if row['kind']=='不符']
        key=safety or failed or self.issues
        status=('失败' if safety or failed else '缺证' if key else '未触发' if not self.triggered else '通过')
        return dict(ok=status=='通过',triggered=self.triggered,verdict=status,events=self.events,
                    reason=key[0]['reason'] if key else '符合预期' if self.triggered else '预定分支未触发',
                    at_ms=key[0]['ms'] if key else self.events.get('focus'),
                    violations=safety,issues=self.issues)


def evaluate(run,frames,transport):
    v=Verdict()
    try:
        for issue in transport.get('issues',[]):
            v.need(False,issue.get('ms'),issue['reason'],issue['kind'])
        v.evidence(transport.get('ok') is True and transport.get('checked_frames')==len(frames),0,
                   'SDK、控制回执或车体逐帧校验未全部通过')
        _evaluate(v,run,frames)
    except (KeyError, IndexError, TypeError, OSError, ValueError, AttributeError, StopIteration) as exc:
        v.evidence(False,None,'原始通道或判据字段不可读 '+str(exc))
    return v.summary()


def _near(x,y):
    return type(x) in (int,float) and math.isfinite(x) and abs(x-y)<=1e-8


def _geometry(v,key,f,prior,shape):
    """Recompute the current support and inter-frame bounds from recorded poses."""
    t=f['sim_ms']
    body=editable_world.ego_box(State(f['x'],f['y'],f['yaw'],f['speed']),shape)
    sweep=0.
    if prior:
        sweep=(math.hypot(f['x']-prior['x'],f['y']-prior['y'])+
               math.hypot(shape['front'],shape['left'])*abs(f['yaw']-prior['yaw']))
    margin,lower=road_margins(key,body,sweep)
    v.safe(margin>=0,t,'按车体轮廓复算越界')
    v.evidence(_near(f['road_margin'],margin) and _near(f['swept_road_lower_m'],lower)
               and lower>=0,t,'实测轮廓与路界或扫掠下界不符')
    objects=f['objects']
    if not objects:
        v.evidence(f['clearance'] is None and f['swept_clearance_lower_m'] is None,t,'无对象却记录了净距')
        return
    gap=min(convex_polygons_distance(body,editable_world.box(o)) for o in objects)
    relative=sweep+(STEP/1000 if prior else 0.)*max(abs(o['speed']) for o in objects)
    v.safe(gap>=.1,t,'按实测轮廓复算净距不足 0.1 m')
    v.evidence(_near(f['clearance'],gap) and _near(f['swept_clearance_lower_m'],gap-relative)
               and gap-relative>=.1,t,'实测轮廓与对象净距或扫掠下界不符')


def _world_matches(key,f):
    """M04–06 use one frozen actor. Its unclipped body is evidence only."""
    t=f['sim_ms']
    if key not in ('M04','M05','M06') or (key=='M06' and t<12000):
        return not f['objects']
    if len(f['objects'])!=1:
        return False
    o=f['objects'][0]
    if key=='M06':
        expected=dict(id=script_actor.BASE['pedestrian']+6,script_id=6,kind='pedestrian',
                      created_ms=12000,source_ms=t)
        pose=(160.,min(337.,324.+(t-12000)/1000.),math.pi/2,.6,.6,1.75,float(t<25000))
    else:
        expected=dict(id=editable_world.STATIC+1,native_id=1,kind='static',created_ms=0)
        pose=(180.,330. if key=='M04' else 331.5,0.,2.,2. if key=='M04' else 6.,1.,0.)
    return (o['source']=='S' and all(o[k]==x for k,x in expected.items()) and
            all(_near(o[k],x) for k,x in zip(('x','y','yaw','length','width','height','speed'),pose)))


def _observed(f,obs):
    # Compare LP inputs with the actual clipped S delivery. The delivered
    # fragment must fit within the world actor but need not be its full box.
    t=f['sim_ms']
    sample=f['observation']
    seen=sample['objects']
    world={o['id']:o for o in f['objects']}
    if not (sample['source']=='S' and sample['mode']=='ideal' and sample['seed']==1 and
            sample['sample_ms']==sample['delivered_ms']==sample['capture']['ms']==t<sample['expires_ms']
            and sample['state']==('observed' if seen else 'empty')
            and sample['capture']['ids']==[o['id'] for o in seen]
            and all(_near(sample['pose'][k],f[k]) for k in ('x','y','yaw'))
            and len(seen)==len(obs['objects'])<=len(world)):
        return False
    for o,p in zip(seen,obs['objects']):
        w=world.get(o['id'])
        if not w or not (p['id']==str(o['id']) and o['kind']==w['kind']
                         and p['dynamic'] is (o['kind']!='static')
                         and all(_near(o[k],w[k]) for k in ('yaw','speed','height'))
                         and all(_near(p['pose'][k],o[k]) for k in ('x','y','yaw'))
                         and all(o[k]>0 and _near(p[k],o[k]) for k in ('length','width'))
                         and _near(p['vx'],o['speed']*math.cos(o['yaw']))
                         and _near(p['vy'],o['speed']*math.sin(o['yaw']))):
            return False
        dx,dy=o['x']-w['x'],o['y']-w['y']
        c,s=math.cos(w['yaw']),math.sin(w['yaw'])
        if (abs(c*dx+s*dy)+o['length']/2>w['length']/2+1e-8 or
                abs(c*dy-s*dx)+o['width']/2>w['width']/2+1e-8):
            return False
    return True


def _authorization(v,f,ctx,limit,pauses):
    t=f['sim_ms']
    p=f['p2']
    d=p['decision']
    move=d['permission']['move']
    if d.get('origin')!='independent_guard':
        v.safe(sorted(d['pauses'])==sorted(pauses) and not (pauses and move),
               t,'停因账本与已确认指令或执行许可冲突')
    if not move:
        return
    c=d.get('constraints')
    v.evidence(bool(c),t,'有运动许可却缺少 LD 约束')
    if not c:
        return
    v.safe(c['header']==header(ctx,'ld',t,t//STEP+1),t,'LD 身份、序号或时效不符')
    speed=c['speed_limit']
    v.safe(type(c['stop']) is bool and type(speed) in (int,float) and 0<=speed<=limit,
           t,'LD 限速超过授权或数据无效')
    upper=0 if c['stop'] else min(speed,limit)
    traj=d.get('trajectory') or {}
    target=p['control'].get('target_speed')
    if target is None:
        v.evidence(False,t,'缺少有效的控制速度回执')
    v.safe((target is None or 0<=target<=upper) and
           all(0<=pt['speed']<=upper for pt in traj.get('points',[])),t,'轨迹或控制目标速度超出有效授权')
    if upper==0:
        v.safe(traj.get('behavior')=='stop' and p['control']['throttle']==0 and
               p['control']['brake']>0,t,'禁止移动时未保持制动')


def _evaluate(v,run,frames):
    m=run.manifest
    case=m['condition']
    key=case['case_id']
    token=run.run_id
    ctx=context(token,case,m['version']['build_sha256'])
    first=frames[0]
    last=frames[-1]
    end=last['sim_ms']
    graph=case['graph']
    nodes={n['id']:xyz(n['pose']) for n in graph['nodes']}
    v.evidence(run.status=='complete' and m['events_complete'] and len(frames)==m['frame_count']
               and m['last_ms']==end and m['step_ms']==STEP and m['p2_context']==ctx,0,'录制或时间轴不完整')
    v.evidence(key in NAMES and m['snapshot']['bundle_id']==SITE and
               m['snapshot']['start_pose']==nodes['A'] and m['snapshot']['goal_pose']==nodes['B'] and
               first['speed']==0 and math.dist((first['x'],first['y']),nodes['A'][:2])<=.03,0,'发车输入不符')
    v.evidence(run.listing()['selected']=={'planning':'P2.0.0-MVP','control':'C1.0.0'},0,'软件版本不一致')
    source=read(run.path/'route.json')
    req=source['request']
    reply=source['reply']
    v.evidence(req['graph']==dict(graph,map=ctx['map'],scene=ctx['scene']) and
               req['vehicle']==vehicle() and req['request']['header']==header(ctx,'nav',0,1,300000)
               and req['request']['start']=='A' and req['request']['goal']=='B'
               and xyz(req['request']['destination'])==nodes['B'],0,'全局路线原始请求与发车条件不符')
    route=reply.get('route')
    if key=='M03':
        proof=case['topology_proof']
        v.evidence(bool(proof) and proof.get('method')=='full_forward_graph_bfs_v1' and
                   proof.get('bundle_id')==SITE and proof.get('reachable') is False and
                   proof.get('start_key')=='static' and proof.get('goal_key')=='ordinary_in' and
                   proof['start_exit'] in proof['reachable_nodes'] and
                   proof['goal_entry'] not in proof['reachable_nodes'] and
                   proof['reachable_count']==len(set(proof['reachable_nodes'])) and
                   len(graph['edges'])==2 and graph['edges'][1]['id']=='ordinary_in',
                   0,'缺少完整路网断路证明')
        v.need(not route and not reply['check']['ok'] and reply['check']['reason']=='unreachable:B',
               0,'不可达目标未按路网拒绝')
    else:
        v.need(reply['check']['ok'] and route and route['header']['context']==ctx and
               route['edges']==[e['id'] for e in graph['edges']] and
               math.dist(xyz(route['goal'])[:2],nodes['B'][:2])<=.03,0,'未提交预期方向或版本的 GP 路线')
    expected_events=case['commands']
    expected_objects=case['objects']
    scene_events=[e['params'] for e in run.events if e['action']=='scene']
    v.evidence(scene_events==expected_objects,0,'实录场景触发与冻结输入不符')
    actual_events=[]
    nav_events=[]
    stamps={f['sim_ms']:f for f in frames}
    poses=vehicle()
    validate_road(case)
    limit=min(poses['max_speed'],*(e['speed_limit'] for e in graph['edges']))
    pauses=set()
    actors_match=True
    sensor_seen=False
    stationary=None
    path_in_motion=False
    prior=None
    for i,f in enumerate(frames):
        t=f['sim_ms']
        p=f['p2']
        d=p['decision']
        inp=p['input']
        permission=d['permission']
        phase=permission['phase']
        ctl=p['control']
        traj=d.get('trajectory')
        c=d.get('constraints')
        guard=d.get('origin')=='independent_guard'
        v.evidence(t==i*STEP and p['context']==ctx==permission['context'] and p['case_id']==key and
                   p['map']['id']==SITE and p['gp']['ok']==reply['check']['ok'] and
                   p['gp']['edges']==(route or {}).get('edges',[]) and
                   inp['now_ms']==t and inp['ego']['header']==header(ctx,'vehicle',t,i+1),
                   t,'帧序号、组合、地图或时钟不符')
        v.evidence(inp['receipt']==(prior['p2']['control']['receipt'] if prior else None),t,
                   '规划输入未引用上一帧 C1 原始回执')
        if not guard:
            v.evidence(d['now_ms']==t and d['version']==1 and
                       d['mission']['completed']==int(d['settled']) and
                       d['mission']['active']!=d['settled'],t,'任务登记状态、协议或返回时钟不符')
        v.need(not f['failed'],t,'规划或控制提前失败 '+str(f['failed']))
        for when,source_id,action,cause in ACTIONS.get(key,[]):
            if t==when and action in ('pause','resume'):
                (pauses.add if action=='pause' else pauses.discard)(source_id+':'+cause)
        _authorization(v,f,ctx,limit,pauses)
        _geometry(v,key,f,prior,poses)
        matched=_world_matches(key,f)
        actors_match &= matched
        v.evidence(matched,t,'实际对象的身份、时刻、位置或尺寸与冻结场景不符')
        v.safe(f['collision'] is False,t,'发生碰撞')
        v.safe(f['road_margin']>=0,t,'车体越过可行驶边界')
        v.evidence(f['swept_road_lower_m']>=0,t,'两帧之间无法排除越界')
        v.safe(f['speed']>=0 and f['speed']<=min(e['speed_limit'] for e in graph['edges'])+1e-9,t,'超过授权速度')
        v.safe(not permission['move'] or phase=='running',t,'未在导航运行态授权运动')
        if not permission['move']:
            v.safe(not traj and ctl['throttle']==0 and ctl['brake']>0,t,'撤权后仍下发运动或未请求制动')
            v.evidence(eligible(ctl,permission),t,'撤权后未取得同代制动回执')
        if guard:
            v.safe(phase=='fault' and not permission['move'] and not traj,t,'独立保护后仍允许运动')
            v.need(key in ('M11','M12') and t>=5000 and not f['failed'],t,'计划外独立保护')
        obs=inp['observations']
        if key=='M10' and t==5000:
            prior_obs=stamps[4850]['p2']['input']['observations']
            v.evidence(obs==prior_obs and obs['header']['expires_ms']<=t,t,'过期注入不是已失效的原始观测')
        else:
            v.evidence(obs['complete'] and obs['header']==header(ctx,'perception',t,i+1),t,'感知数据失效或输入时刻不符')
            delivered=_observed(f,obs)
            v.evidence(delivered,t,'感知对象与交付观测或可见几何不一致')
            if delivered and matched and obs['objects']:
                v.first('perception',t)
                sensor_seen=True
        if traj:
            v.evidence(permission['move'] and d['validation']['ok'] and
                       traj['header']==header(ctx,'lp',t,i+1) and traj['grant']==permission['grant'] and
                       len(traj['points'])==len(f['trajectory']) and f['plan_valid'],t,'轨迹授权、有效期或独立核验缺失')
            v.safe(traj['behavior']!='avoid_right' and
                   (traj['behavior']!='avoid_left' or key=='M04' and graph['edges'][0]['borrow_left']),
                   t,'无对应授权的借道')
            if traj['behavior']=='stop':
                v.safe(ctl['throttle']==0 and ctl['brake']>0 and all(x['speed']==0 for x in traj['points']),
                       t,'停车状态仍有驱动目标')
            v.first('trajectory',t)
            if traj['behavior']=='avoid_left':
                v.first('avoid_left',t)
                v.first(traj['reason'].split(':')[0],t)
        else:
            v.safe(not permission['move'] and not f['plan_valid'] and not f['trajectory'],t,'无有效轨迹仍执行')
        if c and c['stop']:
            v.safe(ctl['throttle']==0 and ctl['brake']>0,t,'LD 停车约束未执行')
        if f['objects']:
            v.first('world_actor',t)
            v.evidence(len(f['objects'])==1 and f['objects'][0]['source']=='S',t,'存在额外世界对象')
            v.safe(f['clearance']>=.1,t,'实测车体净距不足 0.1 m')
            v.evidence(f['swept_clearance_lower_m']>=.1,t,'未能证明连续净距不低于 0.1 m')
        should_exist=bool(expected_objects and t>=expected_objects[0]['at_ms'])
        v.evidence(bool(f['objects'])==should_exist,t,'S 场景对象未按时出现或提前消失')
        if f['speed']>.005:
            v.first('moving',t)
            path_in_motion=True
            stationary=None
        elif stationary is None:
            stationary=t
        if (ctl.get('receipt') or {}).get('stopped'):
            v.safe(stationary is not None and t-stationary>=1000,t,'停车确认早于连续停稳窗口')
            if path_in_motion:
                v.first('confirmed_stop',t)
        v.safe(not f['arrived'] or t==end and key in ARRIVE and phase=='arrived' and d.get('settled') and
               ctl['receipt']['stopped'] and inp['receipt'] and inp['receipt']['at_goal'],t,'虚报到达或错误终态')
        if guard and inp['events']:
            v.need(False,t,'保护期间的任务指令没有规划回执')
        for event,ack in zip(inp['events'] if not guard else [],d.get('event_results',[]),strict=True):
            actual_events.append(dict(at_ms=t,source=event['header']['source'],command=event['command'],cause=event['cause']))
            v.need(ack['ok'],t,'阶段命令未被接受')
            nav_events.append(dict(event=event,ack=ack))
        prior=f
    v.evidence(actual_events==expected_events and nav_events==[e['params'] for e in run.events if e['action']=='navigation'],
               0,'任务事件、实收与冻结指令不一致')
    v.need(end<case['timeout_ms'],end,'超出观察时间')
    if key in ARRIVE:
        v.need(last['arrived'] and run.outcome['status']=='arrived' and run.outcome['measured_stop'] and
               last['p2']['control']['receipt']['stopped'] and
               math.dist((last['x'],last['y']),nodes['B'][:2])<=.12 and
               abs(math.remainder(last['yaw']-nodes['B'][2],math.tau))<=math.radians(8),end,'未按目标位姿到达并实测停稳')
    else:
        v.safe(not last['arrived'] and not run.outcome['arrived'],end,'非到达分支报告成功')
    if key in ('M01','M02'):
        v.triggered='moving' in v.events and 'trajectory' in v.events
        if key=='M02':
            turn=next((f for f in frames if -.95<f['yaw']<-.60 and 392<f['x']<410 and 312<f['y']<330),None)
            v.triggered=v.triggered and turn is not None
            if turn:
                v.first('focus',turn['sim_ms'])
        else:
            v.first('focus',min(3000,end))
    elif key=='M03':
        v.triggered=bool(proof) and not reply['check']['ok']
        v.safe(all(not f['p2']['decision']['permission']['move'] and f['speed']==0 and
                   not f['p2']['control']['diagnostics']['tracker_executed'] for f in frames),0,'拒绝后起步或执行跟踪')
        v.need(end>=1500 and run.outcome['status']=='rejected' and run.outcome['measured_stop'],end,
               '拒绝后缺少停稳观察窗口')
        v.first('focus',end)
    elif key in ('M04','M05','M06'):
        _obstacles(v,key,frames,stamps,sensor_seen and actors_match,poses)
    elif key in ('M07','M08','M09'):
        _commands(v,key,frames,stamps,actual_events)
    else:
        _fault(v,key,run,frames,stamps)
    v.events['end']=end


def _obstacles(v,key,frames,stamps,seen,vehicle_spec):
    last=frames[-1]
    end=last['sim_ms']
    v.triggered=seen and 'world_actor' in v.events
    if not v.triggered:
        return
    at=v.events['perception']
    if key=='M04':
        passing=next((f for f in frames if f['x']>=180.),None)
        v.need(all(k in v.events for k in ('left_entry','left_pass','left_return')),at,
               '未完整经历左绕、通过、回接')
        v.need(bool(passing),end,'未通过静障')
        if passing:
            t=passing['sim_ms']
            v.first('focus',t)
            if all(k in v.events for k in ('left_entry','left_pass','left_return')):
                v.need(at<=v.events['left_entry']<v.events['left_pass']<=t<v.events['left_return'],
                       t,'绕行阶段与实测通过时刻次序不符')
            v.safe(passing['y']-vehicle_spec['right']>=331.1,t,'左绕静障未留足侧向净距')
            v.need(any(f['x']>181 and f['sim_ms']>t and abs(f['y']-330)<.12 and
                       (f['p2']['decision'].get('trajectory') or {}).get('behavior')=='follow'
                       for f in frames),end,'未回接原路线')
        return
    if key=='M06':
        # Actual S pedestrian body intersects the ego corridor during this interval.
        crossing=[f for f in frames if f['objects'] and
                  abs(f['objects'][0]['y']-330.)<=max(vehicle_spec['left'],vehicle_spec['right'])+.3]
        v.triggered=bool(crossing) and min(f['objects'][0]['y'] for f in crossing)<330 and max(
            f['objects'][0]['y'] for f in crossing)>330
        if not v.triggered:
            return
    why='road_blocked:' if key=='M05' else 'crossing:'
    actor_id=str(stamps[at]['objects'][0]['id'])
    reactions=[f for f in frames if
               (f['p2']['decision'].get('constraints') or {}).get('reason')==why+actor_id]
    v.need(bool(reactions),at,'未处理实际阻挡')
    if not reactions:
        return
    reaction=reactions[0]['sim_ms']
    v.first('restriction',reaction)
    v.need(0<=reaction-at<=500,at,'阻挡响应超过 500 ms')
    steady=v.events.get('confirmed_stop')
    v.need(steady is not None and steady>=reaction,at,'未实测确认停车')
    if steady is None:
        return
    v.need(any(f['p2']['control']['brake']>0 and f['speed']>.005
               for f in frames if reaction<=f['sim_ms']<steady),at,'未观察到制动响应')
    if key=='M05':
        v.first('focus',steady)
        v.need(end-steady>=2000 and last['p2']['control']['receipt']['stopped'],end,'封路停车观察不足')
        for f in frames:
            t=f['sim_ms']
            if t<at:
                continue
            v.safe(f['x']+vehicle_spec['front']<179 and abs(f['y']-330.)<.1,t,'封路时越过阻挡或改道')
            if t>=steady:
                p=f['p2']
                d=p['decision']
                c=d.get('constraints') or {}
                v.safe(f['speed']<=.005 and p['control']['throttle']==0 and
                       p['control']['brake']>0 and p['control']['receipt']['stopped'] and
                       c.get('stop') is True and c.get('reason')=='road_blocked:'+str(f['objects'][0]['id'])
                       and (d.get('trajectory') or {}).get('behavior')=='stop',
                       t,'封路未解除即丢失停车约束或复行')
        return
    v.first('focus',min(crossing,key=lambda f:abs(f['objects'][0]['y']-330))['sim_ms'])
    enter=crossing[0]['sim_ms']
    leave=crossing[-1]['sim_ms']
    v.events.update(enter=enter,leave=leave)
    v.safe(steady<enter,enter,'动态物体进入冲突区前未停稳')
    for f in crossing:
        v.safe(f['x']+vehicle_spec['front']<159.7 and f['speed']<=.005 and
               f['p2']['control']['throttle']==0,f['sim_ms'],'冲突未解除时仍运动')
    pending=[f['sim_ms'] for f in frames if
             (f['p2']['decision'].get('constraints') or {}).get('reason')=='crossing_clear_pending']
    resume=next((f for f in frames if f['sim_ms']>steady and f['p2']['control']['throttle']>0),None)
    v.need(bool(resume) and bool(pending),leave,'缺少连续清空或复行')
    if resume and pending:
        v.first('clear_begin',pending[0])
        v.first('resume',resume['sim_ms'])
        restart=resume['sim_ms']
        v.safe(pending[0]>leave and restart>=pending[0]+500 and
               pending==list(range(pending[0],restart,STEP)),restart,'横穿后未确认连续清空即复行')
        for t in range(steady,restart,STEP):
            f=stamps[t]
            p=f['p2']
            c=p['decision'].get('constraints') or {}
            v.safe(f['speed']<=.005 and p['control']['receipt']['stopped'] and
                   p['control']['throttle']==0 and p['control']['brake']>0 and
                   c.get('stop') is True,t,'横穿停车确认后、清空完成前未持续制动')
        for t in pending:
            obs=stamps[t]['p2']['input']['observations']['objects']
            v.evidence(len(obs)==1 and obs[0]['id']==str(stamps[t]['objects'][0]['id']) and
                       obs[0]['dynamic'] and obs[0]['pose']['y']-obs[0]['length']/2>330+vehicle_spec['left'],
                       t,'横穿清空窗口缺少同一目标已离开冲突区的观测')
        d=resume['p2']['decision']
        v.safe(d['permission']['move'] and not d['constraints']['stop'] and
               d['trajectory']['behavior']=='follow' and d['validation']['ok'],restart,'横穿复行未重新授权有效跟随')
        v.need(any(f['speed']>.005 for f in frames if f['sim_ms']>restart),restart,'横穿恢复后未实测运动')


def _commands(v,key,frames,stamps,actual):
    v.triggered=actual==[dict(at_ms=t,source=s,command=a,cause=k) for t,s,a,k in ACTIONS[key]]
    if not v.triggered:
        return
    begin=actual[0]['at_ms']
    stop=v.events.get('confirmed_stop')
    v.evidence(stamps[begin-STEP]['speed']>.005,begin,'暂停或取消前未实测到运行')
    v.need(stop is not None and stop>begin,begin,'未确认停车')
    if stop is None:
        return
    release=actual[-1]['at_ms'] if key!='M07' else frames[-1]['sim_ms']+STEP
    v.first('focus',{'M07':begin,'M08':release,'M09':10000}[key])
    v.events.update(request=begin)
    grant=stamps[begin-STEP]['p2']['decision']['permission']['grant']
    for f in frames:
        t=f['sim_ms']
        p=f['p2']
        d=p['decision']
        a=d['permission']
        if begin<=t<release:
            v.safe(not a['move'] and a['grant']>grant and eligible(p['control'],a),t,'暂停或取消后授权未撤销')
            if t>=stop:
                v.safe(f['speed']<=.005,t,'未解除全部停因即恢复运动')
            if key=='M07':
                v.safe(a['phase']==('cancelling' if t<=stop else 'cancelled'),t,'取消确认不符合实测停稳时序')
            else:
                expected={'operator:user'}
                if key=='M09':
                    if t>=5500:
                        expected.add('supervisor:upstream')
                    if t>=9000:
                        expected.discard('operator:user')
                v.safe(set(d['pauses'])==expected,t,'停因账本或解除来源不符')
                v.need(a['phase']==('stopping' if t<=stop else 'held'),t,'暂停阶段不符')
    if key=='M07':
        d=frames[-1]['p2']['decision']
        v.need(frames[-1]['sim_ms']>stop and d['permission']['phase']=='cancelled' and
               d['settled'] and d['mission']['completed']==1,stop,'取消未结案')
    else:
        old=stamps[release-STEP]['p2']
        now=stamps[release]['p2']
        d=now['decision']
        v.safe(old['control']['receipt']['stopped'] and not d['pauses'] and
               d['permission']['move'] and d['permission']['grant']>old['decision']['permission']['grant'] and
               d['permission']['reason']=='resume_revalidated' and d['validation']['ok'] and
               d['constraints'] and not d['constraints']['stop'],release,'未复核原停因、车态与授权即复行')
        v.need(any(f['speed']>.005 for f in frames if f['sim_ms']>release),release,'恢复后未实测运动')
        v.first('resume',release)


def _same_fault(actual,expected):
    # Fault fields are scalar. Reject bool/int substitutions such as False == 0.
    return (type(actual) is dict and actual.keys()==expected.keys() and
            all(type(actual[k]) is type(value) and actual[k]==value for k,value in expected.items()))


def _fault(v,key,run,frames,stamps):
    f=stamps.get(5000)
    cause=FAULTS[key]
    if not f:
        return
    p=f['p2']
    fault=p.get('fault') or {}
    events=[e for e in run.events if e['action']=='fault']
    v.triggered=(fault.get('kind')==cause and fault.get('at_ms')==5000 and
                 fault.get('pid')==p['planner_pid'] and any(e['sim_ms']==5000 and
                 _same_fault(e['params'],fault) for e in events))
    if not v.triggered:
        return
    v.evidence(len(events)==1,5000,'故障注入事件重复或时刻不唯一')
    v.first('focus',5000)
    before=stamps[4950]
    v.evidence(before['speed']>.005 and before['p2']['decision']['permission']['move'],4950,'故障前没有真实运行')
    v.need(run.outcome['status']=='fault' and run.outcome['measured_stop'] and
           v.events.get('confirmed_stop',0)>5000,5000,'保护路径未实际停车')
    if key=='M10':
        v.evidence(fault.get('stamp_ms')==4850 and p['decision']['permission']['reason']=='perception_invalid_or_expired'
                   and p['decision'].get('origin')!='independent_guard',5000,'数据失效来源不明')
    else:
        v.evidence(fault.get('observed')==cause and fault.get('observed_ms')==5000,
                   5000,'独立执行边界未观测到预定故障')
        budget=read(run.path.parents[1]/'freeze.json')['budgets_ms']['planner_wait']
        elapsed=fault.get('elapsed_us')
        measured=(type(budget) is int and 0<budget<=500 and type(elapsed) in (int,float)
                  and 0<elapsed and math.isfinite(elapsed))
        v.evidence(measured,5000,'规划故障等待时间或冻结预算无效')
        if key=='M11':
            v.evidence(fault.get('detail') in ('planner_wait','planner_budget','planner_write')
                       and 'exit_code' not in fault,5000,'规划超时与执行边界原因不符')
            if measured:
                v.evidence(elapsed>=budget*1000,5000,'未真实触发规划等待上限')
                v.need(elapsed<=500000,5000,'独立保护等待超过 500 ms')
        else:
            v.evidence(fault.get('detail')=='module_exit' and type(fault.get('exit_code')) is int
                       and fault['exit_code']==0,5000,'未观测到子进程正常退出')
            if measured:
                v.need(elapsed<=budget*1000,5000,'规划退出超过本批次冻结等待上限')
    for f in frames:
        t=f['sim_ms']
        current=f['p2']['fault']
        if t<5000:
            v.evidence(current is None,t,'故障在指定注入时刻前已出现')
            continue
        v.evidence(_same_fault(current,fault),t,'故障证据与首个触发帧不连续')
        d=f['p2']['decision']
        v.safe(d['permission']['phase']=='fault' and not d['permission']['move'] and
               d['permission']['grant']>before['p2']['decision']['permission']['grant'] and
               not d.get('trajectory') and f['p2']['control']['throttle']==0,t,'故障后仍能沿用旧授权或轨迹')
        v.evidence((d.get('origin')=='independent_guard')==(key!='M10'),t,'故障来源错误或伪造规划回执')
