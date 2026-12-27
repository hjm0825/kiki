"""S04 单前车直道候选场景。仅供独立复核，不能签发启动许可。"""
from xml.etree import ElementTree as ET

from formal import PLAN,digest,require
from formal_follow import matches,ORIGIN,ROAD
from formal_follow_freeze import recheck
from formal_native_inputs import verify_straight
from formal_scene import MAP,XODR,name
from map_scenes import scene_documents
from pilot import positions,geometry
from release_store import digest_file


def native_site(site,scene,row):
    require(matches(row),'直道跟车之外的条件')
    geometry(site,row)
    road = site.source.references[ROAD]
    require(road['points']==[[150.,400.,0.],[350.,400.,0.]] and road['width']['projected']==[1.5,1.5]
            and road['permissions']=={k:dict(code=c,borrow_left=False,borrow_right=False,
                                               cross_left=False,cross_right=False)
                                      for k,c in [('forward',3),('reverse',0)]}
            and road['obstype']==0 and (site.bundle.map_sha256,site.bundle.xodr_sha256)==(MAP,XODR)
            and not road['curbs'] and not road['markings'],'前车道路断面')
    require(scene.name==name(row) and scene.map_path.name==site.name and digest_file(scene.map_path)==XODR,
            '原生场景或地图')
    docs = scene_documents(site,scene.name,positions(row),scene.traffic_path.name)
    for path,doc in zip((scene.scenario_path,scene.traffic_path),docs):
        require(ET.tostring(ET.parse(path).getroot())==ET.tostring(doc.getroot()),'起终点、原生交通或引用')
    return site


def validate(store,site,scene,row,shape,snapshot,binding):
    native_site(site,scene,row)
    verify_straight(site,scene,row,positions(row),snapshot,binding)
    recheck(store,site,row,shape,snapshot)
    return dict(condition_id=row['id'],condition_sha256=digest(row),source=PLAN,
                origin_m=list(ORIGIN),lateral_m=[-1.5,1.5],roads=[ROAD],
                independent_authorization='不适用',observation_ms=row['params']['observe_s']*1000)
