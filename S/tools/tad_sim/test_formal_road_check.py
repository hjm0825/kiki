"""汇总宽度相同也必须逐点核对 GP、LP、LD 实际输入。"""
from copy import deepcopy
from types import SimpleNamespace as Data

import pytest

from probes.formal_road_check import check_width, context_points, curve_points


def line(y):
    return Data(points=[Data(x=x, y=y, yaw=0.) for x in (140., 180., 220.)])


def path(lane, mode=1):
    return Data(id='static', points=line(330.).points, lanewidth=[lane]*3, llanenum=[1]*3,
                rlanenum=[0]*3, limit=Data(name='static', lanewidth=lane, left_lanenum=1,
                right_lanenum=0, maxspeed=1.5, obstype=mode, direct=3))


def ctx(lane):
    bound = Data(lane_id='static', lane_width=lane, lane_change_left_allowed=True,
                 lane_change_right_allowed=True, centerline=line(330.), left_boundary=line(330.+lane),
                 right_boundary=line(330.))
    road = Data(road_id='static', road_width=lane, left_boundary_offset=lane, right_boundary_offset=0.,
                left_road_boundary=deepcopy(bound.left_boundary),
                right_road_boundary=deepcopy(bound.right_boundary))
    return Data(map_element_valid=True, lane_boundaries=[bound], road_boundaries=[road])


@pytest.mark.parametrize('width', [i/10 for i in range(20,31)])
def test_all_road_widths(width):
    ref = curve_points(path(width), width, 1)
    assert context_points(ctx(width), width) == (ref, (True, True))
    check_width(Data(road_width_valid=True, left_available_width=width, right_available_width=0.,
                     matched_road_width=width, available_drivable_width=width,
                     left_boundary_offset=width, right_boundary_offset=0.), width)


@pytest.mark.parametrize('key,value', [('llanenum', [1,0,1]), ('rlanenum', [0,1,0]),
    ('rlanenum', []), ('lanewidth', [3.,2.9,3.]), ('lanewidth', [3.,3.]),
    ('lanewidth', [3.,float('nan'),3.])])
def test_reject_missing_or_inconsistent_width_arrays(key, value):
    p = path(3.)
    setattr(p, key, value)
    with pytest.raises(ValueError, match='逐点数组'):
        curve_points(p, 3., 1)


@pytest.mark.parametrize('element,key', [('lane_boundaries', 'left_boundary'),
    ('lane_boundaries', 'right_boundary'), ('road_boundaries', 'right_road_boundary'),
    ('road_boundaries', 'left_road_boundary')])
def test_midpoint_drift_with_correct_summary(element, key):
    data = ctx(2.)
    getattr(getattr(data, element)[0], key).points[1].y += .001
    with pytest.raises(ValueError, match='实际边界折线'):
        context_points(data, 2.)


def test_geometry_does_not_grant_permission():
    road = ctx(3.)
    road.lane_boundaries[0].lane_change_right_allowed = False
    assert context_points(road, 3.)[1] == (True, False)
    with pytest.raises(ValueError, match='避障模式'):
        curve_points(path(3.), 3., 0)


def test_reject_invalid_centerline():
    c = path(2.9)
    c.points[1].x = c.points[0].x
    with pytest.raises(ValueError, match='中心线'):
        curve_points(c, 2.9, 1)
