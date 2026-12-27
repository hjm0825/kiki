"""Q22.23 垂直横穿。按实际车头测距，核对目标中心时窗、真值和源端漏检。"""
from collections import Counter
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import yaml

from adapter import script_actor
from adapter.editable_world import ego_box
from adapter.observation import Sensor
from first_cases import observation
from first_trace import T100
from formal import PLAN, approved, digest, require
from probes.isolated import ROOT
from release_store import digest_file


def approach(shape,ms,d,yaw):
    return SimpleNamespace(x=50-d-shape['front']-.06+min(ms,100)*.001,y=0.,yaw=yaw)


def trigger(shape,d,yaw):
    previous = None
    for ms in range(0,151,50):
        pose = approach(shape,ms,d,yaw)
        gap = 50-max(x for x,y in ego_box(pose,shape))
        if previous is not None and previous>d>=gap:
            return ms,gap
        previous = gap
    raise ValueError('参考车头未过线')


def target(p,car):
    start,end = p['offset_m']
    require(abs(start)==4.5 and start==-end and not p['occlusion'] and not p['forced_stop'],'横穿路线')
    body = car['dimensions']
    if p['actor']=='行人':
        kind,length,width,height = 'pedestrian',.5,.5,1.7
    else:
        # 叉车仅用通用脚本车承载中心轨迹和漏检时钟，不作物理包络或类别接收判断。
        kind,length,width,height = 'vehicle',body['length_m'],body['width_m'],body['height_m']
    return dict(op='add',kind=kind,id=23,x=50.,y=start,yaw=math.copysign(math.pi/2,end),length=length,
                width=width,height=height,speed=0.,route=[[50.,0. if 'center_hold_s' in p else end]])


def verify(p,car):
    shape = car['envelope_m']
    d,v = p['trigger_gap_m'],p['speed_mps']
    starts = [trigger(shape,d,yaw) for yaw in (0,.04,-.04)]
    require([t for t,g in starts]==[100,50,50],'车头过线参考时刻')
    begin = starts[0][0]
    cmd = target(p,car)
    actor = script_actor.apply(script_actor.validate(cmd),None,0)
    start,end = p['offset_m']
    hold = p.get('center_hold_s',0)*1000
    drop = round(p.get('drop_s',0)*1000)
    center = begin+round(4500/v) if hold else None
    finish = begin+math.ceil(9000/v/50)*50+hold
    sensor = Sensor(observation())
    lost = []
    occupied = []
    seen = []
    stopped = resume = None
    for ms in range(0,finish+51,50):
        pose = approach(shape,ms,d,0.)
        actor = script_actor.advance(actor,ms)
        if ms==begin:
            action = dict(op='script',kind=cmd['kind'],id=23,speed=v)
            actor = script_actor.apply(script_actor.validate(action),actor,ms)
        if hold and stopped is None and actor['y']==0 and not actor['speed']:
            stopped = ms
        if stopped is not None and ms==stopped+hold:
            resume = ms
            action = dict(op='script',kind=cmd['kind'],id=23,speed=v,route=[[50.,end]])
            actor = script_actor.apply(script_actor.validate(action),actor,ms)
        if drop and stopped is not None and ms==stopped+p['drop_after_stop_s']*1000:
            fault = dict(op='perception',action='perturb',ego='Ego_001',target_id=actor['id'],
                         frames=drop//50,values=dict(miss_rate=1.))
            require(not sensor.apply(ms,'q22_cross',fault),'漏检设置失败')
        elapsed = max(ms-begin,0)
        if hold:
            elapsed -= min(max(ms-center,0),hold)
        y = start+math.copysign(min(9.,elapsed*v/1000),end)
        require(abs(y-actor['y'])<1e-8 and actor['created_ms']==0 and actor['source_ms']==ms,
                '横穿位置、创建或时钟变化')
        if abs(y)<=1.5:
            occupied.append(ms)
        # 在关键帧及干预窗口逐帧走真实感知。该检查不提供 ROS 接收证据。
        if ms in (0,begin,finish) or hold and center<=ms<=center+hold:
            sample,log = sensor.step(ms,pose,[script_actor.public(actor)])
            missing = bool(drop and center+1000<=ms<center+1500)
            require(sample and sample.ms==ms and log['capture']['missed']==([actor['id']] if missing else [])
                    and log['capture']['ids']==([] if missing else [actor['id']])
                    and bool(sample.cloud)==bool(sample.grid.count(100))==(not missing),
                    '真值、漏检或恢复不一致')
            (lost if missing else seen).append(ms)
    require(actor['y']==end and not actor['speed'] and stopped==center and len(lost)==drop//50 and
            (not hold or resume-stopped==5000) and (not lost or lost[-1]+50 in seen),'横穿终点或恢复')
    return dict(front_trigger=starts,center_in_lane_ms=[min(occupied),max(occupied)],stopped_ms=stopped,
                resume_ms=resume,finish_ms=finish,drop_ms=lost,sampled_sensor_frames=len(lost)+len(seen),
                actor=p['actor'],carrier=cmd['kind'],forklift_geometry_verified=False if p['actor']=='叉车' else None)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅核对关闭来源')
    car = yaml.safe_load(T100.read_bytes())
    records = [dict(condition=r['id'],cid=digest(r),positions=[i*3+j for j in (1,2,3)],**verify(r['params'],car))
               for i,r in enumerate(approved(closed/'S/runs/tad-sim')[0]) if r['category']=='S04' and r['clause']=='Q22.23']
    require(Counter(r['actor'] for r in records)=={'车辆':20,'叉车':20,'行人':20} and
            sum(len(r['drop_ms']) for r in records)==60,'横穿类别或漏检数')
    return dict(plan=PLAN,vehicle=digest_file(T100),source=closed.name,formal_executed=0,records=records,
                scope='仅测中心和感知时钟。叉车使用通用车轨迹载体，不证明叉车尺寸、类型和接收。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),allow_nan=False,ensure_ascii=False,indent=2))
