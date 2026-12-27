"""Q21.5 同位姿对照。仅改变通道两端，测试三路观测对视域外几何的敏感性。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import struct
import math
from types import SimpleNamespace as NS

from adapter.editable_world import Owner,Receiver
from formal import PLAN,approved,digest,require
from formal_narrow import ORIGIN,inputs
from formal_native_inputs import frozen_car
from probes.formal_wall_gap_check import runtime,wire
from probes.isolated import ROOT
from view_messages import decode

SAMPLES = (44.,45.,45.25,45.5,46.13,50.,53.87,54.5,54.75,55.,56.)
TOPICS = ('/perception/prediction/objects','/occupancy_grid','/segmented_cloud_pure')


def scan(row,shape,trim):
    from adapter.tad_ros_runtime import TadRosRuntime
    from rosidl_runtime_py.convert import message_to_ordereddict
    walls = deepcopy(inputs(row)['barriers'])
    require(trim in (0.,.25) and len(walls)==2,'端点对照')
    for wall in walls:
        c = wall['command']
        require(c['x']==ORIGIN[0]+60 and c['length']==40 and c['yaw']==0,'墙体轴线')
        c['length'] -= 2*trim
    wanted = [('scene',e['event'],0,e['command']) for e in walls]
    program = dict(events={},elements={})
    world = Owner(row['id'],1,shape,walls,[],program=program)
    sdk = Receiver(row['id'],1,program=program,shape=shape)
    results = []
    for j,s in enumerate((10.,)+SAMPLES):
        t = 50*j
        pose = NS(x=ORIGIN[0]+s,y=ORIGIN[1],yaw=0.,speed=0.)
        packet = json.loads(json.dumps(world.step(t,pose,[],[]),allow_nan=False))
        entities = sdk.accept(t,packet,[],expected_actions=wanted if not j else [],state=pose)
        require(len(entities)==2 and all(e['kind']=='static' and e['length']==40-2*trim
                and e['x']==ORIGIN[0]+60 for e in entities),'墙体真值')
        if not j:
            continue
        node = runtime(shape)
        data = {k:[] for k in TOPICS}
        node.pub = {k:NS(publish=v.append) for k,v in data.items()}
        node.sim_ms,node.state = t,pose
        TadRosRuntime._traffic(node,None,entities)
        obs = node.observation
        require(set(obs['cdr_zlib'])==set(TOPICS) and all(len(v)==1 for v in data.values()),'消息不全')
        fields = {k:wire(k,t,obs['cdr_zlib'][k],v[0])[0] for k,v in data.items()}
        parsed = decode(obs,{},t)
        require(parsed['sample']==parsed['delivered']==t and not parsed['expired'] and
                len(parsed['objects'])==2 and [o['id'] for o in parsed['objects']]==obs['capture']['ids']
                and all(o['kind']=='static' and len(o['prediction'])==101 and
                        all(pt==[o['x'],o['y']] for pt in o['prediction']) for o in parsed['objects']),
                '静物预测或时刻')
        grid = parsed['grid']
        occupied = [(a,b) for a,b,v in grid['spans'] if v==100]
        require((grid['width'],grid['height'])==(600,400) and
                sum(b-a for a,b in occupied)==obs['occupied'] and
                any(a<120000 for a,b in occupied) and any(b>120000 for a,b in occupied),'左右占用')
        half = row['params']['width_m']/2
        cloud = parsed['cloud']
        require(len(cloud)==obs['cloud_points'] and {y>0 for x,y in cloud}=={False,True} and
                all(-5.00001<=x<=25.00001 and half-1e-5<=abs(y)<=3.00001 for x,y in cloud),
                '左右点云超出实际通道')
        lo,hi = max(40+trim,s-5),min(80-trim,s+25)
        ends = []
        for o in parsed['objects']:
            x = o['x']-ORIGIN[0]
            a,b = x-o['length']/2,x+o['length']/2
            require(abs(a-lo)<1e-6 and abs(b-hi)<1e-6,'静态预测目标超出或未覆盖可见段')
            ends.append([a,b])
        xyz = list(struct.iter_unpack('<fff',bytes(data[TOPICS[2]][0].data)))
        require(len(xyz)==len(cloud) and all(math.isfinite(z) for _,_,z in xyz),'点云高度')
        results.append(dict(s_m=s,contact=node.collision,ends=ends,fields=fields,world=digest(entities),
            cloud_count=len(xyz),cloud_sorted=digest(sorted(xyz)),_xyz=xyz,
            _objects=message_to_ordereddict(data[TOPICS[0]][0])))
    return results


def differences(a,b,key=''):
    require(type(a)==type(b),'字段类型不一致')
    if isinstance(a,dict):
        require(a.keys()==b.keys(),'字段集合变化')
        for k in a:
            yield from differences(a[k],b[k],key+'.'+k)
    elif isinstance(a,(list,tuple)):
        require(len(a)==len(b),'对象字段长度变化')
        for i,(x,y) in enumerate(zip(a,b)):
            yield from differences(x,y,key+'['+str(i)+']')
    elif a!=b:
        yield key,a,b


def compare(base,other):
    require([r['s_m'] for r in base]==[r['s_m'] for r in other]==list(SAMPLES),'采样位置')
    records = []
    for a,b in zip(base,other,strict=True):
        s = a['s_m']
        require(a['world']!=b['world'] and set(a['fields'])==set(b['fields'])==set(TOPICS),'对照条件')
        same = [k for k in TOPICS if a['fields'][k]==b['fields'][k]]
        both = 45.25<=s<=54.75
        diff = list(differences(a['_objects'],b['_objects'])) if both else []
        distance = None
        if both and a['cloud_sorted']!=b['cloud_sorted']:
            distance = max(min(math.dist(p,q) for q in ys) for xs,ys in
                           ((a['_xyz'],b['_xyz']),(b['_xyz'],a['_xyz'])) for p in xs)
        records.append(dict(s_m=s,same=same,inside=45.25<s<54.75,
                            object_differences=diff,cloud_hausdorff_m=distance))
    return records


def verify(records):
    require(len(records)==13 and {round(v['width']*10) for v in records}==set(range(14,27)),'净宽范围')
    for item in records:
        require([v['s_m'] for v in item['comparison']]==list(SAMPLES),'测点范围')
        for a,b,c in zip(item['original'],item['shortened'],item['comparison'],strict=True):
            s = c['s_m']
            require(a['s_m']==b['s_m']==s and a['contact']==b['contact']==(item['width']<1.427)
                    and c['same']==[k for k in TOPICS if a['fields'][k]==b['fields'][k]],'消息对照不符')
            if not 45.25<=s<=54.75:
                require(not c['same'],'已进入视域的端点未改变观测')
                continue
            require(TOPICS[1] in c['same'] and a['cloud_count']==b['cloud_count'] and
                    all(abs(x-y)<=1e-10 for x,y in zip(sum(a['ends'],[]),sum(b['ends'],[]),strict=True)),
                    '栅格、点数或可见端点变化')
            if TOPICS[0] not in c['same']:
                require(c['object_differences'] and all(
                    k in {f'.objects[{i}].dimensions.{axis}' for i in (0,1) for axis in 'xy'}
                    and abs(x-y)<=1e-10 for k,x,y in c['object_differences']),'物体字段异常')
            if a['cloud_sorted']!=b['cloud_sorted']:
                require(c['cloud_hausdorff_m'] is not None and 0<=c['cloud_hausdorff_m']<=1e-10,
                        '点云几何差异')


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    shape = frozen_car()['envelope_m']
    records = []
    for i,row in enumerate(rows):
        if row['clause']!='Q21.5':
            continue
        base,other = [scan(row,shape,x) for x in (0.,.25)]
        records.append(dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],width=row['params']['width_m'],
                         original=base,shortened=other,comparison=compare(base,other)))
    verify(records)
    for item in records:
        for name in ('original','shortened'):
            for r in item[name]:
                del r['_objects'],r['_xyz']
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,
                scope='独立静态空间采样。缩短端点只用于灵敏度对照，不是正式场景。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
