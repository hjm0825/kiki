from types import SimpleNamespace
from copy import deepcopy
import math
import pytest

from adapter.editable_world import Owner, Receiver, STATIC, box, schedule, swept_clear
from adapter.tracker_core import State
from world_actions import Inbox, ScriptFeedback, enqueue

EGO=State(0.,0.,0.,0.)
SHAPE=dict(front=1.8,rear=.8,left=.6,right=.6)
ADD=dict(op='add',id=77,x=10.,y=1.,yaw=0.,length=2.,width=2.,height=1.)
CAR=dict(kind='vehicle',id=4,x=6.,y=1.,yaw=0.,length=1.,width=1.,speed=1.4)


def entry(cmd,ms=0):
    return dict(event='e'+str(ms),at_ms=ms,command=cmd)


def manual(cmd,ms=0,created=None,epoch=7):
    return dict(entry(cmd,ms),scene_epoch=epoch,target_created_ms=created)


def test_missing_or_occupied_initial_object_blocks_start():
    for actors in ([],[dict(CAR,x=10)]):
        world=Owner('a',7,SHAPE,[entry(ADD)],[4])
        packet=world.step(0,EGO,actors,[])
        with pytest.raises(RuntimeError,match='初始路障 77 未生效'):
            Receiver('a',7).accept(0,packet,actors)


def test_placement_at_execution_and_conflicts():
    world=Owner('a',7,SHAPE,[entry(ADD,50)], [4])
    assert world.step(0,EGO,[CAR],[])['entities']==[]
    occupied=dict(CAR,x=10.)
    frame=world.step(50,EGO,[occupied],[])
    assert '冲突' in frame['results'][0]['error'] and not frame['entities']
    assert world.step(100,EGO,[],[manual(ADD)])['results'][0]['error']
    assert world.step(150,EGO,[CAR],[manual(ADD)])['entities'][0]['source']=='S'
    cmd=dict(op='move',id=77,x=3.,y=1.,yaw=0.)
    response=world.step(200,EGO,[CAR],[manual(cmd,150,150)])
    assert response['entities'][0]['x']==10 and '扫掠' in response['results'][0]['error']
    assert not response['script_contacts']
    assert world.step(250,EGO,[occupied],[])['script_contacts'][0]['actor']==4
    assert world.step(300,EGO,[CAR], [manual(dict(op='remove',id=77),250,150)])['entities']==[]
    assert world.step(350,EGO,[CAR],[manual(dict(ADD,x=2.,y=0.))])['results'][0]['error']
    with pytest.raises(RuntimeError):
        world.step(450,EGO,[CAR],[])


def test_rotating_sweep():
    long=dict(ADD,x=0,y=0,width=.2,length=10.)
    end=dict(long,yaw=math.pi/2)
    assert not swept_clear(long,end,[box(dict(CAR,x=3.,y=3.))])
    assert swept_clear(long,end,[box(dict(CAR,x=-3.,y=3.))])
    assert not swept_clear(long,dict(long,x=100.),[box(dict(CAR,x=17,y=.59))])


def test_stream_is_not_removal():
    owner=Owner('test',3,SHAPE,[entry(ADD),entry(dict(op='remove',id=77),50)],[])
    sink=Receiver('test',3)
    first=owner.step(0,EGO,[],[])
    assert sink.accept(0,first,[])
    saved=deepcopy(sink.live)
    clear=owner.step(50,EGO,[],[])
    for wrong in (None,first,dict(clear,token='old'),dict(clear,epoch=4),dict(clear,results=[]),
                  dict(clear,entities=first['entities']*2)):
        with pytest.raises(RuntimeError):
            sink.accept(50,wrong,[])
        assert sink.live==saved
    assert sink.accept(50,clear,[])==[]
    assert Owner('test',3,SHAPE,[],[STATIC+77]).step(0,EGO,[],[manual(ADD,epoch=3)])['results'][0]['error']
    with pytest.raises(RuntimeError):
        Receiver('test',3).accept(0,first,[dict(CAR,id=STATIC+77)])


def test_manual_and_script(tmp_path):
    job=SimpleNamespace(directory=tmp_path,token='tok')
    q=Inbox(tmp_path,7)
    assert q.poll()==[]
    data=dict(request_id='manual',command=ADD,scene_epoch=7)
    with pytest.raises(ValueError,match='代次'):
        enqueue(job,data,50,8)
    assert enqueue(job,data,50,7)==enqueue(job,data,100,7)
    with pytest.raises(ValueError,match='代次'):
        Inbox(tmp_path,8).poll()
    with pytest.raises(ValueError,match='相同'):
        enqueue(job,dict(data,command=dict(ADD,id=78)),100,7)
    assert q.poll()==[dict(event='manual',at_ms=50,command=ADD,scene_epoch=7)] and q.poll()==[]
    with pytest.raises(ValueError):
        schedule([entry(ADD),entry(ADD)])
    for cmd in (dict(ADD,id=True),dict(ADD,x=float('nan')),dict(ADD,length=-1),dict(ADD,op='hide')):
        with pytest.raises(ValueError):
            schedule([entry(cmd)])
    script=ScriptFeedback()
    events=[(4,dict(id='a',action='[{type:velocity,value:0.0,subtype:none}]'))]
    condition,=script.update(100,events,[CAR])
    assert condition['observed_ms'] is None and condition['kind']=='script_stop'
    observed,=script.update(150,[],[dict(CAR,speed=0.)])
    assert observed['observed_ms']==150 and observed['effective_ms'] is None
    assert script.update(200,[],[CAR])==[]


def test_contact_precedes_removal_and_no_stale_reuse():
    remove=dict(op='remove',id=77)
    world=Owner('t',7,SHAPE,[entry(ADD),entry(remove,50),entry(ADD,100)],[])
    p=world.step(0,EGO,[dict(CAR,x=8.45)], [manual(remove,0,0)])
    assert p['results'][1]['error'] and len(p['entities'])==1
    q=world.step(50,State(7.3,0.,0.,0.),[dict(CAR,x=8.55)],[])
    assert not q['entities'] and q['script_contacts'][0]['actor']==4
    assert q['ego_contacts'][0]['id']==STATIC+77
    world.step(100,EGO,[],[])
    stale=world.step(150,EGO,[],[manual(remove,0,0)])
    assert stale['results'][0]['error'] and stale['entities'][0]['created_ms']==100
    with pytest.raises(RuntimeError,match='清单'):
        Receiver('t',7).accept(0,p,[],[])
    with pytest.raises(RuntimeError,match='时刻'):
        world.step(200,EGO,[],[manual(remove,250,100)])


def test_native_packet_gap_and_delay():
    from world_actions import TrafficSource
    source=TrafficSource([dict(id=4,source=dict(start_t='2'))])
    source.check(0,[])
    source.check(2000,[])
    source.check(2050,[dict(CAR,source_ms=2000)])
    with pytest.raises(RuntimeError,match='缺少'):
        source.check(2100,[])
    with pytest.raises(RuntimeError,match='时刻'):
        source.check(2100,[dict(CAR,source_ms=2000)])

@pytest.mark.parametrize('reference,angle,u,gap',[
    ('boundary',0,7.8,5.),('boundary',math.pi/2,7.3,5.),('axle',0,5.,2.2),('boundary',0,-6.8,5.)])
def test_measure_relative_at_actual_execution(reference,angle,u,gap):
    ego=State(3.,2.,math.pi/2,1.)
    owner=Owner('t',7,SHAPE,[],[])
    sink=Receiver('t',7,shape=SHAPE)
    sink.accept(0,owner.step(0,EGO,[],[]),[],[],EGO)
    cmd=dict(ADD,x=math.copysign(5.,u),y=3.,yaw=angle,width=1)
    request=dict(manual(cmd),reference=reference)
    packet=owner.step(50,ego,[],[request])
    args=([],[('manual','e0',0,cmd)],ego,[request])
    row,=packet['results']
    assert row['effective_ms']==50 and row['command']['x']==pytest.approx(0.)
    assert row['command']['y']==pytest.approx(2+u)
    assert row['placement']['projected_gap_m']==pytest.approx(gap)
    assert row['placement']['clearance_m']>gap
    bad=deepcopy(packet)
    bad['results'][0]['placement']['forward_m']+=1
    with pytest.raises(RuntimeError,match='间距'):
        sink.accept(50,bad,*args)
    sink.accept(50,packet,*args)


def test_relative_script_route_and_occupied_boundary():
    from adapter.editable_world import placement
    ego=State(3.,2.,math.pi/2,1.)
    script=dict(ADD,kind='vehicle',x=5,y=0,route=[[2,0]],speed=1.)
    request=dict(manual(script),reference='boundary')
    obj,m=placement(request,ego,SHAPE)
    assert obj['route'][0]==pytest.approx([3.,11.8])
    assert m['clearance_m']==pytest.approx(5.)
    owner=Owner('t',7,SHAPE,[],[])
    assert owner.step(0,ego,[dict(CAR,x=3,y=9.8)],[request])['results'][0]['error']

def test_sdk_rejects_claimed_success_for_occupied_or_replaced_object():
    from adapter.editable_world import materialize
    cmd=dict(ADD,x=0)
    request=manual(cmd)
    packet=Owner('t',7,SHAPE,[],[]).step(0,EGO,[],[request])
    assert packet['results'][0]['error']
    packet['results'][0].update(error='',effective_ms=0)
    packet['entities']=[materialize(cmd,None,0)]
    with pytest.raises(RuntimeError,match='扫掠冲突'):
        Receiver('t',7,shape=SHAPE).accept(0,packet,[],[('manual','e0',0,cmd)],EGO,[request])

    sink=Receiver('t',7,shape=SHAPE)
    owner=Owner('t',7,SHAPE,[entry(ADD)],[])
    sink.accept(0,owner.step(0,EGO,[],[]),[],[('scene','e0',0,ADD)],EGO)
    remove=dict(op='remove',id=77)
    req=manual(remove,50,0)
    packet=owner.step(50,EGO,[],[req])
    packet['results'][0]['target_created_ms']=50
    with pytest.raises(RuntimeError,match='创建时刻'):
        sink.accept(50,packet,[],[('manual','e50',50,remove)],EGO,[req])

@pytest.mark.parametrize('gap',[5.,10.,15.])
def test_moving_ego_measures_front_gap_on_tick(gap):
    shape=dict(SHAPE,front=1.767999939322527)
    owner=Owner('t',7,shape,[],[])
    sink=Receiver('t',7,shape=shape)
    sink.accept(0,owner.step(0,EGO,[],[]),[],[],EGO)
    state=State(.05,0.,0.,1.)
    cmd=dict(ADD,x=gap)
    req=dict(manual(cmd),reference='boundary')
    packet=owner.step(50,state,[],[req])
    sink.accept(50,packet,[],[('manual','e0',0,cmd)],state,[req])
    result,=packet['results']
    assert result['effective_ms']==50
    assert result['command']['x']==pytest.approx(.05+shape['front']+1+gap)
    assert result['placement']['clearance_m']==pytest.approx(gap)
