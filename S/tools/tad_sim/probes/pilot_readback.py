"""对已结束的 Q28 试跑做只读复算。使用已部署 ROS 消息类，不创建节点。"""
import argparse
import base64
from collections import Counter
import json
import math
from pathlib import Path
from types import SimpleNamespace
import zlib

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import box,ego_box,object_id
from batch_runtime import reference
from campaign import Ledger
from first_trace import hull,sweep,T100,yaml
from first_wire import read_logs,WIDTH,RULE,APPLIED,CMD,OBJECTS,GP,LP,message,deserialize_message,stamp,limit
from history import read_run
from pilot import BUNDLE,CHECKS,INITIAL,check_plan,digest,geometry,require,validate
from site_map import SiteMap

DISTANCE='/environment/static_obs/distance'
TOPICS=(WIDTH,RULE,CMD,APPLIED,OBJECTS,GP,LP,DISTANCE)
CHANNELS={'motion','observation','control','world','decision','navigation','weather','plan',
          *('wire:'+topic for topic in TOPICS)}


def identity(state,job,plan):
    check_plan(plan)
    row=job['data']
    run=read_run(state/'runs',job['result']['run_id'])
    m=run.manifest
    snap=dict(m['snapshot'])
    sealed=snap['scene_digest']
    snap['scene_digest']=snap.pop('native_scene_digest')
    ref=dict(reference(dict(job,versions=INITIAL)),scene_id=row['id'],revision=row['revision'],
             defaults_revision=row['defaults_revision'])
    require(row in plan['conditions'] and job['cid']==digest(row) and m['campaign']==ref
            and run.run_id==m['request_id'] and m['mode']=='pilot' and 'q18' not in m
            and row['checked']==[digest([m['binding'],snap])],'运行身份')
    info=validate(snap,m['binding'],row['condition'])
    require(m['pilot']==dict(info,plan=digest(plan),admission=CHECKS),'场景与计划')
    geometry(SiteMap.load(state,BUNDLE),row['condition'])
    from editor_scenes import EditorScenes
    archived=EditorScenes(state/'desktop/userdata',state/'scene-snapshots').restore(sealed)
    require(archived.configuration==dict(schema=2,snapshot=snap,binding=m['binding']),'归档快照')
    result=job['result']
    gaps=result.get('gaps',[])
    require(run.status=='complete' and run.locked and m['recording']=='locked'
            and m['events_complete'] and result['locked'],'锁定')
    if result['audit']!='verified':
        # 诊断缺步时仍可查原始运动与回执。保留审计缺口，禁止将其纳入有效结果。
        require(result['audit']=='missing' and gaps and all(g['channel']=='diagnostics' for g in gaps)
                and run.audit()['gaps']==gaps,'非诊断缺口或审计不一致')
    else:
        require(not gaps,'审计状态冲突')
    listing=run.listing()
    require(set(listing['sdk_members'])==set(INITIAL) and listing['selected']==INITIAL,'SDK 成员')
    def load(name):
        return json.loads((run.path/(name+'.json')).read_bytes())
    params=load('module-readback')
    require(params['token']==run.run_id and not params['differences'],'有效参数')
    for role in INITIAL:
        require(all(params['parameters'][k]==v for k,v in m['binding'][role]['values'].items()),role)
    road=load('route-map-service')
    topic=load('map-readback')
    require(not road['differences'] and not topic['differences'] and topic['bundle_id']==BUNDLE
            and topic['graph']==road['graph'],'P1 地图')
    graph=road['graph']
    edges=[e for e in graph['edges'] if e['id'] in info['roads']]
    require(len(edges)==len(info['roads']),'规划道路')
    if info['roads']==['static']:
        e,=edges
        require((e['width'],e['left'],e['right'],e['speed'],e['direction'],e['obstype'])==
                (3,1,0,1.5,108,1),'真实路界规划输入')
    sdk=load('sdk-execution')
    require(sdk['steps']==m['frame_count'] and sdk['first_sdk_ms']==0 and
            sdk['last_sdk_ms']==m['last_ms'] and m['step_ms']==50,'SDK 时钟')
    return run,dict(run_id=run.run_id,slot=job['slot'],cid=job['cid'],scene=sealed,
                    kind=job['kind'],audit=result['audit'],gaps=gaps,
                    parameters=len(params['parameters']),readback_ms=params['sdk_ms'],
                    road=edges,business=graph.get('traffic'),config=m['pilot'],outcome=run.outcome)


def decode(record):
    raw=zlib.decompress(base64.b64decode(record['cdr_zlib'],validate=True))
    return deserialize_message(raw,message(record['type']))


def wire(frame,counts,commands,marks):
    t=frame['sdk_ms']
    actual=frame['control']
    messages=frame['wire']
    require(len(messages.get(APPLIED,[]))==1,'每步执行回执')
    for topic in TOPICS:
        for rec in messages.get(topic,[]):
            msg=decode(rec)
            if topic==WIDTH and msg.road_width_valid:
                counts['widths'][msg.left_available_width,msg.right_available_width,msg.matched_road_width]+=1
            elif topic==RULE and msg.map_element_valid:
                for lane in msg.lane_boundaries:
                    counts['rules'][lane.lane_width,lane.lane_change_left_allowed,lane.lane_change_right_allowed]+=1
            elif topic==CMD:
                commands[msg.scene_epoch,msg.task_id,msg.sequence]=msg
            elif topic==GP:
                counts['gp'].update(limit(c.limit) for c in msg.curves)
            elif topic==LP:
                counts['lp'][limit(msg.nav_limit)]+=1
            elif topic==OBJECTS and msg.obstacles:
                marks.setdefault('forwarded_objects',t)
                for obj in msg.obstacles:
                    counts['forwarded_ids'][obj.obstacle_id]+=1
            elif topic==DISTANCE:
                business=frame['pilot_business']
                require(rec['source']=='S.tx' and msg.data==business['input_m'],'月台发值')
                if business['parallel']:
                    counts['distance_m'][msg.data]+=1
            elif topic==APPLIED:
                require((msg.scene_epoch,msg.task_id,msg.applied_frame)==
                        (frame['world']['epoch'],frame['outputs']['applied_task'],1+t//50)
                        and stamp(msg.header.stamp)==t+rec['clock_origin_ms']
                        and all(getattr(msg,k)==actual[k] for k in ('throttle','brake','steer'))
                        and (msg.source_sequence,msg.accepted,msg.reason)==
                        (actual['sequence'],actual['accepted'],actual['reason']),'执行时刻、身份或施加量')
                if msg.accepted:
                    cmd=commands[msg.scene_epoch,msg.task_id,msg.source_sequence]
                    require(all(getattr(cmd,k)==getattr(msg,k) for k in ('throttle','brake','steer'))
                            and stamp(cmd.header.stamp)==actual['sdk_source_ms']+rec['clock_origin_ms'],'控制请求')
                counts['gate'][msg.reason]+=1


def trace(state,job,plan):
    run,report=identity(state,job,plan)
    m=run.manifest
    row=job['data']['condition']
    cat,p=row['category'],row['params']
    shape=yaml.safe_load(T100.read_text())['envelope_m']
    radius=math.hypot(shape['front'],shape['left'])
    x,y=m['pilot']['origin_m']
    right,left=m['pilot']['lateral_m']
    marks,commands,extrema={}, {}, {}
    counts={k:Counter() for k in ('widths','rules','gp','lp','gate','forwarded_ids','distance_m',
                                  'ld','tracker','rejected_in_motion','weather','sensor','location')}
    barriers={object_id(e['command']):e['command'] for e in m['snapshot']['barriers']}
    previous=corners=low=started=None
    gap,sends,replies,actions=[],[],[],[]
    visit=clock=None
    def extreme(key,value,high=False):
        if value is not None and (key not in extrema or
                (value>extrema[key]['value'] if high else value<extrema[key]['value'])):
            extrema[key]=dict(value=value,ms=t)
    for n,f in enumerate(run.frames(CHANNELS)):
        t=f['sim_ms']
        w=f['world']
        require(t==f['sdk_ms']==50*n==w['ms'] and w['token']==run.run_id
                and not f['fixed_inputs'] and not f['manual_requests'],'时钟、固定输入或干预')
        wire(f,counts,commands,marks)
        pose=SimpleNamespace(x=f['x'],y=f['y'],yaw=f['yaw'])
        poly=ego_box(pose,shape)
        error=sweep(previous,pose,radius)[1] if previous else 0.
        swept=hull([*(corners or []),*poly])
        previous,corners=pose,poly
        side=min(min(b-y-right,left-b+y) for a,b in swept)-error
        extreme('lateral_margin_m',side)
        extreme('s_min_m',min(a-x for a,b in swept)-error)
        extreme('s_max_m',max(a-x for a,b in swept)+error,True)
        extreme('leftmost_m',max(b-y for a,b in swept)+error,True)
        extreme('speed_mps',f['speed'],True)
        extreme('clearance_m',f.get('clearance'))
        if f['collision']:
            marks.setdefault('collision',t)
        actors={o['id']:o for o in f['objects']}
        for key,b in barriers.items():
            if key not in actors:
                require(cat=='S08' and n>0,'静态障碍缺失')
                marks.setdefault('removed',t)
                if t>marks['removed']:
                    continue
            else:
                require(all(actors[key][k]==b[k] for k in ('x','y','yaw','length','width','height'))
                        and actors[key]['speed']==0 and 'removed' not in marks,'路障漂移')
            extreme('static_sweep_lower_m',convex_polygons_distance(swept,box(b))-error)
        if cat=='S04':
            actor,=actors.values()
            require(actor['source']=='S' and actor['kind']=='vehicle' and
                    abs(actor['speed']-p['front_mps'])<1e-6,'前车实际速度')
            distance=actor['x']-actor['length']/2-max(a for a,b in poly)
            if not n:
                report['gap_initial_m']=distance
                require(abs(distance-p['gap_m'])<.001,'初始净距')
            extreme('gap_m',distance)
            extreme('gap_max_m',distance,True)
            report['front_last_x']=actor['x']
        if cat in ('S01','S02') and max(b-y for a,b in poly)>1.5:
            marks.setdefault('cross_left',t)
        if cat=='S03' and max(a-x for a,b in poly)>=49.5:
            marks.setdefault('gate_entry',t)
        if barriers and min(a for a,b in poly)>max(b['x']+b['length']/2 for b in barriers.values()):
            marks.setdefault('passed',t)
            if 'cross_left' in marks and max(b-y for a,b in poly)<=1.5:
                marks.setdefault('returned',t)
        obs=f['observation']
        counts['sensor'][obs['state']]+=1
        if obs['state']=='interrupted':
            gap.append(t)
            marks.setdefault('interrupted',t)
        elif obs.get('recovered_delivery_ms')==t:
            marks.setdefault('recovered',t)
        if (obs.get('capture') or {}).get('ids'):
            marks.setdefault('visible',t)
        if ('removed' in marks and obs['state']=='empty' and obs['objects']==[]
                and obs['sample_ms']==obs['delivered_ms']==t and obs['capture']['ids']==[]):
            marks.setdefault('empty',t)
        counts['weather'][f['weather']['native']['quality']]+=1
        if f.get('location_input'):
            counts['location'][f['location_input']['code']]+=1
        if f['task_start_ms']==t:
            marks['dispatch']=t
        if abs(f['speed'])>.05:
            if started is None:
                started=marks['started']=t
            if not f['control']['accepted']:
                counts['rejected_in_motion'][f['control']['reason']]+=1
                marks.setdefault('rejected_in_motion',t)
            if 'removed' in marks:
                marks.setdefault('restart',t)
            low=None
        elif started is not None:
            if low is None:
                low=t
            if t-low>=1000:
                marks.setdefault('stopped',t)
        ld=f['outputs'].get('ld') or {}
        counts['ld'][ld.get('reason'),ld.get('valid')]+=1
        tracker=f['outputs'].get('tracker') or {}
        if f['control']['accepted'] and tracker.get('sequence')==f['control']['sequence']:
            counts['tracker'][tracker['reason']]+=1
            if tracker['reason']=='planner_stop' and started is not None:
                marks.setdefault('planner_stop',t)
        if cat=='S05':
            permits=w['permits']
            sends.extend(permits['sends'])
            replies.extend(permits['replies'])
            visit=permits['visits'].get('A')
            if visit and visit['visit']:
                marks.setdefault('entered',t)
            if f['x']-x>=40:
                marks.setdefault('passed_stop',t)
        if cat=='S08':
            clock=w['clearances'].get('q26_clear') or clock
        sample=f.get('pilot_business') or {}
        if sample.get('parallel'):
            marks.setdefault('parallel',t)
            extreme('dock_m',sample['measured_m'])
            extreme('parallel_speed_mps',f['speed'],True)
        if sample.get('active') and sample.get('target'):
            marks.setdefault('target',t)
            extreme('side_m',sample['measured_m'])
            if sample.get('occupied'):
                marks.setdefault('occupied',t)
        actions.extend(w['results'])
    require(t==m['last_ms'] and n+1==m['frame_count']==len(m['frame_write_us']),'帧数与写入耗时')
    marks['last']=t
    triggered=bool(barriers)
    if cat=='S04':
        triggered=t==90000
    if cat=='S05':
        report.update(visit=visit,sends=sends,replies=replies)
        triggered=bool(visit and visit.get('stop')=='A1' and visit['entry']=='entry1'
                       and [r['sent_ms'] for r in sends]==([] if p['mode']=='none' else
                       [visit['entered_ms']+p['delay_s']*1000]))
    if cat=='S06':
        triggered=set(counts['distance_m'])=={p['clearance_m']}
    if cat=='S07':
        triggered='target' in marks and abs(extrema['side_m']['value']-p['clearance_m'])<.001
    if cat=='S08':
        report.update(clock=clock)
        triggered=bool(clock and clock.get('confirmed_ms') is not None and
                       clock['confirmed_ms']+p['clear_after_ms']==clock.get('trigger_ms')==marks.get('removed')
                       and 'empty' in marks)
    if cat=='S09':
        triggered=bool(gap and gap==list(range(gap[0],gap[0]+round(p['duration_s']*1000),50))
                       and marks.get('recovered')==gap[-1]+50)
    samples={}
    for ms in sorted(set(marks.values())):
        replay=run.at(ms,observed=True)
        require(replay['status']=='ok' and not replay['gaps'] and replay['sample_ms']==ms,'回放入口')
        frame=replay['frame']
        samples[ms]=dict(s=frame['x']-x,y=frame['y']-y,speed=frame['speed'],target=frame['target_speed'],
                         reason=frame['tracker_reason'],accepted=frame['control']['accepted'],
                         ld=(frame['outputs'].get('ld') or {}).get('reason'))
    return dict(report,logs=read_logs(run.path),triggered=triggered,frames=marks,extrema=extrema,actions=actions,samples=samples,
                goal_error_m=math.dist([f['x'],f['y']],m['snapshot']['goal_pose'][:2]),
                count=n+1,statistics={k:[dict(value=v,count=n) for v,n in c.most_common()] for k,c in counts.items()})


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('state',type=Path)
    parser.add_argument('dest',type=Path)
    args=parser.parse_args()
    args.dest.mkdir(parents=True,exist_ok=True)
    ledger=Ledger(args.state)
    with ledger.transaction() as db:
        batch,key=db.execute("SELECT id,config FROM batches WHERE stage='pilot'").fetchone()
        plan=ledger._read(db,key)
    for job in ledger.positions(batch):
        if not job['result']:
            continue
        target=args.dest/(job['result']['run_id']+'.json')
        if target.exists():
            continue
        report=trace(args.state,job,plan)
        print(job['slot'],report['run_id'],report['triggered'],report['frames'],flush=True)
        with target.open('x') as stream:
            json.dump(report,stream,ensure_ascii=False,indent=2,allow_nan=False)
