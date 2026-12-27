"""代表集后两段的条件、原生场地和场景接入。候选识别、可执行范围和实际派发分开检查。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math
from types import MappingProxyType

from formal import PLAN, digest, require
from formal_scene import BUNDLE, _source

SEGMENTS = (('S01','S02'),('S03','S04'),('S05','S06','S07','S08','S09'))


def driver(row):
    category = row['category']
    if category=='S03':
        import representative_s03 as impl
    elif category=='S04':
        import representative_s04 as impl
    elif category in SEGMENTS[2]:
        import representative_business as impl
    else:
        raise ValueError('非后两段条件')
    return impl


@lru_cache(maxsize=1)
def _index(path, stamp):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN, '正式清单来源')
    plan = json.loads(raw)
    result = {}
    for category in ('S03','S04','S05'):
        impl = driver(dict(category=category))
        for n in impl.FIRST:
            row = plan['conditions'][(n-1)//3]
            cid = digest(row)
            require(n%3==1 and impl.matches(row) and driver(row)==impl and cid not in result
                    and row['seed']==55 and row['sensor_seed']==1 and
                    plan['slots'][n-1:n+2]==[dict(id=row['id'],slot=n+i,cid=cid,rep=i+1,seed=55) for i in range(3)],
                    '正式选样位置、专项或重复号变化')
            result[cid] = (n,json.dumps(row,ensure_ascii=False,allow_nan=False))
    require(len(result)==90, '后段选样总数')
    return MappingProxyType(result)


def selected():
    path = _source()
    st = path.stat()
    return _index(path,(st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size))


def by_cid(cid):
    table = selected()
    require(cid in table,'非代表集后段位置')
    return json.loads(table[cid][1])


def blockers(row):
    """尚缺真实输入、规定条件或实际回读的组保留阻断，不能引用静障例外。"""
    impl = driver(row)
    require(digest(row) in selected() and impl.matches(row), '未选条件或清单变化')
    if row['category']=='S03':
        data=impl.inputs(row)
        spec=impl.trigger(row)
        if 's03_walls' in data:
            from representative_walls import program
            require(not (data['barriers'] or data['draft'] or spec)
                    and program(row)['formal_walls']['walls']==impl.geo.walls(row),'解析墙与输入不符')
        elif spec:
            require(spec['version']==impl.VERSION and spec['first']==impl.first(row)
                    and digest(data['barriers'])==spec['barriers_sha256'],'当帧触发器与输入不符')
        else:
            require(not impl.blockers(row),'存在额外窄通道阻断')
        return []
    return list(impl.blockers(row))


def eligible(row,candidates):
    cid = digest(row)
    return cid in selected() and cid not in candidates and not blockers(row)


def map_source(row):
    """原综合场保留已有地图、请求标识与场景索引。独立场地按地图包复用。"""
    impl = driver(row)
    bundle = impl.hashes(row)[0]
    if bundle==BUNDLE:
        return 'formal_v1','q11','Q28正式综合测试场',impl.model(row)
    tag = bundle[:12]
    return 'formal_'+tag, 'q11_'+tag, 'Q28场地'+tag, impl.model(row)


def check_editor(info,bundle,pose):
    """编辑器的事件引用含主车锚点。运行快照的 scene_objects 仅含其他对象。"""
    actors=info['actors']
    require(info['bundle']==bundle and not info['base'] and len(actors)==1
            and actors[0]['kind']==actors[0]['id']=='ego' and actors[0]['xy'] is not None
            and math.dist(actors[0]['xy'],pose[:2])<1e-5,
            '场景业务地图、主车起点或原生对象不一致')


def save_business(service, scene_id, row):
    """只接受来自冻结条件的完整草稿。已存在的任何条件不得被新草稿覆盖。"""
    impl = driver(row)
    draft = impl.inputs(row)['draft']
    bundle = impl.hashes(row)[0]
    query = dict(action='elements',scene_id=scene_id)
    current = service.scene_config(query)
    pose=impl.positions(row)['start']['pose']
    check_editor(current,bundle,pose)
    if draft and not current['revision']:
        service.scene_config(dict(action='save_elements',scene_id=scene_id,revision=0,bundle=bundle,draft=draft))
        current = service.scene_config(query)
    check_editor(current,bundle,pose)
    require(current['revision']==int(bool(draft)) and digest(current['draft'])==digest(draft),
            '业务场景内容、版本或地图变化')
    if row['category']=='S04':
        # 实际对象由 S 脚本创建，编辑器的原生对象列表为空。只接受明确验证过的本组脚本引用。
        from site_map import SiteMap
        site = SiteMap.load(service.state,bundle)
        impl.freeze(service.map_store,scene_id,site,row)
    else:
        require(not current['issues'], '业务草稿未通过场地检查')


def frozen_business(store, scene_id, site, actors, row=None):
    if row is not None and row['category']=='S04':
        return driver(row).freeze(store,scene_id,site,row,actors)
    from business_elements import freeze
    return freeze(store,scene_id,site,actors)


def active_row(manifest):
    info = manifest.get('formal')
    if not info:
        return
    category = info['condition_id'][:3]
    if category in SEGMENTS[0]:
        return
    row = by_cid(info['condition_sha256'])
    require(manifest['mode']=='formal' and manifest['recording']=='locked' and manifest['record'] is True
            and row['id']==info['condition_id'] and row['category']==category and info['source']==PLAN
            and manifest['campaign']['cid']==digest(row) and not blockers(row),'非正式执行或条件漂移')
    return row


def world_program(snapshot, info, row):
    """生成两端共同校验的确定性程序。初始障碍、业务和预定动作均需来自当次快照。"""
    impl = driver(row)
    cid = digest(row)
    require(cid==info['condition_sha256'] and info['source']==PLAN and not blockers(row)
            and info['condition_id']==row['id'] and snapshot['bundle_id']==impl.hashes(row)[0],
            '世界程序来源变化')
    data = impl.inputs(row)
    business = snapshot.get('business',{})
    require(digest(snapshot['barriers'])==digest(data['barriers'])
            and digest(business.get('draft',{}))==digest(data['draft']), '初始实体或事件输入漂移')
    program = dict(events=business.get('draft',{}).get('events',{}),elements=business.get('elements',{}))
    if row['category']=='S04':
        from representative_s04_world import program as expected
        program['formal_s04'] = info['s04']
        require(digest(program)==digest(expected(row)), '动态交通程序与实际业务不一致')
    elif row['category']=='S03':
        require(info.get('obstacle_trigger')==impl.trigger(row) and
                info.get('s03_walls')==snapshot.get('s03_walls')==data.get('s03_walls'),
                '窄通道事件或墙面未锁定')
        if 'obstacle_trigger' in info:
            require(info['obstacle_trigger']==impl.trigger(row), '窄通道事件变化')
            program['formal_obstacle'] = info['obstacle_trigger']
        if 's03_walls' in info:
            require(snapshot['s03_walls']==info['s03_walls']==data['s03_walls'], '墙体未锁定')
            program['formal_walls'] = dict(cid=cid,walls=snapshot['s03_walls'])
    else:
        require(info['business_selection']==impl.SELECTION and info['business_inputs']==digest(data),
                '末段输入配置漂移')
    return program
