"""直道跟车配置的候选冻结与启动复核，未注册到场景编辑和启动流程。"""
from adapter.editable_world import engine
from business_elements import describe,inspect,saved
from formal_native_inputs import frozen_car
from business_map import canonical,sha
from formal import digest,require
from formal_follow import inputs
from formal_follow_reference import resolve
from pilot import geometry


def candidate(store,scene_id,site,row,shape,*,native=()):
    frozen_car(shape)
    expected = inputs(row)
    geometry(site,row)
    require(type(scene_id) is int and scene_id>0 and not native,'场景或原生交通')
    with store.transaction() as db:
        require(saved(db,scene_id)[1]==site.bundle.identity,'草稿地图版本')
        info = describe(db,scene_id,site,actors=native)
        require(type(info['revision']) is int and info['revision']>0 and not info['base']
                and canonical(info['draft'])==canonical(expected['draft']),'业务草稿与冻结前车不符')
        roads = site.source.references
        proof = resolve(row,expected,shape,native=native,base=info['base'],roads=roads)
        require(info['issues']==proof['original_issues'],'引用错误已变化')
        checked = inspect(info['base'],info['draft'],roads,actors={proof['script_id']})
        require(not checked['issues'] and checked['elements']==info['elements'] and
                checked['references']==info['references'],'前车以外的引用变更')
        info.update(checked)
        engine(dict(events=info['draft']['events'],elements=info['elements']))
        return dict(business=info,business_sha256=sha(canonical(info)))


def recheck(store,site,row,shape,snapshot):
    require(not snapshot['traffic_events'] and not snapshot['barriers']
            and snapshot['bundle_id']==site.bundle.identity,'额外交通、静障或地图变化')
    current = candidate(store,snapshot['scene_id'],site,row,shape,native=snapshot['scene_objects'])
    require(snapshot['business_sha256']==current['business_sha256'] and
            digest(snapshot['business'])==digest(current['business']),'冻结后业务内容、版本或摘要变化')
    return current
