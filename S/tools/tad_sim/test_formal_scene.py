"""正式场景的冻结条件与原生文件回读。在 pytest 私有目录内生成地图与场景。"""
from collections import Counter
from copy import deepcopy
import gzip
import json
from pathlib import Path
import shutil
from xml.etree import ElementTree as ET

import pytest
import yaml

from adapter.editable_world import schedule
from editor_scenes import CapturedScene
import formal_scene as formal
import formal_stop
from map_scenes import scene_documents
from module_binding import digest
from native_scene import scene_task, traffic_inputs
from pilot_yard import generate
from site_map import SiteMap

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT.parent/'openspec/changes/adapt-s-for-p1-baseline/evidence'


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress((EVIDENCE/'conditions/plan.json.gz').read_bytes()))['conditions']


def test_supported_static_scope(rows):
    scope = json.loads((EVIDENCE/'formal/scope-draft.json').read_bytes())
    six_m = {i for g in scope['groups'] if g['group'].endswith('候选 6 m')
             for first,last in g['condition_ordinals'] for i in range(first-1,last)}
    ready = {i for i,r in enumerate(rows) if formal.supported(r)}
    # 6 m 候选还须排除 7 组 S01 和 4 组 S02 中途增删事件。
    assert ready == (six_m | set(range(71,81))) - {4, *range(84,90), *range(207,211)}
    assert Counter(rows[i]['category'] for i in ready) == {'S01':80,'S02':117}
    for i in ready:
        row = rows[i]
        assert formal.name(row) == '正式'+row['id']
        data = formal.inputs(row)
        assert data['draft'] == {}
        barriers = schedule(data['barriers'])
        assert len(barriers) == len(row['params']['obstacles'])
        for j,(b,o) in enumerate(zip(barriers,row['params']['obstacles']),1):
            assert b == dict(at_ms=0,event=f'formal_{j}',command=dict(
                op='add',id=j,x=130+o['s_m'],y=330+o['y_m'],yaw=0.,
                length=o['length_m'],width=o['width_m'],height=1.))


def test_frozen_source_and_edited_row(tmp_path,monkeypatch,rows):
    src = tmp_path/'formal-source.gz'
    shutil.copyfile(EVIDENCE/'conditions/plan.json.gz',src)
    monkeypatch.setattr(formal,'_source',lambda:src)
    assert formal.supported(rows[0])
    for patch in [dict(id=rows[1]['id']),dict(params=rows[2]['params']),dict(seed=56),
                  dict(cases=['S01-06']),dict(trigger='错误'),dict(evidence=[])]:
        with pytest.raises(ValueError):
            formal.inputs(dict(rows[0],**patch))
    src.write_bytes(gzip.compress(b'{}'))
    with pytest.raises(ValueError,match='冻结清单'):
        formal.supported(rows[0])


def test_geometry_drift(tmp_path,rows):
    import yard
    with pytest.raises(ValueError,match='地图版本'):
        formal.geometry(SiteMap.publish(tmp_path,yard.generate()),rows[0])
    site = SiteMap.publish(tmp_path,generate())
    view = formal.geometry(site,rows[0])
    assert 'static' in site.audit['issues'] and 'static' not in view.audit['issues']
    for key,value in [('markings',['solid']),('maxspeed',2.),('direction',103),('obstype',0),
                      ('width',dict(stations=[[0.,4.5,1.5],[1.,4.,1.5]]))]:
        changed = deepcopy(site)
        changed.source.references['static'][key] = value
        with pytest.raises(ValueError):
            formal.geometry(changed,rows[0])
    for key,value in [('borrow_left',False),('borrow_right',True),('cross_left',False)]:
        changed = deepcopy(site)
        changed.source.references['static']['permissions']['forward'][key] = value
        with pytest.raises(ValueError):
            formal.geometry(changed,rows[0])
    changed = deepcopy(site)
    changed.source.references['static']['permissions']['reverse']['borrow_left'] = True
    with pytest.raises(ValueError,match='反向权限'):
        formal.geometry(changed,rows[0])
    for i in (1,71,81,82,211,601):
        with pytest.raises(ValueError):
            formal.geometry(site,rows[i])


@pytest.mark.parametrize('index',[0,2,3,4,70,*range(71,81),81,*range(84,90),90,160,206,*range(207,211)])
def test_native_and_config(tmp_path,rows,index):
    row = rows[index]
    model = formal_stop.model() if index==81 else formal.model(row['params']['lane_m'])
    site = SiteMap.publish(tmp_path,model)
    scene = CapturedScene('test',formal.name(row),41,tmp_path,tmp_path/'formal.sim',
                          tmp_path/site.name,tmp_path/'formal_traffic.xml')
    shutil.copyfile(site.bundle.xodr_path,scene.map_path)
    docs = scene_documents(site,scene.name,formal.positions(row),scene.traffic_path.name)
    for path,doc in zip([scene.scenario_path,scene.traffic_path],docs):
        doc.write(path,encoding='utf-8')
    view = formal.native_site(site,scene,row)
    task = scene_task(scene,view,yaml.safe_load((ROOT/'vehicle/t100.yaml').read_text()))
    pre = json.loads((EVIDENCE/'formal/preflight.json').read_bytes())
    binding = dict(pre['modules'],**pre['defaults_environment'],scene_id=41,ego='Ego_001',
                   barriers=formal.inputs(row)['barriers'])
    snap = dict(task,**traffic_inputs(scene),scene_name=scene.name,scene_id=41,step_ms=pre['step_ms'],
                bundle_id=site.bundle.identity,map_sha256=site.bundle.map_sha256,
                xodr_sha256=site.bundle.xodr_sha256,model_sha256=pre['simulation']['model_sha256'],
                barriers=schedule(binding['barriers']))
    verified = formal.validate(snap,binding,row)
    assert verified['condition_sha256'] == digest(row)
    assert ('obstacle_trigger' in verified)==formal.event_supported(row)
    assert verified.get('strict_stop',False)==(index==81)
    if formal.event_supported(row):
        assert verified['obstacle_trigger']['case']==row['cases'][0]
        assert verified['obstacle_trigger']['condition']==row['id']
    assert verified['independent_authorization'] == '未通过'
    assert verified['lateral_m'] == pytest.approx([-row['params']['road_m']/4,3*row['params']['road_m']/4])
    for key,value in [('first_case','B'),('pilot',{}),('scene_name','试跑'+row['id']),
                      ('business',{'draft':{'events':{}}}),('xodr_sha256','changed'),
                      ('traffic_random_seed',56),('barriers',[] if binding['barriers'] else [{'at_ms':0}]),('step_ms',100),
                      ('start_pose',[140,330,1]),('scene_objects',[{}])]:
        with pytest.raises(ValueError):
            formal.validate(dict(snap,**{key:value}),binding,row)
    for key,patch in [('planning',dict(overrides={'tune':1})),('control',dict(identity={})),
                      ('control',dict(values={})),('observation',dict(occlusion=False)),
                      ('weather',dict(timeline=[{}]))]:
        edited = deepcopy(binding)
        edited[key].update(patch)
        with pytest.raises(ValueError):
            formal.validate(snap,edited,row)
    for path in (scene.scenario_path,scene.traffic_path):
        original = path.read_bytes()
        doc = ET.parse(path)
        doc.getroot().set('x','drift')
        doc.write(path,encoding='utf-8')
        with pytest.raises(ValueError,match='原生任务'):
            formal.native_site(site,scene,row)
        path.write_bytes(original)
    scene.map_path.write_bytes(b'wrong')
    with pytest.raises(ValueError,match='地图'):
        formal.native_site(site,scene,row)


def test_no_borrow_uses_distinct_business_map(tmp_path,rows):
    import formal as campaign
    _,candidates,_,_=campaign.stage_files(tmp_path,ROOT.parent)
    strict=rows[81]
    assert {i for i,r in enumerate(rows) if formal.eligible(r,candidates)
            and not formal.implemented(r)}=={81}
    assert not formal.eligible(strict,candidates|{digest(strict)})
    assert formal.hashes(strict)==formal_stop.HASHES
    assert formal.hashes(strict)[2]==formal.hashes(rows[0])[2]
    assert formal.hashes(strict)[:2]!=formal.hashes(rows[0])[:2]
    site=SiteMap.publish(tmp_path,formal_stop.model())
    assert formal.geometry(site,strict) is site
    for other in (rows[0],rows[1],rows[82]):
        with pytest.raises(ValueError):
            formal.geometry(site,other)
    for name in formal_stop.DENY:
        copy=deepcopy(site)
        copy.source.references['static']['permissions']['forward'][name]=True
        with pytest.raises(ValueError):
            formal.geometry(copy,strict)
    site.source.references['static']['obstype']=1
    with pytest.raises(ValueError):
        formal.geometry(site,strict)
