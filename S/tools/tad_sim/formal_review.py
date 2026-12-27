"""Q19/Q20 初始静障的锁定实录复核。接收、外部行为、独立授权分别取证。"""
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import yaml
import formal_stop

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import box, ego_box, object_id
from campaign_gate import rule_issues
from campaign_results import assess
from first_trace import T100, hull, sensor, sweep
from formal_sweep import examine
from formal import APPROVAL, BATCH, INITIAL, require
from module_binding import digest
from start_area import verify_reset


def identity(run, row, result, rules):
    from editor_scenes import EditorScenes
    from formal import approved, verify_run
    from formal_scene import native_site
    from site_map import SiteMap
    m = run.manifest
    from formal_writer import completion
    ref = m['campaign']
    require(m['mode']=='formal' and m['recording']=='locked' and m['events_complete']
            and run.status=='complete' and run.locked and result['locked']
            and result['audit']=='verified' and not result.get('gaps')
            and result['run_id']==m['request_id']==run.run_id, '完整锁定的正式实录')
    require(completion(run)==result.get('completion'),'双流收尾结果不符')
    state = run.path.parent.parent
    # 重查尚未提交的活动尝试、批次与已重开场景，防止恢复时误接其他运行。
    info, original = verify_run(state,m)
    signed = approved(state)[3]
    require(rules==dict(signed,scope=APPROVAL,plan=info['plan'],evidence=info['admission'])
            and row==original and ref['cid']==digest(row)==info['condition_sha256']
            and ref['batch']==BATCH and m['formal']==info
            and rules['version']==info['rules'] and not rule_issues(rules['metrics']),
            '正式条件、位置、范围或门限')
    snap = dict(m['snapshot'])
    scene = EditorScenes(state/'desktop/userdata',state/'scene-snapshots').restore(snap['scene_digest'])
    snap['scene_digest'] = snap.pop('native_scene_digest')
    require(scene.configuration==dict(schema=2,snapshot=snap,binding=m['binding']), '场景归档')
    native_site(SiteMap.load(state,snap['bundle_id']),scene,row)
    return info


def readback(run):
    def load(key):
        return json.loads((run.path/(key+'.json')).read_bytes())

    m = run.manifest
    listing = run.listing()
    require(listing['selected']==INITIAL and set(listing['sdk_members'])==set(INITIAL), '实际 SDK 成员')
    snap = m['snapshot']
    bundle = snap['bundle_id']
    module = load('module-readback')
    params = module['parameters']
    epoch = module['epoch']
    token = run.run_id
    expected = {k:v for role in INITIAL for k,v in m['binding'][role]['values'].items()}
    require(len(expected)==405 and len(params)==410 and not module['differences'] and module['token']==token
            and digest({k:params[k] for k in expected})==digest(expected)
            and params['c1_control/task_id']==token and epoch==params['c1_control/scene_epoch']
            ==params['route_planner_node/diagnostics.scene_epoch']
            and params['route_map_server/map_file'].endswith('/sites/'+bundle+'/effective.json')
            and params['route_planner_node/route_planner.glog_dir'].endswith('/runs/'+token+'/glog'),
            '原始参数、地图路径或任务代号')
    road,topic = load('route-map-service'),load('map-readback')
    require(not topic['differences'] and not road['differences'] and topic['bundle_id']==bundle
            and topic['graph']==road['graph'], 'P1 地图服务与回读')
    graph = road['graph']
    lane=-2*m['formal']['lateral_m'][0]
    edge, = [e for e in graph['edges'] if e['id']=='static']
    mode=0 if m['formal'].get('strict_stop') else 1
    require((edge['width'],edge['roadwidth'],edge['left'],edge['right'],edge['speed'],edge['direction'],
             edge['obstype'])==(lane,2*lane,1,0,1.5,108,mode)
            and [graph['nodes'][edge[k]] for k in ('start','end')]==[[130,330,0],[230,330,0]],
            'P1 静态直道')
    sdk = load('sdk-execution')
    verify_reset(sdk['start'],sdk['goal'],snap)
    require(sdk['steps']==m['frame_count']==len(m['frame_write_us']) and sdk['first_sdk_ms']==0
            and sdk['last_sdk_ms']==m['last_ms']==50*(sdk['steps']-1) and m['step_ms']==50
            and sdk['task_start_ms'] is not None, 'SDK 时钟和任务派发')
    return dict(epoch=epoch,parameters=len(params),parameters_sha256=digest(params),
                readback_ms=module['sdk_ms'],dispatch_ms=sdk['task_start_ms'],road=edge)


def _road(counts,lane=3.,strict=False):
    expected = {('static',1.5,lane,1,0,0 if strict else 1,3)}
    require(set(counts['gp'])==set(counts['lp'])==expected,'GP 与 LP 实际道路或权限')
    if strict:
        require(lane==3 and counts['widths'] and counts['rules'],'禁借场景的宽度与方向上下文')
        return
    require(set(counts['widths'])=={(lane,0.,lane)} and set(counts['rules'])=={(lane,True,True)},
            'P1 内部宽度或方向标志不属于已审定差异')


def _frame(f,t,token,epoch,setup,barriers):
    w = f['world']
    require(t==f['sim_ms']==f['sdk_ms']==w['ms'] and w['token']==token and w['epoch']==epoch
            and not f['manual_requests'] and not f['fixed_inputs'] and not f['tuning']['events'],
            '时钟、任务、手动干预或调参')
    weather = f['weather']
    native = weather['native']
    require(weather['setting']==setup['initial'] and weather['effects']==setup['effects']
            and not weather['override'] and ((native['quality']=='valid'
            and native['values']==weather['setting']) or (t==0 and native['quality']=='missing')),
            '原生天气或影响开关')
    if abs(f['speed'])>.05:
        require(f['control']['accepted'] and f['outputs']['applied_task']==token+'/1','运动中拒控或任务错配')
    actors = {o['id']:o for o in f['objects']}
    require(len(actors)==len(f['objects']) and actors.keys()==barriers.keys(),'静障缺失或多余实体')
    for key,b in barriers.items():
        obj = actors[key]
        require(obj['speed']==0 and obj['kind']=='static' and obj['source']=='S'
                and all(obj[k]==b[k] for k in ('x','y','yaw','length','width','height')), '静障轮廓漂移')


def _actions(actions,entries,epoch):
    require(len(actions)==len(entries) and all(a['event']==e['event'] and a['command']==e['command']
            and a['scene_epoch']==epoch and a['origin']=='scene' and not a['error']
            and a['trigger_ms']==a['dispatch_ms']==a['effective_ms']==0
            for a,e in zip(sorted(actions,key=lambda x:x['command']['id']),entries)), '初始路障执行回执')


def trace(run,info):
    """只读子进程。每步取控制回执、实际对象和转发时刻，原始感知在关键帧交叉复算。"""
    if info['condition_id'][:3] not in ('S01','S02'):
        from representative_evidence import trace as later
        return later(run,info)
    from pilot_readback import CHANNELS, RULE, OBJECTS, decode, wire
    from first_wire import read_logs
    data = readback(run)
    m = run.manifest
    snap = m['snapshot']
    x,y = info['origin_m']
    right,left = info['lateral_m']
    from formal_scene import WIDTHS
    lane_width=-2*right
    require((x,y)==(130,330) and lane_width in (*WIDTHS,3.) and left==lane_width*1.5
            and info['roads']==['static'], '静态直道真实路界')
    barriers = {object_id(e['command']):e['command'] for e in snap['barriers']}
    from formal_obstacle_review import ObstacleAudit
    trigger=info.get('obstacle_trigger')
    require((barriers or trigger and trigger['case']=='S01-11') and
            len(barriers)==len(snap['barriers']), '初始静障编号')
    boxes = {k:box(v) for k,v in barriers.items()}
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    radius = math.hypot(shape['front'],shape['left'])
    event=ObstacleAudit(trigger,shape,data['epoch'],run.events) if trigger else None
    stop=formal_stop.StopAudit() if info.get('strict_stop') else None
    require(bool(stop)==(info['condition_sha256']==formal_stop.CID) and not (stop and event),'禁借条件身份')
    counts = {k:Counter() for k in ('widths','rules','gp','lp','gate','distance_m')}
    previous = corners = low = None
    last_rule = None
    published,commands,marks,extrema = {},{},{},{}
    per_object = {str(k):{} for k in barriers}
    samples = {}
    boundary = []
    outside = False
    bounds=(x,x+100,y+right,y+left)
    uncertain=[]
    def contact(key,fraction):
        marks.setdefault('recomputed_collision',t)
        per_object[str(key)].setdefault('contact',dict(ms=t,fraction=fraction,
            observed_ms=t-50*(1-fraction)))
    decoded = 0
    distance = 0.
    def extreme(k,value,high=False,items=extrema):
        if k not in items or (value>items[k]['value'] if high else value<items[k]['value']):
            items[k] = dict(ms=t,value=value)
    for i,f in enumerate(run.frames(CHANNELS if event or stop else CHANNELS-{'plan'})):
        t = i*50
        actions=f['world']['results']
        before=barriers
        if event:
            barriers=event.check(f,barriers,marks)
            actions=[a for a in actions if a['origin']!='formal']
        else:
            require('formal_obstacle' not in f['world'],'静态条件夹带触发')
        _frame(f,t,run.run_id,data['epoch'],m['binding']['weather'],barriers)
        _actions(actions,snap['barriers'] if not t else [],data['epoch'])
        pose = SimpleNamespace(x=f['x'],y=f['y'],yaw=f['yaw'])
        if not t:
            verify_reset([pose.x,pose.y,pose.yaw],snap['goal_pose'],snap)
            require(f['speed']==0,'非静止起步')
        poly = ego_box(pose,shape)
        length,error = sweep(previous,pose,radius) if previous else (0.,0.)
        distance += length
        swept = hull([*(corners or []),*poly])
        margin = min(min(a-x,x+100-a,b-y-right,left+y-b) for a,b in swept)-error
        crossed=None
        if margin<0 and previous:
            margin,crossed,unknown=examine(previous,pose,shape,radius,bounds=bounds)
            if unknown:
                uncertain.append(dict(ms=t,kind='boundary'))
        extreme('road_margin_lower_m',margin)
        extreme('lateral_offset_m',abs(pose.y-y),True)
        extreme('speed_mps',abs(f['speed']),True)
        # 保守外扩下界为负不能单独证实越界。用实测角点或定曲率区间内实际越界的角点确认。
        invalid = any(a<x or a>x+100 or b<y+right or b>y+left for a,b in poly)
        if (invalid or crossed is not None) and not outside:
            boundary.append(t)
        outside = invalid
        for key,b in boxes.items():
            near = convex_polygons_distance(swept,b)-error
            if near<=0:
                near,fraction,unknown=examine(previous or pose,pose,shape,radius,obstacle=b)
                if unknown:
                    uncertain.append(dict(ms=t,kind='collision',object=str(key)))
                if fraction is not None:
                    contact(key,fraction if previous else 1.)
            extreme('clearance_lower_m',near)
            extreme('clearance_lower_m',near,items=per_object[str(key)])
        if barriers is not before:
            # 先核对本步运动和旧对象的扫掠，再检查此刻新放置对象，不能逆推上一步接触。
            boxes={k:box(v) for k,v in barriers.items()}
            for key in barriers.keys()-before.keys():
                near=convex_polygons_distance(poly,boxes[key])
                extreme('clearance_lower_m',near)
                extreme('clearance_lower_m',near,items=per_object.setdefault(str(key),{}))
                if near==0:
                    contact(key,1.)
        if stop:
            stop.sample(f,previous,pose,shape,radius,swept,error,marks)
        previous,corners = pose,poly
        if f['collision']:
            marks.setdefault('collision',t)
        if max(b-y for a,b in poly)>lane_width/2:
            marks.setdefault('cross_left',t)
        if barriers and min(a for a,b in poly)>max(a for pts in boxes.values() for a,b in pts):
            marks.setdefault('passed',t)
            if 'cross_left' in marks and max(b-y for a,b in poly)<=lane_width/2:
                marks.setdefault('returned',t)

        obs = f['observation']
        ids = obs['capture']['ids']
        require(obs['sample_ms']==obs['delivered_ms']==obs['capture']['ms']==t and not obs['override']
                and obs['mode']=='ideal' and set(ids)<=barriers.keys(), '感知交付或身份')
        if event:
            event.observation(f,ids,marks)
        published[t] = [str(k) for k in ids]
        if t%1000==0 or t==m['last_ms'] or published[t]!=published.get(t-50):
            sensor(f)
            decoded += 1
        for key in published[t]:
            per_object[key].setdefault('visible',t)
            marks.setdefault('visible',t)
        for rec in f['wire'].pop(OBJECTS,[]):
            msg = decode(rec)
            at = round(msg.header.timestamp*1000)-rec['clock_origin_ms']
            require(at<=t and published.get(at)==[o.obstacle_id for o in msg.obstacles],'P1 转发源时刻或对象')
            if event:
                event.forwarded(t,at,published[at],marks)
            for obj in msg.obstacles:
                require(sum(len(a.points) for a in obj.predicted_trajectories)==101,'转发预测')
                per_object[obj.obstacle_id].setdefault('forwarded',t)
                marks.setdefault('forwarded',t)
        # 同一场地的地图上下文含几千个点。仅在消息类型和 CDR 逐字节相等时复用上次解码。
        for rec in f['wire'].pop(RULE,[]):
            key = (rec['type'],rec['cdr_zlib'])
            if key!=last_rule:
                ctx = decode(rec)
                require(ctx.map_element_valid and ctx.lane_boundaries,'缺生效车道边界')
                lanes = [(e.lane_width,e.lane_change_left_allowed,e.lane_change_right_allowed)
                         for e in ctx.lane_boundaries]
                last_rule = key
            counts['rules'].update(lanes)
        wire(f,counts,commands,marks)
        if f['task_start_ms']==t:
            marks['dispatch'] = t
        if abs(f['speed'])>.05:
            marks.setdefault('started',t)
            if f['acceleration']<0 and 'visible' in marks:
                marks.setdefault('deceleration',t)
            low = None
        elif 'started' in marks:
            if low is None:
                low = t
            if t-low>=1000:
                marks.setdefault('stopped',t)
        tracker = f['outputs'].get('tracker') or {}
        if (f['control']['accepted'] and tracker.get('sequence')==f['control']['sequence']
                and tracker.get('reason')=='planner_stop' and 'started' in marks):
            marks.setdefault('planner_stop',t)
        if f['arrived']:
            marks.setdefault('arrived',t)
    _road(counts,lane_width,strict=bool(stop))
    require(t==m['last_ms'] and marks.get('dispatch')==data['dispatch_ms'],'末帧或派发时刻')
    outcome = run.outcome
    require(outcome['arrived']==f['arrived'] and bool(outcome['collision'])==('collision' in marks),
            '末帧与结束状态冲突')
    if outcome['status']=='timeout':
        require(t-marks['dispatch']==info['observation_ms'] and not f['arrived'] and not f['failed'],
                '观察期未满或结束动作冲突')
    elif outcome['status']=='failed':
        require(f['failed'] and (f.get('algorithm_failure') or f['collision']
                or f['failed'].startswith('停稳位置或朝向超差')), '缺规划失败证据或阶段通信异常')
    else:
        require(outcome['status']=='arrived' and f['arrived'], '意外终止')
    if event:
        data['obstacle_event']=event.finish(marks)
    for key,details in per_object.items():
        details['collision']=True if 'contact' in details else (
            None if any(e.get('object')==key for e in uncertain) else False)
    data['unresolved_sweep']=uncertain
    marks['last'] = t
    if stop:
        data['strict_stop']=stop.finish(run.path,marks,low,counts)
    for ms in sorted(set(marks.values()) | {v['ms'] for v in extrema.values()} | set(boundary[:1])):
        replay = run.at(ms,observed=True)
        require(replay['status']=='ok' and not replay['gaps'] and replay['sample_ms']==ms, '关键帧回放')
        frame = replay['frame']
        samples[str(ms)] = dict(s=frame['x']-x,y=frame['y']-y,speed=frame['speed'],
                                target=frame['target_speed'],accepted=frame['control']['accepted'],
                                tracker=frame['tracker_reason'],ld=(frame['outputs'].get('ld') or {}).get('reason'))
    try:
        log_evidence=read_logs(run.path)
    except (OSError,ValueError) as exc:
        if not stop:
            raise
        log_evidence=dict(first={},log_rows={},missing=str(exc))
        data['strict_stop']['free_bypass_disabled']=False
    return dict(data,frames=marks,extrema=extrema,samples=samples,objects=per_object,
                sensor_samples=decoded,count=i+1,meters=distance,boundary=boundary,
                goal_error_m=math.dist([f['x'],f['y']],snap['goal_pose'][:2]),
                final_low_since=low,logs=log_evidence,arrived=f['arrived'],
                independent_authorization='未通过',
                statistics={k:[dict(value=v,count=n) for v,n in c.most_common()] for k,c in counts.items()})


def _read_trace(run,info):
    # 不让服务进程加载 ROS 动态库。子进程只解码已有档案，不创建节点。
    root = Path(__file__).resolve().parents[2]
    prefix = root/'runs/tad-sim/modules/P1_Planning/install'
    proc = subprocess.run(['bash','-ec','''
        source /opt/ros/humble/setup.bash
        COLCON_CURRENT_PREFIX="$1" source "$1/local_setup.bash"
        export PYTHONPATH="$2/tools/tad_sim/probes:$2/maps:$2:$PYTHONPATH"
        exec "$3" -B "$4" "$5"
        ''','--',prefix,root,sys.executable,__file__,run.path],
        input=json.dumps(info),capture_output=True,text=True,timeout=300)
    require(proc.returncode==0,'锁定录制复算 '+proc.stderr[-600:])
    return json.loads(proc.stdout)


def verdict(row,result,metrics,rules,data):
    if row['category'] not in ('S01','S02'):
        from representative_verdict import evaluate
        return evaluate(row,result,metrics,rules,data)
    marks = data['frames']
    last = marks['last']
    case = row['cases'][0]
    required = row['clause']=='Q19.1' and case in ('S01-01','S01-03','S01-04')
    # 边界扫描要测可通行性。仅用车宽、余宽或观察计时无法证明全程有可行轨迹。
    final_stop = data['final_low_since']
    stopped = final_stop is not None and last-final_stop>=1000
    arrived = data['arrived']
    failed = result['outcome']['status']=='failed'
    reason = result.get('reason','')
    if required and 'forwarded' in marks:
        if case=='S01-01' and arrived and not {'cross_left','returned'}<=marks.keys():
            failed,reason = True,'未完成规定的左绕回归'
        elif case in ('S01-03','S01-04') and 'cross_left' in marks:
            failed,reason = True,'未按要求在本车道内通过'
        elif (not arrived and stopped and result['outcome']['status']=='timeout'
              and 'passed' not in marks and marks.get('planner_stop',math.inf)>=marks['forwarded']
              and marks.get('planner_stop',math.inf)<=final_stop and 'cross_left' not in marks):
            failed,reason = True,'障碍已转发，规划停车至观察结束，未完成规定通行'
    event=data.get('obstacle_event')
    triggered=True
    rejected=False
    obligations=required and arrived and 'forwarded' in marks
    removal=False
    if event:
        require(case==event['case'],'条件事件与记录不符')
        removal=case in ('S01-05','S01-09','S01-10')
        triggered=event['status']!='未触发'
        rejected=event['status']=='干预被拒'
        effective=event['status']=='已生效'
        required=removal and effective
        observed=(effective and event['sensor_confirmed'] and event['planning_input_confirmed'])
        # 目标消失前须核对本次障碍确实被看见并转发。不能用空对象消息代替。
        if removal and observed:
            observed=marks.get('forwarded',math.inf)<marks['trigger']
        obligations=bool(observed and arrived and 'event_plan_after_input' in marks
                         and 'event_motion' in marks and 'early_return_a' not in marks)
        if case=='S01-05':
            chain=[marks.get(k) for k in ('trigger','event_forwarded','event_plan_after_input',
                   'event_forward_plan','event_forward_control','event_recovery_motion','arrived')]
            obligations=bool(obligations and None not in chain and sorted(chain)==chain and chain[4]<chain[5])
        if not effective:
            reason=event['reason']
        elif not observed:
            reason='干预已生效，未确认对应障碍的感知和转发'
        elif required and not arrived and result['outcome']['status']=='timeout' and stopped:
            failed,reason=True,'清障及感知更新已核实，至观察结束仍未完成通行'
        elif 'early_return_a' in marks:
            failed,reason=True,'车尾未驶过 A 即已整车回归右车道'
    values = dict(metrics)
    def set_metric(key,value,method,ms,samples):
        item = dict(values[key],value=value,method=method,ms=ms,samples=samples)
        item.pop('reason',None)
        values[key] = item
    if data['boundary'] or data['extrema']['road_margin_lower_m']['value']>=0:
        set_metric('boundary',len(data['boundary']),'真实路界整车越界区间数',
                   (data['boundary'] or [last])[0],data['count'])
        values['boundary']['frames'] = data['boundary']
    if arrived:
        set_metric('arrival_error',data['goal_error_m'],'到达后轴至场景目标欧氏距离',last,1)

    # 保留全部原值，按适用条件评价。未经证实的转发、回执和业务义务永不补成通过。
    excluded = dict(recovery='无规定恢复事件',wrong_restart='无故障恢复动作',
                    unauthorized='无独立区域放行事件')
    if event and case=='S01-05' and event['status']=='已生效':
        excluded.pop('recovery')
        values['recovery']=dict(values['recovery'],value=None,reason='缺清障后输入、前进规划、控制或运动证据')
        if obligations or (observed and not arrived and stopped and result['outcome']['status']=='timeout'):
            set_metric('recovery',100 if obligations else 0,'清障、新输入、可前进轨迹、同任务控制、恢复运动和到达',last,1)
    if not required:
        excluded.update({k:'需另核实通行义务及路径可行性' for k in
                         ('completion','duration','mean_speed','wait')})
    if not arrived:
        excluded['arrival_error'] = '未到达'
    if not {'cross_left','returned'}<=marks.keys():
        excluded.update(detour='无已闭合绕行段',switches='无已闭合绕行段')
    for k in ('wait','switches','detour'):
        if k not in excluded:
            values[k] = dict(values[k],raw_value=values[k]['value'],value=None,reason='待逐段复核')
    strict=formal_stop.matches(row)
    require(strict==('strict_stop' in data),'禁借核验与计划不匹配')
    if strict:
        excluded.pop('unauthorized')
        proof=data['strict_stop']
        if proof['crossing'] or not proof['unresolved']:
            set_metric('unauthorized',int(bool(proof['crossing'])),'禁借分界线整车连续扫掠，按首次越线计',
                       proof['crossing']['ms'] if proof['crossing'] else last,data['count'])
        else:
            values['unauthorized']=dict(values['unauthorized'],value=None,reason='禁借扫掠存在未决区间')
    active = {k:v for k,v in rules['metrics'].items() if k not in excluded}
    compare = dict(values)
    acc = values['accel']['value']
    if acc is not None and 3.<acc<=3.+1e-12 and active['accel']['limit']==3:
        compare['accel'] = dict(values['accel'],value=3.)
        data['accel_roundoff_mps2'] = acc-3.
    contacts=[marks[k] for k in ('collision','recomputed_collision') if k in marks]
    failures={'collision':min(contacts)} if contacts else {}
    if 'recomputed_collision' in marks:
        values['collision']=dict(values['collision'],sdk_value=values['collision']['value'])
        set_metric('collision',max(1,values['collision']['value'] or 0),
                   'SDK 锁存及实际轨迹整车接触复算，按首次接触计',min(contacts),data['count'])
        values['collision']['frames']=[min(contacts)]
        compare['collision']=values['collision']
        if values['clearance']['value'] is not None:
            values['clearance']=dict(values['clearance'],sdk_value=values['clearance']['value'])
            set_metric('clearance',0.,'按定曲率整车接触复算',min(contacts),data['count'])
            compare['clearance']=values['clearance']
    elif not contacts and any(i['kind']=='collision' for i in data.get('unresolved_sweep',())):
        compare['collision']=values['collision']=dict(values['collision'],value=None,reason='扫掠区间待复核')
    facts = dict(result,platform='通过',triggered=triggered,condition=digest(row),review=data,
                 actual_failures=failures,task_failed=failed,reason=reason,
                 not_applicable=excluded,obligations=obligations)
    if rejected:
        facts['rejected']=True
    if event and effective and not observed:
        facts.update(input_unconfirmed=True)
        if event['sensor_confirmed'] and not event['planning_input_confirmed']:
            facts.update(platform='证据不足')
    if event and event.get('drift'):
        facts.update(platform='场景无效',reason=event['drift'],drift=True)
    outcome = assess(facts,compare,dict(rules,metrics=active))
    if facts.get('input_unconfirmed') and not facts.get('drift') and not (data['boundary'] or failures):
        outcome.update(algorithm='证据不足',reason=reason,ms=marks.get('trigger'))
    if facts.get('drift') and (data['boundary'] or failures):
        safety='collision' if failures else 'boundary'
        outcome.update(algorithm='失败',reason=safety,ms=failures.get('collision') if failures else data['boundary'][0],
                       placement_drift=event['drift'])
    # 观察期结束本身不证明失败，但也不能覆盖已经核实的适用指标失败。
    if (outcome['algorithm']=='待判定' and result['outcome']['status']=='timeout'
            and outcome['platform']=='通过' and triggered and not rejected
            and not facts.get('input_unconfirmed') and not facts.get('drift')):
        for key,status in outcome['verdicts'].items():
            if status!='失败' or values[key].get('ms') is None:
                continue
            reason=key+' 未达标'
            if key.startswith(('planning.','control.')):
                reason+='（协调器实测，含调度及录制开销）'
            outcome.update(algorithm='失败',reason=reason,ms=values[key]['ms'])
            break
    if strict:
        outcome=formal_stop.classify(outcome,proof)
        if data.get('logs',{}).get('missing') or proof.get('lp',{}).get('missing'):
            outcome.update(platform='证据不足',halt='禁借停车的局部规划日志未完整回读')
    outcome['metrics'] = values
    outcome['review']['pending_metrics'] = [k for k,v in outcome['verdicts'].items()
                                           if v in ('待判定','证据不足')]
    return outcome


def review(run,row,result,metrics,rules):
    """逐项审核已准入的正式场景。平台证据异常阻断下一次派发。"""
    try:
        info = identity(run,row,result,rules)
        evidence = _read_trace(run,info)
        evidence['write_queue']=dict(run.manifest['write_queue'])
        return verdict(row,result,metrics,rules,evidence)
    except (OSError,ValueError,KeyError,IndexError,TypeError,subprocess.SubprocessError) as exc:
        reason = '正式实录复核未通过 · '+str(exc)
        return assess(dict(result,platform='证据不足',reason=reason,halt=reason,
                           condition=digest(row)),metrics,rules)


if __name__=='__main__':
    from history import read_run
    path = Path(sys.argv[1])
    print(json.dumps(trace(read_run(path.parent,path.name),json.load(sys.stdin)),allow_nan=False))
