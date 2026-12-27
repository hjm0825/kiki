"""窄道复算反例。测试出口方向、后悬、离散停稳、空缺及回放错帧。"""
import math

import pytest

from narrow_review import NO_REASON, POINT_ERROR, crosscheck, extents, faces, motion, road_context

SHAPE=dict(front=2.,rear=1.,left=.8,right=.7)


def test_contexts_are_not_interchangeable():
    detail=road_context(dict(width={POINT_ERROR:7},map={'有效':3},gp=[],lp=[],
        ld={POINT_ERROR+' / 有效':4,NO_REASON+' / '+NO_REASON:3,
            POINT_ERROR+' / '+POINT_ERROR:2,'有效 / 有效':1}))
    assert detail['ld']['total']==10 and detail['ld']['invalid']==9
    assert detail['ld']['pointwise']==2 and detail['ld']['unspecified']==3
    assert detail['width']['invalid']==7 and detail['map']['invalid']==0


@pytest.mark.parametrize('bad',[dict(width={POINT_ERROR:-1}),dict(map={'有效':True}),
    dict(ld={NO_REASON:1}),dict(width={'无效':5}),
    dict(gp=[dict(count=3,value=['pilot_straight',1.5,3.,0,0,0,3])]),
    dict(lp=[dict(count=5,value=['s03_in',1.5,6.,1,0,0,3])])])
def test_context_drift_fails_closed(bad):
    with pytest.raises(ValueError):
        road_context(dict(dict(width={},map={},gp=[],lp=[],ld={}),**bad))


def frame(i,x=190.,y=370.,yaw=0.,speed=0.,arrived=False):
    return dict(sim_ms=i*50,sdk_ms=i*50,x=x,y=y,yaw=yaw,speed=speed,arrived=arrived,collision=False)


def test_geometry_retains_offset_and_rejects_outside_center():
    g=dict(dimensions=dict(length=3,width=1.5),boundingBoxCenter=dict(x=.5,y=.05))
    assert extents(g)==pytest.approx(SHAPE)
    g['boundingBoxCenter']['x']=1.5
    with pytest.raises(ValueError):
        extents(g)


def test_short_boundary_requires_whole_body_and_arrival_is_separate():
    samples=[frame(i,x) for i,x in enumerate((197.,197.5,198.5,198.51,201.5,201.51))]
    result=motion(samples,6,SHAPE,faces(652,{}))
    assert result['marks']==dict(entry=50,front_out=150,rear_out=250)
    assert result['approach'] is None


def test_turns_distinguish_south_and_east():
    params=dict(radius_m=8,tangent_link_m=0,turns_deg=[-90])
    samples=[frame(0,187.9),frame(1,198.,362.,-math.pi/2),frame(2,198.,360.9,-math.pi/2)]
    single=motion(samples,3,SHAPE,faces(1066,params))
    assert single['marks']==dict(entry=50,front_out=50,rear_out=100)
    double=motion(samples,3,SHAPE,faces(1246,dict(params,turns_deg=[-90,90])))
    assert double['marks']==dict(entry=50)
    with pytest.raises(ValueError):
        faces(1246,params)


def test_turning_corner_projects_larger_lateral_half_width():
    samples=[frame(0,198.75,yaw=math.pi/2),frame(1,198.75,yaw=-math.pi/2)]
    assert motion(samples,2,SHAPE,faces(652,{}))['marks']==dict(entry=50)


@pytest.mark.parametrize('first,point,x',[(1516,'front',205.),(1555,'axle',180.)]+
    [(k,'front',188.) for k in (1558,1561,1564,1576)]+[(k,'axle',200.) for k in (1762,1786,1789)])
def test_trigger_uses_only_first_upward_crossing_and_includes_equality(first,point,x):
    rows=[frame(i,k) for i,k in enumerate((x,x+.1,x-.3,x,x-.1,x+.5))]
    event=motion(rows,len(rows),SHAPE,(190.,230.,None,False),first)['event']
    assert event['reference']==point and event['hit']['ms']==150 and event['hit']['remaining_m']==0
    assert event['before']['ms']==100 and event['before']['remaining_m']==pytest.approx(.3)
    assert event['furthest']['ms']==250


def test_trigger_uses_rotated_corners_and_distinguishes_stop_short():
    samples=[frame(i,k,yaw=math.pi/2) for i,k in enumerate((204.8,205.9,205.8))]
    event=motion(samples,3,SHAPE,(190.,230.,None,False),1516)['event']
    assert event['hit'] is None and event['before'] is None
    assert event['furthest']['remaining_m']==pytest.approx(.4) and event['furthest']['ms']==50
    assert motion(samples,3,SHAPE,faces(1699,{}),1699)['event'] is None


def test_event_cannot_be_claimed_by_a_script_without_geometric_crossing():
    result=motion([frame(0,200.),frame(1,201.)],2,SHAPE,(190.,230.,None,False),1516)
    d=dict(marks=dict(trigger=50),timeline=dict(trigger=50))
    with pytest.raises(ValueError,match='首次越线'):
        crosscheck(result,dict(details=d),{})


def test_taper_uses_narrow_end():
    params=dict(widths_m=[2,3],transition_bounds_m=[57.5,62.5],entry_m=40,exit_m=80)
    row=[frame(0,209.)]
    assert 'transition_rear' in motion(row,1,SHAPE,faces(1426,params))['marks']
    reverse=faces(1429,dict(params,widths_m=[3,2]))
    assert 'transition_front' not in motion(row,1,SHAPE,reverse)['marks']


def test_stop_excludes_initial_hold_and_brief_dip():
    rows=[frame(i,180.,speed=s) for i,s in enumerate([0.]*25+[.2]+[.05]*20+[.2]+[0.]*21+[.3])]
    res=motion(rows,len(rows),SHAPE,faces(652,{}))
    assert res['stops']==[dict(low=47*50,confirmed=67*50,resume=68*50)]
    assert res['approach']==dict(ms=0,to_entry_m=17.5)


@pytest.mark.parametrize('rows',[[frame(1)],[frame(0),frame(2)],[frame(0,y=float('nan'))],[]])
def test_gap_rejects_incomplete_motion(rows):
    with pytest.raises(ValueError):
        motion(rows,len(rows),SHAPE,faces(652,{}))


def test_replay_cannot_substitute_a_nearby_pose_or_time():
    result=motion([frame(0,198.)],1,SHAPE,faces(652,{}))
    d=dict(gates=result['gates'],stops=[],marks=result['marks'],timeline=dict(entry=0,last=0))
    v=dict(mapping={'review.entry':0,'review.last':0},samples={'0':dict(x=197.,y=370.,speed=0.)})
    with pytest.raises(ValueError,match='位置回读'):
        crosscheck(result,dict(details=d),v)
    v['mapping']['review.entry']=50
    with pytest.raises(ValueError,match='绑定'):
        crosscheck(result,dict(details=d),v)
