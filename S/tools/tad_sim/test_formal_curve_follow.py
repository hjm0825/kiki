"""圆弧两端、内外侧和相对量测均按 T100 后轴坐标检查。"""
import math

import pytest
import yaml

from adapter.editable_world import ego_box
from first_trace import T100
from formal_curve_follow import Route

SHAPE = yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.mark.parametrize('sign',[-1,1])
@pytest.mark.parametrize('r',[5,10,15,20])
def test_endpoints_and_perimeter(sign,r):
    road = Route(r,sign)
    arc = math.pi*r/2
    end = road.pose(arc)
    assert (end.x,end.y,end.yaw)==pytest.approx((r,sign*r,sign*math.pi/2))
    for s in (-20,-1,0,.5,arc/2,arc-.2,arc,arc+1,arc+10):
        pose = road.pose(s)
        assert road.station((pose.x,pose.y))==pytest.approx(s)
        poly = ego_box(pose,SHAPE)
        samples = [road.station((x+(u-x)*j/100,y+(v-y)*j/100))
                   for (x,y),(u,v) in zip(poly,poly[1:]+poly[:1]) for j in range(101)]
        assert road.span(poly)==pytest.approx((min(samples),max(samples)))


def test_two_distances_and_overlap():
    road = Route(5,1)
    a,b = road.pose(-28),road.pose(-20)
    gaps = road.measure(a,b,SHAPE)
    assert gaps['longitudinal_m']==pytest.approx(8-SHAPE['front']-SHAPE['rear'])
    assert gaps['clearance_m']==pytest.approx(gaps['longitudinal_m'])
    curve = road.measure(road.pose(0),road.pose(7),SHAPE)
    assert 0<curve['clearance_m']<curve['longitudinal_m']
    overlap = road.measure(a,a,SHAPE)
    assert overlap['longitudinal_m']<0 and overlap['clearance_m']==0


def test_ambiguous_projection():
    road = Route(5,-1)
    with pytest.raises(ValueError):
        road.station((0,-5))
    with pytest.raises(ValueError):
        road.span([(-1,-4),(1,-6),(1,-4)])
