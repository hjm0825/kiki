"""S T100 SDK dynamics and sensor front end for the new P2 transport.

The longitudinal ramp and steering sign follow S/adapter/tad_ros_runtime.py
(_integrate_speed and _advance). No ROS node or vehicle connection is needed.
"""
from dataclasses import dataclass
import math
from adapter import editable_world, script_actor
from adapter.adapter_core import convex_polygons_distance
from adapter.observation import Sensor
from .scenarios import NAMES, STEP, SPEC, header, pose


@dataclass(frozen=True)
class State:
    x: float
    y: float
    yaw: float
    speed: float


def advance(state, cmd, dt):
    cfg=SPEC['kinematics']
    if cmd['brake']>0:
        a=-cmd['brake']*cfg['brake_deceleration_mps2']
    elif cmd['throttle']>0:
        a=cmd['throttle']*cfg['drive_acceleration_mps2']
    else:
        a=-cfg['coasting_deceleration_mps2']
    v=min(cfg['maximum_speed_mps'],max(0.,state.speed+a*dt))
    ramp=min(dt,(v-state.speed)/a) if a else 0.
    ds=(state.speed+v)*.5*ramp + v*(dt-ramp)
    angle=-cmd['steer']*math.radians(SPEC['equivalent_front_steer_limit_deg'])
    curvature=math.tan(angle)/SPEC['dimensions']['wheelbase_m']
    delta=ds*curvature
    chord=ds if abs(delta)<1.e-8 else ds*math.sin(delta/2)/(delta/2)
    result=State(state.x+chord*math.cos(state.yaw+delta/2),
                 state.y+chord*math.sin(state.yaw+delta/2),
                 math.remainder(state.yaw+delta,math.tau),v)
    return result, v*curvature, (v-state.speed)/dt if dt else 0., -math.degrees(angle)


# 固定场地的物理路界。SDK 已核对场地身份，路线裁剪起终点不能裁掉车身余量。
_CX, _CY, _RADIUS = 392., 312., 18.
_BEND_ERROR = .005  # 原三次贝塞尔和导出折线相对 R18 的径向偏差上界。


def _side_points(a, b):
    """圆心在边上的垂足和直弯交界。直线段到圆心的最短距离可能在两角之间。"""
    x, y = a
    dx, dy = b[0]-x, b[1]-y
    norm2 = dx*dx + dy*dy
    if norm2:
        t = ((_CX-x)*dx + (_CY-y)*dy)/norm2
        if 0 < t < 1:
            yield x+t*dx, y+t*dy
    if dx and 0 < (_CX-x)/dx < 1:
        yield _CX, y+(_CX-x)/dx*dy
    if dy and 0 < (_CY-y)/dy < 1:
        yield x+(_CY-y)/dy*dx, _CY


def validate_road(case):
    """只接受已核验的场景与实测宽度，不从车道借用、计划偏移或目标点推定路界。"""
    key = case['case_id']
    edges = case['graph']['edges']
    if key not in NAMES:
        raise ValueError('无此路界模型')
    if key == 'M02':
        expected = [('north', (380.,330.), (392.,330.)), ('bend_0', (392.,330.), (410.,312.)),
                    ('east_in', (410.,312.), (410.,300.))]
    else:
        expected = [('static', (140.,330.), (230. if key == 'M03' else 220.,330.))]
        if key == 'M03':
            expected.append(('ordinary_in', (345.,20.), (345.,45.)))
    if len(edges) != len(expected):
        raise ValueError('路段数量与路界模型不符')
    for edge, (name, start, end) in zip(edges, expected):
        points = [(p['x'], p['y']) for p in edge['center']]
        left = 4.5 if name == 'static' else 1.5
        if (edge['id'] != name or edge['left'] != left or edge['right'] != 1.5
                or edge['closed'] or edge['borrow_left'] != (name == 'static') or edge['borrow_right']
                or not points or points[0] != start or points[-1] != end):
            raise ValueError('路界、方向或借道授权与实图不符：'+name)
        if name != 'bend_0':
            if points != [start, end]:
                raise ValueError('直道几何已变化：'+name)
            continue
        for a, b in zip(points, points[1:]):
            if not (a[0] < b[0] and a[1] > b[1]) or any(
                    not abs(math.dist(p, (_CX, _CY))-_RADIUS) <= _BEND_ERROR
                    for p in (a, b, *_side_points(a, b))):
                raise ValueError('弯道方向或整段径向误差超限')


def road_margins(case_id, contour, sweep=0.):
    """实测车身和相邻两帧间的路界净距下界，单位 m。轮廓须按周向排列。"""
    if (case_id not in NAMES or not contour or not math.isfinite(sweep) or sweep < 0.
            or not all(math.isfinite(x) and math.isfinite(y) for x, y in contour)):
        raise ValueError('无效的车身边界输入')
    if case_id != 'M02':
        # static 从 x=130 到 x=230，左 4.5 右 1.5。M03 不可达，仍须在起点路段停车。
        margin = min(min(x-130., 230.-x, 334.5-y, y-328.5) for x, y in contour)
        return margin, margin-sweep

    # 到西南象限的距离分别给出北直道、圆弧、东直道的横向坐标。
    # 每条车身侧边分段后，最大值在端点，最小值还可能在垂足。
    points = list(contour)
    for i, point in enumerate(contour):
        points.extend(_side_points(contour[i-1], point))
    margin = min(min(x-230., y-265., 1.5-abs(math.hypot(max(0., x-_CX),
                                                          max(0., y-_CY))-_RADIUS))
                 for x, y in points)
    # 进入弧段前的最后一个采样间隔也须扣除实图偏差。直道本身保留原宽。
    gap = max(_CX-max(x for x, _ in contour), _CY-max(y for _, y in contour))
    return (margin - (_BEND_ERROR if gap <= 0. else 0.),
            margin - sweep - (_BEND_ERROR if gap <= sweep else 0.))


def road_margin(case_id, x, y):
    return road_margins(case_id, [(x, y)])[0]


class World:
    def __init__(self, case, start):
        validate_road(case)
        self.case=case
        self.sensor=Sensor(case['sensor'])
        self.state=State(*start,0.)
        self.live={}
        self.previous_obs=None

    def step(self, ms, command, native):
        previous=self.state
        dt=STEP/1000 if ms else 0.
        self.state,yaw_rate,a,steer_deg=advance(previous,command,dt)
        s=self.state
        self.live,paths=editable_world.advance(self.live,ms)
        for item in self.case['objects']:
            if item['at_ms']==ms:
                obj=editable_world.materialize(item['command'],None,ms)
                self.live[obj['id']]=obj
        actors=[*native,*(script_actor.public(o) for o in self.live.values())]
        envelope=SPEC['envelope_m']
        contour=editable_world.ego_box(s,envelope)
        clearance=min((convex_polygons_distance(contour,editable_world.box(o)) for o in actors),default=None)
        # Keep an inter-step bound for the body and all observed S actors. Even at
        # obstacle creation the current footprint is checked before any planning.
        sweep=math.hypot(s.x-previous.x,s.y-previous.y)+math.hypot(envelope['front'],envelope['left'])*abs(s.yaw-previous.yaw)
        margin,swept_margin=road_margins(self.case['case_id'],contour,sweep)
        relative=sweep+dt*max((abs(o['speed']) for o in actors),default=0.)
        moving=[o for o in self.live.values() if o['id'] in paths]
        hits=editable_world.ego_contacts(s,previous,envelope,moving,paths)
        sample,log=self.sensor.step(ms,s,actors)
        return dict(x=s.x,y=s.y,yaw=s.yaw,speed=s.speed,acceleration=a,yaw_rate=yaw_rate,
                    steer_deg=steer_deg,objects=actors,road_margin=margin,clearance=clearance,
                    swept_road_lower_m=swept_margin,
                    swept_clearance_lower_m=clearance-relative if clearance is not None else None,
                    collision=bool(hits or clearance==0.),observation=log),sample

    def observe(self, context, sample, ms):
        if sample is None:
            return dict(header=header(context,'perception',ms,ms//STEP+1),objects=[],complete=False)
        objects=[]
        for o in sample.objects:
            objects.append(dict(id=str(o['id']),pose=pose(o['x'],o['y'],o['yaw']),
                                length=o['length'],width=o['width'],
                                vx=o['speed']*math.cos(o['yaw']),vy=o['speed']*math.sin(o['yaw']),
                                dynamic=o['kind']!='static'))
        return dict(header=header(context,'perception',sample.ms,sample.ms//STEP+1,
                                  min(100,sample.expires-sample.ms)),objects=objects,complete=True)
