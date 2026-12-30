"""Resolve the selected T100 from the local editor, then bind its saved module values."""
from contextlib import closing
import hashlib
import re
import sqlite3
from xml.etree import ElementTree as ET

from ego_config import encode, scene_key

from .contract import ensure
from .editor_egos import groups
from .editor_geometry import mirror
from .engineering_release import DEFAULT, VERSION, digest, plain
from .engineering_store import CONTROL, package_identity


EGO = 'Ego_001'
PAIR = dict(planning=VERSION, control='C1.0.0')


def saved_scene(egos, scene_id, *, limit=None):
    name, path, root = egos.lookup(scene_id)
    ensure(path.suffix.lower() == '.sim' and plain(path).is_relative_to(root),
           '请选择已保存的原生 SIM 场景')
    try:
        with path.open('rb') as f:
            raw = f.read() if limit is None else f.read(limit+1)
        ensure(limit is None or len(raw) <= limit, '工程发车来源场景过大')
        tree = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError('原生场景文件损坏') from exc
    vehicles = groups(tree)
    ensure(vehicles and len(tree.findall('planner'))==len(tree.findall('planner/egolist'))==1,
           '缺少唯一的已保存 T100 主车清单')
    mirror(tree, vehicles)
    return dict(name=name, sha256=hashlib.sha256(raw).hexdigest(), groups=vehicles, map=tree.findtext('mapfile'))


def saved_modules(service, scene, *, origin=None):
    egos = service.egos
    from p2_product.editor_origin import MAX_SCENE, MAX_SOURCE, encoded
    source = saved_scene(egos, scene, limit=MAX_SCENE)
    ensure(list(source['groups']) == [EGO], '工程发车只接受原生单主车 Ego_001 的已保存算法')
    reply = egos.request(dict(scene_id=scene, ego=EGO))
    config = reply['config']
    ensure(reply['revision'] > 0 and config['selected'] == PAIR,
           '请先为当前主车选择并保存 P2.0.0 和 C1.0.0')
    ensure(not reply['blockers'], '原包缺失或版本不兼容 · '+'，'.join(reply['blockers'].values()))
    selected = package_identity(config)
    ensure(selected['speed'] == DEFAULT, '本次工程位置只允许默认速度插件')
    # Resolve both local installations again. C1 comes from its frozen
    # installation, with a new Tracker configuration held only in memory.
    from adapters.control.frozen import load
    from p2_product.scenarios import vehicle
    frozen = load(vehicle())[2]
    control = config['versions']['C1.0.0']
    ensure(control['identity'] == CONTROL and all(frozen[k] == v for k,v in CONTROL.items()),
           '编辑器与实装 C1 身份不一致')
    baseline = frozen['effective_parameters']
    ensure(len(baseline) == 7 and set(control['values']) ==
           {'c1_control/use_sim_time', *('c1_control/'+k for k in baseline)} and
           control['values']['c1_control/use_sim_time'] is True, 'C1 实装参数不完整')
    values = {k:control['values']['c1_control/'+k] for k in baseline}
    base = values['lookahead_base']
    ensure(type(base) is float and base in (.5, .6)
           and encode(values) == encode(dict(baseline, lookahead_base=base)),
           '工程实装只支持基础前视距离 0.50 或 0.60 m，其余参数须保持交付默认值')
    with closing(sqlite3.connect(plain(egos.path).as_uri()+'?mode=ro',uri=True)) as db:
        row = db.execute('SELECT rev,value FROM configs WHERE k=?',(scene_key(scene,EGO),)).fetchone()
    ensure(row == (reply['revision'],encode(config)) and saved_scene(egos, scene, limit=MAX_SCENE) == source,
           '原生场景、主车或保存内容已变化，请重新检查')
    ref = dict(scene_id=scene, revision=reply['revision'], config_sha256=digest(config))
    settings = dict(schema=1, ego=EGO, source_scene_sha256=source['sha256'],
                    parameters=values, **ref, **selected)
    if origin is not None:
        # Only the desktop's consumed Start path can request original bytes.
        # They never enter the renderer response or process arguments.
        from base64 import b64encode
        _, path, root = egos.lookup(scene)
        ensure(plain(path).is_relative_to(root), '来源场景路径已变化')
        with path.open('rb') as f:
            raw = f.read(MAX_SCENE+1)
        ensure(0 < len(raw) <= MAX_SCENE and hashlib.sha256(raw).hexdigest() == source['sha256'],
               '来源场景过大或交接前已变化')
        origin.update(ref=ref, config=config, scene_b64=b64encode(raw).decode('ascii'),
                      record=service.engineering.read(installed=True))
        ensure(len(encoded(origin)) <= MAX_SOURCE-1024, '工作台配置或来源登记过大，未派发')
        ensure(digest(origin['record']) == service.engineering.bound, '交接原件与当前工程登记摘要不符')
    return source['name'], ref, settings


def reference(service, body):
    ensure(set(body) == {'scene_id','ego'} and body['ego'] == EGO and
           type(body['scene_id']) is int and body['scene_id'] > 0,
           '请指定保存的单车场景')
    name, ref, settings = saved_modules(service, body['scene_id'])
    return dict(name=name, ref=ref, settings=settings)


def verified_profile(service, ref, case, *, origin=None):
    ensure(isinstance(ref,dict) and set(ref) == {'scene_id','revision','config_sha256'} and
           all(type(ref[k]) is int and ref[k] > 0 for k in ('scene_id','revision')) and
           isinstance(ref['config_sha256'],str) and re.fullmatch('[0-9a-f]{64}',ref['config_sha256']),
           '需要当前主车已保存的配置修订和摘要')
    ensure(case['slot'] == 1 and case['rep'] == 1 and not case.get('supplement') and
           case['supported'] is True, '主车参数实装只接受独立工程位置 1 的原始条件')
    from p2_product import cases
    cases.verify(case)
    _, current, profile = saved_modules(service, ref['scene_id'], origin=origin)
    ensure(current == ref, '主车保存的算法配置已变化，请重新选择')
    return dict(**profile, slot=1, case_sha256=case['case_sha256'], bundle_id=case['bundle_id'])


def _ordinary_source(egos, scene):
    """Leave the original single Ego_001 migration and geometry workflow alone."""
    ensure(type(scene) is int and scene > 0, '另存来源场景编号无效')
    name, path, root = egos.lookup(scene)
    if path.suffix.lower() != '.sim':
        return None
    ensure(plain(path).is_relative_to(root), '请核对另存来源文件')
    raw = path.read_bytes()
    try:
        tree = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError('另存来源场景解析失败') from exc
    entries = tree.findall('planner/egolist/egoinfo')
    if not entries or (len(entries) == 1 and
                       all(v.get('group', EGO) == EGO for v in entries[0].findall('ego'))):
        return None
    vehicles = groups(tree)
    ensure(len(tree.findall('planner')) == len(tree.findall('planner/egolist')) == 1,
           '请核对另存来源的主车登记')
    mirror(tree, vehicles)
    return dict(name=name, sha256=hashlib.sha256(raw).hexdigest(), groups=vehicles,
                map=tree.findtext('mapfile'))


def ordinary_request(egos, scene):
    """Snapshot only saved rows. Never create or migrate an ego in a multi-ego source."""
    source = _ordinary_source(egos, scene)
    if source is None:
        return None
    with egos.transaction() as db:
        defaults, _ = egos.read(db, 'defaults')
        original = {name:egos.read(db, scene_key(scene,name)) for name in source['groups']}
    return dict(body=dict(scene_id=scene, ego=None, defaults_revision=defaults),
                source=source, original=original)


def copy_request(egos, body):
    """Prepare, but never save over, a source scene's module change."""
    ensure(isinstance(body,dict) and set(body) == {'scene_id','ego','revision','defaults_revision','changes'}
           and isinstance(body['changes'],dict) and bool(body['changes'])
           and body['changes'].keys() <= {'planning','control'}, '另存时仅可更换主车算法')
    source = saved_scene(egos, body['scene_id'])
    ensure(body['ego'] in source['groups'], '原场景没有该主车')
    current = egos.request(dict(scene_id=body['scene_id'],ego=body['ego']))
    preview = egos.request(dict(body,action='preview'))
    ensure(preview['revision'] > 0 and not preview['blockers'] and
           current['config']['selected'] != preview['config']['selected'],
           '另存前请先选择其他可用版本并解决缺失项')
    with egos.transaction() as db:
        original = {name:egos.read(db, scene_key(body['scene_id'],name)) for name in source['groups']}
    ensure(original[body['ego']] == (current['revision'],current['config']),
           '原车配置已改变，请重新打开')
    return dict(body=body, source=source, original=original, draft=preview['config'])


def copy_finish(egos, ticket, target, *, geometry=None):
    """Commit all existing ego rows together after native Save As creates a new .sim."""
    body, source = ticket['body'], ticket['source']
    old_id, ego = body['scene_id'],body['ego']
    inspect = saved_scene if ego else _ordinary_source
    ensure(type(target) is int and target > 0 and target != old_id and inspect(egos, old_id) == source,
           '原场景已变化或目标不是副本，停止复制算法')
    new = saved_scene(egos, target)
    ensure(new['name'] != source['name'] and new['map'] == source['map'] and
           set(new['groups']) == set(source['groups']), '另存后的地图或主车编号不符')
    copied = {}
    with egos.transaction() as db:
        defaults, _ = egos.read(db, 'defaults')
        ensure(defaults == body['defaults_revision'], '另存期间默认修订已变化')
        for name,(revision,config) in ticket['original'].items():
            key = scene_key(target,name)
            prior = egos.read(db, scene_key(old_id,name))
            ensure(prior[0] == revision and encode(prior[1]) == encode(config)
                   and not egos.read(db,key)[0], '来源配置已变化或副本已有配置，停止覆盖')
            if not revision:
                continue
            if name == ego:
                config = ticket['draft']
                ensure(not egos.blockers(config), '候选包已变化，请重新检查')
            db.execute('INSERT INTO configs VALUES (?,?,?)', (key,1,encode(config)))
            copied[name] = digest(config)
        ensure(inspect(egos, old_id) == source and saved_scene(egos, target) == new,
               '另存期间场景发生变化')
        if geometry is not None:
            result = geometry(new['sha256'])
            ensure(inspect(egos, old_id) == source and
                   saved_scene(egos,target) == dict(new,sha256=result['revision']),
                   '另存期间主车或来源发生变化')
    return dict(scene_id=target, source_id=old_id, ego=ego, configurations=copied)
