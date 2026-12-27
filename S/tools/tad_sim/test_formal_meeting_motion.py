from types import SimpleNamespace as Obj
import math

import pytest
from adapter.editable_world import ego_box
from formal_meeting_motion import angles,CRUISE,lower
from formal_native_inputs import frozen_car


def transit(original):
    q=frozen_car()['envelope_m']
    goal=-1.55+q['right']+(3.1-2*(q['left']+q['right'])-.2)/2
    y = 0.
    minimum = math.inf
    hs=angles(goal,136 if original else 150,original=original)
    for a,b in zip(hs,hs[1:]):
        dt = (b-a)/2
        y += CRUISE*math.sin((a+b)/2)*(math.sin(dt)/dt if dt else 1.)
        minimum=min(minimum,1.55+min(v for _,v in ego_box(Obj(x=0,y=y,yaw=b),q)))
    assert abs(y-goal)<1.e-9 and hs[0]==hs[-1]==0.
    return minimum


def test_same_final_shift_different_sweep():
    assert transit(True)<0<.012<transit(False)


def test_stale_motion():
    q=frozen_car()['envelope_m']
    a,b = [Obj(x=x,y=0.,yaw=0.) for x in (0.,.05)]
    obj=dict(x=4.,y=0.,length=2.,width=1.,speed=1.,yaw=math.pi)
    with pytest.raises(ValueError):
        lower(a,b,obj,obj,q)
    assert lower(a,b,obj,dict(obj,x=3.95),q)[0]>0
    obj.update(x=2.83)
    assert lower(a,b,obj,dict(obj,x=2.78),q)[0]<0
