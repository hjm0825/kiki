"""对照前角越线与障碍投放。两端独立搭建事件实例，不替换现有生产运行器。"""
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

from adapter.editable_world import Owner,Receiver
from formal import PLAN,approved,digest,require
from formal_native_inputs import frozen_car
from formal_narrow_block import CheckClock,matches
from formal_crossing import matches as pedestrian
from formal_pose_event import PoseEvent,source
from probes.formal_crossing_check import datum
from probes.isolated import ROOT


def stream(row,shape,yaw):
    p = row['params']
    is_block = 'block' in p
    x = 200. if is_block else 210.-shape['front']-p['pedestrian']['front_gap_m']
    x -= .06
    # 先匀速经过标线，150 ms 起以 1 m/s² 减速至静止。只取触发邻域。
    for t in range(0,10001,50):
        tau = min(max(t/1000-.15,0.),1.)
        ds = min(.15,t/1000)+tau-tau*tau/2
        yield t,SimpleNamespace(x=x+ds*math.cos(yaw),y=370.+ds*math.sin(yaw),yaw=yaw,speed=1.-tau)


def pair(row,shape):
    cfg = source(row,shape)
    program = dict(events=cfg['draft']['events'],elements={})
    world = Owner(row['id'],1,shape,cfg['barriers'],[],program=program)
    sdk = Receiver(row['id'],1,program=program,shape=shape)
    for obj in (world,sdk):
        obj.runner = PoseEvent(row,shape,cfg)
    wanted = [('scene',e['event'],0,e['command']) for e in cfg['barriers']]
    return world,sdk,wanted


def exercise(row,shape,yaw):
    world,sdk,wanted = pair(row,shape)
    triggered = None
    clock = CheckClock()
    block = matches(row)
    p = row['params']
    previous = None
    log = []
    for t,pose in stream(row,shape,yaw):
        if block:
            remaining = 200.-pose.x
        else:
            remaining = datum(pose,shape)-p['pedestrian']['front_gap_m']
        if previous is not None and previous>0>=remaining:
            require(triggered is None,'多次越线')
            triggered = t
        previous = remaining
        world.runner.feed(t,pose)
        packet = json.loads(json.dumps(world.step(t,pose,[],[]),allow_nan=False))
        sdk.runner.feed(t,pose)
        entities = sdk.accept(t,packet,[],state=pose,expected_actions=wanted if t==0 else [])
        require(not packet['ego_contacts'] and not packet['script_contacts'] and
                all(not a['error'] and a['dispatch_ms']==a['effective_ms']==t for a in packet['results']),
                '动作回执或接触')
        events = [a for a in packet['results'] if a['origin']=='event']
        log.extend(events)
        if block:
            add = [e for e in events if e['command']['op']=='add']
            remove = [e for e in events if e['command']['op']=='remove']
            require(len(add)==int(t==triggered) and len(events)==len(add)+len(remove),'投放时刻或额外动作')
            clock.observe(t,pose.speed,bool(add),bool(remove),'clear' in p)
            if add:
                cmd = add[0]['command']
                # 用近侧角点沿车轴投影反算，不能拿后轴标线或近侧边中点代替。
                s,c = math.sin(yaw),math.cos(yaw)
                gap = (cmd['x']-1-pose.x)*c+(370.-pose.y)*s-.9*abs(s)-shape['front']
                require(abs(gap-p['block']['front_gap_m'])<1.e-8,'投放姿态净距')
            require(len(entities)==2+int(triggered is not None and clock.removed is None),'阻塞持续时间')
        else:
            start = [e for e in events if e['event'].endswith('/start')]
            require(len(start)==int(triggered==t) and len(entities)==5,'行人启动或开口')
            if start:
                require(start[0]['command']['speed']==p['pedestrian']['speed_mps'],'横穿速度')
    record = world.runner.record
    require(record==sdk.runner.record and record['ms']==triggered and triggered==(100 if block or not yaw else 50),
            '触发与实际姿态不一致')
    if block:
        require((clock.removed is not None)==('clear' in p),'清障条件')
    else:
        require(len(log)==2+int(bool(p['pedestrian']['center_hold_s'])),'横穿动作漏发或重复')
    return dict(transition=record,frames=t//50+1,events=digest(log),removed=clock.removed)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    shape = frozen_car()['envelope_m']
    records = []
    for i,r in enumerate(rows):
        if matches(r) or (pedestrian(r) and r['params']['pedestrian'] is not None):
            records.append(dict(cid=digest(r),positions=[3*i+j for j in (1,2,3)],clause=r['clause'],
                                samples=[exercise(r,shape,h) for h in (-.04,0.,.04)]))
    require(len(records)==24,'横穿和投放范围')
    return dict(plan=PLAN,source=closed.name,formal_executed=0,records=records,
                scope='标线邻域参考帧，独立注入两端候选事件引擎。不启动生产世界，不验证 P1 实收。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
