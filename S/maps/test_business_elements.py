import shutil
import sqlite3

import pytest

from business_elements import inspect,freeze,request
from map_store import MapStore
from site_map import SiteMap
from test_business_editor import call,load
from test_map_positions import graph,placements


def elements(distance):
    return {
        '48':dict(kind='traffic',points=[[21,0],[30,0],[30,distance],[21,distance]],zone=48,entries={'a':'p','b':'q'}),
        'a':dict(kind='trigger',points=[[20,0],[20,1]]),
        'b':dict(kind='trigger',points=[[31,0],[31,1]]),
        'p':dict(kind='stop',points=[[17,0]],distance=distance),
        'q':dict(kind='wait',points=[[34,0]],distance=3)}


def test_two_scenes_and_resolution(tmp_path):
    index=tmp_path/'desktop/userdata/sys/scenario/simu_scene.sqlite'
    index.parent.mkdir(parents=True)
    with sqlite3.connect(index) as db:
        db.executescript('CREATE TABLE scenes(id INTEGER PRIMARY KEY,name,map,path,info,label,sets,content,type,traffictype);'
                         'CREATE TABLE scenesets(id INTEGER PRIMARY KEY,content);INSERT INTO scenesets VALUES(1,",");')
    data=tmp_path/'desktop/userdata/data/scenario'
    (data/'scene').mkdir(parents=True)
    (data/'hadmap').mkdir()
    store=MapStore(tmp_path)
    load(store,graph().raw)
    def publish(n,d):
        call(store,'edit',n,changes=[dict(op='elements',id='business',elements=elements(d))])
        site=SiteMap.load(tmp_path,call(store,'publish',n+1)['bundle_id'])
        shutil.copyfile(site.bundle.xodr_path,data/'hadmap'/site.name)
        assert site.bundle.effective_path.read_bytes()==graph().raw
        return site
    first=publish(1,3)
    a,b,c=[call(store,'new_scene',3,name=name,objects=placements())['scene_id'] for name in '甲乙丙']
    def read(i):
        return request(MapStore(tmp_path),None,dict(scene_id=i,action='elements'))
    def save(i,draft):
        info=read(i)
        return request(store,None,dict(scene_id=i,action='save_elements',draft=draft,
                                      revision=info['revision'],bundle=info['bundle']))
    trigger=dict(kind='trigger',points=[[34,1],[35,1],[36,1]])
    for i in (a,c):
        save(i,dict(patch={'p':{'distance':5}},added={'special':trigger}))
    second=publish(3,4)
    def upgrade(i,action,choice=None):
        req=dict(scene_id=i,revision=1,business_revision=1)
        if choice:
            req.update(resolutions={'p':{'distance':choice}})
        return call(store,action,5,scenes=[req])
    for action in ('preview_upgrade','upgrade'):
        info=upgrade(a,action)
        conflict,=info['proposals'][0]['conflicts']
        assert [conflict[k] for k in ('old','scene','map')]==[3,5,4] and not info['applied']
        assert read(a)['bundle']==first.bundle.identity
    assert upgrade(a,'upgrade','scene')['applied']
    assert upgrade(c,'upgrade','map')['applied']
    assert [read(i)['elements']['p']['distance'] for i in [a,b,c]]==[5,3,4]
    assert read(a)['elements']['48']['points']==elements(4)['48']['points']
    assert 'special' not in read(b)['elements']
    assert read(b)['bundle']==first.bundle.identity
    draft=read(a)['draft']
    draft['patch']['48']={'enabled':False}
    draft['events']={'go':{'targets':['48']}}
    assert save(a,draft)['issues'] and read(a)['references']['48']==['event/go']
    with pytest.raises(ValueError,match='业务草稿'):
        freeze(store,a,second)
    draft['events']['go']['enabled']=False
    assert not save(a,draft)['issues']
    assert freeze(store,a,second)['business']['elements']['48']['enabled'] is False
    assert 'enabled' not in freeze(store,b,first)['business']['elements']['48']
    draft['patch']['48']={'entries':{'a':'lost'}}
    assert 'lost' in save(a,draft)['issues'][0]['error']
    draft['patch']['48']['entries']['a']='q'
    assert not save(a,draft)['issues']


def test_broken_refs_and_cycles():
    info=inspect(elements(3),dict(events={'first':dict(requires=['next']),'next':dict(requires=['first'])}))
    assert '成环' in info['issues'][0]['error']
    assert inspect(elements(3),dict(patch={'a':dict(enabled=False)}))['references']['a']==['48']
    assert inspect(elements(3),dict(patch={'q':dict(enabled=False)}))['issues']
    assert not inspect(elements(3),dict(events={'go':dict(targets=['48'],send_zone=49)}))['issues']
    with pytest.raises(ValueError):
        inspect(elements(3),dict(added={'p':dict(kind='wait')}))


def test_event_actor_and_action_references():
    gate=dict(type='line',target='a',actor=1)
    action=dict(command=dict(op='remove',id=1),until=dict(type='region',target='48',edge='inside',actor=2))
    draft=dict(events={'横穿':dict(condition=dict(type='all',items=[gate]),actions={'走':action})})
    def failures(*actors):
        return [i['error'] for i in inspect(elements(3),draft,actors=set(actors))['issues']]
    assert not failures(1,2)
    assert len(failures())==2
    gate['target']='48'
    assert any('不匹配' in msg for msg in failures(1,2))
    gate['target']='a'
    action['command']=dict(op='velocity',actor=3,speed=1.5)
    action['wait']=['走']
    problems=failures(1,2)
    for word in ('成环','对象 3 缺失','仅可保存草稿'):
        assert any(word in msg for msg in problems)
    draft['events']['横穿']['enabled']=False
    assert not failures()
