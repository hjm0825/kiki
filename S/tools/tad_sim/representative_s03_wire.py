"""离线走 S 的 ROS 发送和 CDR 解码，核实语义字段。没有启动节点，不代表 P1 实收。"""
import json
from math import cos, sin, dist
from types import SimpleNamespace

from adapter.editable_world import ego_box, materialize
from adapter.observation import Sensor
from adapter.tad_ros_runtime import TadRosRuntime
from first_cases import observation
from formal import digest,require
from formal_native_inputs import frozen_car
from probes.formal_wall_gap_check import runtime, wire
from representative_s03 import conditions, inputs, Runtime, trigger
from representative_s03_audit import published
from representative_s03_events import reference
from view_messages import decode


def sample(node, t, p, entities):
    data = {k:[] for k in ('/perception/prediction/objects','/occupancy_grid','/segmented_cloud_pure')}
    node.pub = {k:SimpleNamespace(publish=v.append) for k,v in data.items()}
    node.sim_ms,node.state = t,p
    minimum,_,_ = TadRosRuntime._traffic(node,None,entities)
    obs = node.observation
    require(not node.collision and minimum>0 and set(obs['cdr_zlib'])==set(data)
            and all(len(v)==1 for v in data.values()),'发送数量或参考接触')
    fields = {k:wire(k,t,obs['cdr_zlib'][k],v[0])[0] for k,v in data.items()}
    decoded = decode(obs,{},t)
    require(decoded['sample']==decoded['delivered']==t and not decoded['expired']
            and len(decoded['cloud'])==obs['cloud_points']
            and sum(b-a for a,b,v in decoded['grid']['spans'] if v==100)==obs['occupied'],
            '点云、栅格或采样时间不符')
    actors = {o['id']:o for o in entities}
    for obj in decoded['objects']:
        actor = actors[obj['id']]
        vx,vy = actor['speed']*cos(actor['yaw']),actor['speed']*sin(actor['yaw'])
        require(obj['kind']==actor['kind'] and len(obj['prediction'])==101
                and all(dist(q,[obj['x']+.1*k*vx,obj['y']+.1*k*vy])<1e-8
                        for k,q in enumerate(obj['prediction'])), '预测泄露后续脚本或缺少原定速度')
    return dict(ms=t,clearance_m=minimum,visible=[o['id'] for o in decoded['objects']],
                missed=obs['capture']['missed'],point_count=obs['cloud_points'],
                occupied=obs['occupied'],digest=fields)


def run():
    shape = frozen_car()['envelope_m']
    items = {}
    for n,row in conditions().items():
        if not trigger(row):
            continue
        node = runtime(shape)
        witness = Sensor(observation())
        runtime_ = Runtime(row)
        entities = {e['command']['id']:materialize(e['command'],None,0) for e in inputs(row)['barriers']}
        samples = []
        meeting = {1555:(100,150,500,1000,10000,17000,18350,20000,24550,24600,24650,25000,30000,40000,52650),
                   1558:(5000,15000,20000,21000,25000,32000,41000,44000,46000,47000,48000,50000,52000),
                   1561:(100,5000,10000,15000,17000,19000,20350)}
        for t,p in reference(row,shape):
            proof,action = runtime_.step(t,p)
            if action:
                cmd = action['command']
                if cmd['op']=='perception':
                    require(not node.sensor.apply(t,action['event'],cmd)
                            and not witness.apply(t,action['event'],cmd), '漏检被拒绝')
                elif 'kind' not in cmd:
                    if cmd['op']=='add':
                        entities[cmd['id']] = materialize(cmd,None,t)
                    elif cmd['op']=='remove':
                        del entities[cmd['id']]
            if t==0 or n==1762 or action or t in meeting.get(n,()) or n==1516 and t in (1300,1400,6350,6450,7800) or (
                    n==1564 and t in (21250,21350,21400,22000,24000,28000,44000)) or (
                    n==1576 and t in (10000,25000,28150,28250)) or (
                    n in (1786,1789) and t in (50,150,7050,7150)):
                truth = list(entities.values())
                if runtime_.actor:
                    truth.append({k:v for k,v in runtime_.actor.items() if k!='route'})
                actual = sample(node,t,p,truth)
                observed,ref = witness.step(t,p,truth)
                require(published(node.observation,t,observed,ref)==[str(i) for i in actual['visible']],
                        '传感器参考与原始三路字段不符')
                if runtime_.actor:
                    actual['actor_visible'] = runtime_.actor['id'] in actual['visible']
                    actual['ego_front_m'] = max(x for x,y in ego_box(p,shape))-150.
                samples.append(actual)
        if n==1555:
            require(not samples[0]['actor_visible'] and any(s['actor_visible'] and s['ego_front_m']<40.
                    for s in samples),'入口前未见对车')
        if n in (1558,1561):
            require(any(s['actor_visible'] for s in samples),'未实际观测等待或相遇车辆')
        if n==1762:
            require(sum(bool(s['missed']) for s in samples)==20 and
                    all(len(s['visible'])==2-int(150<=s['ms']<1150) for s in samples),
                    '漏检时段或对象数量')
        if n==1564:
            require(any(s['ms']>21300 and any(i>=3<<30 for i in s['visible']) for s in samples),
                    '倒退实速未进入观测')
        items[n] = dict(cid=digest(row),samples=samples)
    require(len(items)==9,'动态消息组数')
    return dict(phase='Q28-R1',groups=len(items),formal_executed=0,
                scope='离线参考位姿，S 三路消息序列化和原字段反解。未启动节点，不代表 P1 接收、触发或通行。',
                records=items)


if __name__ == '__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2,allow_nan=False))
