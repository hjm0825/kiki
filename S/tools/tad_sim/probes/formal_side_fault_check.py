"""Q25.7–8，仅检查源端输入及试跑观察器的适用边界。"""
from pathlib import Path
import json
import sys

import yaml

from adapter import script_actor as actor
from adapter.adapter_core import Pose2D, convex_polygons_distance
from adapter.editable_world import box, ego_box
from adapter.observation import Sensor
from adapter.sensor_config import factory
from adapter.traffic_map import side_observation
from first_trace import T100
from formal import PLAN, approved, digest, require
from pilot_business import build
from probes.isolated import ROOT


def observe(sensor,t,pose,shape,area,target):
    obj = actor.public(target)
    truth = convex_polygons_distance(ego_box(pose,shape),box(obj))
    pilot = side_observation(area,pose,shape,[obj])
    sample,log = sensor.step(t,pose,[obj])
    if sample is None:
        require(log['state']=='interrupted' and log['capture'] is None and
                log['delivered_ms'] is None,'中断时交付了观测')
    else:
        require(log['delivered_ms']==sample.ms==t and
                log['capture']['ids']==[v['id'] for v in sample.objects] and
                all('route' not in v for v in sample.objects),'交付样本或路线泄漏')
    return dict(ms=t,truth_id=obj['id'],distance_m=truth,pilot_target=pilot['target'],
                pilot_occupied=pilot['occupied'],state=log['state'],capture=log['capture'])


def exercise(key,template,shape):
    draft = build(template,150.,370.)['draft']
    area = draft['added']['q25_area']
    cmd = draft['events']['q25_side']['actions']['place']['command']
    pose = Pose2D(190.,370.,0.)
    sensor = Sensor(factory())
    if key=='目标实际横穿':
        cmd = dict(cmd,speed=1.,route=[[190.,365.]])
    target = actor.apply(actor.validate(cmd),None,0)
    frames = []
    for t in range(0,10001 if key=='目标实际横穿' else 5101,50):
        if t==50 and key in ('短暂漏检','持续断流'):
            args = (dict(action='perturb',values=dict(miss_rate=1.),frames=1)
                    if key=='短暂漏检' else dict(action='interrupt'))
            require(not sensor.apply(t,'q25',dict(op='perception',ego='Ego_001',**args)),'传感器故障注入')
        if t==50 and key=='目标编号变化':
            target = actor.apply(actor.validate(dict(cmd,id=26)),None,t)
        target = actor.advance(target,t)
        frames.append(observe(sensor,t,pose,shape,area,target))
    initial = frames[0]
    require(initial['pilot_occupied'] and initial['state']=='observed','首帧未实际观测')
    contacts = [f['ms'] for f in frames if f['distance_m']<1e-8]
    if key=='目标实际横穿':
        require(contacts and not frames[-1]['pilot_occupied'] and frames[-1]['distance_m']>3 and
                all(not f['pilot_occupied'] for f in frames if f['distance_m']<1e-8 and
                    f['ms']>contacts[0]+50),'横穿区间')
    else:
        require(all(abs(f['distance_m']-2.95)<1e-8 for f in frames),'真值几何改变')
        for f in frames[1:]:
            t = f['ms']
            if key=='短暂漏检' and t==50:
                require(f['state']=='empty' and f['capture']['missed']==[initial['truth_id']],'漏检')
            elif key=='持续断流':
                require(f['state']=='interrupted','提前恢复')
            else:
                require(f['state']=='observed' and f['capture']['ids']==[f['truth_id']],'编号或样本')
            if key=='目标编号变化':
                require(f['truth_id']!=initial['truth_id'] and f['pilot_target'] is None,'试跑观察器编号边界')
    points = {0,50,100,frames[-1]['ms']}
    if contacts:
        points.update((contacts[0],contacts[-1]))
    return dict(frames=len(frames),contact_ms=([contacts[0],contacts[-1]] if contacts else None),
                samples=[f for f in frames if f['ms'] in points],algorithm_ack=None)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    template, = [r for r in rows if r['clause']=='Q25.4' and r['params']['side']=='左'
                 and r['params']['clearance_m']==2.95]
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    records = []
    for i,row in enumerate(rows):
        if row['clause'] not in ('Q25.7','Q25.8'):
            continue
        p = row['params']
        key = p.get('fault') or p['overlap']
        pending = key in ('必需规则加载失败','Traffic 未放行','外部停障','月台限速')
        records.append(dict(condition=row['id'],cid=digest(row),positions=[i*3+j for j in (1,2,3)],
                            key=key,pending_injection=pending,reference=None if pending else exercise(key,template,shape)))
    require(len(records)==8 and sum(x['pending_injection'] for x in records)==4,'侧方补充范围')
    return dict(source=closed.name,plan=PLAN,template=digest(template),records=records,formal_executed=0,
                scope='静止主车输入反例。换号重建脚本真值，横穿记录50毫秒离散接触首末帧，采至10000毫秒。未执行闭环。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
