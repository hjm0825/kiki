"""Q21.9 独立核验事件、双端时钟和墙体遮挡。输入为规定的对照位姿，不运行 P1 或 C1。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from types import SimpleNamespace

import yaml

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import Owner, Receiver, box, ego_box, object_id
from adapter.visibility import View
from business_elements import inspect
from first_cases import observation
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_crossing import ORIGIN, inputs, matches
from formal_narrow import ROAD, inputs as idle
from formal_scene import BUNDLE
from pilot import geometry, positions
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap


def replay(row, shape, script, poses):
    info = inspect({},script['draft'],actors=set())
    require(not info['issues'],'事件业务检查')
    program = dict(events=script['draft'].get('events',{}),elements=info['elements'])
    owner = Owner(row['id'],1,shape,script['barriers'],[],program=program)
    sdk = Receiver(row['id'],1,program=program,shape=shape)
    expected = [('scene',e['event'],0,e['command']) for e in script['barriers']]
    for i,pose in enumerate(poses):
        t = i*50
        packet = json.loads(json.dumps(owner.step(t,pose,[],[]),allow_nan=False))
        targets = sdk.accept(t,packet,[],expected_actions=expected if not t else [],state=pose)
        require(not packet['ego_contacts'] and not packet['script_contacts'] and
                all(not a['error'] and a['effective_ms']==a['dispatch_ms']==t for a in packet['results']),
                '对照运动实体冲突或动作时刻')
        events = [a for a in packet['results'] if a['origin']=='event']
        yield t,pose,targets,events


def datum(pose,shape):
    # 车头两角在道路 x 轴上的正交投影，不依赖后轴触发线定义。
    c,s = math.cos(pose.yaw),math.sin(pose.yaw)
    front = pose.x+shape['front']*c+max(shape['right']*s,-shape['left']*s)
    require(abs(front-max(x for x,y in ego_box(pose,shape)))<1.e-9,'车头最前点')
    return ORIGIN[0]+60-front


def compare(row,shape,script,poses):
    """以实际前角第一次穿过距离阈值为准，保留候选事件引擎的触发偏差。"""
    threshold = row['params']['pedestrian']['front_gap_m']
    fired,observed,previous = None,None,None
    samples = []
    for ms,pose,_,events in replay(row,shape,script,poses):
        gap = datum(pose,shape)
        if observed is None and previous is not None and gap<=threshold<previous:
            observed = ms
        previous = gap
        if any(a['event']=='q21_cross/1/start' for a in events):
            require(fired is None,'重复横穿')
            fired = ms
        samples.append(dict(ms=ms,gap_m=gap,yaw=pose.yaw))
    return dict(threshold_m=threshold,front_ms=observed,line_ms=fired,samples=samples,
                status='未触发' if fired is observed is None else
                       '对齐' if fired==observed else '条件漂移')


def approach(shape, threshold, yaw):
    """从后轴标线前 6 cm 以 1 m/s 行进两步，用于揭示非零航向下的位置差异。"""
    x = ORIGIN[0]+60-threshold-shape['front']-.06
    return [SimpleNamespace(x=x+k*.05*math.cos(yaw),y=ORIGIN[1]+k*.05*math.sin(yaw),
                            yaw=yaw,speed=1.) for k in range(3)]


def expected_motion(actor, age):
    """按离散到达帧复算中心停留和终点。到达帧速度归零，继续命令下一步产生位移。"""
    a,b = actor['offset_m']
    if age<0:
        return a,0.
    rate = math.copysign(1.5,b-a)
    if actor['center_hold_s']:
        if age<1350:
            return a+rate*age/1000,1.5
        if age<6350:
            return 0.,0.
        if age<7700:
            return rate*(age-6350)/1000,1.5
        return b,0.
    return (a+rate*age/1000,1.5) if age<2700 else (b,0.)


def verify(row, shape, script):
    actor = row['params']['pedestrian']
    distance = actor['front_gap_m'] if actor else 2.
    x,y = ORIGIN
    # 参考位姿从冻结起点每步前进 5 cm，达到标线即停，分离行人动作与主车响应。
    stop = math.ceil((60.-distance-shape['front']-10.)/.05)
    poses = (SimpleNamespace(x=x+10+min(k,stop)*.05,y=y,yaw=0.,speed=1. if k<stop else 0.)
             for k in range(stop+161))
    view = View(observation())
    require(view.opaque,'关闭了遮挡')
    unmasked = View(dict(observation(),occlusion=False))
    shadow_frames = 0
    visible, actions, samples = [], [], []
    start = previous = center = arrived = None
    walls = {object_id(e['command']):e['command'] for e in script['barriers']}
    require(len(walls)==4,'开口墙体数量')
    person = object_id(dict(kind='pedestrian',id=21))
    min_margin = math.inf
    for t,pose,objects,events in replay(row,shape,script,poses):
        by_id = {o['id']:o for o in objects}
        require(len(objects)==len(by_id) and by_id.keys()==set(walls)|({person} if actor else set()) and
                all(by_id[k]['kind']=='static' and box(by_id[k])==box(v) for k,v in walls.items()),
                '开口实体、编号或行人对照不符')
        gap = datum(pose,shape)
        if start is None and previous is not None and gap<=distance<previous:
            start = t
        previous = gap
        actions.extend((t,r['event']) for r in events)
        if actor:
            o = by_id[person]
            require(o['source_ms']==t and o['kind']=='pedestrian' and o['created_ms']==0 and
                    'route' not in o and (o['length'],o['width'],o['height'])==(.5,.5,1.7) and
                    abs(o['x']-x-60)<1.e-9 and o['yaw']==math.copysign(math.pi/2,actor['offset_m'][1]),
                    '横穿实体初始时刻、朝向、包络或脚本字段外泄')
            age = t-start if start is not None else -1
            offset, speed = expected_motion(actor,age)
            require(abs(o['y']-y-offset)<1.e-8 and o['speed']==speed,'行人离散位置或速度')
            if o['y']==y and center is None:
                center = t
            if o['y']==y+actor['offset_m'][1] and arrived is None:
                arrived = t
            if t==0 or age>=0:
                margin = min(convex_polygons_distance(box(o),box(wall)) for wall in walls.values())
                min_margin = min(min_margin,margin)
        targets,polys,cloud,grid = view.observe(pose,objects)
        require(all('route' not in saved for saved in targets),'感知对象含未来路线')
        detected = any(item['id']==person for item in targets)
        if actor and start is not None and not detected and age<=(7700 if actor['center_hold_s'] else 2700):
            # 对照用的去遮挡观测只在复算中生成，绝不传给算法。
            unobstructed = unmasked.observe(pose,objects)[0]
            require(any(v['id']==person for v in unobstructed),'行人未处在实际视域内')
            shadow_frames += 1
        if detected:
            if not visible or visible[-1]['last_ms']+50!=t:
                visible.append(dict(first_ms=t))
            visible[-1]['last_ms']=t
        if t==0 or events or start is not None and t-start in (0,1300,1350,2700,6350,7700,8000):
            samples.append(dict(ms=t,front_gap_m=gap,visible=detected,cloud=len(cloud),
                                occupied=grid.count(100),y_m=o['y']-y if actor else None,
                                speed=o['speed'] if actor else None))
    require(start==stop*50,'对照未真实经过标线')
    if actor:
        expected = [(0,'q21_wait/1/place'),(start,'q21_cross/1/start')]
        if actor['center_hold_s']:
            expected.append((start+6350,'q21_cross/1/resume'))
            require(center==start+1350,'首次停在中心的时间')
        require(actions==expected and arrived==start+(7700 if actor['center_hold_s'] else 2700)
                and abs(min_margin-.35)<1.e-8 and visible and visible[0]['first_ms']>start and shadow_frames>0,'横穿触发、停留、开口净距或可见性')
    else:
        require(not actions and not visible,'无行人对照出现横穿动作或对象')
    return dict(frames=t//50+1,front_ms=start if actor else None,actions=actions,
                stop_center_ms=center,arrived_ms=arrived,visible=visible,
                wall_gap_m=min_margin if actor else None,samples=samples,
                occluded_frames=shadow_frames)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅检查已关闭的来源')
    state = closed/'S/runs/tad-sim'
    ledger = digest_file(state/'batches.sqlite')
    rows = approved(state)[0]
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    site = SiteMap.load(state,BUNDLE)
    control, = [r for r in rows if matches(r) and not r['params']['pedestrian']]
    walls = idle(control)['barriers']
    records = []
    for i,row in enumerate(rows):
        if not matches(row):
            continue
        geometry(site,row)
        require(positions(row)['start']['pose']==[ORIGIN[0]+10,ORIGIN[1],0.] and
                positions(row)['goal']['pose']==[ORIGIN[0]+90,ORIGIN[1],0.],'实际起终点')
        script = inputs(row,shape)
        require(walls==script['barriers'],'开口与无人对照不一致')
        actor = row['params']['pedestrian']
        orientations = [compare(row,shape,script,approach(shape,actor['front_gap_m'],yaw))
                        for yaw in (0.,.04,-.04)] if actor else []
        proof = verify(row,shape,script)
        records.append(dict(condition=row['id'],cid=digest(row),positions=[i*3+j for j in (1,2,3)],
                            candidate=digest(script),actor=actor,straight=proof,headings=orientations))
    require(len(records)==17 and len({digest(r['actor']) for r in records})==17 and
            len({n for r in records for n in r['positions']})==51 and
            digest_file(state/'batches.sqlite')==ledger,'行人条件、位置或台账变化')
    return dict(plan=PLAN,bundle=BUNDLE,source=closed.name,ledger=ledger,vehicle=digest_file(T100),
                origin=ORIGIN,road=ROAD,barriers=walls,conditions=records,formal_executed=0,
                headings=Counter(a['status'] for v in records for a in v['headings']),
                frames=sum(v['straight']['frames'] for v in records),
                note='沿用试跑 0.5 m × 0.5 m × 1.7 m 行人包络。核验脚本和参考位姿，不推断 P1 观测、决策或真实响应。')


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    print(json.dumps(check(parser.parse_args().closed.resolve(strict=True)),ensure_ascii=False,allow_nan=False))
