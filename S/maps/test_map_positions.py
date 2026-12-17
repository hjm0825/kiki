from pathlib import Path
import json
import math
import shutil
import sqlite3

import pytest
import yaml

from business_editor import apply
from business_map import BusinessMap,canonical
from editor_scenes import EditorScenes
from map_positions import position,relocate
from map_store import MapStore
from native_scene import scene_task
from site_map import SiteMap
from test_business_map import road
from test_business_editor import call,load


def graph():
    return BusinessMap(canonical(road(lanewidth=4.,leftlanenum=0,roadwidth=4.)))


def shift(delta=3):
    return [dict(op='move_node',id=k,point=[x,delta]) for x,k in [(0,'a'),(100,'b')]]


def placements():
    return dict(start=dict(kind='start',pose=[10,.5,.1]),goal=dict(kind='goal',pose=[90,0,0]),
                platform=dict(kind='platform',pose=[50,5,.7],width=1,length=2))


def test_position_modes_and_turn():
    initial=graph()
    moved=apply(initial,shift())
    objects,errors=relocate(initial,moved,placements())
    assert not errors and objects['start']['pose']==pytest.approx([10,3.5,.1])
    assert objects['platform']['pose']==[50,5,.7]
    rotated=apply(moved,[dict(op='move_node',id='b',point=[0,103])])
    result,errors=relocate(moved,rotated,objects)
    assert not errors
    assert result['start']['pose']==pytest.approx([-.5,13,.1+math.pi/2])
    obj=position(moved,dict(objects['start'],mode='world'))
    assert 'anchor' not in obj
    assert relocate(moved,rotated,dict(start=obj))[1]
    assert position(moved,dict(obj,mode='road'))['anchor']==objects['start']['anchor']
    collision=dict(placements(),wall=dict(kind='wall',pose=[50,5.1,.5],width=3,length=1))
    assert '重叠' in relocate(initial,moved,collision)[1][0]['error']


def test_split_renamed_or_missing():
    model=graph()
    for first in ('road','renamed'):
        split=apply(model,[dict(op='drop',id='road'),
            dict(op='draw',id=first,shape='line',start='a',end='mid',b=[50,0],width=4.,direct=108,speed=1.),
            dict(op='draw',id='second',shape='line',start='mid',end='b',width=4.,direct=108,speed=1.)])
        actual,errors=relocate(model,split,placements())
        assert set(actual)=={'platform'} and all('拆分' in e['error'] for e in errors)
    with pytest.raises(ValueError,match='纵距'):
        position(model,dict(kind='start',anchor=dict(road='road',s=200,d=0,relative_yaw=0)))


def test_index_update_and_pinned_replay(tmp_path,monkeypatch):
    userdata=tmp_path/'desktop/userdata'
    data=userdata/'data/scenario'
    (data/'scene').mkdir(parents=True)
    (data/'hadmap').mkdir()
    index=userdata/'sys/scenario/simu_scene.sqlite'
    index.parent.mkdir(parents=True)
    with sqlite3.connect(index) as db:
        db.executescript('CREATE TABLE scenes(id INTEGER PRIMARY KEY,name,map,path,info,label,sets,content,type,traffictype);'
                         'CREATE TABLE scenesets(id INTEGER PRIMARY KEY,content);INSERT INTO scenesets VALUES(1,",");')
    editor=EditorScenes(userdata,tmp_path/'snapshots')
    store=MapStore(tmp_path)
    def publish(n):
        ref=call(store,'publish',n)
        site=SiteMap.load(tmp_path,ref['bundle_id'])
        shutil.copyfile(site.bundle.xodr_path,data/'hadmap'/site.name)
        return site

    load(store,graph().raw)
    original=publish(1)
    a,b=[call(store,'new_scene',2,name=name,objects=placements()) for name in ('甲','乙')]
    history=editor.capture(a['scene_id'])
    with sqlite3.connect(tmp_path/'ego-config.sqlite') as db:
        db.execute('CREATE TABLE configs(k PRIMARY KEY,rev,value)')
        config=dict(barriers=[dict(event='e1',at_ms=500,command=dict(op='add',id=77,x=20,y=0,yaw=0,
                    length=1,width=1,height=1))])
        db.execute('INSERT INTO configs VALUES (?,?,?)',(str(a['scene_id'])+'/Ego_001',1,json.dumps(config)))
    call(store,'edit',2,changes=[*shift(),dict(op='edit',id='road',properties=dict(lanewidth=2.5))])
    latest=publish(3)
    diff=call(store,'diff',4,base=2)
    assert diff['roads']['changed']['road']['properties']['after']['lanewidth']==2.5
    assert diff['changed_nodes']==['a','b']
    world=placements()
    world['start']['pose'][1]=3.25
    world['goal']['pose'][1]+=3
    c=call(store,'new_scene',4,name='丙',objects=world)
    assert c['map_revision']==4
    def refs():
        return [s['map_revision'] for s in call(store,'references')['scenes']]
    def request(ref):
        return dict(scene_id=ref['scene_id'],revision=ref['revision'],ego_revision=int(ref==a),
                    positions={'start':dict(anchor=dict(road='road',s=10,d=.25,relative_yaw=.1))})
    # Keeping the original +0.5 m offset would put the front-left corner outside v4.
    narrow=call(store,'preview_upgrade',4,scenes=[dict(request(a),positions={})])
    assert '轮廓越界' in narrow['proposals'][0]['conflicts'][0]['error']
    assert refs()==[2,2,4]
    problem=dict(request(a),positions=dict(start=dict(mode='world')))
    result=call(store,'upgrade',4,scenes=[request(b),problem])
    assert not result['applied'] and result['proposals'][1]['conflicts']
    assert refs()==[2,2,4]
    import map_scenes
    activate=map_scenes.activate
    def interrupted(*args):
        path=activate(*args)
        if path.name=='乙.sim':
            raise InterruptedError('模拟原生入口切换后、索引提交前中断')
        return path
    with monkeypatch.context() as patch:
        patch.setattr(map_scenes,'activate',interrupted)
        with pytest.raises(InterruptedError):
            call(store,'upgrade',4,scenes=[request(a),request(b)])
    assert refs()==[2,2,4]
    assert editor.capture(a['scene_id']).digest==history.digest
    assert editor.capture(b['scene_id']).map_path.name==original.name
    assert not call(store,'preview_upgrade',4,scenes=[request(a)])['applied']
    assert call(store,'upgrade',4,scenes=[request(a)])['applied']
    assert refs()==[4,2,4]
    with sqlite3.connect(tmp_path/'ego-config.sqlite') as db:
        rev,body=db.execute('SELECT rev,value FROM configs').fetchone()
        assert rev==2 and json.loads(body)['barriers'][0]['command']['y']==3
    current=editor.capture(a['scene_id'])
    vehicle=yaml.safe_load((Path(__file__).parents[1]/'vehicle/t100.yaml').read_text())
    assert scene_task(current,latest,vehicle)['start_pose']==pytest.approx([10,3.25,.1],abs=1e-5)
    assert current.map_path.name==latest.name
    assert editor.capture(b['scene_id']).map_path.name==original.name
    restored=editor.restore(history.digest)
    assert SiteMap.for_scene(tmp_path,restored.map_path).source.references['road']['width']['projected']==[2.,2.]
    assert scene_task(restored,original,vehicle)['start_pose']==pytest.approx([10,.5,.1],abs=1e-5)
    assert call(store,'upgrade',4,scenes=[request(b),request(c)])['applied']
    assert refs()==[4,4,4]
    with pytest.raises(ValueError,match='过期'):
        call(store,'upgrade',4,scenes=[request(a)])
    source=editor._row(a['scene_id'])[1]
    source.write_bytes(source.read_bytes()+b'\n')
    assert not call(store,'upgrade',4,scenes=[dict(request(a),revision=2,ego_revision=2)])['applied']
