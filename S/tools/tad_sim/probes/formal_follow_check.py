"""Q22 单车道、禁止超车的前车实速核验。检查脚本世界，主车保持初态，不派发。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from types import SimpleNamespace

import yaml

from adapter.editable_world import Owner,Receiver,box,ego_box,object_id
from business_elements import inspect
from first_trace import T100
from formal import PLAN,approved,digest,require
from formal_follow import ORIGIN,ROAD,matches,inputs
from formal_scene import BUNDLE
from pilot import geometry,positions
from release_store import digest_file
from site_map import SiteMap


def profile(row,trigger):
    """按原条款独立计算每段线性速度的起止时刻，不读取脚本动作序列。"""
    p=row['params']
    spans=[]
    def change(rate,goal,wait=0):
        if spans:
            before=spans[-1]['to_mps']
            start=spans[-1]['end_ms']+wait*1000
        else:
            before=p['front_mps']
            start=trigger
        length=1000*(goal-before)/rate
        require(length>0 and abs(length-50*round(length/50))<1.e-6,'变速时长')
        spans.append(dict(start_ms=start,end_ms=start+round(length),from_mps=before,
                          to_mps=goal,rate_mps2=rate))
    case=row['cases'][0]
    if case=='S04-01-01':
        require(trigger is None,'匀速不应有里程触发')
    elif case in ('S04-01-02','S04-01-03','S04-02-01','S04-02-02'):
        change(-p['brake_mps2'],p['target_mps'])
    elif case=='S04-01-04':
        change(p['accel_mps2'],p['target_mps'])
    elif case=='S04-01-05':
        for i in range(3):
            change(p['accel_mps2'],1.,p['each_hold_s'] if i else 0)
            change(-p['brake_mps2'],.5,p['each_hold_s'])
    else:
        require(case in ('S04-02-03','S04-02-04'),'停车重启用例')
        for i in range(1 if case=='S04-02-03' else 3):
            change(-.5,0,5 if i else 0)
            change(p['accel_mps2'],1.,p['hold_s'])
    return spans


def speed(spans,at,initial):
    expected=initial
    for s in spans:
        if at<=s['start_ms']:
            break
        if at<s['end_ms']:
            return s['from_mps']+s['rate_mps2']*(at-s['start_ms'])/1000
        expected=s['to_mps']
    return expected


def verify(row,vehicle,script):
    require(matches(row) and not script['barriers'],'冻结直道跟车条件')
    # 首帧的前车由脚本创建，不能把它伪装成现有 Traffic 原生对象。
    business=inspect({},script['draft'],actors=set())
    program=dict(events=script['draft']['events'],elements=business['elements'])
    shape,body=vehicle['envelope_m'],vehicle['dimensions']
    p=row['params']
    x,y,yaw=positions(row)['start']['pose']
    require((x,y,yaw)==(ORIGIN[0]+10,ORIGIN[1],0.),'主车起点')
    pose=SimpleNamespace(x=x,y=y,yaw=0.,speed=0.)
    front=max(a for a,b in ego_box(pose,shape))
    token=row['id']
    owner=Owner(token,1,shape,[],[],program=program)
    sdk=Receiver(token,1,program=program,shape=shape)
    end=p['observe_s']*1000
    first=last=None
    trigger=None
    spans=[]
    u=p['front_mps']
    changes=0
    measured=[]
    for ms in range(0,end+1,50):
        packet=owner.step(ms,pose,[],[])
        objects=sdk.accept(ms,packet,[],expected_actions=[],state=pose)
        require(len(objects)==1 and not packet['ego_contacts'] and not packet['script_contacts'],
                '前车缺失、重复或接触')
        o=objects[0]
        require(o['id']==object_id(dict(kind='vehicle',id=22)) and o['kind']=='vehicle' and o['source']=='S'
                and o['source_ms']==ms and o['created_ms']==0 and 'route' not in o and o['yaw']==0
                and [o[k] for k in ('length','width','height')]==[body[k+'_m'] for k in ('length','width','height')],
                '前车身份、时钟、可见字段或包络不一致')
        xs,ys=zip(*box(o))
        require(abs(max(ys)-y-shape['left'])<1.e-8 and abs(min(ys)-y+shape['right'])<1.e-8
                and max(xs)<=ORIGIN[0]+200,'前车偏离直道或超出终点')
        if not ms:
            first=o['x']
            gap=min(xs)-front
            require(abs(gap-p['gap_m'])<1.e-8,'实测车尾初距')
        else:
            require(abs(o['x']-last['x']-.05*last['speed'])<1.e-8,'前车位移与上一帧速度不一致')
        distance=o['x']-first
        if 'at_m' in p and trigger is None and distance>=p['at_m']:
            trigger=ms
            actual=distance
            spans=profile(row,ms)
            require(last and last['x']-first<p['at_m'] and ms in (40000,40050),'实际里程首次越过')
        expected=speed(spans,ms,u)
        require(abs(expected-o['speed'])<1.e-8,'前车逐帧实速与条款不符')
        change=last is None or abs(last['speed']-o['speed'])>1.e-8
        require(len(packet['results'])==int(change),'速度变化与回执数不符')
        for result in packet['results']:
            require(result['origin']=='event' and not result['error'] and
                    result['effective_ms']==result['dispatch_ms']==ms and
                    result['command']['op']==('add' if not ms else 'script') and
                    result['command']['speed']==o['speed'],'动作未在对应步生效')
            changes+=1
        if any(ms in (s['start_ms'],s['end_ms']) for s in spans) or ms in (0,end):
            measured.append(dict(ms=ms,speed=o['speed'],distance_m=distance))
        last=o
    require(('at_m' not in p or trigger is not None) and
            (not spans or spans[-1]['end_ms']<end) and set(owner.runner.done)==set(program['events']),
            '漏触发或序列未完成')
    return dict(ms=end,frames=end//50+1,initial_gap_m=gap,travel_m=distance,
                business_issues=business['issues'],
                trigger_ms=trigger,trigger_distance_m=actual if trigger is not None else None,
                spans=spans,actions=changes,checkpoints=measured)


def check(state):
    rows=approved(state)[0]
    site=SiteMap.load(state,BUNDLE)
    vehicle=yaml.safe_load(T100.read_bytes())
    results=[]
    for i,row in enumerate(rows):
        if not matches(row):
            continue
        geometry(site,row)
        script=inputs(row)
        results.append(dict(condition=row['id'],cid=digest(row),clause=row['clause'],
                            positions=[3*i+j for j in (1,2,3)],script=digest(script),
                            **verify(row,vehicle,script)))
    require(len(results)==112 and len({n for r in results for n in r['positions']})==336,'跟车范围')
    return dict(plan=PLAN,vehicle=digest_file(T100),bundle=BUNDLE,origin=ORIGIN,road=ROAD,
                conditions=Counter(r['clause'] for r in results),measurements=results,
                drafts_verified=sum(not r['business_issues'] for r in results),
                frames=sum(r['frames'] for r in results),formal_executed=0)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    out=parser.parse_args().closed.resolve()
    require((out/'before.json').read_bytes()==(out/'after.json').read_bytes(),'仅核对关闭来源')
    print(json.dumps(check(out/'S/runs/tad-sim'),ensure_ascii=False,allow_nan=False))
