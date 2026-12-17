import sqlite3
import shutil

import pytest

from business_map import sha
from map_store import MapStore
from site_map import SiteMap
from test_business_editor import call


def test_scoped_zones(tmp_path):
    index=tmp_path/'desktop/userdata/sys/scenario/simu_scene.sqlite'
    index.parent.mkdir(parents=True)
    with sqlite3.connect(index) as db:
        db.executescript('CREATE TABLE scenes(id INTEGER PRIMARY KEY,name,map,path,info,label,sets,content,type,traffictype);'
                         'CREATE TABLE scenesets(id INTEGER PRIMARY KEY,content);INSERT INTO scenesets VALUES(1,",");'
                         'INSERT INTO scenes(id,map) VALUES(101,"city.xodr");')
    data=tmp_path/'desktop/userdata/data/scenario'
    (data/'scene').mkdir(parents=True)
    (data/'hadmap').mkdir()
    store=MapStore(tmp_path)
    call(store,'yard',name='园区',parameters={'channel':1.8})
    original=call(store,'publish',1)
    site=SiteMap.load(tmp_path,original['bundle_id'])
    shutil.copyfile(site.bundle.xodr_path,data/'hadmap'/site.name)
    assert len(call(store,'zones')['zones'])==9
    def make(name,rev):
        def anchor(kind,s):
            return dict(kind=kind,anchor=dict(road='channel',s=s,d=0,relative_yaw=0))
        return call(store,'new_scene',2,name=name,objects=dict(start=anchor('start',10),goal=anchor('goal',60)),
                    zone='yard_3',zone_revision=rev)['scene_id']
    a=make('窄道甲',0)
    b=make('窄道乙',1)
    before={p:sha(p.read_bytes()) for p in data.rglob('*') if p.is_file()}
    def read(i):
        return MapStore(tmp_path).request(dict(action='zones',scene_id=i))
    def update(i,op,key,**args):
        state=read(i)
        return store.request(dict(action='zones',scene_id=i,op=op,id=key,scope=state['scope'],
                                  revision=state['revision'],**args))
    assert read(a)['assigned']==read(b)['assigned']=='yard_3'
    assert read(a)['zones'][2]['count']==2
    bounds=[121.,31.,121.1,31.1]
    update(a,'edit','yard_3',bounds=bounds,name='窄道试验')
    update(b,'move','yard_3',index=0)
    assert read(b)['zones'][0]==dict(name='窄道试验',id='yard_3',bounds=bounds,count=2)
    assert not read(101)['zones']
    update(101,'create',None,bounds=bounds,name='窄道试验')
    assert len(read(a)['zones'])==9
    for args in ({},{'count':1,'transfer':'yard_2'},{'count':2,'transfer':'yard_3'}):
        with pytest.raises(ValueError,match='关联 2'):
            update(b,'delete','yard_3',**args)
    update(a,'delete','yard_3',count=2,transfer='yard_6')
    assert read(a)['assigned']==read(b)['assigned']=='yard_6'
    update(b,'delete','yard_6',count=2,transfer='')
    assert read(a)['assigned']==read(b)['assigned']==''
    assert update(b,'assign','yard_2')['assigned']=='yard_2' and not read(a)['assigned']
    assert call(store,'read',2)['source_id']==original['source_id']
    assert all(sha(p.read_bytes())==v for p,v in before.items())
