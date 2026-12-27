"""S03 固定矩形场景的候选校验。仅约束输入，未注册到正式派发或判定。"""
import math
from xml.etree import ElementTree as ET

from adapter import weather
from adapter.editable_world import box
from ego_config import INITIAL
from first_cases import MODEL, observation
from formal import PLAN, digest, require
import formal_door
import formal_narrow
from formal_native_inputs import verify,frozen_car
from formal_scene import BUNDLE, MAP, XODR, VALUES, name
from map_scenes import scene_documents
from pilot import geometry as site_geometry, positions as site_positions
from release_store import FROZEN, digest_file, identity
from start_area import assess, check_actors, initial_barriers


def matches(row):
    return row.get('category')=='S03' and (formal_door.matches(row) or
            (formal_narrow.matches(row) and row['clause']!='Q21.8'))


def positions(row):
    require(matches(row),'未核实的固定墙体')
    points = site_positions(row)
    x,y = formal_narrow.ORIGIN
    for key,s in [('start',10),('goal',90)]:
        require(points[key]==dict(kind=key,road='pilot_straight',pose=[x+s,y,0.]),'窄通道起终点')
    return points


def inputs(row):
    require(matches(row),'非固定矩形场景')
    return (formal_door if formal_door.matches(row) else formal_narrow).inputs(row)


def geometry(site,row):
    require(matches(row) and (site.bundle.identity,site.bundle.map_sha256,site.bundle.xodr_sha256)
            ==(BUNDLE,MAP,XODR),'窄通道场地版本')
    site_geometry(site,row)
    road = site.source.references['pilot_straight']
    require(road['permissions']=={k:dict(code=code,borrow_left=False,borrow_right=False,
                                          cross_left=False,cross_right=False)
                                  for k,code in [('forward',3),('reverse',0)]}
            and road['obstype']==0 and not road['curbs'] and not road['markings']
            and road['points']==[[150.,370.,0.],[250.,370.,0.]]
            and road['width']['projected']==[3.,3.], '直道权限、端点或投影')
    return site


def native_site(site,scene,row):
    geometry(site,row)
    require(scene.name==name(row) and scene.map_path.name==site.name and digest_file(scene.map_path)==XODR,
            '原生场景或地图漂移')
    docs = scene_documents(site,scene.name,positions(row),scene.traffic_path.name)
    for path,doc in zip((scene.scenario_path,scene.traffic_path),docs):
        require(ET.tostring(ET.parse(path).getroot())==ET.tostring(doc.getroot()),'原生任务或交通漂移')
    return site


def validate(snapshot,binding,row,*,site,scene):
    native_site(site,scene,row)
    require(scene.scene_id==snapshot['scene_id'],'原生场景编号')
    verify(scene,site,snapshot)
    points = positions(row)
    require(not {'first_case','q18','pilot','business','business_sha256'} & snapshot.keys()
            and snapshot['scene_name']==name(row) and snapshot['scene_id']==binding['scene_id']
            and binding['ego']=='Ego_001' and snapshot['step_ms']==50
            and (snapshot['bundle_id'],snapshot['map_sha256'],snapshot['xodr_sha256'],
                 snapshot['model_sha256'])==(BUNDLE,MAP,XODR,MODEL),'场景、主车或地图身份')
    for role,version in INITIAL.items():
        member = binding[role]
        frozen = next(v for v in FROZEN.values() if v['display']==version)
        require(member['identity']==identity(frozen['registration']) and member['overrides']=={}
                and digest(member['values'])==VALUES[role],version+' 原始参数或版本')
    require(all(math.dist(snapshot[key+'_pose'],obj['pose'])<1e-5 for key,obj in points.items())
            and snapshot['start_speed']==0 and not snapshot['waypoints'] and not snapshot['scene_objects']
            and not snapshot['traffic_events'] and snapshot['traffic_random_seed']==row['seed']==55,
            '初态、导航或原生交通')
    require(row['sensor_seed']==1 and binding['observation']==observation()
            and binding['weather']==dict(weather.factory(),override_file=True),'感知或天气')
    expected = inputs(row)
    require(not expected['draft'] and snapshot['barriers']==binding['barriers']==expected['barriers'],
            '墙体与冻结断面不符')
    return dict(condition_id=row['id'],condition_sha256=digest(row),source=PLAN,
                origin_m=list(formal_narrow.ORIGIN),lateral_m=[-3.,3.],roads=['pilot_straight'],
                independent_authorization='不适用',observation_ms=180000)


def initial(site,snapshot,shape):
    frozen_car(shape)
    obstacles = initial_barriers(snapshot)
    require(len(obstacles)==len(snapshot['barriers'])>0,'初始墙体动作')
    assess(site,snapshot['start_pose'],shape,obstacles)
    for i,obj in enumerate(obstacles):
        check_actors(box(obj),obstacles[:i])
