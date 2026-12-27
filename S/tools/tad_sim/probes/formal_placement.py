"""用 SDK 两端实际的初始化逻辑复查首帧，并确认次帧实体持续存在。

不运行车辆或改变准入。几何吻合、初始布置有效、完成正式实测分别取证。
"""
import argparse
from collections import Counter
import json
from pathlib import Path
from types import SimpleNamespace

import yaml

from adapter.editable_world import Owner,Receiver,object_id,schedule
from adapter.formal_obstacles import definition
from first_trace import T100
from formal import PLAN,approved,digest,require
import formal_narrow as narrow
import formal_scene as scene
from release_store import digest_file


def exercise(entries,pose,shape,spec=None):
    entries=schedule(entries)
    require(all(e['at_ms']==0 and e['command']['op']=='add' and 'kind' not in e['command']
                for e in entries),'初态检查仅接受零时刻固定静障')
    inputs=dict(events={},elements={})
    if spec is not None:
        inputs['formal_obstacle']=spec
    token='placement'
    state=SimpleNamespace(x=pose[0],y=pose[1],yaw=pose[2],speed=0.)
    owner=Owner(token,1,shape,entries,[],program=inputs)
    sdk=Receiver(token,1,program=inputs,shape=shape)
    expected=[('scene',e['event'],0,e['command']) for e in entries]
    initial=None
    for ms in (0,50):
        packet=json.loads(json.dumps(owner.step(ms,state,[],[]),allow_nan=False))
        require(not packet['ego_contacts'] and not packet['script_contacts'],'初始实体接触')
        errors=[r for r in packet['results'] if r['error']]
        try:
            objects=sdk.accept(ms,packet,[],expected_actions=expected if ms==0 else [],state=state)
        except RuntimeError as exc:
            if not errors or ms!=0:
                raise
            first=errors[0]
            reason="初始路障 {} 未生效：{}".format(first['command']['id'],first['error'])
            if str(exc)!=reason:
                raise
            return dict(accepted=False,ms=ms,errors=errors,receiver=reason)
        require(not errors and len(objects)==len(entries),'接收端漏检或初始数量不符')
        for obj,e in zip(objects,entries):
            cmd=e['command']
            require(obj['id']==object_id(cmd) and obj['kind']=='static' and obj['source']=='S'
                    and obj['speed']==0 and obj['created_ms']==0
                    and all(obj[k]==cmd[k] for k in ('x','y','yaw','length','width','height')),
                    '首两帧实体与初始指令不符')
        if ms==0:
            initial=objects
        require(initial==objects,'次帧实体变化')
    return dict(accepted=True,ms=50,entities=len(initial),entities_sha256=digest(initial))


def placement(row,shape):
    spec=None
    if narrow.matches(row):
        entries=narrow.inputs(row)['barriers']
        x,y=narrow.ORIGIN
        pose=[x+row['params']['start_m'],y,0.]
    else:
        entries=scene.inputs(row)['barriers']
        pose=scene.positions(row)['start']['pose']
        if scene.event_supported(row):
            spec=definition(row,entries,scene.layout(row)[0])
    return exercise(entries,pose,shape,spec)


def check(state):
    rows,candidates,_,_=approved(state)
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    records=[]
    for i,row in enumerate(rows):
        if not (scene.eligible(row,candidates) or narrow.matches(row)):
            continue
        records.append(dict(cid=digest(row),condition=row['id'],category=row['category'],
                            clause=row['clause'],positions=[i*3+r for r in (1,2,3)],
                            **placement(row,shape)))
    counts=Counter(r['category'] for r in records)
    require(counts==dict(S01=88,S02=121,S03=99) and
            len({p for r in records for p in r['positions']})==3*len(records),'首帧复查范围')
    return dict(plan=PLAN,vehicle=digest_file(T100),groups=counts,
                accepted=Counter(r['category'] for r in records if r['accepted']),
                rejected=Counter(r['category'] for r in records if not r['accepted']),
                formal_executed=0,records=records)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    out=parser.parse_args().closed.resolve()
    require((out/'after.json').read_bytes()==(out/'before.json').read_bytes(),'仅核对已关闭的来源')
    print(json.dumps(check(out/'S/runs/tad-sim'),ensure_ascii=False,allow_nan=False))
