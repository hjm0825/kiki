import math
from pathlib import Path

import pytest
import yaml

from business_map import BusinessMap,canonical
from site_map import SiteMap
from start_area import assess,uncovered,verify_reset,footprint,intersects
from test_business_map import road
from test_city_map import city


SHAPE=yaml.safe_load((Path(__file__).parents[1]/'vehicle/t100.yaml').read_text())['envelope_m']


def test_cross_line_and_reverse(tmp_path):
    graph=BusinessMap(canonical(road()),dict(references={'road':dict(markings=['broken'])}))
    site=SiteMap.publish(tmp_path,graph)
    for yaw in (0.,.8,math.pi,-math.pi/2):
        corners=assess(site,[30.,1.5,yaw],SHAPE)
        assert min(y for _,y in corners)<1.5<max(y for _,y in corners)
    assert site.road_pose(30,1.5,math.pi)==(30,1.5,0.)
    corners=assess(site,[30,0,0],SHAPE)
    assert max(x for x,y in corners)==pytest.approx(31.768)
    assert max(y for x,y in corners)==pytest.approx(SHAPE['left'])
    assert min(y for x,y in corners)==pytest.approx(-SHAPE['right'])
    for pose in ([30,-.8,0],[30,3.79,0],[.8,0,0],[99,0,0],[30,0,-math.pi/2]):
        with pytest.raises(ValueError,match='越界'):
            assess(site,pose,SHAPE)
    barrier=dict(id=76,x=32.1,y=0,yaw=0,length=1,width=.4)
    with pytest.raises(ValueError,match='重叠'):
        assess(site,[30,0,0],SHAPE,[barrier])
    assess(site,[30,0,0],SHAPE,[dict(barrier,x=32.4)])
    from start_area import initial_barriers
    scene=dict(start_pose=[10,0,0],goal_pose=[70,0,0],barriers=[
        dict(at_ms=0,command=dict(barrier,op='add',x=12.28)),
        dict(at_ms=50,command=dict(barrier,op='add',x=10))])
    assess(site,scene['start_pose'],SHAPE,initial_barriers(scene))
    actual=[10.02,0,0]
    verify_reset(actual,scene['goal_pose'],scene)
    with pytest.raises(ValueError,match='重叠'):
        assess(site,actual,SHAPE,initial_barriers(scene))


def test_intersection_and_holes():
    def rect(l,b,r,t):
        return [(l,b),(r,b),(r,t),(l,t)]
    shape=footprint([0,0,0],SHAPE)
    roads=[rect(-2,-2,.1,2),rect(.3,-2,2,2),rect(.1,.3,.3,2),rect(.1,-2,.3,.1)]
    assert uncovered(shape,roads)==pytest.approx(.04)
    assert uncovered(shape,[*roads,rect(.1,.1,.3,.3)])<1e-12
    assert intersects(shape,rect(.1,.1,.3,.3))
    assert intersects(shape,rect(-3,-.1,3,.1))
    assert not intersects(shape,rect(2,2,3,3))


def test_real_city_reverse(city):
    x,y=27826.762770372858,26818.676932370152
    assert assess(city,[x,y,0],SHAPE)==footprint([x,y,0],SHAPE)
    # -1/6030/-1:7 and :8 share one bend. Its sampling seam is not a road hole.
    pose=[27294.44414446432,26828.795511450324,1.9274825847182473]
    assert assess(city,pose,SHAPE)==footprint(pose,SHAPE)


def test_sdk_drift():
    snapshot=dict(start_pose=[30,0,math.pi],goal_pose=[70,0,0])
    verify_reset([30,0,-math.pi],[70,0,0],snapshot)
    for pose in ([30,0,math.pi-.003],[30.031,0,math.pi],[30,0,math.nan]):
        with pytest.raises(ValueError):
            verify_reset(pose,[70,0,0],snapshot)
