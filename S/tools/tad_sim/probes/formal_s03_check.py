"""按关闭台账核对 S03 逐项依据。原生文件仅在内存中生成、解析，不创建场景或绑定。"""
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import io
import json
import math
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import yaml

from first_trace import T100
from formal import PLAN, approved, digest, require
import formal_door
import formal_narrow
from formal_scene import BUNDLE, MAP, XODR, eligible, name
from map_scenes import scene_documents
from native_scene import scene_task, traffic_inputs
from pilot import geometry, positions
from probes.formal_placement import exercise
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap


SOURCES = {
    'narrow-straight-check': ('survey',99),
    'placement-308': ('records',99),
    'rotated-door-check': ('measurements',54),
    'bend-check-21': ('cases',120),
    'taper-check-4092': ('records',50),
    'wall-profile-check-4092': ('records',50),
    'crossing-check-4092': ('conditions',17),
    'meeting-check-4092': ('records',43),
    'wall-gap-check-4092': ('records',20),
    'narrow-block-check-4092': ('records',8),
}


def expected(row):
    case = row['cases'][0]
    if case in ('S03-03','S03-04'):
        yield 'bend-check-21'
    if case in ('S03-05','S03-06'):
        yield 'taper-check-4092'
        yield 'wall-profile-check-4092'
    if case=='S03-07':
        yield 'crossing-check-4092'
    if case.startswith('S03-08-'):
        yield 'meeting-check-4092'
    if case in ('S03-11','S03-12'):
        yield 'wall-gap-check-4092'
    if case in ('S03-13','S03-14'):
        yield 'narrow-block-check-4092'
    if formal_door.matches(row):
        yield 'rotated-door-check'
    if formal_narrow.matches(row):
        yield 'narrow-straight-check'
        yield 'placement-308'


def read_sources(folder,ledger):
    links = defaultdict(dict)
    stamps = {}
    for key,(field,count) in SOURCES.items():
        raw = (folder/(key+'.json')).read_bytes()
        stamps[key] = hashlib.sha256(raw).hexdigest()
        doc = json.loads(raw)
        require(doc['plan']==PLAN and doc['formal_executed']==0 and
                ('ledger' not in doc or doc['ledger']==ledger) and
                ('bundle' not in doc or doc['bundle']==BUNDLE) and
                ('vehicle' not in doc or doc['vehicle']==digest_file(T100)), key+' 证据版本')
        records = [item for item in doc[field] if key!='placement-308' or item['category']=='S03']
        require(len(records)==count, key+' 记录数')
        for item in records:
            group = links[item['cid']]
            require(key not in group,key+' 重复引用条件')
            group[key] = item
    return stamps,links


def check_links(row,slots,group):
    require(group and set(expected(row))==group.keys(),'缺失或多余的预检依据')
    for key,item in group.items():
        require(item['condition']==row['id'] and item['cid']==digest(row) and item['positions']==slots,
                key+' 条件或位置漂移')
    if 'taper-check-4092' in group:
        require(group['taper-check-4092']['placement']['accepted'] is False,'变宽接缝结论变化')
    if 'placement-308' in group:
        require(group['placement-308']['accepted']==('taper-check-4092' not in group),'直墙接收结论变化')


def read_native(site,row,car,sim,traffic):
    scene = SimpleNamespace(name=name(row),scenario_path=io.BytesIO(sim),traffic_path=io.BytesIO(traffic))
    task = scene_task(scene,site,car)
    native = traffic_inputs(scene)
    root = ET.fromstring(sim)
    require(root.findtext('info')==name(row) and root.findtext('mapfile')=='../hadmap/'+site.name and
            root.findtext('traffic')=='traffic.xml','原生场景引用')
    require(not native['scene_objects'] and not native['traffic_events'] and
            native['traffic_random_seed']==row['seed']==55 and row['sensor_seed']==1 and
            task['start_speed']==0 and not task['waypoints'],'原生交通、任务或种子变化')
    for label,s in [('start',10),('goal',90)]:
        require(math.dist(task[label+'_pose'],[formal_narrow.ORIGIN[0]+s,formal_narrow.ORIGIN[1],0.])<1e-5,
                '任务起终点漂移')
    return task


def candidate(site,row,car,group):
    require(row['category']=='S03' and (formal_door.matches(row) or
            (formal_narrow.matches(row) and row['clause']!='Q21.8')), '未核实的固定墙体')
    geometry(site,row)
    ref = site.source.references['pilot_straight']
    require((site.bundle.identity,site.bundle.map_sha256,site.bundle.xodr_sha256)==(BUNDLE,MAP,XODR)
            and ref['permissions']=={k:dict(code=code,borrow_left=False,borrow_right=False,
                                            cross_left=False,cross_right=False)
                                      for k,code in [('forward',3),('reverse',0)]}
            and not ref['curbs'] and not ref['markings'], '地图或通行权限变化')
    sim,traffic = [ET.tostring(doc.getroot(),encoding='utf-8') for doc in
                   scene_documents(site,name(row),positions(row),'traffic.xml')]
    task = read_native(site,row,car,sim,traffic)
    rotated = formal_door.matches(row)
    source = group['rotated-door-check' if rotated else 'narrow-straight-check']
    cfg = (formal_door if rotated else formal_narrow).inputs(row)
    require(not cfg['draft'] and cfg['barriers']==source['barriers'],'初态或墙体动作变化')
    actual = exercise(cfg['barriers'],task['start_pose'],car['envelope_m'])
    prior = source['placement'] if rotated else group['placement-308']
    require(actual['accepted'] and all(prior[k]==v for k,v in actual.items()),'两端实体与原预检不一致')
    return dict(sim=hashlib.sha256(sim).hexdigest(),traffic=hashlib.sha256(traffic).hexdigest(),
                task=digest(task),barriers=digest(cfg['barriers']),entities=actual['entities_sha256'])


def check(closed,folder):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅核验已关闭副本')
    state = closed/'S/runs/tad-sim'
    db = state/'batches.sqlite'
    ledger = digest_file(db)
    rows,scope,_,_ = approved(state)
    site = SiteMap.load(state,BUNDLE)
    car = yaml.safe_load(T100.read_bytes())
    stamps,links = read_sources(folder,ledger)
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1',uri=True)) as con:
        slots = con.execute("""SELECT s.slot,s.cid,s.rep,s.result,f.seal FROM slots s
          JOIN batches b ON b.id=s.batch JOIN conditions c ON c.config=b.config AND c.cid=s.cid
          LEFT JOIN formal_scenes f ON f.batch=s.batch AND f.cid=s.cid
          WHERE b.stage='formal' AND s.kind='original' AND json_extract(c.data,'$.category')='S03'
          ORDER BY s.slot""").fetchall()
    records = []
    for i,row in enumerate(rows):
        if row['category']!='S03':
            continue
        cid = digest(row)
        ids = list(range(i*3+1,i*3+4))
        offset = len(records)*3
        require(slots[offset:offset+3]==[(slot,cid,rep,None,None) for rep,slot in enumerate(ids,1)]
                and not eligible(row,scope),'原始位置、重复、正式结果或准入发生变化')
        group = links.pop(cid,{})
        check_links(row,ids,group)
        rec = dict(condition=row['id'],cid=cid,positions=ids,case=row['cases'][0],sources=sorted(group))
        if 'rotated-door-check' in group or ('placement-308' in group and group['placement-308']['accepted']):
            rec['native_files'] = candidate(site,row,car,group)
        records.append(rec)
    count = sum('native_files' in r for r in records)
    require(not links and len(records)==390 and count==143 and len(slots)==1170 and
            [s[0] for s in slots]==list(range(634,1804)) and ledger==digest_file(db),'S03 范围或台账漂移')
    return dict(plan=PLAN,source=closed.name,ledger=ledger,vehicle=digest_file(T100),evidence=stamps,
                scope='仅关闭库对账、文件解析及初始化，无服务加载、发车或 P1 结论',
                groups=Counter(r['case'] for r in records),native_files=count,records=records)


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,allow_nan=False,indent=2))
