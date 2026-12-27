"""从冻结起点发车的合成控制对照。无 ROS 节点、无 C1/规划输出、无正式派发。"""
import math
from types import SimpleNamespace as NS

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import ego_box,box
from adapter.observation import Sensor
from first_cases import observation
from first_trace import hull,sweep
from formal import digest,require
from formal_meeting import ORIGIN,Reference
from formal_narrow import actors

DT = .05
CRUISE = (1.5+1.4925)/2*DT


def angles(target,count,*,original=False):
    # 先转出再回正，按离散车模积分求峰值，末段留出车头转正距离。
    profile = [(i/count)**2*(1-i/count)**5 for i in range(count+1)]
    if not original:
        profile = [(1.-math.exp(-i*CRUISE/1.2))**5*math.exp(-i*CRUISE/2.1)*
                   (1.-math.exp(-(count-i)*CRUISE/.5)) for i in range(count+1)]
        if target>0:
            profile.reverse()
    scale = max(profile)
    def curve(amplitude):
        heading = [amplitude*v/scale for v in profile]
        total = 0.
        for a,b in zip(heading,heading[1:]):
            u = (b-a)/2
            total += CRUISE*math.sin((a+b)/2)*(math.sin(u)/u if abs(u)>=5e-9 else 1.)
        return heading,total
    lo,hi = -.5,.5
    for _ in range(50):
        mid = (lo+hi)/2
        h,d = curve(mid)
        if d<target:
            lo = mid
        else:
            hi = mid
    require(abs(d-target)<1.e-10,'所需横移超出参考范围')
    return h


def lower(a,b,o,q,shape):
    pts = ego_box(a,shape)
    end = ego_box(b,shape)
    radius = math.hypot(shape['front'],max(shape['left'],shape['right']))
    _,error = sweep(a,b,radius)
    # 对向车在此区间内匀速平移。主车以角进度插值时，非匀速造成的弧长误差不超过 a*t²/8。
    require(o['yaw']==q['yaw']==math.pi and o['y']==q['y'] and
            math.isclose(o['x']-q['x'],o['speed']*DT,abs_tol=1.e-8),'对向车非连续平移')
    delta = o['x']-q['x']
    swept = hull([*pts,*[(x+delta,y) for x,y in end]])
    return (convex_polygons_distance(swept,box(o))-error-3.*DT**2/8,
            min(y for x,y in pts+end)-error,max(y for x,y in pts+end)+error)


def exercise(row,car,*,original=False):
    from adapter.tad_ros_runtime import TadRosRuntime,State
    ref = Reference(row,car)
    require(ref.kind==5,'仅会车矩阵')
    X,Y = ORIGIN
    shape = car['envelope_m']
    width = row['params']['width_m']
    allowance = width-2*car['dimensions']['width_m']-.2
    target = -width/2+shape['right']+allowance/2
    runtime = NS(state=State(X+10.,Y,0.,0.),weather=None,spec=car)
    marks,frames = {},[]
    shift = {}
    view = Sensor(observation()).view
    barriers = actors(ref.walls)
    previous = old = None
    gap = wall = math.inf
    peak = rate = last = 0.
    braking = False
    for t in range(0,85001,50):
        p = runtime.state
        obj = ref.step(t,p)
        ex,ey = zip(*ego_box(p,shape))
        ox,oy = zip(*box(obj))
        require(abs(Y+width/2-max(oy)-.2)<1.e-8 and 0<=p.speed<=1.5+1.e-9,'靠右或限速')
        if previous:
            d,l,r = lower(previous,p,old,obj,shape)
            gap = min(gap,d)
            wall = min(wall,l-(Y-width/2),Y+width/2-r)
            if original and min(ey)<Y-width/2 and X+40<min(ex)<max(ex)<X+80:
                require(convex_polygons_distance(ego_box(p,shape),box(barriers[1]))==0.,'接触须有实际姿态')
                return dict(ms=t,pose=[p.x,p.y,p.yaw],penetration_m=Y-width/2-min(ey),visible=marks['visible'])
            require(gap>0 and wall>0,f'扫掠余量不足 {t} {gap} {wall}')
        if ref.trigger==t:
            require(previous and max(x for x,_ in ego_box(previous,shape))<X+40<=max(ex)
                    and old['speed']==0. and obj['speed']==ref.speed,'车头触发时序')
            marks['trigger'] = t
        if 'visible' not in marks and min(ox)-p.x<=25.4:
            require(p.yaw==0. and p.y==Y,'感知之前提前横移')
            obs = view.observe(p,[*barriers,obj])[0]
            if any(o['id']==obj['id'] for o in obs):
                marks['visible'] = t
                if allowance>0:
                    shift = dict(enumerate(angles(target,136 if original else 150,original=original),t//50))
                else:
                    braking = True
        if max(ex)>=min(ox) and min(ex)<=max(ox):
            if 'meet' not in marks:
                require(min(ex)>X+40 and max(ox)<X+80 and max(ey)<min(oy),'未在通道内错车')
                marks.update(meet=t,ego_speed=p.speed,other_speed=obj['speed'],
                             ego_s=p.x-X,other_s=obj['x']-X,closing_speed=p.speed+obj['speed'])
        elif 'meet' in marks and min(ex)>max(ox):
            marks.setdefault('passed',t)
        if p.x>=X+76 and 'return' not in marks and allowance>0:
            require('passed' in marks,'未完成会车')
            marks['return'] = t
            shift = dict(enumerate(angles(Y-p.y,150),t//50))
        if p.x>=X+88.5:
            braking = True
        frames.append((t,p.x,p.y,p.yaw,p.speed,obj['x'],obj['speed']))
        if braking and p.speed==0.:
            marks.setdefault('stopped',t)
            if t-marks['stopped']>=1000 and (allowance>0 or ref.stopped is not None):
                break
        if braking:
            marks.setdefault('brake',t)
        next_heading = shift.get(t//50+1,0.)
        steer = -math.atan(car['dimensions']['wheelbase_m']*(next_heading-p.yaw)/CRUISE)
        require(abs(math.degrees(steer))<=car['equivalent_front_steer_limit_deg'],'转向超限')
        peak = max(peak,abs(steer))
        rate = max(rate,abs(steer-last)/DT)
        last = steer
        if abs(steer)>1.e-8:
            marks.setdefault('turn',t)
        throttle = 0. if braking or p.speed>=1.5-1.e-10 else min(.15,(1.5-p.speed)/.15)
        cmd = NS(steer=steer/math.radians(car['equivalent_front_steer_limit_deg']),
                 brake=.25 if braking else 0.,throttle=throttle)
        previous,old = p,obj
        TadRosRuntime._advance(runtime,cmd,DT)
        require(abs(runtime.state.yaw-next_heading)<1.e-8,'离散航向')
    require('trigger' in marks and marks['trigger']<marks['visible']<=marks['brake'] and
            'stopped' in marks and t>=marks['stopped']+1000,'时序不完整')
    if allowance>0:
        require(ref.stopped is None and marks['visible']<=marks['turn']<marks['meet']<marks['passed']
                and abs(p.x-X-90)<.1 and abs(p.y-Y)<1e-7 and abs(p.yaw)<1e-8,'错车或回归不完整')
    else:
        require(ref.stopped is not None and marks['stopped']<ref.stopped and
                not {'meet','passed','turn'} & marks.keys(),'停车对照')
    return dict(allowance_m=allowance,events=marks,script_stop=ref.stopped,frames=len(frames),
                peak_steer_deg=math.degrees(peak),peak_rate_rad_s=rate,ego_wall_lower_m=wall,
                vehicle_lower_m=gap,final_s=p.x-X,trace=digest(frames))
