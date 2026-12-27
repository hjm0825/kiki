"""Q28-R1 窄通道 18 组。仅解析冻结条件，独立检查场地、原生文件和场景绑定。"""
from copy import deepcopy
from functools import lru_cache
import gzip
import hashlib
import json
import math
from xml.etree import ElementTree as ET

from adapter import weather
from adapter.adapter_core import Pose2D
from ego_geometry import expected
from first_cases import MODEL, observation
from formal import INITIAL, PLAN, digest, require
import formal_crossing
import formal_meeting
import formal_narrow_block
import formal_s03
import formal_wall_gap
from formal_narrow import ORIGIN
from formal_native_inputs import frozen_car, verify
from formal_scene import BUNDLE, MAP, VALUES, XODR, _source, name
from release_store import FROZEN, digest_file, identity
import representative_s03_geometry as geo

FIRST = (652, 973, 1066, 1246, 1426, 1429, 1516, 1555, 1558, 1561, 1564, 1576,
         1696, 1699, 1732, 1762, 1786, 1789)
VERSION = 'Q28-R1-S03-1'
CURVE_HASHES = {
    'Q21.6': ('8d3f66ae0cf03c7b5973b9ce54379afa41f212ecd91d6a9ead04685bf019d412',
              '32a5be831ec6e1ab897ba9d3c31a80109600a55a07de64ea7b2155ac572ccec2',
              '22a0ab9af2fce2ca56af0936e1c687d356601d582fb86ceadcd6aca6885d5dc0'),
    'Q21.7': ('e90613bbac6e4db11e3d26802243f8bb52aefcd8e7ad5b35ad482e834d370e94',
              '376a947dd737600d594c774694ad1a18124d910558468ce1c993fca27aba18ff',
              'def70eeb327f9acc541e0732444583f99dc1557da9088630052fc2a281e49bb4'),
}


@lru_cache(maxsize=1)
def _index(path, stamp):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest() == PLAN, '窄通道原计划摘要')
    source = json.loads(raw)
    records = {}
    for n in FIRST:
        row = source['conditions'][(n-1)//3]
        cid = digest(row)
        slots = source['slots'][n-1:n+2]
        require(row['category'] == 'S03' and len(row['cases']) == 1 and not row['params']['preset_narrow']
                and row['sensor_seed'] == 1 and row['seed'] == 55 and len(slots) == 3
                and all((s['slot'], s['rep'], s['cid'], s['seed']) == (n+j,j+1,cid,55)
                        for j,s in enumerate(slots)), '代表窄通道计划、位置、种子或初态漂移')
        records[cid] = n,row
    require(len(records) == 18, '代表窄通道组首数量')
    return records


def _selected():
    path = _source()
    st = path.stat()
    return _index(path, (st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size))


def conditions():
    return {n:deepcopy(row) for n,row in _selected().values()}


def by_cid(cid):
    require(cid in _selected(),'非本轮窄通道条件')
    return deepcopy(_selected()[cid][1])


def matches(row):
    return row.get('category') == 'S03' and digest(row) in _selected()


def first(row):
    require(matches(row), '窄通道选样或条件漂移')
    return _selected()[digest(row)][0]


def blockers(row):
    """专项接入缺口。公共准入、正式签发和原生接入仍需按变更逐项核对。"""
    n = first(row)
    issues = []
    if row['clause'] in geo.SHAPED:
        issues.append('解析墙体需完整接入快照、实体、遮挡与传感器、接触及回放')
    if trigger(row):
        issues.append('需接入专属当帧触发、SDK 独立复算和正式回放')
    if n==1564:
        issues.append('仅限该脚本的倒退推进尚未接入通用世界与 SDK')
    return issues


def model(row):
    first(row)
    return geo.model(row)


def hashes(row):
    first(row)
    return CURVE_HASHES.get(row['clause'], (BUNDLE, MAP, XODR))


def layout(row):
    first(row)
    roads, end, _ = geo.route(row)
    return ORIGIN, roads, (10.,end), (-3.,3.)


def positions(row):
    first(row)
    roads, _, goal = geo.route(row)
    return dict(start=dict(kind='start',road=roads[0],pose=[ORIGIN[0]+10.,ORIGIN[1],0.]),
                goal=dict(kind='goal',road=roads[-1],pose=goal))


def inputs(row):
    """横穿与投放由绑定的位姿事件实时解析，不能把零航向参考事件存入通用草稿。"""
    n = first(row)
    if formal_s03.matches(row):
        return formal_s03.inputs(row)
    if n == 1516:
        barriers = formal_crossing.inputs(row, frozen_car()['envelope_m'])['barriers']
    elif formal_meeting.matches(row):
        barriers = formal_meeting.inputs(row, frozen_car())[0]
    elif n == 1762:
        barriers = formal_wall_gap.inputs(row)['barriers']
    elif n in (1786,1789):
        barriers = formal_narrow_block.reference(row, frozen_car()['envelope_m'], Pose2D(200.,370.,0.))['barriers']
    else:
        require(row['clause'] in geo.SHAPED and geo.walls(row), '非矩形墙体未构建')
        return dict(draft={}, barriers=[], s03_walls=geo.walls(row))
    return dict(draft={}, barriers=barriers)


def trigger(row):
    n = first(row)
    if n not in (1516,1555,1558,1561,1564,1576,1762,1786,1789):
        return None
    return dict(version=VERSION, first=n, condition=row['id'], cid=digest(row), case=row['cases'][0],
                origin=list(ORIGIN), source=PLAN, barriers_sha256=digest(inputs(row)['barriers']))


def geometry(site, row):
    require((site.bundle.identity,site.bundle.map_sha256,site.bundle.xodr_sha256) == hashes(row)
            and digest_file(site.bundle.xodr_path) == hashes(row)[2], '窄通道场地或原生地图版本')
    geo.inspect_roads(row, site, ET.parse(site.bundle.xodr_path))
    return site


def native_site(site, scene, row):
    from map_scenes import scene_documents
    geometry(site, row)
    require(scene.name == name(row) and scene.map_path.name == site.name
            and digest_file(scene.map_path) == hashes(row)[2], '窄通道原生身份或地图')
    expected = scene_documents(site,scene.name,positions(row),scene.traffic_path.name)
    for path,doc in zip((scene.scenario_path,scene.traffic_path), expected, strict=True):
        require(ET.tostring(ET.parse(path).getroot()) == ET.tostring(doc.getroot()), '窄通道原生任务或交通')
    return site


def validate(snapshot, binding, row, *, site=None, scene=None):
    """准备、SDK 和回放对照同一条件。只有带 site、scene 时才核对实际原生文件。"""
    origin, roads, _, limits = layout(row)
    require((site is None) == (scene is None), '缺少窄通道场地或原生场景')
    if scene is not None:
        native_site(site,scene,row)
        require(scene.scene_id == snapshot['scene_id'], '窄通道原生编号不符')
        require(all(digest(snapshot[k])==digest(v) for k,v in site.snapshot_fields.items()),
                '窄通道场地快照、生成器或连接审计漂移')
        verify(scene,site,snapshot)
    require(not {'first_case','q18','pilot','business','business_sha256'} & snapshot.keys()
            and snapshot['scene_name'] == name(row) and snapshot['scene_id'] == binding['scene_id']
            and type(binding['scene_id']) is int and binding['scene_id']>0
            and binding['ego'] == 'Ego_001' and snapshot['step_ms'] == 50 and snapshot['model_sha256'] == MODEL
            and digest(snapshot['ego_geometry']) == digest(expected(frozen_car()))
            and (snapshot['bundle_id'],snapshot['map_sha256'],snapshot['xodr_sha256']) == hashes(row),
            '窄通道身份、步长、主车或地图')
    for role, version in INITIAL.items():
        member = binding[role]
        package = next(v for v in FROZEN.values() if v['display'] == version)
        require(member['identity'] == identity(package['registration']) and member['overrides'] == {}
                and digest(member['values']) == VALUES[role], version+' 版本或原始参数漂移')
    require(all(math.dist(snapshot[k+'_pose'],v['pose']) < 1e-5 for k,v in positions(row).items())
            and snapshot['start_speed'] == 0 and not snapshot['waypoints'] and not snapshot['coincident_goal_waypoints']
            and not snapshot['scene_objects']
            and not snapshot['traffic_events'] and snapshot['traffic_random_seed'] == row['seed'] == 55,
            '窄通道起终点、起步、交通、随机种子')
    require(row['sensor_seed'] == 1 and binding['observation'] == observation()
            and binding['weather'] == dict(weather.factory(),override_file=True), '窄通道天气或感知')
    source = inputs(row)
    require(snapshot['barriers'] == binding['barriers'] == source['barriers'], '窄通道初始墙体错误')
    extra = {}
    if 's03_walls' in source:
        require(snapshot.get('s03_walls') == source['s03_walls'], '非矩形墙面未接入快照或发生漂移')
        extra['s03_walls'] = source['s03_walls']
    else:
        require('s03_walls' not in snapshot, '直墙场景出现额外墙体')
    spec = trigger(row)
    if spec:
        extra['obstacle_trigger'] = spec
    return dict(condition_id=row['id'], condition_sha256=digest(row), source=PLAN,
                origin_m=list(origin), lateral_m=list(limits), roads=list(roads),
                independent_authorization='不适用', observation_ms=180000, **extra)


# 在场景模块完成初始化后导入，避免让通用脚本依赖正式调度。
from representative_s03_runtime import Runtime, advance_reverse
