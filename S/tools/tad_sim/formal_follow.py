"""Q22.2–6、9–11 的直道前车脚本。用既有 S 事件与车速指令，不授予正式派发资格。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math

import yaml

from adapter.editable_world import object_id
from first_trace import T100
from formal import PLAN,digest,require
from formal_scene import _source
from pilot_yard import ORIGINS,ROADS

ORIGIN=ORIGINS['follow']
ROAD,=ROADS['follow']
CLAUSES=frozenset(f'Q22.{i}' for i in (2,3,4,5,6,9,10,11))
STEP=50


@lru_cache(maxsize=1)
def _identities(path,stamp):
    raw=gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'直道跟车清单')
    rows=json.loads(raw)['conditions']
    ids=frozenset(digest(r) for r in rows if r['category']=='S04' and r['clause'] in CLAUSES)
    require(len(ids)==112,'直道跟车覆盖')
    return ids


def matches(row):
    path=_source()
    stat=path.stat()
    return digest(row) in _identities(path,(stat.st_dev,stat.st_ino,stat.st_size,stat.st_ctime_ns))


def ramps(clause,p):
    """每段从前段实际完成时刻起计时，返回保持秒数、目标速度、变速幅度。"""
    if clause=='Q22.2':
        return
    if clause in ('Q22.3','Q22.4','Q22.9'):
        yield 0,p['target_mps'],p['brake_mps2']
    elif clause=='Q22.5':
        yield 0,p['target_mps'],p['accel_mps2']
    elif clause=='Q22.6':
        high,low=p['cycle_mps']
        for i in range(p['cycles_count']):
            yield p['each_hold_s'] if i else 0,high,p['accel_mps2']
            yield p['each_hold_s'],low,p['brake_mps2']
    else:
        require(clause in ('Q22.10','Q22.11'),'无对应的前车变速序列')
        for i in range(p['cycles_count']):
            yield p['cruise_per_cycle_s'] if i else 0,p['target_mps'],p['brake_mps2']
            yield p['hold_s'],p['resume_mps'],p['accel_mps2']


def inputs(row):
    require(matches(row),'未经核验的直道跟车条件')
    p=row['params']
    require(p['length_m']==200 and p['lane_m']==3 and p['ego_mps']==0 and p['limit_mps']==1.5
            and p['front_vehicle']=='T100' and not p['overtake'] and not p.get('borrow')
            and p['observe_s']==(180 if row['clause']=='Q22.11' else 90),'直道初态')
    car=yaml.safe_load(T100.read_bytes())
    shape,body=car['envelope_m'],car['dimensions']
    x,y=ORIGIN
    x0=x+10+shape['front']+p['gap_m']+body['length_m']/2
    y0=y+(shape['left']-shape['right'])/2
    v=p['front_mps']
    cmd=dict(op='add',kind='vehicle',id=22,x=x0,y=y0,yaw=0.,length=body['length_m'],
             width=body['width_m'],height=body['height_m'],speed=v,route=[[x+198,y0]])
    events=dict(q22_follow=dict(condition=dict(type='time',ms=0),actions=dict(spawn=dict(command=cmd))))
    previous=None
    for hold,target,rate in ramps(row['clause'],p):
        ticks=abs(target-v)*1000/(rate*STEP)
        require(ticks>0 and math.isclose(round(ticks),ticks,abs_tol=1e-8),'变速终点须与仿真步对齐')
        ticks=round(ticks)
        # 小段串联，避免每帧携带整条速度曲线。只有前一段收到全部生效回执才接续。
        for start in range(0,ticks,8):
            if previous is None:
                condition=dict(type='distance',actor=object_id(cmd),points=[[x0,y0]],compare='ge',value=p['at_m'])
            else:
                condition=dict(type='complete',event=previous,hold_ms=0 if start else hold*1000)
            actions={}
            for k in range(start+1,min(ticks,start+8)+1):
                speed=target if k==ticks else round(v+(target-v)*k/ticks,10)
                change=dict(op='script',kind=cmd['kind'],id=cmd['id'],speed=speed)
                actions[f'v{k-start}']=dict(command=change,delay_ms=STEP*(k-start))
            previous=f'q22_segment_{len(events):03d}'
            events[previous]=dict(condition=condition,actions=actions)
        v=target
    return dict(barriers=[],draft=dict(events=events))
