"""Q22.7 core geometry from the recorded S world. Never an input to planning.

bind checks the complete original case once. Its result is a stateless,
frame-local reader. Adjacent poses, control and observation provenance still
require an independent full-window audit.
"""
import math
import re

from .scenarios import SPEC, STEP, digest


# compile_case(slot) including the graph, all map/source digests, native
# S04 implementation, original condition, repeat, time step and sensor.
_CASES = {
    2020: '2cf4369f70ff000771538d32fd9c83ecc07ce3be36125e51da5e72346ccbde16',
    2021: '6e5f552605431d45d49b3169bd034513fc5c3b8a2b81a81683669d3eddfa45b0',
    2022: 'b68b8a85b3a54ed6814bfffd96a38712917d3560d59113586b73abe5c975417e',
}
_CID = 'daa0a7deaf88bf94de05da550d62f15bdd2d15938eea4e362547b9b9278e3c4a'
_T100 = '7b947f6459f42decd0a8bdfb7a376a663cb3c7199383238d5abba1dad91adf3a'
LEADER = (3 << 30) + 1
END_MS = 150000
# Relative to the circle centre. The full road goes from (230,330)
# through (395,330) and (410,315) to (410,155).
_CX, _CY = 395., 315.
_RADIUS, _HALF = 15., 1.5
_ARC = _RADIUS * math.pi / 2
MAP_ERROR_M = 1.e-6 * _RADIUS  # cases/bounds.py, four 22.5 degree cubics
_EPS = 1.e-7  # reconstruction precision only, never a safety allowance
_F, _B, _L, _R = (SPEC['envelope_m'][k] for k in ('front', 'rear', 'left', 'right'))
_DX, _DY = (_F-_B)/2, (_L-_R)/2
_DIMS = dict(SPEC['dimensions'])
_BAD = (AttributeError, KeyError, IndexError, TypeError, ArithmeticError, RecursionError)


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def _finite(*values):
    return all(type(x) in (float, int) and math.isfinite(x) for x in values)


def _near(a, b):
    return _finite(a, b) and abs(a-b) <= _EPS


def _pose(row):
    x, y, yaw = (row[k] for k in ('x', 'y', 'yaw'))
    _check(_finite(x, y, yaw) and abs(yaw) <= math.pi, '实测位姿缺失或无效')
    return x-_CX, y-_CY, yaw


def _corners(axle):
    x, y, yaw = axle
    c, s = math.cos(yaw), math.sin(yaw)
    return [(x+a*c-b*s, y+a*s+b*c)
            for a, b in ((-_B,-_R), (_F,-_R), (_F,_L), (-_B,_L))]


def _radius(x, y):
    # Distance to the closed south-west quadrant. Its level set consists
    # of the entry tangent, quarter circle and exit tangent.
    return math.hypot(max(0., x), max(0., y))


def _margin(poly):
    # By convexity the radial maximum is at a vertex. For the minimum
    # include the interior perpendicular on each edge and both seams.
    radii = [_radius(x, y) for x, y in poly]
    outer, inner = max(radii), min(radii)
    if max(x for x, _ in poly) > 0. and max(y for _, y in poly) > 0.:
        for i, (x, y) in enumerate(poly):
            u, v = poly[i-1]
            dx, dy = u-x, v-y
            t = -(x*dx+y*dy)/(dx*dx+dy*dy)
            if 0. < t < 1.:
                inner = min(inner, _radius(x+t*dx, y+t*dy))
            if x*u < 0.:
                inner = min(inner, _radius(0., y-x*dy/dx))
            if y*v < 0.:
                inner = min(inner, _radius(x-y*dx/dy, 0.))
    return min(165.+min(x for x, _ in poly), 160.+min(y for _, y in poly),
               inner-(_RADIUS-_HALF), _RADIUS+_HALF-outer)


def margin(pose):
    """Signed whole-body clearance on the analytic road, before map uncertainty."""
    try:
        return _margin(_corners(_pose(pose)))
    except _BAD as exc:
        raise ValueError('弯道外廓或路界无法复核') from exc


def inside(pose):
    """False covers both a road violation and insufficient map precision."""
    try:
        return margin(pose) >= MAP_ERROR_M
    except ValueError:
        return False


def _station(x, y):
    _check(x > 0 or y > 0, '无法唯一投影到弯道里程')
    if x < 0:
        return x
    if y < 0:
        return _ARC-y
    return _RADIUS * math.atan2(x, y)


def _heading(station):
    return -min(_ARC, max(0., station))/_RADIUS


def _phase(station):
    return 'entry' if station < 0. else 'bend' if station < _ARC else 'exit'


def _distance(poly, other_axle):
    # Inverse-rotate vertices into the other T100's asymmetric box.
    x, y, yaw = other_axle
    c, s = math.cos(yaw), math.sin(yaw)
    result = math.inf
    for px, py in poly:
        dx, dy = px-x, py-y
        a, b = dx*c+dy*s, dy*c-dx*s
        result = min(result, math.hypot(max(0., -_B-a, a-_F), max(0., -_R-b, b-_L)))
    return result


def _world(frame, ms):
    world = frame['world']
    token = world['token']
    _check(type(ms) is int and 0 <= ms <= END_MS and ms % STEP == 0
           and type(frame['sim_ms']) is type(world['ms']) is int
           and frame['sim_ms'] == world['ms'] == ms
           and type(frame['task_start_ms']) is int and frame['task_start_ms'] == 0
           and type(token) is str and re.fullmatch('[0-9a-f]{32}', token)
           and type(world['epoch']) is int and world['epoch'] == (int(token[:13], 16) or 1),
           '世界时钟、派发时刻或代次不符')
    _check(set(world) == {'token', 'epoch', 'ms', 'results', 'entities', 'events', 'clearances',
                          'permits', 'event_overrides', 'manual_triggers', 'script_contacts',
                          'ego_contacts', 's04'}
           and world['events'] == world['results'] == world['manual_triggers'] == []
           and world['script_contacts'] == world['ego_contacts'] == []
           and world['clearances'] == world['event_overrides'] == {}
           and world['permits'] == dict(visits={}, sends=[], replies=[], last_send=None, last_reply=None)
           and frame['traffic_changes'] == [], '弯道出现脚本外操作、许可或接触')
    _check(type(frame['objects']) is list and len(frame['objects']) == 1
           and type(world['entities']) is list and digest(frame['objects']) == digest(world['entities']),
           '前车实体及原始世界回读不符')
    return frame['objects'][0], world['s04']


def _leader(obj, truth, ms):
    _check(set(obj) == {'id', 'script_id', 'kind', 'source', 'created_ms', 'source_ms', 'x', 'y',
                        'yaw', 'length', 'width', 'height', 'speed'}
           and type(obj['id']) is type(obj['script_id']) is int and obj['id'] == LEADER
           and obj['script_id'] == 1 and obj['kind'] == 'vehicle' and obj['source'] == 'S'
           and type(obj['source_ms']) is type(obj['created_ms']) is int
           and obj['created_ms'] == 0 and obj['source_ms'] == ms
           and all(obj[k] == _DIMS[k+'_m'] for k in ('length','width','height'))
           and _finite(obj['speed']) and obj['speed'] == 1., '前车身份、车型、实速或时间不符')
    _, _, yaw = _pose(obj)
    c, s = math.cos(yaw), math.sin(yaw)
    # S records the box centre. Recover the rear axle with BOTH offsets.
    axle = ((obj['x']-_DX*c+_DY*s)-_CX, (obj['y']-_DX*s-_DY*c)-_CY, yaw)
    station = _station(*axle[:2])
    expected = -20. + ms/1000.
    turning = [LEADER] if _heading(expected) != _heading(expected-STEP/1000.) else []
    _check(set(truth) == {'station_m', 'longitudinal_m', 'clearance_m', 'cid', 'turning', 'ego_turning'}
           and type(truth['turning']) is list and truth['cid'] == _CID
           and _finite(truth['station_m']) and truth['station_m'] == expected
           and _phase(station) == _phase(expected)
           and _near(station, expected) and _near(_radius(*axle[:2]), _RADIUS)
           and _near(yaw, _heading(expected)) and digest(truth['turning']) == digest(turning)
           and type(truth['ego_turning']) is bool and (ms or not truth['ego_turning']),
           '前车后轴、方向、转弯时刻或里程与原条件不符')
    return axle, station


def _sample(frame, ms):
    obj, truth = _world(frame, ms)
    leader, lead_s = _leader(obj, truth, ms)
    ego = _pose(frame)
    ego_s = _station(*ego[:2])
    _check(_finite(frame['speed']) and 0. <= frame['speed'] <= 1.5
           and abs(math.remainder(ego[2]-_heading(ego_s), math.tau)) < math.pi/2,
           '主车超速、反向或实速无效')
    a, b = _corners(ego), _corners(leader)
    edge = _margin(a)
    _check(edge >= MAP_ERROR_M and _margin(b) >= MAP_ERROR_M
           and _near(edge, frame['road_margin']) and frame['road_margin'] >= MAP_ERROR_M
           and frame['road_contact'] is None and frame['sweep_unknown'] is False
           and _finite(frame['swept_road_lower_m'])
           and 0. <= frame['swept_road_lower_m'] <= edge-MAP_ERROR_M+_EPS,
           '路界越线、扫掠缺证或四段曲线近似误差内无法确认')
    # Station is monotone along a line inside each piece. The tangent
    # joins do not reverse that order. Vertex extrema suffice.
    longitudinal = min(_station(*p) for p in b)-max(_station(*p) for p in a)
    _check(longitudinal > 0. and _near(longitudinal, truth['longitudinal_m']),
           '沿线弧长净距不符或前后顺序未证实')
    # Disjoint station intervals prove separation, so a closest pair of
    # these two rectangles includes at least one vertex.
    clearance = min(_distance(a, leader), _distance(b, ego))
    lower = frame['swept_clearance_lower_m']
    # plant.World.step includes at least 50 mm of lead travel per moving
    # tick and its rotation. Only the paired audit can verify the entire sweep.
    travel = 0.
    if ms:
        turn = abs(leader[2]-_heading(-20.+(ms-STEP)/1000.))
        travel = STEP/1000. + .5*math.hypot(obj['length'], obj['width'])*turn
    _check(frame['collision'] is False and _finite(lower)
           and clearance >= .1 and .1 <= lower <= clearance-travel+_EPS
           and _near(clearance, frame['clearance']) and frame['clearance'] >= .1
           and _near(clearance, truth['clearance_m']) and truth['clearance_m'] >= .1,
           '碰撞、轮廓净距或区间扫掠不符')
    if not ms:
        _check(frame['speed'] == 0. and _near(ego_s, -25.-_DIMS['length_m'])
               and _near(ego[1], _RADIUS) and _near(ego[2], 0.)
               and _near(longitudinal, 5.) and _near(clearance, 5.)
               and _near(lower, clearance) and _near(frame['swept_road_lower_m'], edge-MAP_ERROR_M),
               '主车起点、初速或初始净距不符')
    return dict(leader=str(obj['id']), ego_s_m=ego_s, lead_s_m=lead_s,
                ego_phase=_phase(ego_s), lead_phase=_phase(lead_s),
                longitudinal_m=longitudinal, clearance_m=clearance,
                lead_mps=obj['speed'], ego_mps=frame['speed'])


def bind(case):
    """Verify the immutable profile once without retaining caller-owned data."""
    try:
        slot = case['slot']
        _check(type(slot) is int and slot in _CASES and STEP == 50
               and _CASES[slot] == case['case_sha256'] == digest(
                   {k:v for k,v in case.items() if k != 'case_sha256'})
               and digest(dict(dimensions=SPEC['dimensions'], envelope=SPEC['envelope_m'])) == _T100,
               '未绑定原始 Q22.7 核心位置、地图、脚本或 T100 尺寸')
    except _BAD as exc:
        raise ValueError('弯道场景记录缺失或损坏') from exc

    def read(frame, ms):
        try:
            return _sample(frame, ms)
        except (ValueError,) + _BAD as exc:
            raise ValueError(f'{ms} ms 弯道原始记录不符 · {exc}') from exc
    return read


def geometry(case, frame, ms):
    return bind(case)(frame, ms)
