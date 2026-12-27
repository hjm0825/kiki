"""Q28-R1 末段场景。选样、场景重开和真实运行准入分别检查。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math
from xml.etree import ElementTree as ET

from adapter import weather
from adapter.editable_world import schedule
from business_elements import inspect
from ego_config import INITIAL
from first_cases import MODEL, observation
from formal import PLAN, digest, require
from formal_native_inputs import frozen_car
from formal_scene import BUNDLE, MAP, XODR, VALUES, _source, name
from release_store import FROZEN, digest_file, identity
from representative_business_runtime import Runtime, project
import pilot
import pilot_yard
import representative_business_inputs as stimuli


# 直接与冻结清单核对全行和三个位置。隔离副本不依赖工作区文档或外部传入的选样。
FIRST = (3181, 3193, 3208, 3214, 3226, 3238, 3271,
         3382, 3406, 3430, 3466, 3481, 3499, 3517,
         3661, 3676, 3682, 3703, 3715, 3799, 3820,
         3823, 3850, 3892, 3901, 3919, 3943, 3964, 3973, 4003, 4021)
SELECTION = '00a2b0b7f6c35c2b7c795a07c1b6209d3c86e4240bfe30f54e86d813af6514dc'


@lru_cache(maxsize=1)
def _rows(path, stamp):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest() == PLAN, '末段冻结清单摘要')
    plan = json.loads(raw)
    selected = []
    for n in FIRST:
        row = plan['conditions'][(n-1)//3]
        cid = digest(row)
        require(row['seed'] == 55 and row['sensor_seed'] == 1 and
                plan['slots'][n-1:n+2] == [dict(slot=n+i, rep=i+1, seed=55, cid=cid, id=row['id'])
                                         for i in range(3)], '末段原始位置、重复号或种子')
        selected.append((n, cid))
    require(digest(selected) == SELECTION, '末段选样变化')
    return frozenset(cid for n, cid in selected)


def matches(row):
    """仅作候选识别，不授予派车权。"""
    if row.get('category') not in ('S05', 'S06', 'S07', 'S08', 'S09'):
        return False
    path = _source()
    st = path.stat()
    return digest(row) in _rows(path, (st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns))


def hashes(row):
    require(matches(row), '非冻结的末段代表条件')
    return BUNDLE, MAP, XODR


def model(row):
    hashes(row)
    return pilot_yard.generate()


def layout(row):
    hashes(row)
    return pilot.layout(row)


def positions(row):
    hashes(row)
    return pilot.positions(row)


def inputs(row):
    """构建原生端旁的 S 业务草稿与路障。故障执行前另查 blockers。"""
    hashes(row)
    data = stimuli.build(row)
    require(schedule(data['barriers']) == data['barriers'], '固定路障顺序')
    report = inspect({}, data['draft'], actors=set())
    require(not report['issues'], '末段输入未通过业务检查 ' + str(report['issues']))
    return data


def geometry(site, row):
    require((site.bundle.identity, site.bundle.map_sha256, site.bundle.xodr_sha256) == hashes(row)
            and digest_file(site.bundle.effective_path) == MAP and digest_file(site.bundle.xodr_path) == XODR,
            '末段综合场地身份或地图内容')
    pilot.geometry(site, row)
    keys = set(layout(row)[1])
    if row['category'] == 'S05':
        keys.add('pilot_traffic2')
    if row['category'] == 'S08':
        from formal_blockage import geometry as branches
        from formal_branch_reference import lanes
        branches(site)
        keys.update(k for path in pilot_yard.ROUTES.values() for k in path)
        if row['clause'] == 'Q26.3':
            check = lanes(site, frozen_car()['envelope_m'])
            require(tuple(stimuli.BLOCK_B[k] for k in ('x', 'y', 'length', 'width')) == check['walls']['B'],
                    'B 路障未落在实测横断面')
    for key in keys:
        ref = site.source.references[key]
        require(key not in site.audit['issues'] and ref['obstype'] == 0 and not ref['curbs']
                and ref['permissions'] == {direction: dict(code=code, borrow_left=False,
                    borrow_right=False, cross_left=False, cross_right=False)
                    for direction, code in [('forward', 3), ('reverse', 0)]}, '方向、借道或权限 ' + key)
    if row['category'] == 'S05':
        for key, y in [('pilot_traffic', 420.), ('pilot_traffic2', 430.)]:
            ref = site.source.references[key]
            require(ref['points'] == [[150., y, 0.], [250., y, 0.]] and ref['maxspeed'] == 1.5
                    and ref['direction'] == 108 and ref['width']['stations'] == [[0., 1.5, 1.5], [1., 1.5, 1.5]],
                    '许可入口位置、限速或路宽')
    return site


def native_site(site, scene, row):
    from map_scenes import scene_documents
    require(scene.name == name(row) and scene.map_path.name == site.name
            and digest_file(scene.map_path) == hashes(row)[2], '原生名称或地图变化')
    docs = scene_documents(site, scene.name, positions(row), scene.traffic_path.name)
    for path, doc in zip((scene.scenario_path, scene.traffic_path), docs):
        require(ET.tostring(ET.parse(path).getroot()) == ET.tostring(doc.getroot()), '原生任务或交通变化')
    return geometry(site, row)


def blockers(row):
    """这些条件还缺实体或执行入口，不能靠给场景加标签代替。"""
    hashes(row)
    return stimuli.BLOCKERS.get(row['clause'], ())


def validate_candidate(snapshot, binding, row):
    """候选快照检查。另由 native_site 重开两份 XML，正式入口必须走 validate。"""
    origin, roads, _, limits = layout(row)
    i = snapshot['scene_id']
    require(type(i) is int and i > 0 and i == binding['scene_id'] and binding['ego'] == 'Ego_001'
            and not {'first_case', 'q18', 'pilot'} & snapshot.keys() and snapshot['scene_name'] == name(row)
            and (snapshot['bundle_id'], snapshot['map_sha256'], snapshot['xodr_sha256']) == hashes(row)
            and snapshot['model_sha256'] == MODEL and snapshot['step_ms'] == 50, '场景、地图、主车或步长')
    for role, version in INITIAL.items():
        entry = binding[role]
        frozen = next(v for v in FROZEN.values() if v['display'] == version)
        require(entry['identity'] == identity(frozen['registration']) and entry['overrides'] == {}
                and digest(entry['values']) == VALUES[role], '原始参数或版本 ' + version)
    require(binding['observation'] == observation() and binding['weather'] == dict(weather.factory(), override_file=True)
            and snapshot['traffic_random_seed'] == 55 and snapshot['start_speed'] == 0
            and not any(snapshot[k] for k in ('waypoints', 'coincident_goal_waypoints', 'scene_objects', 'traffic_events')),
            '天气、感知、交通或任务')
    for key, obj in positions(row).items():
        require(math.dist(snapshot[key+'_pose'], obj['pose']) < 1e-5, '起终点 ' + key)
    from pyproj import Transformer
    goal = Transformer.from_crs('EPSG:4326', snapshot['projection'], always_xy=True).transform(
        *snapshot['goal_wgs84'], errcheck=True)
    require(math.dist(goal, snapshot['goal_pose'][:2]) < 1e-5, '地理目标与原生落点不符')
    expected = inputs(row)
    require(digest(snapshot['barriers']) == digest(binding['barriers']) == digest(expected['barriers']),
            '路障时刻、身份或几何变化')
    draft = expected['draft']
    if draft:
        actual = snapshot['business']
        reference = dict(revision=1, bundle=BUNDLE, base={}, draft=draft, **inspect({}, draft, actors=set()))
        require(digest(actual) == snapshot['business_sha256'] == digest(reference), '业务草稿、关联或事件变化')
    else:
        require('business' not in snapshot and 'business_sha256' not in snapshot, '额外业务或事件')
    return dict(condition_id=row['id'], condition_sha256=digest(row), source=PLAN,
                origin_m=list(origin), roads=list(roads), lateral_m=list(limits),
                independent_authorization='不适用', observation_ms=180000,
                business_selection=SELECTION, business_inputs=digest(expected))


def validate(snapshot, binding, row):
    missing = blockers(row)
    require(not missing, '缺少专项执行入口 ' + '、'.join(missing))
    return validate_candidate(snapshot, binding, row)
