from types import SimpleNamespace as Obj

import pytest

from adapter.tracker_core import State
from probes.formal_follow_speed_check import project


def test_interpolation_uses_position_at_plan():
    def point(x,v):
        return Obj(pose=Obj(position=Obj(x=x,y=3.)),longitudinal_velocity_mps=v)
    pts = [point(2.,0.),point(4.,1.)]
    msg = Obj(header=Obj(frame_id='map'),trajectory=Obj(points=pts))
    state = State(2.5,3.1,0.,.9)
    assert project(msg,state)==pytest.approx(.25)
    msg.header.frame_id='ego'
    with pytest.raises(ValueError):
        project(msg,state)
    msg.header.frame_id='map'
    pts[1]=point(4.,float('nan'))
    with pytest.raises(ValueError):
        project(msg,state)
