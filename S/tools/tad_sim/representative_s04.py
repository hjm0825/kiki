"""Q28-R1 的 41 组动态交通。只读冻结条件，严格区分文件准备、通道支持和正式准入。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from pyproj import Transformer

from adapter import editable_world as world, weather
from business_elements import inspect, saved
from business_map import canonical, sha
from ego_config import INITIAL
from ego_geometry import expected
from first_cases import MODEL, observation
from formal import PLAN, digest, require
import formal_adjacent
import formal_follow
from formal_native_inputs import frozen_car
import formal_queue
from formal_scene import BUNDLE, VALUES, _source, name
from release_store import FROZEN, digest_file, identity
import representative_s04_map as roads
from site_map import files

FIRST = (1837,1891,1930,1954,1981,2020,2092,2119,2149,2194,2224,2251,2266,2269,2272,
         2275,2284,2332,2344,2443,2446,2551,2590,2632,2677,2713,2725,2740,2812,2833,
         2983,3004,3040,3052,3070,3088,3100,3118,3136,3154,3172)
SELECTION = '8a0b27ac6c24b26a3f5108cdb80df2c223cdb3e35b41375b8824499c29c595d7'
MAPS = dict(follow=BUNDLE,junction=BUNDLE,
            curve='e9a04abbd6d7455f710db7eb789f89294a58ea755a287e2c64c8ad4b8eae658a',
            cross='013cfdcc872fa655c6ab8e2260a6f3c253ea2b326d3d4f45032a4e5c8612d1fb',
            loop='08029ccac7007148187b998114703a5babbb8b3c0c7ba79729a2690c6d91bf9f',
            warehouse='96245f9d0e2643529d1188799659be9d5b0f5d3240d2f25b4ed1de2bdf7b15ab',
            opposite='740a2ae06f00faf94bd90bca8fcbd7194b14e51f13c6fcd8f1ee120cf6bf16fc',
            borrow='90a5fe0fe831c74d00c916fbbe2b62a81cd90d75a26c9b3e692d1aee84290cc3',
            double='ecc75b73391910920958339208085809d428b8379fdc843776df44a4b7b88c63')


@lru_cache(maxsize=1)
def _index(path, stamp):
    data = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(data).hexdigest()==PLAN,'S04 全量计划摘要')
    rows = json.loads(data)
    table = {}
    for first in FIRST:
        row = rows['conditions'][(first-1)//3]
        cid = digest(row)
        require(row['category']=='S04' and first%3==1 and cid not in table and row['seed']==55
                and row['sensor_seed']==1,'S04 位置或条件')
        for rep in range(1,4):
            slot = rows['slots'][first+rep-2]
            require((slot['slot'],slot['cid'],slot['rep'],slot['seed'])==(first+rep-1,cid,rep,55),
                    'S04 计划位置、条件或重复号')
        table[cid] = (first, canonical(row))
    require(len(table)==41 and digest([(n,k) for k,(n,_) in table.items()])==SELECTION,'S04 代表选样')
    return table


def _table():
    path = _source()
    st = path.stat()
    return _index(path,(st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns))


def matches(row):
    """只表示冻结选样成员，不能用作派发许可。"""
    return row.get('category')=='S04' and digest(row) in _table()


def selected():
    return {n:json.loads(data) for n,data in _table().values()}


def by_cid(cid):
    require(cid in _table(),'未选中的 S04 条件')
    return json.loads(_table()[cid][1])


def _check(row):
    require(matches(row),'S04 非本轮条件、参数或种子变化')
    return roads.variant(row)


def blockers(row):
    """当前没有独立执行依据的配置。不能把阻断当正式能力缺口或试验失败。"""
    kind = _check(row)
    p, reasons = row['params'], []
    if kind in ('borrow','opposite'):
        reasons.append('原生跨线和借道权限须独立核实，不适用静障例外')
    if 'overtake' in p and p.get('borrow') and row['clause'] not in ('Q22.13','Q22.14'):
        reasons.append('须独立证明超车许可语义及其实际输入')
    if kind=='opposite':
        reasons.append('对向参考线未获双向占道及换道连接证明')
    if p.get('has_forklift') or p.get('visibility') or p.get('restriction')=='叉车占用':
        reasons.append('缺叉车实际外廓、类别和消息接收依据')
    if kind=='warehouse' and 'comparison' in p and 'visibility' not in p:
        reasons.append('缺 P1 探行事件、已验证停车余量及对应实驶起点')
    if p.get('junction')=='受控':
        reasons.append('缺红绿灯有效输入及对应接收回执')
    if kind in ('loop','junction'):
        reasons.append('须复核实际路口优先级、提前减速及独立强停配置的加载来源')
    return reasons


def model(row):
    return roads.build(_check(row))


@lru_cache(maxsize=None)
def _map(kind):
    manifest, parts = files(roads.build(kind))
    require(manifest['bundle_id']==MAPS[kind], 'S04 场地生成器、道路、业务或原生地图变化')
    return manifest, json.loads(parts['audit.json'])


def hashes(row):
    manifest, _ = _map(_check(row))
    return tuple(manifest[k] for k in ('bundle_id','map_sha256','xodr_sha256'))


def layout(row):
    _check(row)
    a = roads.axis(row)
    return a.origin,a.roads,a.span,a.limits


def positions(row):
    _check(row)
    return roads.positions(row)


def inputs(row):
    """事件引擎能表达的动作继续使用原草稿。几何触发由专属程序逐帧执行。"""
    _check(row)
    if formal_follow.matches(row):
        return formal_follow.inputs(row)
    if formal_queue.matches(row):
        vehicle = frozen_car()
        draft = (formal_queue.inputs(row,vehicle) if row['clause']=='Q22.12'
                 else formal_adjacent.draft(row,vehicle)[1])
    else:
        added = roads.markings(row)
        draft = dict(added=added) if added else {}
    return dict(draft=draft,barriers=[])


def _script_ids(row,draft):
    """只接受已核对的 0 ms 同代 S 对象，保留空的原生交通清单。"""
    events = draft.get('events',{})
    if not events:
        return set()
    if formal_follow.matches(row):
        from formal_follow_reference import resolve
        proof = resolve(row,dict(draft=draft,barriers=[]),frozen_car()['envelope_m'],roads=layout(row)[1])
        return {proof['script_id']}
    commands = {}
    for event in events.values():
        for action in event['actions'].values():
            cmd = action['command']
            if cmd['op']=='add':
                key = world.object_id(world.validate(cmd))
                require(cmd['kind']=='vehicle' and key not in commands and
                        event['condition']==dict(type='time',ms=0) and not action.get('delay_ms'),
                        'S04 创建时刻、编号或类型变化')
                commands[key] = cmd
    key = world.object_id(dict(kind='vehicle',id=22))
    require(key in commands and len(commands)<=2,'S04 缺少前车或出现额外车辆')
    leader = commands[key]
    distance = dict(type='distance',actor=key,points=[[leader['x'],leader['y']]],
                    compare='ge',value=row['params'].get('at_m',20))
    require([v['condition'] for v in events.values() if v['condition']['type']=='distance']==[distance],
            'S04 里程未指向本代前车起点')
    for event in events.values():
        for action in event['actions'].values():
            cmd = action['command']
            require(cmd['op']=='permit' and row['clause']=='Q22.12' or
                    cmd['op'] in ('add','script') and cmd['kind']=='vehicle' and
                    world.object_id(world.validate(cmd)) in commands and
                    (cmd['op']=='add' or 'route' not in cmd),'S04 脚本代次、许可或动作变化')
    shape = frozen_car()['envelope_m']
    config = dict(events=events,elements=draft.get('added',{}))
    owner = world.Owner(row['id'],1,shape,[],[],program=config)
    receiver = world.Receiver(row['id'],1,config,shape)
    x,y,yaw = positions(row)['start']['pose']
    pose = SimpleNamespace(x=x,y=y,yaw=yaw,speed=0.)
    for ms in (0,50):
        packet = json.loads(canonical(owner.step(ms,pose,[],[])))
        entities = receiver.accept(ms,packet,[],[],pose)
        actions = packet['results']
        require(not packet['script_contacts'] and not packet['ego_contacts'] and
                len(actions)==(len(commands) if ms==0 else 0) and
                all(not r['error'] and r['origin']=='event' and
                    r['trigger_ms']==r['dispatch_ms']==r['effective_ms']==0 for r in actions)
                and (ms>0 or {world.object_id(a['command']):a['command'] for a in actions}==commands),
                'S04 创建回执或初态接触')
        require(len(entities)==len(commands) and {v['id'] for v in entities}==set(commands),
                'S04 参考对象身份')
        for obj in entities:
            cmd = commands[obj['id']]
            require(obj['source']=='S' and obj['kind']=='vehicle' and obj['created_ms']==0
                    and obj['source_ms']==ms and obj['speed']==cmd['speed'] and
                    abs(obj['x']-cmd['x']-cmd['speed']*ms*.001)<1e-8 and obj['y']==cmd['y'],
                    'S04 车辆代次或首步运动')
    return set(commands)


def _business(row,draft):
    # 只对照本组冻结的完整草稿，不能由用户态草稿自声明可引用对象。
    require(digest(draft)==digest(inputs(row)['draft']),'S04 草稿、动作或事件引用变化')
    if not draft:
        return {}
    keys = _script_ids(row,draft)
    original = inspect({},draft,roads=layout(row)[1],actors=set())
    info = inspect({},draft,roads=layout(row)[1],actors=keys)
    references = [dict(object='event/'+key,error=f"关联原生对象 {event['condition']['actor']} 缺失")
                  for key,event in draft.get('events',{}).items() if event['condition']['type']=='distance']
    require(original['issues']==references and not info['issues'] and
            original['elements']==info['elements'] and original['references']==info['references'],
            'S04 未知业务问题或脚本以外的引用变化')
    business = dict(revision=1,bundle=hashes(row)[0],base={},draft=draft,**info)
    return dict(business=business,business_sha256=sha(canonical(business)))


def freeze(store,scene_id,site,row,actors=()):
    """仅供两处准备核验调用。通用业务检查、原生对象集合和旧档均保持原样。"""
    require(type(scene_id) is int and scene_id>0 and not actors,'S04 场景编号或原生对象变化')
    geometry(site,row)
    with store.transaction() as db:
        revision,bundle,draft = saved(db,scene_id)
    require(not site.source.supplement.get('elements') and
            ((revision,bundle)==(1,site.bundle.identity) if draft else (revision,bundle)==(0,None)),
            'S04 草稿地图、继承元素或修订变化')
    return _business(row,draft)


def implementation():
    """几何程序可能没有编辑器动作。对照运行、SDK 和回放三处实际文件。"""
    root = Path(__file__).resolve().parent
    modules = ('representative_s04','representative_s04_map','representative_s04_world',
               'representative_s04_wait','formal_follow','formal_adjacent','formal_queue',
               'formal_merge','formal_curve_follow','formal_overtake','formal_visibility_wait',
               'formal_follow_reference')
    return digest({k:digest_file(root/(k+'.py')) for k in modules})


def definition(row):
    """冻结实际动作、方向和访问，不把参考姿态、回执或通过标记写入运行配置。"""
    kind = _check(row)
    a = roads.axis(row)
    return dict(version='Q28-R1',cid=digest(row),first=_table()[digest(row)][0],source=PLAN,
                course=kind,heading_rad=a.heading,crossing_m=a.crossing,stop_line_m=a.stop_line,
                script_sha256=digest(inputs(row)),implementation=implementation(),
                observation_ms=1000*row['params'].get('observe_s',90))


def observation_end(info,frame):
    """S04 的对象从 SDK 第 0 帧推进。与原到达、失败分支并列，不将期满判成通过。"""
    script = info['s04']
    ms = frame['sim_ms']
    require(type(ms) is int and ms==frame['sdk_ms']==frame['world']['ms'] and
            ms%50==0 and 0<=ms<=script['observation_ms']==info['observation_ms'] and
            script['cid']==info['condition_sha256'] and script['source']==PLAN,
            'S04 观察窗身份或时钟')
    if frame['failed'] or frame['arrived'] or ms<info['observation_ms']:
        return None
    require(frame['task_start_ms'] is not None and 0<=frame['task_start_ms']<ms,
            'S04 观察窗内缺少派发后的记录')
    return dict(arrived=False,collision=frame['collision'],status='observed',reason='动态交通观察期结束')


def geometry(site,row):
    kind = _check(row)
    manifest, audit = _map(kind)
    require((site.bundle.identity,site.bundle.map_sha256,site.bundle.xodr_sha256)==hashes(row)
            and site.manifest==manifest and site.audit==audit
            and site.source.identity==manifest['source_id'] and
            digest_file(site.bundle.xodr_path)==manifest['xodr_sha256'],'S04 场地或原生路网变化')
    expected_roads = roads.build(kind).references
    for key in set(layout(row)[1]) | ({'s04_opposite'} if kind=='opposite' else set()):
        require(site.source.references[key]==expected_roads[key], 'S04 路段或权限变化 '+key)
    # 不删除审计项。route 或起点检查仍须拒绝没有独立执行通道的道路。
    return site


def native_site(site,scene,row):
    from map_scenes import scene_documents
    geometry(site,row)
    require(scene.name==name(row) and site.name==scene.map_path.name and
            digest_file(scene.map_path)==hashes(row)[2],'S04 原生文件名或地图版本')
    docs = scene_documents(site,name(row),positions(row),scene.traffic_path.name)
    for file,doc in zip((scene.scenario_path,scene.traffic_path),docs):
        require(ET.tostring(ET.parse(file).getroot())==ET.tostring(doc.getroot()), 'S04 原生任务或交通漂移')
    return site


def _pose(actual,wanted):
    return (len(actual)==3 and math.dist(actual[:2],wanted[:2])<1e-5
            and abs(math.remainder(actual[2]-wanted[2],math.tau))<1e-5)


def validate(snapshot,binding,row):
    """在正式准入和 SDK 重置时使用，缺少真实接入依据时禁止生成可用运行配置。"""
    kind = _check(row)
    require(not blockers(row),'S04 接入未完成 · '+'，'.join(blockers(row)))
    manifest, audit = _map(kind)
    require(not {'first_case','q18','pilot'} & snapshot.keys() and
            snapshot['scene_name']==name(row) and binding['ego']=='Ego_001'
            and snapshot['scene_id']==binding['scene_id'] and type(binding['scene_id']) is int
            and binding['scene_id']>0 and snapshot['step_ms']==50 and snapshot['model_sha256']==MODEL
            and digest(snapshot['ego_geometry'])==digest(expected(frozen_car())) and
            (snapshot['bundle_id'],snapshot['map_sha256'],snapshot['xodr_sha256'])==hashes(row)
            and snapshot['map_issues']==audit['issues'] and snapshot['projection']==manifest['crs']
            and snapshot['source_id']==manifest['source_id']
            and snapshot['supplement_sha256']==manifest['config_sha256']
            and snapshot['map_generator_sha256']==manifest['generator_sha256']
            and snapshot['connection_audit_sha256']==manifest['audit_sha256'],'S04 身份、场地、车型或步长')
    for role,version in INITIAL.items():
        entry = binding[role]
        frozen = next(v for v in FROZEN.values() if v['display']==version)
        require(entry['identity']==identity(frozen['registration']) and entry['overrides']=={}
                and digest(entry['values'])==VALUES[role],version+' 版本或原始参数')
    pts = positions(row)
    geo = Transformer.from_crs('EPSG:4326',manifest['crs'],always_xy=True)
    require(all(_pose(snapshot[k+'_pose'],pts[k]['pose']) for k in ('start','goal'))
            and math.dist(geo.transform(*snapshot['goal_wgs84'],errcheck=True),pts['goal']['pose'][:2])<1e-5
            and not snapshot['waypoints'] and not snapshot['coincident_goal_waypoints']
            and snapshot['start_speed']==0 and not snapshot['scene_objects'] and not snapshot['traffic_events']
            and snapshot['traffic_random_seed']==row['seed']==55 and row['sensor_seed']==1
            and snapshot['barriers']==binding['barriers']==[],'S04 任务、交通或种子')
    require(binding['observation']==observation() and binding['weather']==dict(weather.factory(),override_file=True),
            'S04 天气或感知')
    current = {k:snapshot[k] for k in ('business','business_sha256') if k in snapshot}
    require(digest(current)==digest(_business(row,inputs(row)['draft'])),'S04 冻结业务变化')
    origin,route,_,limits = layout(row)
    script = definition(row)
    return dict(condition_id=row['id'],condition_sha256=digest(row),source=PLAN,
                origin_m=list(origin),lateral_m=list(limits),roads=list(route),
                independent_authorization='不适用',observation_ms=script['observation_ms'],s04=script)
