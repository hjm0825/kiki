"""Q21.15 走实际世界端、接收端和 ROS 序列化路径。消息仅进入本进程内存，未启动节点。"""
import argparse
import base64
from collections import Counter
import json
import hashlib
from pathlib import Path
from types import SimpleNamespace
import zlib

import yaml

from adapter.adapter_core import _point_segment_distance, convex_polygons_distance
from adapter.editable_world import Owner, Receiver, box, ego_box, object_id
from adapter.observation import Sensor
from business_elements import inspect
from first_cases import observation
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_scene import BUNDLE
from formal_wall_gap import ORIGIN, matches, inputs, quantities, check_side, channel_signature
from pilot import geometry, positions
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap
from view_messages import CDR, cloud, decode, detections, grid


class Layout(CDR):
    def __init__(self, payload):
        super().__init__(payload)
        self.padding = set()

    def take(self,n,align=1):
        offset = self.i
        value = super().take(n,align)
        self.padding.update(range(offset+4,self.i-n+4))
        return value


def aligned(raw,repeat,offsets):
    require(len(raw)==len(repeat) and all(4<=i<len(raw) for i in offsets),'CDR 消息长度或对齐位置')
    filled,other = bytearray(raw),bytearray(repeat)
    count = 0
    for i in offsets:
        count += filled[i]!=other[i]
        filled[i] = other[i] = 0
    require(filled==other,'两份序列化消息在实际字段上有差异')
    return hashlib.sha256(filled).hexdigest(),count


def wire(topic,ms,payload,message):
    from rclpy.serialization import deserialize_message,serialize_message
    c = Layout(payload)
    stamp,reference = c.header()
    require(stamp==ms+1000 and reference==('map' if topic.endswith('objects') else 'base_link'),
            '观测源时刻或坐标系')
    if topic.endswith('objects'):
        detections(c,stamp)
    elif topic=='/occupancy_grid':
        grid(c)
    else:
        require(topic=='/segmented_cloud_pure','未知感知通道')
        cloud(c)
    c.finish()
    raw = zlib.decompress(base64.b64decode(payload,validate=True))
    repeat = serialize_message(message)
    require(deserialize_message(raw,type(message))==deserialize_message(repeat,type(message)),
            '内存消息与记录的 ROS 字段不一致')
    return aligned(raw,repeat,c.padding)


def runtime(shape):
    sensor = Sensor(observation())
    require(sensor.config['hz']==20 and sensor.config['mode']=='ideal' and sensor.view.opaque and
            not sensor.config['delay_ms'],'参考传感器配置')
    return SimpleNamespace(sensor=sensor,spec=dict(envelope_m=shape),grid_spec=sensor.view.grid,collision=False)


def observe(node, ms, pose, entities):
    from adapter.tad_ros_runtime import TadRosRuntime
    topics = ('/perception/prediction/objects','/occupancy_grid','/segmented_cloud_pure')
    data = {k:[] for k in topics}
    node.pub = {k:SimpleNamespace(publish=data[k].append) for k in topics}
    node.sim_ms,node.state = ms,pose
    minimum,_,_ = TadRosRuntime._traffic(node,None,entities)
    obs = node.observation
    require(not node.collision and minimum>0 and set(obs['cdr_zlib'])==set(topics) and
            all(len(v)==1 for v in data.values()),'发送消息数量不符或参考车身接触')
    layout = {k:wire(k,ms,obs['cdr_zlib'][k],v[0]) for k,v in data.items()}
    semantic = {k:v[0] for k,v in layout.items()}
    padding = sum(v[1] for v in layout.values())
    parsed = decode(obs,{},ms)
    groups = quantities(parsed,obs,ms,ORIGIN[1])
    for side,group in groups.items():
        group['signature'] = channel_signature(parsed,side)
    return minimum,obs,groups,semantic,padding


def verify(row,shape,scene):
    p = row['params']
    side = p['side']
    other = '右' if side=='左' else '左'
    n = p.get('drop_frames',0)
    setup = inspect({},scene['draft'],actors=set())
    require(not setup['issues'],'真实缺口或单侧漏检的业务草稿')
    program = dict(events=scene['draft'].get('events',{}),elements=setup['elements'])
    walls = scene['barriers']
    commands = {object_id(e['command']):e['command'] for e in walls}
    wanted = [('scene',e['event'],0,e['command']) for e in walls]
    token = row['id']
    world = Owner(token,1,shape,walls,[],program=program)
    sdk = Receiver(token,1,program=program,shape=shape)
    active,control = runtime(shape),runtime(shape)
    x,y = ORIGIN
    sign = 1 if side=='左' else -1
    affected = [key for key,w in commands.items() if (w['y']-y)*sign>0]
    require(len(affected)==(1 if n else 2) and len(commands)==len(affected)+1,'单侧墙体数量')
    samples,events = [],[]
    trigger,previous = None,None
    for ms in range(0,301+n*50,50):
        pose = SimpleNamespace(x=x+49.875+ms/1000,y=y,yaw=0.,speed=1.)
        if previous is not None and previous<x+50<=pose.x:
            require(trigger is None,'重复经过触发线')
            trigger = ms
        previous = pose.x
        packet = json.loads(json.dumps(world.step(ms,pose,[],[],channels={'perception':active.sensor.apply}),
                                       allow_nan=False))
        entities = sdk.accept(ms,packet,[],expected_actions=wanted if not ms else [],state=pose)
        require(not packet['script_contacts'] and not packet['ego_contacts'] and
                len(entities)==len(commands) and {o['id'] for o in entities}==commands.keys() and
                all(o['created_ms']==0 and o['source']=='S' and o['kind']=='static' and not o['speed'] and
                    box(o)==box(commands[o['id']]) for o in entities),'墙体真值移动、移除、缺失或接触')
        events.extend(r for r in packet['results'] if r['origin']=='event')
        minimum,o,groups,active_fields,pad = observe(active,ms,pose,entities)
        normal,ref,baseline,control_fields,ref_pad = observe(control,ms,pose,entities)
        dropped = bool(n and trigger is not None and trigger<=ms<trigger+n*50)
        first = bool(n and trigger==ms)
        recovery = bool(n and trigger is not None and ms==trigger+n*50)
        require(minimum==normal==min(convex_polygons_distance(ego_box(pose,shape),box(a)) for a in entities),
                '感知干预改变了真实净距')
        require([(r['action'],r['effective_ms']) for r in o['transitions']]==
                ([('perturb',ms)] if first else [('recover',ms)] if recovery else []),'干预和恢复次数')
        require(groups[other]==baseline[other] and o['capture']['missed']==(affected if dropped else []) and
                not o['capture']['false_ids'] and not o['capture']['offsets_m'],'另一侧观测、指定漏检或额外扰动')
        if dropped:
            override = o['override']
            require(override['effective_ms']==trigger and override['remaining']==n-(ms-trigger)//50 and
                    override['command']['target_id']==affected[0] and override['command']['frames']==n and
                    override['command']['values']==dict(miss_rate=1.) and o['sample_event']==override['event'],
                    '目标、帧数或干预范围')
        else:
            require(o['override'] is None and active_fields==control_fields,'非漏检帧与对照不一致')
        check_side(groups,side,dropped)
        require((groups[side]['signature']!=baseline[side]['signature'])==dropped,
                '感知变化的时段与应漏检时段不符')
        if not n:
            require(set(groups[side]['ids'])==set(affected),'真实缺口前后两段未共同可见')
        samples.append(dict(ms=ms,missed=dropped,truth_clearance_m=minimum,channels=groups,
                            current=digest(active_fields),baseline=digest(control_fields),alignment_differences=pad+ref_pad,
                            raw=digest(o['cdr_zlib']),ref_raw=digest(ref['cdr_zlib'])))
    end = trigger+n*50
    require(trigger==150 and len(events)==int(bool(n)) and
            all(not a['error'] and a['effective_ms']==a['dispatch_ms']==a['trigger_ms']==trigger for a in events)
            and [s['ms'] for s in samples if s['missed']]==list(range(trigger,end,50)) and
            len({s['current'] for s in samples})==len(samples),'漏检、恢复或数据刷新时刻')
    # 与感知无关的世界几何。取缺口中心点在两墙之间的最近距离作反证。
    point = (x+60,y+sign)
    gap = min(_point_segment_distance(point,poly[i-1],pnt) for key in affected
              for poly in [box(commands[key])] for i,pnt in enumerate(poly))
    require(abs(2*gap-p.get('hole_length_m',0))<1.e-8,'缺口中心至真值墙体距离')
    return dict(side=side,wall_ids=affected,frames=n,physical_hole_m=2*gap,events=events,
                start_ms=trigger if n else None,recovery_ms=end if n else None,samples=samples)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅核对已关闭的正式来源')
    state = closed/'S/runs/tad-sim'
    ledger = digest_file(state/'batches.sqlite')
    rows = approved(state)[0]
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    site = SiteMap.load(state,BUNDLE)
    records = []
    for i,row in enumerate(rows):
        if not matches(row):
            continue
        geometry(site,row)
        require(positions(row)['start']['pose']==[ORIGIN[0]+10,ORIGIN[1],0.],'侧墙初态')
        scene = inputs(row)
        records.append(dict(cid=digest(row),case=row['cases'][0],condition=row['id'],scene=digest(scene),
                            positions=[3*i+j for j in (1,2,3)],**verify(row,shape,scene)))
    counts = Counter(r['case'] for r in records)
    require(counts=={'S03-11':10,'S03-12':10} and len({s for r in records for s in r['positions']})==60
            and sum(r['frames'] for r in records)==76 and ledger==digest_file(state/'batches.sqlite'),
            '单侧漏检和真实缺口计划或历史台账')
    return dict(plan=PLAN,source=closed.name,ledger=ledger,bundle=BUNDLE,vehicle=digest_file(T100),
                groups=counts,frames=sum(len(r['samples']) for r in records),records=records,
                formal_executed=0,note='参考位姿经过 50 m 标线，消息保存在内存。未运行算法，未核对实际订阅。')


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('closed',type=Path)
    print(json.dumps(check(p.parse_args().closed.resolve(strict=True)),ensure_ascii=False,allow_nan=False))
