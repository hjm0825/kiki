"""本地临时文件往返，不建立正式批次。"""
from copy import deepcopy
import gzip
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from first_trace import T100
import formal_follow_scene as follow
from business_elements import write,freeze,InvalidDraft
from formal_follow import inputs,matches
from formal_follow_freeze import candidate
from map_store import MapStore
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
    return SiteMap.publish(tmp_path_factory.mktemp('follow'),generate())


def prepare(folder,site,row):
    scene = SimpleNamespace(scene_id=41,name=formal_scene.name(row),map_path=folder/site.name,
                            scenario_path=folder/'sample.sim',traffic_path=folder/'sample_traffic.xml')
    if not scene.map_path.exists():
        scene.map_path.write_bytes(site.bundle.xodr_path.read_bytes())
    docs = scene_documents(site,scene.name,follow.positions(row),scene.traffic_path.name)
    for path,doc in zip((scene.scenario_path,scene.traffic_path),docs):
        doc.write(path,encoding='utf-8')
    follow.native_site(site,scene,row)
    cfg = json.loads((DOCS/'formal/preflight.json').read_bytes())
    binding = dict(cfg['modules'],**cfg['defaults_environment'],scene_id=41,ego='Ego_001',
                   barriers=[])
    snap = dict(scene_task(scene,site,CAR),**traffic_inputs(scene),scene_name=scene.name,scene_id=41,
                step_ms=cfg['step_ms'],bundle_id=site.bundle.identity,map_sha256=site.bundle.map_sha256,
                xodr_sha256=site.bundle.xodr_sha256,model_sha256=cfg['simulation']['model_sha256'],
                barriers=deepcopy(binding['barriers']))
    store = MapStore(folder)
    with store.transaction() as db:
        write(db,41,0,formal_scene.BUNDLE,inputs(row)['draft'])
    snap.update(candidate(store,41,site,row,CAR['envelope_m']))
    return store,scene,snap,binding



def test_all_round_trips(tmp_path,site,rows):
    chosen = [r for r in rows if matches(r)]
    assert len(chosen)==112
    for row in chosen:
        assert not formal_scene.eligible(row,set())
        store,scene,snap,binding = prepare(tmp_path,site,row)
        meta = follow.validate(store,site,scene,row,CAR['envelope_m'],snap,binding)
        assert meta['roads']==['pilot_follow'] and meta['lateral_m']==[-1.5,1.5]
        assert meta['observation_ms']==(180000 if row['clause']=='Q22.11' else 90000)
        if row['clause']=='Q22.2':
            assert freeze(store,41,site,[])['business']==snap['business']
        else:
            with pytest.raises(InvalidDraft):
                freeze(store,41,site,[])


def test_drift(tmp_path,site,rows):
    row = rows[626]
    store,scene,snap,binding = prepare(tmp_path,site,row)
    def check(data=snap,bound=binding):
        with pytest.raises(ValueError):
            follow.validate(store,site,scene,row,CAR['envelope_m'],data,bound)
    for k,v in [('traffic_events',[{}]),('scene_objects',[dict(id=22)]),('q18',{}),('pilot',{}),
                ('goal_wgs84',[0.,0.]),('ego_geometry',{}),('coincident_goal_waypoints',[0]),
                ('traffic_settings',{'wrong':1}),('start_speed',.1),('waypoints',[[0,0,0]]),('business_sha256','wrong'),('business',{}),
                ('start_pose',[170,400,0]),('scene_id',1),('traffic_random_seed',56),('step_ms',100)]:
        check(dict(snap,**{k:v}))
    check(bound=dict(binding,planning=dict(binding['planning'],overrides=dict(speed=1.5))))
    with store.transaction() as db:
        write(db,41,1,formal_scene.BUNDLE,inputs(row)['draft'])
    check()
    with store.transaction() as db:
        write(db,41,2,formal_scene.BUNDLE,inputs(rows[627])['draft'])
    with pytest.raises(ValueError):
        candidate(store,41,site,row,CAR['envelope_m'])
    with store.transaction() as db:
        write(db,41,0,'',inputs(row)['draft'])
    with pytest.raises(ValueError,match='草稿地图'):
        candidate(store,41,site,row,CAR['envelope_m'])
    with store.transaction() as db:
        write(db,41,0,formal_scene.BUNDLE,inputs(row)['draft'])
    with pytest.raises(ValueError,match='包络'):
        candidate(store,41,site,row,dict(CAR['envelope_m'],front=.1))
    scene.traffic_path.write_text('<traffic/>')
    with pytest.raises(ValueError):
        follow.native_site(site,scene,row)
