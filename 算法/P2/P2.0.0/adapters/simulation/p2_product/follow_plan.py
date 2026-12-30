"""Independent checks on the native LP plan as received by C1."""
import math
from .scenarios import vehicle

_EPS = 1e-8
_V = vehicle()
_MAX_K = math.tan(_V['steer_limit_rad'])/_V['wheelbase']


def _finite(value):
    return type(value) in (int,float) and math.isfinite(value)


def _wrap(a):
    return math.remainder(a,math.tau)


def inside(pose):
    x,y,yaw = (pose[k] for k in ('x','y','yaw'))
    if not all(map(_finite,(x,y,yaw))) or abs(yaw)>=math.pi/2:
        return False
    c,s = math.cos(yaw),math.sin(yaw)
    return all(150. <= x+dx*c-dy*s <= 350. and 398.5 <= y+dx*s+dy*c <= 401.5
               for dx in (_V['front'],-_V['rear']) for dy in (_V['left'],-_V['right']))


def _require(ok,ms,reason):
    if not ok:
        raise ValueError(f'{ms} ms 跟车规划越线或执行轨迹异常 · {reason}')


def verify_plan(f,d,ctl,*,boundary=inside):
    """Mirror motion inspector limits and the C1 nearest-segment speed projection.

    The separate receipt audit binds these columns to the ROS service. This
    routine checks geometry and timing even if a damaged plan was re-hashed.
    """
    ms = f['sim_ms']
    pts = d['trajectory']['points']
    timed = d['product']['lp']['timed']
    cap = d['product']['guard']['cap']
    _require(len(pts)==len(timed) and 2<=len(pts)<=4096 and _finite(cap) and cap>0,ms,'点数或保护限速')
    vmax = min(1.2,cap)
    last = nearest = None
    distance = 0.
    for i,(pt,row) in enumerate(zip(pts,timed)):
        _require(len(row)==5 and all(map(_finite,row)) and type(row[4]) is int and row[4]==1
                 and boundary(pt['pose']) and _finite(pt['speed']) and pt['speed']==row[1],ms,'方向、外廓或投影')
        x,y,yaw = (pt['pose'][name] for name in ('x','y','yaw'))
        t,v,a,k,_ = row
        _require(0<=v<=vmax+_EPS and abs(k)<=_MAX_K+_EPS and v*v*abs(k)<=1.+_EPS,ms,'速度或曲率')
        if i==0:
            _require(t==0 and v>0 and math.hypot(x-f['x'],y-f['y'])<=.01 and abs(_wrap(yaw-f['yaw']))<=.01
                     and -.6-_EPS<=v-f['speed']<=.16+_EPS,ms,'首点与实测衔接')
        else:
            x0,y0,yaw0,t0,v0,a0 = last
            dx,dy,dt = x-x0,y-y0,t-t0
            length = math.hypot(dx,dy)
            _require(dt>0 and 1e-7<length<=.4 and dx*math.cos(yaw0)+dy*math.sin(yaw0)>0
                     and abs(.5*(v0+v)*dt-length)<=1e-5,ms,'反向、时间或积分位移')
            course = math.atan2(dy,dx)
            _require(abs(_wrap(yaw-yaw0)/length-k)<=1e-5 and abs(_wrap(course-yaw0))<=.15
                     and abs(_wrap(course-yaw))<=.15,ms,'曲率或航向')
            measured = (v-v0)/dt
            _require(abs(a-measured)<=1e-5 and -3.-_EPS<=measured<=.8+_EPS and
                     (i==1 or abs(a-a0)/dt<=10.+_EPS),ms,'加速度或加加速度')
            norm = dx*dx+dy*dy
            if norm>=1e-12:
                alpha = min(1.,max(0.,((f['x']-x0)*dx+(f['y']-y0)*dy)/norm))
                error = math.hypot(f['x']-(x0+alpha*dx),f['y']-(y0+alpha*dy))
                if nearest is None or error<nearest[0]:
                    nearest = error,v0*(1.-alpha)+v*alpha
            distance += length
        last = x,y,yaw,t,v,a
    _require(last[4]==0 and distance+_EPS>=f['speed']**2/6,ms,'末点或制动距离')
    _require(nearest is not None and nearest[0]<=.5 and _finite(ctl['cte']) and
             abs(nearest[0]-ctl['cte'])<=_EPS and _finite(ctl['target_speed']) and
             abs(nearest[1]-ctl['target_speed'])<=_EPS,ms,'C1 投影速度或偏差')
