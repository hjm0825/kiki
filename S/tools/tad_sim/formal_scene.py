"""Q28 正式场景。区分初始静障、条件投放和移除，只有冻结计划中的条件可进入运行。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET

import formal_stop
from adapter import weather
from conditions_static import STATIC
from ego_config import INITIAL
from first_cases import MODEL, left_geometry, observation
from module_binding import digest
from release_store import FROZEN, identity

PLAN = '00abb248b34ce1139a20fa2cbd7c576774a8b4fb2b68cd28847cc6f06d421e13'
BUNDLE = '29ddafbb287de23f7422e23318850c2c272265fae6acd26e4f3a7e5e760865cf'
MAP = '5f5705b91c7a533732985a45845a04b074dc45e6bbfd0cd3e56cb09607549f11'
XODR = '03f649904c0282ca8adbc02276c382df33ce026021acd80194e4b01afe095d9f'
# evidence/formal/preflight.json 中按模块分别冻结的 397 + 8 个有效原始参数。
VALUES = dict(planning='724c1f08c0199b53043c3da8f8192bca24287d260ae2f41e47c6adfc247d376e',
              control='df10c8b94c617165cbd880c2d1cafd93e5863da44c2b95e506427ada94ba72fc')


def require(ok, issue):
    if not ok:
        raise ValueError('正式场景核验失败 · ' + issue)


def _source():
    root = Path(__file__).resolve().parents[2]
    staged = root/'runs/tad-sim/formal-source.gz'
    if staged.exists():
        return staged
    return root.parent/'openspec/changes/adapt-s-for-p1-baseline/evidence/conditions/plan.json.gz'


@lru_cache(maxsize=1)
def _ids(path, stamp):
    # 仅缓存只读摘要，不把可变条件对象暴露给调用方。源文件变化后重验摘要。
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest() == PLAN, '冻结清单摘要')
    rows = json.loads(raw)['conditions']
    return frozenset(digest(r) for r in rows
                     if r['category'] in ('S01','S02') and r['trigger'] == STATIC
                     and r['params']['borrow']=='左' and r['params']['ego_offset_m']==0
                     and r['params']['lane_m']*2==r['params']['road_m']
                     and (r['params']['road_m']==6 or r['clause']=='Q19.4'))


def supported(row):
    """场景实现范围。另须通过实际批次、权限范围和正式准入核验。"""
    path = _source()
    stat = path.stat()
    return digest(row) in _ids(path, (stat.st_dev,stat.st_ino,stat.st_ctime_ns,stat.st_size))


@lru_cache(maxsize=1)
def _event_ids(path,stamp):
    from adapter.formal_obstacles import CASES
    raw=gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'冻结清单摘要')
    frozen=json.loads(raw)['conditions']
    ids={digest(r) for r in frozen if r['category'] in ('S01','S02')
         and len(r['cases'])==1 and r['cases'][0] in CASES and r['trigger']!=STATIC
         and r['params']['borrow']=='左' and r['params']['road_m']==6 and r['params']['lane_m']==3}
    require(len(ids)==11,'条件投放或移除范围')
    return frozenset(ids)


def event_supported(row):
    path=_source()
    stat=path.stat()
    return digest(row) in _event_ids(path,(stat.st_dev,stat.st_ino,stat.st_ctime_ns,stat.st_size))


def implemented(row):
    """已实现的左借例外。严格组须另经 eligible 核对。"""
    return supported(row) or event_supported(row)


def representative_eligible(row,candidates):
    if row['category'] not in ('S01','S02'):
        from representative_cases import eligible as later
        return later(row,candidates)
    return eligible(row,candidates)


def eligible(row,candidates):
    """旧批次入口仍只认原静障实现，不能替代代表集分段准入。"""
    if row['category'] not in ('S01','S02'):
        return False
    if formal_stop.matches(row):
        return digest(row) not in candidates
    return digest(row) in candidates and implemented(row)


def model(lane):
    if lane==3:
        from pilot_yard import generate
        return generate()
    import yard
    require(lane in WIDTHS,'非计划道路宽度')
    return yard.generate(lane_width=lane)


WIDTHS=tuple(i/10 for i in range(29,19,-1))


@lru_cache(maxsize=1)
def narrow_maps():
    from site_map import files
    items=[]
    for width in WIDTHS:
        manifest,parts=files(model(width))
        roads=ET.fromstring(parts['roads.xodr']).findall("road[@name='static']")
        require(len(roads)==1 and float(roads[0].get('length'))==100,'缩窄道路长度')
        lanes=roads[0].findall('.//lane')
        require([e.get('id') for e in lanes]==['0','-1','-2'] and
                [e.find('roadMark').get('type') for e in lanes]==['none','broken','none'] and
                all(e.get('type')=='driving' and len(e.findall('width'))==1 and
                    [float(e.find('width').get(k)) for k in 'abcd']==[width,0,0,0]
                    for e in lanes[1:]),'缩窄道路 XODR 车道或标线')
        items.append(tuple(manifest[k] for k in ('bundle_id','map_sha256','xodr_sha256')))
    require(digest(items)=='593a6f194ca559869597f93cd5ade3bd0abe04eeb9eba3df84299d6f6bd1adfb',
            '缩窄场地版本')
    return tuple(items)


def hashes(row):
    if row['category'] not in ('S01','S02'):
        from representative_cases import driver
        return driver(row).hashes(row)
    if formal_stop.matches(row):
        return formal_stop.HASHES
    lane=row['params']['lane_m']
    return (BUNDLE,MAP,XODR) if lane==3 else narrow_maps()[WIDTHS.index(lane)]


def name(row):
    return '正式'+row['id']


def layout(row):
    if row['category'] not in ('S01','S02'):
        from representative_cases import driver
        return driver(row).layout(row)
    require(implemented(row) or formal_stop.matches(row), '未绑定的条件、方向、道路宽度或触发方式')
    lane=row['params']['lane_m']
    return (130., 330.), ('static',), (10., 90.), (-lane/2, lane*1.5)


def positions(row):
    if row['category'] not in ('S01','S02'):
        from representative_cases import driver
        return driver(row).positions(row)
    (x,y), (road,), (start,goal), _ = layout(row)
    return {k:dict(kind=k,road=road,pose=[x+s,y,0.])
            for k,s in [('start',start),('goal',goal)]}


def inputs(row):
    if row['category'] not in ('S01','S02'):
        from representative_cases import driver
        return driver(row).inputs(row)
    (x,y), _, _, _ = layout(row)
    barriers = [dict(event=f'formal_{i}',at_ms=0,command=dict(
        op='add',id=i,x=x+obj['s_m'],y=y+obj['y_m'],yaw=0.,length=obj['length_m'],
        width=obj['width_m'],height=1.)) for i,obj in enumerate(row['params']['obstacles'],1)]
    return dict(draft={},barriers=barriers)


def geometry(site,row):
    if row['category'] not in ('S01','S02'):
        from representative_cases import driver
        return driver(row).geometry(site,row)
    *_,(right,left)=layout(row)
    require((site.bundle.identity,site.bundle.map_sha256,site.bundle.xodr_sha256)==hashes(row),
            '综合场地图版本')
    if formal_stop.matches(row):
        return formal_stop.geometry(site)
    ref = site.source.references['static']
    require(ref['permissions']['reverse'] == dict(code=0,borrow_left=False,borrow_right=False,
            cross_left=False,cross_right=False) and not ref['curbs']
            and math.dist(ref['width'].get('projected',[]),[left,-right])<1e-10,
            '反向权限、路缘或投影宽度')
    if left==4.5:
        return left_geometry(site)
    from copy import copy
    stations=ref['width']['stations']
    require(len(stations)==2 and all(math.dist(st,[i,left,-right])<1e-10 for i,st in enumerate(stations))
            and ref['points']==[[130.,330.,0.],[230.,330.,0.]] and ref['direction']==108
            and ref['maxspeed']==1.5 and ref['markings']==['broken'] and ref['obstype']==1
            and ref['permissions']['forward']==dict(code=3,borrow_left=True,cross_left=True,
                borrow_right=False,cross_right=False)
            and site.audit['issues'].get('static')==['路缘或跨线、借道授权需核对独立执行通道'],
            '缩窄场地实际边界、方向与授权')
    view=copy(site)
    view.audit=dict(site.audit,issues={k:v for k,v in site.audit['issues'].items() if k!='static'})
    return view


def native_site(site,scene,row):
    if row['category'] not in ('S01','S02'):
        from representative_cases import driver
        return driver(row).native_site(site,scene,row)
    from map_scenes import scene_documents
    require(scene.name == name(row) and scene.map_path.name == site.name
            and hashlib.sha256(scene.map_path.read_bytes()).hexdigest() == hashes(row)[2], '原生名称或地图')
    docs = scene_documents(site,scene.name,positions(row),scene.traffic_path.name)
    for path,doc in zip((scene.scenario_path,scene.traffic_path),docs):
        require(ET.tostring(ET.parse(path).getroot()) == ET.tostring(doc.getroot()), '原生任务或交通')
    return geometry(site,row)


def validate(snapshot,binding,row):
    if row['category'] not in ('S01','S02'):
        from representative_cases import blockers,driver
        require(not blockers(row),'缺少已核验的专项接入')
        return driver(row).validate(snapshot,binding,row)
    origin,roads,_,limits = layout(row)
    require(not {'first_case','q18','pilot'}.intersection(snapshot)
            and snapshot['scene_name'] == name(row) and
            (snapshot['bundle_id'],snapshot['map_sha256'],snapshot['xodr_sha256'])==hashes(row)
            and snapshot['model_sha256'] == MODEL and snapshot['step_ms'] == 50
            and binding['ego'] == 'Ego_001' and snapshot['scene_id'] == binding['scene_id'],
            '场景、地图、车型或步长')
    for role,version in INITIAL.items():
        entry = binding[role]
        frozen = next(v for v in FROZEN.values() if v['display']==version)
        require(entry['identity'] == identity(frozen['registration']) and entry['overrides'] == {}
                and digest(entry['values']) == VALUES[role], version+' 版本或原始参数')
    for key,obj in positions(row).items():
        require(math.dist(snapshot[key+'_pose'],obj['pose']) < 1e-5, key+' 位姿')
    require(snapshot['start_speed'] == 0 and not snapshot['waypoints'] and not snapshot['scene_objects']
            and not snapshot['traffic_events'] and snapshot['traffic_random_seed'] == row['seed'] == 55,
            '初态、任务或交通')
    require(binding['observation'] == observation() and row['sensor_seed'] == 1
            and binding['weather'] == dict(weather.factory(),override_file=True), '天气与感知')
    expected = inputs(row)
    require(snapshot['barriers'] == binding['barriers'] == expected['barriers'], '静障布置')
    require('business' not in snapshot and 'business_sha256' not in snapshot, '未规定的业务或事件')
    extra={}
    if formal_stop.matches(row):
        extra['strict_stop']=True
    if event_supported(row):
        from adapter.formal_obstacles import definition
        extra['obstacle_trigger']=definition(row,expected['barriers'],origin)
    return dict(condition_id=row['id'],condition_sha256=digest(row),source=PLAN,**extra,
                origin_m=list(origin),lateral_m=list(limits),roads=list(roads),
                independent_authorization='未通过',observation_ms=180000)
