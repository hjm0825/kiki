"""独立的场景、地图和配置索引。原生服务登记用复制文件代替，SDK 另做桌面实测。"""
from copy import deepcopy
from pathlib import Path
import shutil
import sqlite3
from xml.etree import ElementTree as ET

import pytest

from control import Control
from editor_scenes import EditorScenes
from ego_config import EgoConfig
from first_cases import BUNDLE, validate, sdk_site, run_config, creation_site, positions, NAMES
from map_store import MapStore
from module_binding import bind
from probes.first_presets import install
from site_map import SiteMap
from test_ego_config import Entry
from test_live_session import isolated_control
from release_store import FROZEN,identity,digest_file


@pytest.fixture
def presets(tmp_path,monkeypatch):
    api=isolated_control(tmp_path)
    user=tmp_path/'desktop/userdata'
    root=user/'data/scenario'
    (root/'scene').mkdir(parents=True)
    (root/'hadmap').mkdir()
    index=user/'sys/scenario/simu_scene.sqlite'
    index.parent.mkdir(parents=True)
    with sqlite3.connect(index) as db:
        db.execute('CREATE TABLE scenes(id INTEGER PRIMARY KEY,name,map,path,info,label,sets,content,type,traffictype)')
        db.execute('CREATE TABLE scenesets(id INTEGER PRIMARY KEY,content)')
        db.execute("INSERT INTO scenesets VALUES(1,',')")
    api.scenes=EditorScenes(user,tmp_path/'scene-snapshots')
    api.map_store=MapStore(tmp_path)
    api.root=Path(__file__).resolve().parents[2]
    api.vehicle=api.root/'vehicle/t100.yaml'
    api.city=object()
    api.resources=lambda site:dict(bundle_id=site.bundle.identity,model_sha256=digest_file(api.vehicle),
                                   step_ms=50,**site.snapshot_fields)
    def register(root_path,state,sites):
        for site in sites:
            shutil.copyfile(site.bundle.xodr_path,root/'hadmap'/site.name)
    monkeypatch.setattr('control.install_replay_maps',register)
    def catalog(version):
        entry=Entry(version)
        entry.rules={}
        entry.identity=identity(next(v['registration'] for v in FROZEN.values() if v['display']==version))
        return entry
    api.parameter_set=catalog
    api.egos=EgoConfig(tmp_path/'ego-config.sqlite',catalog,api.scenes._row,None)
    def call(route,**kwargs):
        return {'maps':api.map_config,'scenes':api.scene_config}[route](kwargs)
    saved=install(call)
    api.scenes=EditorScenes(user,api.scenes.archive)
    assert install(call)==saved
    return api,saved


def test_reopen_and_scope(presets):
    api,rows=presets
    site=SiteMap.load(api.state,BUNDLE)
    for case,row in rows.items():
        scene=api.scenes.capture(row['scene_id'])
        binding=bind(api,scene.scene_id,row['revision'])
        snap=api._scene_snapshot(scene,binding,None)
        assert snap['first_case']==case and 'static' in snap['map_issues']
        assert snap['goal_pose'][0]==pytest.approx(220.)
        assert api.scenes.restore(scene.digest)==scene
        m=dict(binding=binding,snapshot=snap,step_ms=50,recording='locked',mode='platform_check',record=True)
        m['q18']=run_config(m)
        assert m['q18']['independent_authorization']=='未通过'
        view=sdk_site(site,m)
        assert view.road_pose(150.,330.)==(150.,330.,0.)
        assert set(view.audit['issues'])=={'taper_in','taper_out'}
        with pytest.raises(ValueError,match='借道'):
            site.road_pose(150.,330.)
        for patch in [dict(mode='pilot'),dict(mode='formal'),dict(recording='off'),dict(step_ms=100)]:
            with pytest.raises(ValueError):
                sdk_site(site,dict(m,**patch))
        for path,value in [(('snapshot','bundle_id'),'0'*64),(('snapshot','start_pose'),[140,330,3.14]),
                (('snapshot','scene_objects'),[{}]),(('binding','weather','effects','physics'),True),
                (('binding','observation','occlusion'),False),(('binding','planning','overrides'),{'x':1}),
                (('binding','control','identity','build_sha256'),'another'),(('snapshot','barriers'),[{}]),
                (('snapshot','business'),{'draft':{'events':{'clear':{}}}})]:
            broken=deepcopy(m)
            target=broken
            for k in path[:-1]:
                target=target[k]
            target[path[-1]]=value
            with pytest.raises(ValueError):
                sdk_site(site,broken)


def test_wrong_map_direction_permissions_and_edited_scene(presets):
    api,rows=presets
    site=SiteMap.load(api.state,BUNDLE)
    from yard import generate
    wrong=SiteMap.publish(api.state,generate(channel=2.3))
    with pytest.raises(ValueError,match='地图版本'):
        creation_site(wrong,NAMES['A'],positions())
    for key,value in [('direction',103),('points',list(reversed(site.source.references['static']['points']))),
                      ('markings',['solid']),('maxspeed',2.)]:
        changed=SiteMap.load(api.state,BUNDLE)
        changed.source.references['static'][key]=value
        with pytest.raises(ValueError):
            creation_site(changed,NAMES['A'],positions())
    site.source.references['static']['permissions']['forward']['borrow_left']=False
    with pytest.raises(ValueError,match='授权'):
        creation_site(site,NAMES['A'],positions())
    i=rows['C']['scene_id']
    src=api.scenes.capture(i,preview=True)
    doc=ET.parse(src.scenario_path)
    doc.find('planner/theta').text='3.14'
    doc.write(src.scenario_path,encoding='utf-8')
    with pytest.raises(ValueError,match='原生任务'):
        api._scene_snapshot(api.scenes.capture(i),bind(api,i,rows['C']['revision']),None)
