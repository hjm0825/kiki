"""有限圆弧的内移后轴参考。双弯以对称缓和曲线在两段定曲率之间连续过渡。"""
import math
from dataclasses import dataclass

from adapter.adapter_core import Pose2D
from adapter.editable_world import ego_box
from formal import require
from formal_bend import arcs


def integral(u,ramp,radius):
    # 复平面积分 ∫exp(-i*v²/(2 L r))dv，v 从 0 到 u。末项后的绝对余项小于 1e-14 米。
    require(0<=u<=ramp<=3 and ramp>0 and radius>=2.57,'缓和段参数')
    z = -.5j*u*u/(ramp*radius)
    return u*sum(z**n/(math.factorial(n)*(2*n+1)) for n in range(17))


@dataclass(frozen=True)
class Course:
    R: float
    r: float
    sign: int
    L: float
    angle: float
    arc: float
    straight: float

    @property
    def half(self):
        return self.arc+self.L+self.straight

    @property
    def length(self):
        return self.half*(2 if self.L else 1)

    def pose(self,s):
        require(0<=s<=self.length,'路线里程')
        second = self.L and s>self.half
        if second:
            s = self.length-s
        if s<=self.arc:
            h = s/self.r
            z = complex(self.r*math.sin(h),self.R-self.r*math.cos(h))
        else:
            u = max(0.,self.arc+self.L-s)
            h = self.angle-u*u/(2*self.L*self.r)
            axis = complex(math.cos(self.angle),math.sin(self.angle))
            z = complex(self.R,self.R)-axis*(min(self.straight,self.half-s)+integral(u,self.L,self.r))
        if second:
            z = 2*complex(self.R,self.R)-z
        return Pose2D(z.real,self.sign*z.imag,self.sign*h)


def course(R,offset,sign,L):
    r = R-offset
    if not L:
        return Course(R,r,sign,0.,math.pi/2,r*math.pi/2,0.)
    b = L/(2*r)
    delta = integral(L,L,r)
    rho = r*math.cos(b)-delta.imag
    if not 0<rho<R:
        return None
    angle = math.asin(rho/R)
    straight = R*math.cos(angle)+r*math.sin(b)-delta.real
    if straight<0 or angle<=b:
        return None
    return Course(R,r,sign,L,angle,r*(angle-b),straight)


def clearance(path,shape,turns):
    # 任一点速度相对后轴弧长至多 1+外廓角点半径/后轴半径。
    # 扩张中间姿态整车矩形后再裁剪到有限扇区，覆盖跨接缝的前悬和后悬。
    speed = 1.+math.hypot(max(shape['front'],shape['rear']),max(shape['left'],shape['right']))/path.r
    stack = [(0.,path.length,0)]
    low = [[math.inf,math.inf] for _ in turns]
    cells = 0
    while stack:
        a,b,n = stack.pop()
        mid = (a+b)/2
        p = path.pose(mid)
        expand = speed*(b-a)/2+1.e-9
        poly = ego_box(p,{k:v+expand for k,v in shape.items()})
        test = [wall.measure(poly) for wall in turns]
        if any(m and min(m.values())<=1e-8 for m in test):
            if n>=21 or any(m and min(m.values())<=0 for m in
                            (wall.measure(ego_box(p,shape)) for wall in turns)):
                return None
            stack.extend(((a,mid,n+1),(mid,b,n+1)))
            continue
        cells += 1
        for i,m in enumerate(test):
            if m:
                low[i] = [min(u,m[k]) for u,k in zip(low[i],('inner_m','outer_m'))]
    require(all(math.isfinite(v) for pair in low for v in pair),'未覆盖两面墙')
    return dict(cells=cells,lower_m=low)


def solve(row,car):
    shape = car['envelope_m']
    turns = arcs(row)
    a = turns[0]
    R,W = a.radius,a.width
    inside,outside = (shape[k] for k in (('left','right') if a.sign>0 else ('right','left')))
    if len(turns)==2:
        inside = outside = max(inside,outside)
    low = R+outside-math.sqrt((R+W/2)**2-shape['front']**2)
    high = W/2-inside
    result = dict(offset_interval_m=[low,high])
    if low>=high:
        return result
    for frac in (.5,.75,.25,.9,.1):
        offset = max(low,0.)+(high-max(low,0.))*frac
        for L in ((0.,) if len(turns)==1 else (2.,1.,.5,.25,.1,3.)):
            path = course(R,offset,a.sign,L)
            if not path:
                continue
            steer = math.degrees(math.atan(car['dimensions']['wheelbase_m']/path.r))
            require(steer<=car['equivalent_front_steer_limit_deg'],'转向限值')
            bounds = clearance(path,shape,turns)
            if bounds:
                result.update(offset_m=offset,radius_m=path.r,ramp_m=L,
                              straight_m=2*path.straight,length_m=path.length,peak_steer_deg=steer,**bounds)
                return result
    return result
