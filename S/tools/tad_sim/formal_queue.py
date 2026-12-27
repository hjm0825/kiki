"""Q22.12–14 隔离前车编排。车道权限、故障事实和主车收到的信息单独核验。"""
from functools import lru_cache
import gzip
import hashlib
import json

from adapter.editable_world import object_id
from formal import PLAN, digest, require
from formal_follow import ORIGIN
from formal_scene import _source


@lru_cache(maxsize=1)
def _ids(path,stamp):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'停车前车清单')
    ids = {digest(r) for r in json.loads(raw)['conditions']
           if r['category']=='S04' and r['clause'] in ('Q22.12','Q22.13','Q22.14')}
    require(len(ids)==22,'停车条件范围')
    return ids


def matches(row):
    path = _source()
    st = path.stat()
    return digest(row) in _ids(path,(st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size))


def car(vehicle,ident):
    shape,dims = vehicle['envelope_m'],vehicle['dimensions']
    x,y = ORIGIN
    center = x+10+shape['front']+5+dims['length_m']/2
    if ident==23:
        center += dims['length_m']+5
    lateral = y+(shape['left']-shape['right'])/2
    return dict(op='add',kind='vehicle',id=ident,x=center,y=lateral,yaw=0.,
                length=dims['length_m'],width=dims['width_m'],height=dims['height_m'],
                speed=1.,route=[[x+198,lateral]])


def braking(events,cmd,at):
    ident = cmd['id']
    events[f'add_{ident}'] = dict(condition=dict(type='time',ms=0),actions=dict(place=dict(command=cmd)))
    cond = dict(type='distance',actor=object_id(cmd),points=[[cmd['x'],cmd['y']]],compare='ge',value=at)
    for step in range(0,40,8):
        key = f'brake_{ident}_{step:02d}'
        actions = {f'v{k}':dict(command=dict(op='script',kind='vehicle',id=ident,speed=(40-step-k)/40),
                                  delay_ms=50*k) for k in range(1,9)}
        events[key] = dict(condition=cond,actions=actions)
        cond = dict(type='complete',event=key)
    return key


def release(events,stop,delay,ident):
    cmd = dict(op='script',kind='vehicle',id=ident,speed=1.)
    events[f'resume_{ident}'] = dict(condition=dict(type='complete',event=stop,hold_ms=delay),
                                    actions=dict(go=dict(command=cmd)))


def inputs(row,vehicle):
    require(matches(row),'停车脚本漂移')
    p = row['params']
    fault = row['clause']=='Q22.14'
    if not fault:
        require(p['front_mps']==1 and p['brake_mps2']==.5 and p['gap_m']==5 and p['ego_mps']==0
                and p['lane_m']==3 and not p['overtake'] and p['front_vehicle']=='T100','跟车初态')
    events,elements = {},{}
    primary = car(vehicle,22)
    stop = braking(events,primary,p.get('at_m',20))
    if fault:
        require(p['world_failure'] and p['preserve_vehicle_id'],'故障车保留条件')
    else:
        hold = 1000*p['hold_s']
        if row['clause']=='Q22.13':
            require(not p['report_cause'],'禁止提供停因')
            release(events,stop,hold,22)
        elif 'permission_interval_s' not in p:
            other = braking(events,car(vehicle,23),18)
            release(events,other,hold,23)
            release(events,stop,hold,22)
        else:
            require(not p['fixed_permission'] and p['permission_interval_s']==5,'放行间隔')
            x,y = ORIGIN
            elements = dict(A=dict(kind='traffic',zone=22,entries=dict(entry='stop'),
                                   points=[[x+20,y-1.5],[x+50,y-1.5],[x+50,y+1.5],[x+20,y+1.5]]),
                            entry=dict(kind='trigger',points=[[x+20,y-1.5],[x+20,y+1.5]]),
                            stop=dict(kind='stop',area='A',points=[[x+30,y]]))
            ego_first = p['action']=='先放主车再放前车'
            release(events,stop,hold+(5000 if ego_first else 0),22)
            cmd = dict(op='permit',target='A',mode='once',
                       metadata=dict(request=row['id'],vehicle='Ego_001',visit=1))
            events['permission'] = dict(condition=dict(type='complete',event=stop,
                                                       hold_ms=hold+(0 if ego_first else 5000)),
                                        actions=dict(send=dict(command=cmd)))
    return dict(added=elements,events=events)
