"""Q22.20 与 Q22.21 的对向车世界轨迹与两条反向参考线对照。没有授权或变道连接。"""
from collections import Counter
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from adapter.editable_world import box
from adapter.visibility import View
from adapter.adapter_core import map_to_base
from first_cases import observation
from business_map import BusinessMap,canonical
from formal import PLAN,approved,digest,require
from formal_adjacent import ROAD
from formal_native_inputs import frozen_car
from formal_overtake import Trial
from formal_stop import DENY
from pilot_yard import generate
from probes.formal_overtake_check import sample
from probes.isolated import ROOT
from site_map import SiteMap

REVERSE = 'probe_opposite'


def paired():
    base = generate()
    doc,settings = base.document,base.supplement
    edge, = [f for f in doc['features'] if f['properties']['id']==ROAD]
    edge['properties']['obstype'] = 1
    flags = dict(DENY,borrow_left=True,cross_left=True)
    settings['references'][ROAD].update(permissions=dict(forward=flags))
    rev = deepcopy(edge)
    rev['properties'].update(name=REVERSE,id=REVERSE,startid='opp_a',endid='opp_b',obstype=0)
    rev['geometry']['coordinates'] = [[350.,403.],[150.,403.]]
    for key,pt in zip(['opp_a','opp_b'],rev['geometry']['coordinates']):
        doc['features'].append(dict(type='Feature',properties=dict(name=key,id=key,yaw=math.pi),
                                    geometry=dict(type='Point',coordinates=pt)))
    doc['features'].append(rev)
    settings['references'][REVERSE] = dict(material='asphalt',surface=ROAD,level=0)
    return BusinessMap(canonical(doc),settings)


def roads(site):
    doc = ET.parse(site.directory/'roads.xodr')
    result = {}
    for name,start,yaw in ((ROAD,[150.,400.],0.),(REVERSE,[350.,403.],math.pi)):
        road, = [r for r in doc.findall('road') if r.get('name')==name]
        g, = road.findall('planView/geometry')
        require(g.find('line') is not None and [float(g.get(k)) for k in ('x','y')]==start and
                [float(g.get(k)) for k in ('hdg','s','length')]==[yaw,0.,200.],'道路方向或位置')
        driving, = road.findall(".//lane[@type='driving']")
        width, = driving.findall('width')
        off, = road.findall('lanes/laneOffset')
        require(driving.get('id')=='-1' and float(width.get('a'))==3. and float(off.get('a'))==1.5
                and all(float(v.get(k))==0 for k in ('b','c','d') for v in (width,off)),'车道断面')
        end = [start[0]+200*math.cos(yaw),start[1]]
        ref = site.source.references[name]
        require(ref['points']==[start+[0.],end+[0.]] and ref['direction']==108 and ref['maxspeed']==1.5,
                '地图源与导出方向')
        linked = [n.get('elementId') for n in road.findall('link/*')]
        result[name] = dict(start=start,end=end,heading=yaw,road=road.get('id'),linked=linked,
            issues=site.audit['issues'].get(name,[]),marking=[m.attrib for m in road.findall('.//roadMark')])
    require(result[ROAD]['issues']==['路缘或跨线、借道授权需核对独立执行通道'] and
            not result[REVERSE]['linked'] and result[REVERSE]['road'] not in result[ROAD]['linked'],
            '独立对向路段关系变化')
    return result


def coordinates(poly,ref):
    a,b = ref['start']
    c,s = math.cos(ref['heading']),math.sin(ref['heading'])
    pts = [(150+x-a,400+y-b) for x,y in poly]
    u = [x*c+y*s for x,y in pts]
    v = [y*c-x*s for x,y in pts]
    require(len(pts)==4 and min(u)>=-1e-7 and max(u)<=200+1e-7 and max(map(abs,v))<=1.5+1e-7,
            '脚本车超出独立道路范围')
    return min(u),max(u),min(v),max(v)


def exercise(row,car,refs,old):
    p = row['params']
    require(p['borrow'] and p['overtake'] and p['occupy_opposite'] and p['lane_m']==3 and
            p['length_m']==200 and p['observe_s']==90,'对向条件')
    trial = Trial(row,car)
    times = {}
    states = []
    previous = {}
    view = View(observation())
    after = []
    samples = []
    for ms in range(0,90001,50):
        pose = sample(trial.start,ms,bool(trial.phase))
        actors = trial.step(ms,pose)
        for k,v in actors.items():
            ref = refs[REVERSE if k==3 else ROAD]
            require(v['yaw']==ref['heading'] and v['kind']=='vehicle','运行方向或对象类型')
            u,h,lo,hi = coordinates(box(v),ref)
            if k in previous:
                require(u>=previous[k]-1e-7,'车辆反向移动')
            previous[k] = u
            if k==3:
                times.setdefault('appear',ms)
                if v['speed']==0:
                    require(abs(h-200.)<1e-7,'端点前意外停车')
                    times.setdefault('stopped_at_end',ms)
                nearest = max(map_to_base(q,pose)[0] for q in box(v))
                if nearest<-5.:
                    times.setdefault('behind',ms)
                if ms in (times.get('behind'),times.get('stopped_at_end'),90000):
                    detected = view.observe(pose,list(actors.values()))[0]
                    require(all(obj['id']!=v['id'] for obj in detected),'车尾视域外目标仍有观测')
                    samples.append(dict(ms=ms,detected_ids=[obj['id'] for obj in detected],frontmost_m=nearest))
                if times.get('stopped_at_end') is not None:
                    require(nearest<-5. and v['speed']==0,'路端目标重新进入参考视域或运动')
                    after.append(nearest)
                states.append((ms,u,h,lo,hi,v['speed']))
    require(times['appear']==old.get('trigger_ms',0) and
            times.get('stopped_at_end')==old.get('opposite_reached_road_end_ms') and
            len(states)==(90000-times['appear'])//50+1,'投放或行程不符')
    require(after and times['behind']<times['stopped_at_end'] and len(samples)==3,'路端轨迹或观测')
    return dict(**times,samples=samples,max_endpoint_x_m=max(after),endpoint_frames=len(after),frames=len(states),motion=digest(states),first=states[0],last=states[-1],
                end_hold_ms=None if 'stopped_at_end' not in times else 90000-times['stopped_at_end'])


def check(closed,prior):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows,scope,*_ = approved(closed/'S/runs/tad-sim')
    old = json.loads(prior.read_bytes())
    require(old['source']==closed.name and old['plan']==PLAN and old['formal_executed']==0,'历史脚本')
    with TemporaryDirectory() as tmp:
        site = SiteMap.publish(Path(tmp),paired())
        refs = roads(SiteMap.load(Path(tmp),site.bundle.identity))
        bundle = site.bundle.identity
    records = []
    car = frozen_car()
    for i,r in enumerate(rows):
        if r['clause'] not in ('Q22.20','Q22.21') or r['params']['lanes']!='双向两车道':
            continue
        item, = [v for v in old['records'] if v['cid']==digest(r)]
        require(digest(r) not in scope and item['positions']==[i*3+j for j in (1,2,3)],'条件或授权不符')
        records.append(dict(cid=digest(r),positions=item['positions'],case=r['cases'][0],
                            **exercise(r,car,refs,item)))
    require(Counter(v['case'] for v in records)=={'S04-03-06':15,'S04-03-08':18,'S04-03-10':4},'双向范围')
    return dict(plan=PLAN,source=closed.name,bundle=bundle,roads=refs,records=records,previous=digest(old),
                formal_executed=0,scope='两个独立单向路段，仅量测方向和包络。无双向路权、连通或闭环结论。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve(),Path(sys.argv[2])),ensure_ascii=False,indent=2))
