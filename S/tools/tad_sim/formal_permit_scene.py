"""双入口单次访问的未注册场景。实际投影、入口、路线及业务条件必须同时一致。"""
from xml.etree import ElementTree as ET

from business_elements import freeze,saved
from formal import PLAN,digest,require
from formal_native_inputs import verify_straight
from formal_permits import Y,disposition,prepare
from formal_scene import BUNDLE,MAP,XODR,name
from map_scenes import scene_documents
from release_store import digest_file


def layout(row):
    require(disposition(row)=='单次访问','未覆盖的许可类型')
    p = row['params']
    key = p['entry']
    require(not p['fixed_injection'] and p['stop_point']=='A'+key and p['position']=='后轴中心'
            and p['speed_limit_mps']==1.5 and p['lane_width_m']==3 and p['stop_offset_m']==10
            and p['area_length_m']==30,'入口、限速或固定注入')
    road = {'1':'pilot_traffic','2':'pilot_traffic2'}[key]
    return road,Y[key]


def positions(row):
    road,y = layout(row)
    return {k:dict(kind=k,road=road,pose=[x,y,0.]) for k,x in [('start',160.),('goal',240.)]}


def elements():
    base = dict(A=dict(kind='traffic',zone=23,entries=dict(entry1='A1',entry2='A2'),
                       points=[[180.,418.5],[210.,418.5],[210.,431.5],[180.,431.5]]))
    for key,y in Y.items():
        base['entry'+key] = dict(kind='trigger',points=[[180.,y-1.5],[180.,y+1.5]])
        base['A'+key] = dict(kind='stop',area='A',points=[[190.,y]])
    return base


def draft(row):
    layout(row)
    cfg = prepare(row,elements())
    return dict(added=cfg['elements'],events=cfg['events'])


def validate(store,site,scene,row,snapshot,binding):
    road,y = layout(row)
    require((site.bundle.identity,site.bundle.map_sha256,site.bundle.xodr_sha256)==(BUNDLE,MAP,XODR)
            and scene.name==name(row) and scene.map_path.name==site.name and digest_file(scene.map_path)==XODR,
            '路网或场景不符')
    ref = site.source.references[road]
    require(road not in site.audit['issues'] and ref['direction']==108 and ref['maxspeed']==1.5 and
            ref['points']==[[150.,y,0.],[250.,y,0.]] and ref['width']['stations']==[[0.,1.5,1.5],[1.,1.5,1.5]]
            and ref['permissions']=={k:dict(code=c,borrow_left=False,borrow_right=False,
                                              cross_left=False,cross_right=False)
                                      for k,c in [('forward',3),('reverse',0)]},'入口方向、路宽或权限')
    pts = positions(row)
    docs = scene_documents(site,scene.name,pts,scene.traffic_path.name)
    for path,doc in zip((scene.scenario_path,scene.traffic_path),docs):
        require(ET.tostring(ET.parse(path).getroot())==ET.tostring(doc.getroot()),'原生入口任务或交通变化')
    verify_straight(site,scene,row,pts,snapshot,binding)
    with store.transaction() as db:
        revision,bundle,body = saved(db,scene.scene_id)
        require(revision>0 and bundle==BUNDLE and digest(body)==digest(draft(row)),'草稿或地图错绑')
    current = freeze(store,scene.scene_id,site,[])
    info = current['business']
    require(info['revision']==revision and not info['base'] and digest(info['draft'])==digest(body)
            and digest(info['elements'])==digest(elements()) and
            all(k in snapshot and digest(snapshot[k])==digest(v) for k,v in current.items()),'业务快照不符')
    return dict(condition_id=row['id'],condition_sha256=digest(row),source=PLAN,origin_m=[150.,y],
                lateral_m=[-1.5,1.5],roads=[road],independent_authorization='不适用',observation_ms=180000)
