"""隔离回读 Q22.12–14，区别许可发送、脚本速度、位移与主车响应。"""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import yaml

from adapter.editable_world import Owner, Receiver, box, ego_box, object_id
from adapter.traffic_permits import wire
from business_elements import inspect
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_queue import ORIGIN, inputs, matches
from probes.isolated import ROOT
from release_store import digest_file


def reference(ms):
    x,y = ORIGIN
    return SimpleNamespace(x=x+10+max(0,min(20,(ms-1000)/1000)),y=y,yaw=0.,
                           speed=1. if 1000<=ms<21000 else 0.)


def verify(row,vehicle,draft):
    require(digest(draft)==digest(inputs(row,vehicle)),'停车前车动作变化')
    shape = vehicle['envelope_m']
    raw = inspect({},draft,actors=set())
    program = dict(events=draft['events'],elements=raw['elements'])
    primary = object_id(dict(kind='vehicle',id=22))
    p = row['params']
    queue = p.get('action')=='两前车依次停车再依次起步'
    ids = [primary,primary+1] if queue else [primary]
    require(len(raw['issues'])==len(ids) and not inspect({},draft,actors=set(ids))['issues'],
            '存在前车引用之外的业务问题')
    owner = Owner(row['id'],1,shape,[],[],program=program)
    reader = Receiver(row['id'],1,program=program,shape=shape)
    sends,visits,previous = [],[],{}
    marks = {key:{} for key in ids}
    minimum = float('inf')
    end = p.get('observe_s',90)*1000
    for ms in range(0,end+1,50):
        pose = reference(ms)
        packet = owner.step(ms,pose,[],[],publish=sends.append)
        objects = reader.accept(ms,packet,[],[],pose)
        require(not packet['ego_contacts'] and not packet['script_contacts'] and
                all(not e['error'] and e['effective_ms']==e['dispatch_ms']==ms for e in packet['results']),
                '接触或动作未生效')
        require(not packet['permits']['replies'],'未模拟许可回执')
        for rec in packet['permits']['sends']:
            visit = rec['visit']
            require(rec['metadata']==dict(request=row['id'],vehicle='Ego_001',visit=1)
                    and visit['inside'] and visit['visit']==1 and visit['entry']=='entry'
                    and visit['stop']=='stop' and rec['sent_ms']==ms,'访问、停车点或许可时间错配')
            visits.append(dict(ms=ms,visit=visit))
        live = {obj['id']:obj for obj in objects}
        require(len(objects)==len(ids) and set(live)==set(ids),'前车丢失或编号变化')
        last = max(x for x,y in ego_box(pose,shape))
        for key in ids:
            obj = live[key]
            require(obj['kind']=='vehicle' and obj['source']=='S' and obj['created_ms']==0
                    and obj['source_ms']==ms and not {'route','failure','cause'} & obj.keys(),
                    '前车类别、来源、代次或未声明信息')
            xs = [x for x,y in box(obj)]
            gap = min(xs)-last
            require(gap>0 and (ms or abs(gap-5)<1e-8),'前车间距或初距')
            last = max(xs)
            minimum = min(minimum,gap)
            old = previous.get(key)
            stamp = marks[key]
            if old:
                delta = obj['x']-old['x']
                require(abs(delta-old['speed']*.05)<1e-8,'前车实速与位移')
                if obj['speed']<old['speed']:
                    stamp.setdefault('brake_ms',ms)
                    require(abs(old['speed']-obj['speed']-.025)<1e-8,'制动减速度')
                if obj['speed']==0:
                    stamp.setdefault('stopped_ms',ms)
                if old['speed']==0 and obj['speed']>0:
                    require('resume_ms' not in stamp and obj['speed']==1.,'多次起步或恢复速度')
                    stamp['resume_ms'] = ms
                if 'resume_ms' in stamp and delta>0:
                    stamp.setdefault('motion_ms',ms)
        previous = live
    for key,stamp in marks.items():
        start = (18 if key!=primary else p.get('at_m',20))*1000
        require(stamp['brake_ms']==start+50 and stamp['stopped_ms']==start+2000,'制动和实停时间')
        if row['clause']=='Q22.14':
            require('resume_ms' not in stamp and previous[key]['speed']==0,'故障车提前起步')
        else:
            delay = p['hold_s']*1000+(5000 if p.get('action')=='先放主车再放前车' else 0)
            require(stamp['resume_ms']-stamp['stopped_ms']==delay and
                    stamp['motion_ms']==stamp['resume_ms']+50,'实停等待或首次位移')
    if 'permission_interval_s' in p:
        due = marks[primary]['resume_ms']+(5000 if p['action']=='先放前车再放主车' else -5000)
        require(sends==[wire(22,due)] and [e['ms'] for e in visits]==[due],'两次放行间隔或方向')
    else:
        require(not sends and not visits,'额外许可')
    return dict(frames=end//50+1,actors=marks,min_sample_gap_m=minimum,permit=visits,
                original_issues=raw['issues'],world_failure=p.get('world_failure',False))


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅核验已关闭来源')
    vehicle = yaml.safe_load(T100.read_bytes())
    records = []
    for i,row in enumerate(approved(closed/'S/runs/tad-sim')[0]):
        if matches(row):
            draft = inputs(row,vehicle)
            records.append(dict(condition=row['id'],cid=digest(row),positions=[i*3+j for j in (1,2,3)],
                                clause=row['clause'],script=digest(draft),**verify(row,vehicle,draft)))
    require(len(records)==22 and sum(bool(r['permit']) for r in records)==6,'前车条件或许可数')
    return dict(plan=PLAN,source=closed.name,vehicle=digest_file(T100),formal_executed=0,records=records,
                scope='只核对前车与许可脚本，不核定相邻车道、实际接收或主车响应')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),allow_nan=False,ensure_ascii=False,indent=2))
