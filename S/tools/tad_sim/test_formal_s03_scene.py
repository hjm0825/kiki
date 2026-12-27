"""本地临时文件往返，不建立正式批次。"""
from copy import deepcopy
import gzip
import json
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest
import yaml

from first_trace import T100
import formal_s03 as narrow
import formal_scene
from map_scenes import scene_documents
from native_scene import scene_task,traffic_inputs
from pilot_yard import generate
from site_map import SiteMap

DOCS = Path(__file__).resolve().parents[3]/'openspec/changes/adapt-s-for-p1-baseline/evidence'
CAR = yaml.safe_load(T100.read_bytes())


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress((DOCS/'conditions/plan.json.gz').read_bytes()))['conditions']


@pytest.fixture(scope='module')
def site(tmp_path_factory):
    return SiteMap.publish(tmp_path_factory.mktemp('s03'),generate())


def prepare(folder,site,row):
    scene = SimpleNamespace(scene_id=41,name=formal_scene.name(row),map_path=folder/site.name,
                            scenario_path=folder/'sample.sim',traffic_path=folder/'sample_traffic.xml')
    if not scene.map_path.exists():
        scene.map_path.write_bytes(site.bundle.xodr_path.read_bytes())
    docs = scene_documents(site,scene.name,narrow.positions(row),scene.traffic_path.name)
    for path,doc in zip((scene.scenario_path,scene.traffic_path),docs):
        doc.write(path,encoding='utf-8')
    narrow.native_site(site,scene,row)
    cfg = json.loads((DOCS/'formal/preflight.json').read_bytes())
    binding = dict(cfg['modules'],**cfg['defaults_environment'],scene_id=41,ego='Ego_001',
                   barriers=narrow.inputs(row)['barriers'])
    snap = dict(scene_task(scene,site,CAR),**traffic_inputs(scene),scene_name=scene.name,scene_id=41,
                step_ms=cfg['step_ms'],bundle_id=site.bundle.identity,map_sha256=site.bundle.map_sha256,
                xodr_sha256=site.bundle.xodr_sha256,model_sha256=cfg['simulation']['model_sha256'],
                barriers=deepcopy(binding['barriers']))
    narrow.initial(site,snap,CAR['envelope_m'])
    return scene,snap,binding


def test_private_round_trip(tmp_path,site,rows):
    chosen = [r for r in rows if narrow.matches(r)]
    assert len(chosen)==143
    for row in chosen:
        assert not formal_scene.eligible(row,set())
        scene,snap,binding = prepare(tmp_path,site,row)
        meta = narrow.validate(snap,binding,row,site=site,scene=scene)
        assert meta['lateral_m']==[-3.,3.] and meta['roads']==['pilot_straight']
        assert meta['condition_id']==row['id'] and meta['independent_authorization']=='不适用'
        assert not narrow.matches(dict(row,seed=0))


def test_reject_incompatible_inputs(tmp_path,site,rows):
    row = rows[211]
    scene,snap,binding = prepare(tmp_path,site,row)
    for key,value in [('first_case','B'),('pilot',{}),('scene_id',0),('step_ms',25),('start_speed',1),
                      ('waypoints',[[1,2,0]]),('scene_objects',[{}]),('traffic_random_seed',56),
                      ('goal_wgs84',[0.,0.]),('ego_geometry',{}),('coincident_goal_waypoints',[0]),
                      ('traffic_settings',{'wrong':1}),('goal_pose',[240,371,0]),('business',{}),('barriers',[]),('model_sha256','')]:
        with pytest.raises(ValueError):
            narrow.validate(dict(snap,**{key:value}),binding,row,site=site,scene=scene)
    for key,value in [('control',dict(values={})),('planning',dict(overrides={'a':1})),
                      ('observation',dict(occlusion=False)),('weather',dict(timeline=[{}]))]:
        edited = deepcopy(binding)
        edited[key].update(value)
        with pytest.raises(ValueError):
            narrow.validate(snap,edited,row,site=site,scene=scene)
    for path in (scene.scenario_path,scene.traffic_path):
        raw = path.read_bytes()
        doc = ET.parse(path)
        doc.getroot().set('drift','1')
        doc.write(path)
        with pytest.raises(ValueError,match='任务或交通'):
            narrow.native_site(site,scene,row)
        path.write_bytes(raw)
    scene.map_path.write_bytes(b'wrong')
    with pytest.raises(ValueError,match='地图'):
        narrow.native_site(site,scene,row)


def test_no_borrow_or_implicit_repair(site,rows):
    changed = deepcopy(site)
    changed.source.references['pilot_straight']['permissions']['forward']['borrow_left'] = True
    with pytest.raises(ValueError,match='权限'):
        narrow.geometry(changed,rows[211])
    for row in rows:
        if row['category']=='S03' and not narrow.matches(row):
            with pytest.raises(ValueError):
                narrow.inputs(row)
