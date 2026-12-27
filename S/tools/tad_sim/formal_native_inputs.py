"""候选场景在原生文件核对后重算运行字段，涵盖导航覆盖与整车外廓。"""
import hashlib
import math

import yaml

from adapter import weather
from ego_config import INITIAL
from first_cases import MODEL,observation
from formal_scene import BUNDLE,MAP,XODR,VALUES
from release_store import FROZEN,identity
from first_trace import T100
from formal import digest,require
from native_scene import scene_task,traffic_inputs


def frozen_car(shape=None):
    raw = T100.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==MODEL,'冻结车型文件')
    car = yaml.safe_load(raw)
    if shape is not None:
        require(digest(shape)==digest(car['envelope_m']),'T100 包络不一致')
    return car


def verify(scene,site,snapshot):
    expected = dict(scene_task(scene,site,frozen_car()),**traffic_inputs(scene))
    for k,v in expected.items():
        require(k in snapshot and digest(snapshot[k])==digest(v),'原生输入 '+k)


def verify_straight(site,scene,row,points,snapshot,binding,*,walls=None):
    require(type(scene.scene_id) is int and scene.scene_id>0,'场景编号')
    verify(scene,site,snapshot)
    require(not {'pilot','first_case','q18'} & snapshot.keys() and
            snapshot['scene_name']==scene.name and snapshot['scene_id']==binding['scene_id']==scene.scene_id
            and snapshot['step_ms']==50 and binding['ego']=='Ego_001'
            and (snapshot['bundle_id'],snapshot['map_sha256'],snapshot['xodr_sha256'],
                 snapshot['model_sha256'])==(BUNDLE,MAP,XODR,MODEL),'场景、步长、地图或主车')
    for role,version in INITIAL.items():
        entry = binding[role]
        frozen = next(v for v in FROZEN.values() if v['display']==version)
        require(entry['identity']==identity(frozen['registration']) and entry['overrides']=={}
                and digest(entry['values'])==VALUES[role],version+' 版本或原始参数')
    require(all(math.dist(snapshot[k+'_pose'],v['pose'])<1e-5 for k,v in points.items())
            and snapshot['start_speed']==0 and not snapshot['waypoints']
            and not snapshot['scene_objects'] and not snapshot['traffic_events']
            and snapshot['traffic_random_seed']==row['seed']==55 and snapshot['barriers']==binding['barriers']==([] if walls is None else walls),
            '起终点、初速、交通种子或静障')
    require(binding['observation']==observation() and row['sensor_seed']==1
            and binding['weather']==dict(weather.factory(),override_file=True),'天气或感知')
