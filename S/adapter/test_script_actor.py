from copy import deepcopy
from types import SimpleNamespace

import pytest

from adapter.editable_world import Owner, Receiver, object_id, validate, schedule
from adapter.script_actor import BASE

EGO=SimpleNamespace(x=0,y=0,yaw=0,speed=0)
SHAPE=dict(front=2,rear=1,left=1,right=1)
WALK=dict(op='add',kind='pedestrian',id=1,x=5.,y=-1.,yaw=0.,speed=1.,
          route=[[5.,0.],[6.,0.]],length=.4,width=.4,height=1.7)
CAR=dict(WALK,kind='vehicle',x=10.,y=0.,route=[[11.,0.]],length=2.,width=1.2)
NATIVE=dict(id=1,x=20.,y=0.,yaw=0.,speed=0.,length=2.,width=1.,kind='vehicle',source='Traffic')
BLOCK=dict(op='add',id=1,x=5.,y=0.,yaw=0.,length=.4,width=.4,height=1.)


def scenario():
    owner=Owner('run',7,SHAPE,[],[1],program=dict(events={}))
    sink=Receiver('run',7,dict(events={}))
    def step(t,*commands,created=0,tamper=False):
        manual=[dict(event='edit'+str(i),at_ms=t,command=c,scene_epoch=7,target_created_ms=created)
                for i,c in enumerate(commands)]
        frame=owner.step(t,EGO,[NATIVE],manual)
        if tamper:
            frame['entities'][0]['x']+=1
        expected=[('manual',r['event'],t,r['command']) for r in manual]
        assert sink.accept(t,frame,[NATIVE],expected,EGO,manual)==frame['entities']
        return frame
    return step


def test_namespaces_motion_stop_and_contacts():
    step=scenario()
    first=step(0,WALK,CAR,BLOCK)
    assert len({a['id'] for a in [*first['entities'],NATIVE]})==4
    assert all(not r['error'] for r in first['results'])
    for t in range(50,2101,50):
        f=step(t)
        walker,car,barrier=f['entities']
        assert walker['source_ms']==car['source_ms']==t and 'route' not in walker
        assert car['x']==pytest.approx(min(11.,10.+t/1000))
        assert car['speed']==(1. if t<1000 else 0.)
        assert walker['x']==pytest.approx(min(6.,5.+max(0,t-1000)/1000))
        if t==900:
            contact,=f['script_contacts']
            assert contact['static']==barrier['id'] and contact['actor']==walker['id']
            assert walker['speed']==1 and not f['ego_contacts']
    assert walker['speed']==car['speed']==0.
    assert first['entities'][0]['y']==-1.


def test_script_update_and_native_isolation():
    step=scenario()
    stop=dict(op='script',id=1,kind='vehicle',speed=0.)
    assert step(0,stop)['results'][0]['error']
    assert step(50,dict(CAR,x=20.))['results'][0]['error']
    step(100,CAR)
    assert step(150,stop)['results'][0]['error']
    assert not step(200,stop,created=100)['results'][0]['error']
    assert step(250)['entities'][0]['x']==pytest.approx(10.1)
    step(300,dict(stop,speed=2.,route=[[10.1,4.]]),created=100)
    assert step(350)['entities'][0]['y']==pytest.approx(.1)
    move=dict(op='move',id=1,kind='vehicle',x=-5.,y=0.,yaw=0.)
    assert '扫掠' in step(400,move,created=100)['results'][0]['error']
    assert not step(450,dict(op='remove',kind='vehicle',id=1),created=100)['entities']
    assert NATIVE['x']==20.


def test_invalid_scripts_and_corrupt_readback():
    for fields in (dict(id=1<<29),dict(speed=-1),dict(route=[[float('nan'),0]]),
                   dict(kind='native'),dict(kind=[]),dict(op=[]),dict(op='takeover'),dict(speed=True),dict(route=[])):
        with pytest.raises(ValueError):
            validate(dict(WALK,**fields))
    assert object_id(WALK)==BASE['pedestrian']+1
    with pytest.raises(ValueError):
        schedule([dict(event='actor',at_ms=0,command=CAR)])
    with pytest.raises(RuntimeError,match='回读'):
        scenario()(0,deepcopy(WALK),tamper=True)


def test_step_crossing_short_barrier_and_move_pose():
    step=scenario()
    cmd=dict(WALK,y=0.,length=.2,width=.2,speed=10.,route=[[5.5,0.],[5.5,1.]])
    assert not step(0,cmd,dict(BLOCK,x=5.25,length=.2))['script_contacts']
    hit,=step(50)['script_contacts']
    assert hit['phase']=='between_steps' and hit['contact_ms']==pytest.approx(5.)
    move=dict(op='move',id=1,kind='pedestrian',x=6.,y=.7,yaw=1.57)
    assert step(100,move)['entities'][0]['yaw']==1.57


def test_ego_contact_cannot_be_erased_by_same_frame_remove():
    walker=dict(WALK,x=-1.3,y=0.,speed=4.,route=[[1.,0.]])
    events=dict(events={})
    owner=Owner('test',1,SHAPE,[],[],program=events)
    sink=Receiver('test',1,events,SHAPE)
    for t,cmd in [(0,walker),(50,dict(op='remove',kind='pedestrian',id=1))]:
        manual=[dict(event='walk',at_ms=t,scene_epoch=1,command=cmd,target_created_ms=0)]
        f=owner.step(t,EGO,[],manual)
        expected=[('manual','walk',t,cmd)]
        if t==50:
            assert not f['entities'] and f['ego_contacts']
            with pytest.raises(RuntimeError,match='主车接触'):
                sink.accept(t,dict(f,ego_contacts=[]),[],expected,EGO,manual)
        sink.accept(t,f,[],expected,EGO,manual)
