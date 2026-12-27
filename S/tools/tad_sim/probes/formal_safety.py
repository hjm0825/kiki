"""停派实录的独立整车复查。与采集程序分离，拒控后仍须核对剩下每个区间。"""
import argparse
import json
import math
from pathlib import Path
from types import SimpleNamespace

import yaml

from adapter.editable_world import box,object_id
from first_trace import T100
from formal import approved,digest,require
from formal_archive import Catalog
from formal_obstacle_review import ObstacleAudit
from formal_review import readback,_actions
from formal_scene import eligible,hashes,inputs
import formal_stop
from formal_sweep import examine
from probes.isolated import ROOT
from release_store import digest_file


def scan(frames,*,bounds,shape,barriers,epoch,token,deny=None,event=None):
    """对象在本帧动作生效，先对旧对象检查上一个运动区间，再看新增对象的当前姿态。"""
    radius=math.hypot(max(shape['front'],shape['rear']),max(shape['left'],shape['right']))
    prior=None
    current={object_id(item['command']):item['command'] for item in barriers}
    require(len(current)==len(barriers),'静障编号重复')
    marks={}
    minimum={}
    violations={}
    unknown=[]
    count=0
    def check(key,start,end,**where):
        low,hit,uncertain=examine(start,end,shape,radius,**where)
        if key not in minimum or low<minimum[key]['lower_m']:
            minimum[key]=dict(ms=t,lower_m=low)
        if hit is not None:
            violations.setdefault(key,dict(ms=t,fraction=hit,interval_start=t if start is end else t-50))
        if uncertain:
            unknown.append(dict(kind=key,ms=t))
    for f in frames:
        t=count*50
        w=f['world']
        require(t==f['sdk_ms']==f['sim_ms']==w['ms'] and w['token']==token and w['epoch']==epoch
                and all(math.isfinite(f[k]) for k in ('x','y','yaw')),'整车位姿、时钟或场次')
        pose=SimpleNamespace(x=f['x'],y=f['y'],yaw=f['yaw'])
        check('boundary',prior or pose,pose,bounds=bounds)
        if deny is not None:
            check('no_borrow',prior or pose,pose,bounds=(-math.inf,math.inf,-math.inf,deny))
        if f['collision']:
            violations.setdefault('sdk_collision',dict(ms=t))
        for key,command in current.items():
            check('object_'+str(key),prior or pose,pose,obstacle=box(command))
        before=current
        actions=w['results']
        if event:
            current=event.check(f,current,marks)
            actions=[a for a in actions if a['origin']!='formal']
        else:
            require('formal_obstacle' not in w,'无事件场景夹带事件')
        _actions(actions,barriers if t==0 else [],epoch)
        for key in current.keys()-before.keys():
            check('object_'+str(key),pose,pose,obstacle=box(current[key]))
        objects={o['id']:o for o in f['objects']}
        require(len(objects)==len(f['objects']) and objects.keys()==current.keys(),'对象集合')
        for key,cmd in current.items():
            o=objects[key]
            require(o['source']=='S' and o['kind']=='static' and o['speed']==0 and
                    all(o[k]==cmd[k] for k in ('x','y','yaw','width','height','length')),'对象轮廓')
        prior=pose
        count+=1
    require(count>0,'无运动帧')
    return dict(frames=count,intervals=count-1,minimum=minimum,violations=violations,
                unresolved=unknown,events=marks,bounds=list(bounds))


def check_run(run,row,candidates,entry):
    if row['category'] not in ('S01','S02'):
        from representative_incident_safety import check
        return check(run,row,candidates,entry)
    m=run.manifest
    info=m['formal']
    snap=m['snapshot']
    x,y=info['origin_m']
    lo,hi=info['lateral_m']
    strict=formal_stop.matches(row)
    width=row['params']['road_m']
    require(eligible(row,candidates) and info['condition_sha256']==digest(row)
            and hashes(row)==tuple(snap[k] for k in ('bundle_id','map_sha256','xodr_sha256'))
            and (x,y)==(130,330) and (lo,hi)==(-width/4,width*3/4) and info['roads']==['static']
            and bool(info.get('strict_stop'))==strict and snap['barriers']==inputs(row)['barriers'],
            '实测直道、业务范围或初始障碍')
    measured=readback(run)
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    trigger=info.get('obstacle_trigger')
    event=ObstacleAudit(trigger,shape,measured['epoch'],run.events) if trigger else None
    result=scan(run.frames({'motion','world'}),bounds=(x,x+100,y+lo,y+hi),shape=shape,
                token=run.run_id,epoch=measured['epoch'],barriers=snap['barriers'],event=event,
                deny=y+width/4 if strict else None)
    require(result['frames']==m['frame_count'] and ('sdk_collision' in result['violations'])==
            bool(run.outcome['collision']),'动作帧或锁存碰撞')
    return dict(result,entry=entry,token=run.run_id,shape=shape,vehicle=digest_file(T100),
                algorithm_changed=False,scope='整车碰撞、真实路界及适用的禁借分界线，独立复查，不改变原判')


def check_all(catalog):
    rows,candidates,_,_=approved(catalog.roots[0])
    by_cid={digest(row):row for row in rows}
    for token,entry in catalog.entries.items():
        if catalog.results[token].get('halt'):
            run=catalog.recorded_run(token)
            yield check_run(run,by_cid[entry['campaign']['cid']],candidates,entry)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    args=parser.parse_args()
    source=args.folder.resolve(strict=True)
    require((source/'before.json').read_bytes()==(source/'after.json').read_bytes(),'仅核对已关闭实例')
    catalog=Catalog(source/'S/runs/tad-sim',ROOT)
    print(json.dumps(list(check_all(catalog)),ensure_ascii=False,indent=2,allow_nan=False))
