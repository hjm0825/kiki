"""Q18 首测。仅在内容完全匹配时使用直道实测路界，保留地图原审计。"""
from copy import copy
import math
from hashlib import sha256
from xml.etree import ElementTree as ET

from adapter import weather
from adapter.q18_timing import clearance_event, settings
from ego_config import INITIAL
from module_binding import digest
from release_store import FROZEN, identity

NAMES = {'A':'首测A直行', 'B':'首测B左绕', 'C':'首测C清障'}
# 绑定原图、补充配置、转换器、坐标系、审计与原生道路文件。改图后须重新核验。
BUNDLE = '2413a126386e7676a925a09756981cdc5128724c46a57b578837acb6872f3cb8'
MODEL = '1305ec956a6f51af3725b7817833f71d55985bd5986afc2d86c7bd12c7d2e365'
START, GOAL = [140.,330.,0.], [220.,330.,0.]


def positions():
    return {k:dict(kind=k,pose=list(p)) for k,p in [('start',START),('goal',GOAL)]}


def observation():
    return dict(mode='ideal',x_m=0.,y_m=0.,yaw_deg=0.,front_m=25.,rear_m=5.,left_m=10.,right_m=10.,
                fov_deg=360.,blind_m=0.,occlusion=True,hz=20,seed=1,noise_m=0.,delay_ms=0,
                miss_rate=0.,false_rate=0.,ttl_ms=500,
                grid=dict(resolution=.05,width=600,height=400,origin_x=-5.,origin_y=-10.))


def barriers(case):
    if case=='A':
        return []
    y,width={'B':(330.,2.),'C':(331.5,6.)}[case]
    return [dict(event='q18_block',at_ms=0,command=dict(op='add',id=18,x=180.,y=y,yaw=0.,
                                                       length=2.,width=width,height=1.))]


def draft(case):
    return dict(events=clearance_event(barriers(case)[0]['command'])) if case=='C' else {}


def require(value, name):
    if not value:
        raise ValueError('首测预设不符 · '+name)


def _geometry(site):
    require(site.bundle.identity==BUNDLE,'综合场地图版本')
    return left_geometry(site)


def left_geometry(site):
    ref=site.source.references['static']
    require(ref['points']==[[130.,330.,0.],[230.,330.,0.]] and ref['direction']==108
            and ref['width']['stations']==[[0.,4.5,1.5],[1.,4.5,1.5]] and ref['maxspeed']==1.5
            and ref['markings']==['broken'] and ref['obstype']==1,'直道方向、标线、宽度与限速')
    require(ref['permissions']['forward']==dict(code=3,borrow_left=True,cross_left=True,
            borrow_right=False,cross_right=False) and not ref['permissions']['reverse']['code'],'左借道授权')
    require(site.audit['issues'].get('static')==['路缘或跨线、借道授权需核对独立执行通道'],'道路审计')
    # 局部副本只供轮廓和位姿计算。禁止修改原始审计或用此副本生成资源清单。
    view=copy(site)
    view.audit=dict(site.audit,issues={k:v for k,v in site.audit['issues'].items() if k!='static'})
    return view


def creation_site(site,name,objects):
    if name not in NAMES.values():
        return site
    require(set(objects)==set(positions()) and all(objects[k]['kind']==k and
            objects[k]['pose']==p['pose'] for k,p in positions().items()),'首测起终点')
    return _geometry(site)


def native_site(site,scene):
    from map_scenes import scene_documents
    expected=scene_documents(site,scene.name,positions(),scene.traffic_path.name)
    sim=ET.parse(scene.scenario_path).getroot()
    if sim.find('environment') is None:
        require(ET.tostring(sim)==ET.tostring(expected[0].getroot()) and
                ET.tostring(ET.parse(scene.traffic_path).getroot())==ET.tostring(expected[1].getroot()),
                '原生任务或交通')
    else:
        # TAD 1.0.0 另存会加入园区路口信号和默认天气。仅接受已核对的重写结果。
        # 不比较保存时间、索引号和文件名。天气由 S 在运行副本中整份覆盖。
        for key in ('date_version','sim_id'):
            sim.attrib.pop(key,None)
        for key in ('environment','traffic'):
            sim.find(key).text=key
        require(sha256(ET.tostring(sim)).hexdigest()==
                '5e042111c9ae2d9d6bdb4580c0f2e78c1ac43f39e9de04fd0e251ca82a476cce','桌面保存的任务')
        require(sha256(scene.traffic_path.read_bytes()).hexdigest()==
                'f13a51164a61bb61509d1236a0219e6e487a1efa681dfb5fa0c314cda23c652e','桌面保存的交通')
    return _geometry(site)


def validate(snapshot,binding):
    case=snapshot.get('first_case')
    require(case in NAMES and snapshot['scene_name']==NAMES[case],'场景身份')
    require(snapshot['bundle_id']==BUNDLE and snapshot['model_sha256']==MODEL and
            snapshot['step_ms']==50,'地图、T100 与步长')
    require(binding['scene_id']==snapshot['scene_id'] and binding['ego']=='Ego_001','主车身份')
    for role,version in INITIAL.items():
        entry=binding[role]
        expected=next(v for v in FROZEN.values() if v['display']==version)
        require(entry['identity']==identity(expected['registration']) and not entry['overrides'],version+' 原始配置')
    for key,pose in [('start_pose',START),('goal_pose',GOAL)]:
        require(math.dist(snapshot[key],pose)<1e-5,key)
    require(snapshot['start_speed']==0 and not snapshot['waypoints'],'静止与直达任务')
    require(not snapshot['scene_objects'] and not snapshot['traffic_events'] and
            snapshot['traffic_random_seed']==55,'原生交通')
    require(binding['observation']==observation() and binding['weather']==dict(weather.factory(),override_file=True),'理想感知与晴天')
    require(snapshot['barriers']==barriers(case)==binding.get('barriers',[]),'初始障碍')
    business=snapshot.get('business',{})
    require(not business.get('elements') and business.get('draft',{})==draft(case),'业务条件与清障事件')
    return case


def run_config(manifest):
    case=validate(manifest['snapshot'],manifest['binding'])
    original=(manifest['mode'] in ('platform_check','batch') and manifest['recording']=='locked'
              and manifest['record'] is True and not manifest.get('baseline_id'))
    replay=manifest['mode']=='manual' and manifest.get('baseline_id')
    require(manifest['step_ms']==50 and (original or replay),'仅限锁定首测、日常批量或原样重跑，禁止专项套用')
    return dict(case=case,timing=settings(),independent_authorization='未通过',
                longitudinal_m=[0.,100.],lateral_m=[-1.5,4.5],origin_m=[130.,330.])


def sdk_site(site,manifest):
    require(manifest.get('q18')==run_config(manifest),'SDK 首测配置')
    return _geometry(site)


def summary(snapshot,binding,front):
    case=validate(snapshot,binding)
    result=dict(first_case=case,bundle=snapshot['bundle_id'],scene_digest=snapshot['scene_digest'],
                distance_m=round(math.dist(snapshot['start_pose'][:2],snapshot['goal_pose'][:2]),6),
                observation=binding['observation'],weather=binding['weather'],independent_authorization='未通过',
                configuration_sha256=digest([snapshot,binding]))
    if case!='A':
        obj=snapshot['barriers'][0]['command']
        y=obj['y']-330.
        result.update(left_m=4.5-y-obj['width']/2,right_m=1.5+y-obj['width']/2,
                      head_gap_m=round(obj['x']-obj['length']/2-snapshot['start_pose'][0]-front,6))
    return result
