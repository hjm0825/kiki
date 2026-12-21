"""Exercise saved scene checks with real task parsing and a small module catalog."""
import json
import shutil
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from business_elements import write
from editor_scenes import EditorScenes
from ego_config import EgoConfig
from map_store import MapStore
from module_binding import bind, check_prepared
from release_store import digest_file
from test_ego_config import Entry
from test_live_session import isolated_control
from test_navigation_goal import TestMap


@pytest.fixture
def nav(tmp_path):
    api = isolated_control(tmp_path)
    user = tmp_path/'user'
    folder = user/'data/scenario/scene'
    folder.mkdir(parents=True)
    for path in (Path(__file__).parent/'desktop/scenes').glob('横车穿行*'):
        shutil.copyfile(path, folder/path.name)
    road = folder.parent/'hadmap/sim_map_downtown_001.xodr'
    road.parent.mkdir()
    road.write_text('city')
    dbpath = user/'sys/scenario/simu_scene.sqlite'
    dbpath.parent.mkdir(parents=True)
    with sqlite3.connect(dbpath) as db:
        db.execute('CREATE TABLE scenes(id,name,path,type)')
        db.execute("INSERT INTO scenes VALUES(1,'横车穿行',?,'sim')", (str(folder/'横车穿行.sim'),))
    api.scenes = EditorScenes(user, tmp_path/'archive')
    api.vehicle = tmp_path/'vehicle.yaml'
    api.vehicle.write_text('kinematics: {maximum_speed_mps: 3.0}')
    api.city = TestMap()
    api.city.bundle = SimpleNamespace(identity='road-1', xodr_sha256=digest_file(road))
    api.resources = lambda site: dict(bundle_id=(site or api.city).bundle.identity)
    api.map_store = MapStore(tmp_path)
    api.catalog = {v:Entry(v) for v in ['P1.0.0','C1.0.0']}
    for e in api.catalog.values():
        e.rules = {}
        e.identity['registration'] = e.identity['version']
    api.parameter_set = api.catalog.__getitem__
    api.egos = EgoConfig(tmp_path/'config.db',api.parameter_set,api.scenes._row,
                         lambda _:dict(planning='P1.0.0',control='C1.0.0'))
    api.query = dict(ego='Ego_001',scene_id=1)
    api.goal = [-30.561,51.1735]
    api.check = lambda: api.scene_config(dict(api.query,action='check_navigation',goal_wgs84=api.goal))
    return api


def test_cancel_and_drift(nav):
    first = nav.check()
    assert first['issues'] == [] and first['summary']['traffic_events'] == 1
    assert not nav.sessions and not nav.scenes.archive.exists()
    assert nav.scene_config(nav.query)['revision'] == 0
    nav.scene_config(dict(nav.query,action='migrate',request_id='m',legacy='old',revision=0,defaults_revision=0))
    assert nav.check()['checked_digest'] == first['checked_digest']
    with nav.map_store.transaction() as db:
        write(db,1,0,'road-1',dict(events={}))
    with pytest.raises(ValueError,match='导航确认'):
        nav.prepare_v2(dict(scene_id=1,revision=1,mode='manual',request_id='b'*32,
                            checked_digest=first['checked_digest'],goal_wgs84=nav.goal))
    assert not nav.sessions and not nav.scenes.archive.exists()


def test_blockers_and_identity(nav):
    nav.scene_config(dict(nav.query,action='create',request_id='c',revision=0,defaults_revision=0))
    entry = nav.catalog.pop('C1.0.0')
    with nav.map_store.transaction() as db:
        write(db,1,0,'road-1',dict(events={'bad':dict(targets=['unknown'])}))
    result = nav.check()
    assert {v['target'] for v in result['issues']} == {'control','events'}
    assert 'checked_digest' not in result and result['summary']['selected']['control']=='C1.0.0'
    nav.catalog['C1.0.0'] = entry
    path = nav.scenes._row(1)[1]
    path.write_text(path.read_text().replace('Ego_001','Ego_002',1))
    assert 'Ego_001' in nav.check()['issues'][0]['error']


def test_native_actor_checked_again(nav,tmp_path):
    nav.scene_config(dict(nav.query,action='create',request_id='c',revision=0,defaults_revision=0))
    event = dict(condition=dict(type='speed',actor=1,value=1,compare='ge'),
                 actions={'go':dict(command=dict(op='remove',id=2))})
    with nav.map_store.transaction() as db:
        write(db,1,0,'road-1',dict(events={'move':event}))
    assert not nav.check()['issues']
    binding = bind(nav,1,1)
    snap = nav._scene_snapshot(nav.scenes.capture(1),binding,nav.goal)
    manifest = dict(binding=binding,snapshot=snap)
    (tmp_path/'run.t100.json').write_text(json.dumps(manifest))
    check_prepared(nav,SimpleNamespace(directory=tmp_path,path=tmp_path/'run.sim',manifest=manifest))
