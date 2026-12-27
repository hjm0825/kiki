import pytest

from adapter.adapter_core import Pose2D
from adapter.observation import Sample
from formal_native_inputs import frozen_car
from formal_side_observation import Watch,overlap,rename


@pytest.mark.parametrize('delay',[0,2000])
def test_loss_not_a_clear_frame(delay):
    w = Watch(delay)
    assert w.step(0,True,True)['held']
    for t in range(50,3050,50):
        assert w.step(t,True,None)==dict(held=True,unknown=True,safe_since=None)
    assert w.step(3050,True,False)['held']==bool(delay)
    assert not w.step(3100,False,None)['held']


@pytest.mark.parametrize('break_state',[True,None])
def test_restart_counter(break_state):
    w = Watch(2000)
    w.step(0,True,True)
    for t in range(50,2050,50):
        assert w.step(t,True,False)['held']
    assert w.step(2050,True,break_state)['safe_since'] is None
    for t in range(2100,4100,50):
        assert w.step(t,True,False)['held']
    assert not w.step(4100,True,False)['held']
    with pytest.raises(ValueError):
        w.step(4200,True,False)


@pytest.mark.parametrize('side,sign',[('左',1),('右',-1)])
def test_equality_and_new_track(side,sign):
    shape = frozen_car()['envelope_m']
    pose = Pose2D(0.,0.,0.)
    near = shape['left' if sign>0 else 'right']
    obj = dict(kind='pedestrian',id=25,x=0.,y=(near+3.25)*sign,yaw=0.,width=.5,length=.5)
    original = Sample(0,0,50,pose,[obj],[],[],b'grid',None)
    changed = rename(original,25,26)
    assert changed.grid==original.grid and changed.objects[0]['id']==26 and obj['id']==25
    assert overlap(pose,shape,changed.objects[0],side)['occupied']
    assert not overlap(pose,shape,dict(obj,y=obj['y']+.0001*sign),side)['occupied']
    for old,new in [(26,25),(25,25),(25,2**32)]:
        with pytest.raises(ValueError):
            rename(original,old,new)
