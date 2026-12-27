from math import hypot

import pytest
import yaml

from adapter.adapter_core import Pose2D
from adapter.editable_world import ego_box
from first_trace import T100
from formal_bend import Arc
from formal_bend_sweep import interval,sides

SHAPE = yaml.safe_load(T100.read_bytes())['envelope_m']


def test_hidden_corner_between_frames():
    # 同一圆运动的前右角在中点离墙圆心最远，两个采样姿态均不触墙。
    axle = Arc(Pose2D(0,0,0),1,5,2)
    r = hypot(SHAPE['front'],5+SHAPE['right'])
    x = -SHAPE['front']/r
    y = 5+(5+SHAPE['right'])/r
    radius = r-.00001
    wall = Arc(Pose2D(x,y-radius,0),1,radius,2)
    from math import cos,sin
    a,b = [Pose2D(5*sin(t),5*(1-cos(t)),t) for t in (-.012,.012)]
    assert not sides(wall,ego_box(a,SHAPE)) and not sides(wall,ego_box(b,SHAPE))
    assert sides(wall,ego_box(axle.start,SHAPE))=={'outer_m'}
    assert interval(a,b,SHAPE,wall)==dict(status='相交',fraction=.5,sides=['outer_m'])


def test_finite_faces_only():
    arc = Arc(Pose2D(0,0,0),1,8,1.8)
    for p in (Pose2D(-5,2,0),Pose2D(15,1,0),Pose2D(1,7,0)):
        assert interval(p,p,SHAPE,arc) is None
    p = arc.pose(.7)
    assert interval(p,arc.pose(.71),SHAPE,arc) is None
    with pytest.raises(ValueError,match='定曲率'):
        interval(p,arc.pose(.9),SHAPE,arc)


def test_grazing_uncertain_instead_of_false_collision():
    arc = Arc(Pose2D(0,0,0),1,8,2.)
    pose = arc.pose(.7,1.-SHAPE['left'])
    assert interval(pose,pose,SHAPE,arc,depth=1)['status']=='未决'
