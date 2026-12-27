"""Q21.14 配对检查。相同位姿下区分文件、实体和 ROS 感知输入。"""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from adapter.editable_world import Owner,Receiver
from formal import PLAN,approved,digest,require
from formal_narrow import inputs,ORIGIN
from formal_native_inputs import frozen_car
from probes.formal_wall_gap_check import runtime,wire
from probes.isolated import ROOT
from view_messages import decode


def sample(row,shape):
    from adapter.tad_ros_runtime import TadRosRuntime
    walls = inputs(row)['barriers']
    wanted = [('scene',e['event'],0,e['command']) for e in walls]
    program = dict(events={},elements={})
    world = Owner(row['id'],1,shape,walls,[],program=program)
    sdk = Receiver(row['id'],1,program=program,shape=shape)
    topics = ('/perception/prediction/objects','/occupancy_grid','/segmented_cloud_pure')
    frames = []
    x,y = ORIGIN
    # 各帧是独立空间采样，不把相邻样点串成车辆运动。
    for j,s in enumerate((20.,25.,35.,45.,47.5)):
        ms = 50*j
        pose = SimpleNamespace(x=x+s,y=y,yaw=0.,speed=0.)
        packet = json.loads(json.dumps(world.step(ms,pose,[],[]),allow_nan=False))
        entities = sdk.accept(ms,packet,[],expected_actions=wanted if not ms else [],state=pose)
        require(len(entities)==len(walls) and all(e['kind']=='static' and e['native_type']==-1
                and e['source']=='S' and e['speed']==0 for e in entities),'静物真值')
        node = runtime(shape)
        data = {k:[] for k in topics}
        node.pub = {k:SimpleNamespace(publish=v.append) for k,v in data.items()}
        node.sim_ms,node.state = ms,pose
        clearance,_,_ = TadRosRuntime._traffic(node,None,entities)
        obs = node.observation
        require(not node.collision and clearance>0 and set(obs['cdr_zlib'])==set(topics)
                and all(len(v)==1 for v in data.values()),'感知通道或参考接触')
        hashes = {k:wire(k,ms,obs['cdr_zlib'][k],v[0])[0] for k,v in data.items()}
        objects = decode(obs,{},ms)['objects']
        require(len(objects)==(0 if s==20 else len(walls)) and all(o['kind']=='static'
                and len(o['prediction'])==101 for o in objects),'视域或静态预测')
        frames.append(dict(s_m=s,world=digest(entities),count=len(objects),messages=hashes))
    return dict(barriers=digest(walls),frames=frames)


def compare(single,pair,door):
    require(pair==door,'相同占地的输入已经可以区分，请重核对象语义')
    require(single['barriers']!=pair['barriers'] and len(pair['frames'])==5,'单墙对照')
    for a,b in zip(single['frames'],pair['frames'],strict=True):
        require(a['s_m']==b['s_m'] and a['world']!=b['world'],'位姿或真值对照')
        visible = a['s_m']>=25
        require((a['count'],b['count'])==((1,2) if visible else (0,0)) and
                len(a['messages'])==3 and a['messages'].keys()==b['messages'].keys() and
                all((v!=b['messages'][k])==visible for k,v in a['messages'].items()),'对照未区分真实几何')


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows,_,_,_ = approved(closed/'S/runs/tad-sim')
    shape = frozen_car()['envelope_m']
    selected = [(i,r) for i,r in enumerate(rows) if r['clause']=='Q21.14' or
                (r['clause']=='Q21.1' and r['params']['width_m'] in (1.4,1.8,2.2))]
    records,doors,cases = [],{},{}
    for i,r in selected:
        p = r['params']
        obs = sample(r,shape)
        records.append(dict(cid=digest(r),positions=[3*i+j for j in (1,2,3)],**obs))
        if r['clause']=='Q21.1':
            doors[p['width_m']] = obs
        else:
            cases[p['wall_side'],p['wall_m'],bool(p['opposite_cargo_m'])] = obs
    require(len(cases)==12 and len(doors)==3 and len(records)==15,'货物、单墙与复用门洞范围')
    for side in ('左','右'):
        for wall,gap in [(2.3,1.4),(2.1,1.8),(1.9,2.2)]:
            compare(cases[side,wall,False],cases[side,wall,True],doors[gap])
    return dict(plan=PLAN,source=closed.name,formal_executed=0,records=records,
                scope='静止空间样点，屏蔽 CDR 对齐填充后比较完整字段，不启动节点，不代表 P1 收到。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
