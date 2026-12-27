"""离线反例驱动的事件检查。两端分别构造，不将参考位姿记作正式执行。"""
import json
from math import atan2,pi
from types import SimpleNamespace

from adapter.editable_world import Owner, Receiver, advance, box, ego_box, object_id
from adapter.observation import Sensor
from first_cases import observation
from formal import digest, require
from formal_narrow import ORIGIN
from probes.formal_pose_event_check import stream
import representative_s03 as s03
from representative_s03_sweep import actor_boundary, actor_wall, road_margin

X,Y = ORIGIN


def pair(row):
    cfg = s03.inputs(row)
    spec = s03.trigger(row)
    shape = s03.frozen_car()['envelope_m']
    token = row['id']
    world = Owner(token,1,shape,cfg['barriers'],[])
    sdk = Receiver(token,1,shape=shape)
    if spec:
        world.obstacle_trigger = s03.Runtime.from_spec(spec,shape)
        sdk.obstacle_trigger = s03.Runtime.from_spec(json.loads(json.dumps(spec)),shape)
    return world,sdk,[('scene',e['event'],0,e['command']) for e in cfg['barriers']]


def pose(s, v=0., lateral=0.):
    return SimpleNamespace(x=X+s,y=Y+lateral,yaw=0.,speed=v)


def reference(row,shape):
    n = s03.first(row)
    if n in (1516,1786,1789):
        yield from stream(row,shape,.04)
        return
    if n == 1762:
        for t in range(0,1301,50):
            yield t,pose(49.875+t/1000,1.)
        return
    begin = 29.95 if n == 1555 else 40.-shape['front']-.05
    end = {1555:30.4,1558:90.,1561:50.,1564:50.,1576:50.}[n]
    for t in range(0,76001,50):
        s = min(end,begin+t/1000)
        yield t,pose(s,float(s<end))


def reverse(row):
    """倒退分支独立复算。宿主未接入前不向通用脚本入口传入负速。"""
    runtime = s03.Runtime(row)
    log,back = [],[]
    for t,p in reference(row,runtime.shape):
        proof,action = runtime.step(t,p)
        other = runtime.actor
        if action:
            log.append(action)
        if runtime.reversed is not None:
            require(other['yaw']==pi and other['speed'] in (-1.,0.) and other['y']==Y,'倒退中车头翻转或横向漂移')
            if back:
                require(0 < other['x']-back[-1][1] <= .05+1e-8,'倒退位移未沿路线')
            back.append([t,other['x'],other['speed']])
            if not other['speed']:
                break
    require([a['event'] for a in log]==['s03_place','s03_enter','s03_wait','s03_reverse']
            and back and back[-1][2]==0 and back[-1][1]==X+98 and min(x for x,y in box(other))>X+80,
            '倒退退出未完成')
    return dict(steps=t//50+1,actions=log,reverse_steps=len(back),trace=digest(back),
                last=back[-1],scope='候选倒退推进器，通用脚本拒绝负速，待公共入口限定接入')


def exercise(row):
    n = s03.first(row)
    if n == 1564:
        return reverse(row)
    world,sdk,wanted = pair(row)
    sensor = Sensor(observation())
    log = []
    samples = []
    left_misses = []
    events = []
    correction = {}
    if n==1555:
        spawn = world.obstacle_trigger.spawn
        # 本对照主车只在这一闭区间上居中直行，取所有可能车身的并集保守核对。
        xs,ys = zip(*(ego_box(pose(29.95),world.shape)+ego_box(pose(30.4),world.shape)))
        ego_area = dict(x=(min(xs)+max(xs))/2,y=(min(ys)+max(ys))/2,yaw=0.,
                        length=max(xs)-min(xs),width=max(ys)-min(ys))
        def endpoint(d):
            tilt = dict(spawn,x=X+32.,y=Y+d,yaw=atan2(d,-6.))
            return road_margin([],box(tilt))
        correction = dict(previous_offset_m=2.,offset_m=1.8,previous_endpoint_m=endpoint(2.),
                          endpoint_m=endpoint(1.8),boundary_lower_m=float('inf'),
                          wall_lower_m=float('inf'),ego_lower_m=float('inf'))
    for t,p in reference(row,world.shape):
        if n==1555 and t:
            key = object_id(spawn)
            old = world.live[key]
            _,paths = advance(world.live,t)
            margin,hit,uncertain = actor_boundary(old,paths[key])
            require(margin>0 and hit is None and not uncertain, '对车行驶或转向越界')
            correction['boundary_lower_m'] = min(correction['boundary_lower_m'],margin)
            gap,hit,uncertain = actor_wall(old,paths[key],ego_area)
            require(gap>0 and hit is None and not uncertain,'对车避让期间与主车接触或未决')
            correction['ego_lower_m'] = min(correction['ego_lower_m'],gap)
            for oid,wall in world.live.items():
                if oid!=key:
                    gap,hit,uncertain = actor_wall(old,paths[key],wall)
                    require(gap>0 and hit is None and not uncertain,'对车避让期间墙体接触或未决')
                    correction['wall_lower_m'] = min(correction['wall_lower_m'],gap)
        packet = json.loads(json.dumps(world.step(t,p,[],[],channels={'perception':sensor.apply}),
                                       allow_nan=False))
        entities = sdk.accept(t,packet,[],expected_actions=wanted if not t else [],state=p)
        require(not packet['ego_contacts'] and not packet['script_contacts'] and
                all(not a['error'] and a['dispatch_ms']==a['effective_ms']==t for a in packet['results']),
                '场景或运行时动作被拒、接触或时刻变化')
        log.extend(a for a in packet['results'] if a['origin']=='formal')
        if n == 1762 or n == 1516 and t % 100 == 0 or n in (1786,1789) and t in (0,100,7050,7100):
            sample,observed = sensor.step(t,p,entities)
            if observed['capture']['missed']:
                left_misses.append(t)
            events.extend(observed['transitions'])
            samples.append(dict(t=t,truth=[o['id'] for o in entities],visible=observed['capture']['ids'],
                                grid_cells=sample.grid.count(100),cloud=len(sample.cloud)))
        if n == 1576 and packet['formal_obstacle']['script_stop_ms'] is not None:
            break
        if n == 1561 and packet['formal_obstacle']['script_stop_ms'] is not None:
            break
        if n == 1555 and entities[-1]['x']==X+4. and not entities[-1]['speed']:
            break
    expected = {1516:['place','cross','resume'],1555:['place','enter'],1558:['place'],
                1561:['place','enter','wait'],1576:['place','enter','collision_stop'],
                1762:['wall_drop'],1786:['block'],1789:['block','clear']}
    require([r['event'] for r in log] == ['s03_'+k for k in expected[n]], '动作次序')
    if n == 1516:
        require(log[1]['effective_ms']==50 and log[-1]['effective_ms']==6400
                and not any(i>=3<<30 for i in samples[0]['visible'])
                and any(i>=3<<30 for sample in samples for i in sample['visible']), '横穿启动、停留或遮挡错误')
    if n==1555:
        require(entities[-1]['x']==X+4. and entities[-1]['y']==Y+1.8 and not entities[-1]['speed']
                and correction['previous_endpoint_m']<0<correction['boundary_lower_m']
                and correction['endpoint_m']>0,'对车退出终态或原斜行反例')
    if n == 1762:
        require(left_misses == list(range(150,1150,50)) and [a['action'] for a in events]==['perturb','recover']
                and all(len(s['truth'])==2 and len(s['visible'])==2-int(s['t'] in left_misses) for s in samples),
                '真实墙体、漏检次数或恢复')
    if n in (1786,1789):
        require(log[0]['effective_ms']==100 and (n==1786 or log[-1]['effective_ms']==7100),
                '阻塞或低速清障时刻')
    return dict(steps=t//50+1,actions=log,final_proof=packet['formal_obstacle'],missed_ms=left_misses,
                sampling=events,sample_digest=digest(samples),samples=len(samples),
                scope='隔离 Owner、Receiver 注入独立候选触发器，参考位姿，无 P1 或真实调度',
                **(dict(pull_out=correction) if correction else {}))


def check():
    items = {str(n):exercise(row) for n,row in s03.conditions().items() if s03.trigger(row)}
    require(len(items) == 9, '动态组数')
    return dict(phase='Q28-R1',formal_executed=0,records=items)


if __name__ == '__main__':
    print(json.dumps(check(),ensure_ascii=False,indent=2,allow_nan=False))
