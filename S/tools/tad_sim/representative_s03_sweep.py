"""按相邻两帧的实测后轴姿态和脚本车分段运动重建闭区间，区分接触和未决。"""
from math import cos, hypot, pi, radians, remainder, sin, tan

from adapter.adapter_core import Pose2D, convex_polygons_distance, map_to_base, _point_segment_distance
from adapter.script_actor import overlap_time
from adapter.editable_world import box, ego_box
from adapter.visibility import cut
from first_trace import hull, sweep
from formal import require
from formal_sweep import midpoint
import representative_s03_geometry as geo


def road_margin(turns, poly):
    """裁剪到直线、单弯或 S 弯对应分区，内部接缝不当作道路边界。"""
    if not turns:
        return min(min(x-150.,250.-x,y-367.,373.-y) for x,y in poly)
    margins = []
    def straight(part, axis, start, end, lo, hi):
        for pt in part:
            margins.append(min(pt[axis]-start,end-pt[axis] if end else float('inf'),
                               pt[1-axis]-lo,hi-pt[1-axis]))
    def bend(part, a):
        if not part:
            return
        uv = [(u,a.radius-a.sign*v) for u,v in (map_to_base(q,a.start) for q in part)]
        near = min(_point_segment_distance((0.,0.),uv[i-1],p) for i,p in enumerate(uv))
        far = max(hypot(*p) for p in uv)
        margins.append(min(near-5.,11.-far))
    top = cut(poly,(0.,1.,-362.))
    lower = cut(poly,(0.,-1.,362.))
    straight(cut(top,(-1.,0.,190.)),0,150.,None,367.,373.)
    bend(cut(top,(1.,0.,-190.)),turns[0])
    if len(turns) == 1:
        straight(lower,1,347.,None,195.,201.)
    else:
        bend(cut(lower,(-1.,0.,206.)),turns[1])
        for x,y in cut(lower,(1.,0.,-206.)):
            margins.append(min(221.-x,y-351.,357.-y))
    require(margins, '未取得整车路界')
    return min(margins)


def static(a,b,shape,measure,*,boundary=False):
    """按定曲率弓高保守外扩。只有明确姿态上的越界或相交才返回命中。"""
    radius = hypot(max(shape['front'],shape['rear']),max(shape['left'],shape['right']))
    budget = 256
    def safe(d):
        return d>=0 if boundary else d>0
    def inspect(p,q,u,v,lo,hi,depth):
        nonlocal budget
        budget -= 1
        _,err = sweep(p,q,radius)
        lower = measure(hull(u+v))-err
        if safe(lower):
            return lower,None,False
        if not safe(measure(u)):
            return lower,lo,False
        if not safe(measure(v)):
            return lower,hi,False
        if depth>=16 or budget<=0:
            return lower,None,True
        mid = midpoint(p,q)
        body = ego_box(mid,shape)
        frac = (lo+hi)/2
        if not safe(measure(body)):
            return lower,frac,False
        left = inspect(p,mid,u,body,lo,frac,depth+1)
        if left[1] is not None:
            return lower,left[1],False
        right = inspect(mid,q,body,v,frac,hi,depth+1)
        return min(left[0],right[0]),right[1],(left[2] or right[2]) and right[1] is None
    return inspect(a,b,ego_box(a,shape),ego_box(b,shape),0.,1.,0)


def motion(car, a, b, command):
    """独立复算匀加速度到达限速或零速的实际时间，保留两帧间位置函数。"""
    k = car['kinematics']
    shape = car['envelope_m']
    require(0<=command['brake']<=1 and 0<=command['throttle']<=1 and -1<=command['steer']<=1
            and 0<=a.speed<=k['maximum_speed_mps'] and 0<=b.speed<=k['maximum_speed_mps'],
            '主车控制量或实速超出模型范围')
    acc = (-command['brake']*k['brake_deceleration_mps2'] if command['brake']>0 else
           command['throttle']*k['drive_acceleration_mps2'] if command['throttle']>0 else
           -k['coasting_deceleration_mps2'])
    curvature = -tan(command['steer']*radians(car['equivalent_front_steer_limit_deg']))/car['dimensions']['wheelbase_m']
    top = k['maximum_speed_mps']
    last = max(0.,min(top,a.speed+.05*acc))
    # 近匀速时两帧速度相减会丢失有效位，直接计算抵达物理边界所需的时间。
    ramp = min(.05,(top-a.speed)/acc if acc>0 else -a.speed/acc if acc<0 else .05)
    require(abs(last-b.speed)<1e-8 and -.000001<=ramp<=.050001,'控制与实测速度不符')
    def at(fraction):
        t = fraction*.05
        tau = min(ramp,t)
        ds = a.speed*tau+acc*tau*tau/2 + last*(t-tau)
        half = ds*curvature/2
        chord = ds*sin(half)/half if abs(half)>1e-10 else ds
        return Pose2D(a.x+chord*cos(a.yaw+half),a.y+chord*sin(a.yaw+half),a.yaw+2*half)
    end = at(1.)
    require(hypot(end.x-b.x,end.y-b.y)<1e-8 and abs(remainder(end.yaw-b.yaw,2*pi))<1e-8,
            '控制与实测姿态不符')
    radius = hypot(max(shape['front'],shape['rear']),max(shape['left'],shape['right']))
    return at, .05*max(a.speed,b.speed)*(1.+radius*abs(curvature))


def dynamic(car, a,b,command, actor,legs):
    """脚本车每个匀速段单独处理。用角点最大速度界排除，允许精确到点后静止。"""
    pose,travel = motion(car,a,b,command)
    require(legs and legs[0][0]==0. and legs[-1][1]==1. and
            all(abs(r[1]-s[0])<1e-10 for r,s in zip(legs,legs[1:])), '脚本运动缺段')
    lowest = float('inf')
    unresolved = False
    prior_yaw = actor['yaw']
    for start,stop,x,y,yaw,vx,vy in legs:
        require(0<=start<=stop<=1., '脚本分段时刻')
        if abs(remainder(yaw-prior_yaw,2*pi)) > 1e-8:
            # 折点处脚本切换航向。两姿态凸包与旋转弓高不足以证明安全时，记录未决。
            gap = turn_margin(actor,x,y,prior_yaw,yaw,ego_box(pose(start),car['envelope_m']))
            unresolved |= gap<=0.
            lowest = min(lowest,gap)
        prior_yaw = yaw
        budget = 300
        bound = travel+hypot(vx,vy)
        def distance(t):
            subject = ego_box(pose(t),car['envelope_m'])
            other = box(dict(actor,x=x+(t-start)*vx,y=y+(t-start)*vy,yaw=yaw))
            return convex_polygons_distance(subject,other)
        stack = [(start,stop)]
        while stack:
            lo,hi = stack.pop()
            mid = (lo+hi)/2
            gap = distance(mid)
            lower = gap-bound*(hi-lo)/2
            if lower>0.:
                lowest = min(lowest,lower)
                continue
            for f in (lo,mid,hi):
                if distance(f)==0:
                    return 0.,f,False
            budget -= 1
            if budget<=0 or hi-lo<1e-6:
                unresolved = True
                lowest = min(lowest,lower)
            else:
                stack.extend(((mid,hi),(lo,mid)))
    return lowest,None,unresolved


def turn_margin(actor,x,y,previous,yaw,polygon):
    radius = hypot(actor['length'],actor['width'])/2
    a = box(dict(actor,x=x,y=y,yaw=previous))
    b = box(dict(actor,x=x,y=y,yaw=yaw))
    return convex_polygons_distance(hull(a+b),polygon)-radius*(1.-cos(remainder(yaw-previous,2*pi)/2))


def actor_boundary(actor,legs):
    """脚本参与者只出现在直道。平移按端点极值，折点转向按两姿态之间的角点弓高。"""
    require(legs,'缺少脚本分段')
    radius = hypot(actor['length'],actor['width'])/2
    previous = actor['yaw']
    lowest = float('inf')
    uncertain = False
    for start,stop,x,y,yaw,vx,vy in legs:
        a = box(dict(actor,x=x,y=y,yaw=yaw))
        b = box(dict(actor,x=x+(stop-start)*vx,y=y+(stop-start)*vy,yaw=yaw))
        old = box(dict(actor,x=x,y=y,yaw=previous))
        margin = road_margin([],old+a)
        for poly,at in ((old,start),(a,start),(b,stop)):
            gap = road_margin([],poly)
            lowest = min(lowest,gap)
            if gap<0:
                return lowest,at,False
        margin -= radius*(1.-cos(remainder(yaw-previous,2*pi)/2))
        lowest = min(lowest,margin)
        uncertain |= margin<0.
        previous = yaw
    return lowest,None,uncertain


def actor_wall(actor,legs,wall):
    """定航向平移取两端凸包即为真实占用。碰撞时另求相交分数。"""
    target = box(wall)
    other = (0.,1.,wall['x'],wall['y'],wall['yaw'],0.,0.)
    previous = actor['yaw']
    lowest = float('inf')
    uncertain = False
    for leg in legs:
        start,stop,x,y,yaw,vx,vy = leg
        if abs(remainder(yaw-previous,2*pi)) > 1e-8:
            gap = turn_margin(actor,x,y,previous,yaw,target)
            uncertain |= gap<=0.
            lowest = min(lowest,gap)
        previous = yaw
        at = overlap_time(actor,wall,leg,other)
        if at is not None:
            return 0.,at,False
        a = box(dict(actor,x=x,y=y,yaw=yaw))
        b = box(dict(actor,x=x+(stop-start)*vx,y=y+(stop-start)*vy,yaw=yaw))
        gap = convex_polygons_distance(hull(a+b),target)
        uncertain |= gap<=0.
        lowest = min(lowest,gap)
    return lowest,None,uncertain


class Sweep:
    def __init__(self,row,car):
        self.car,self.shape = car,car['envelope_m']
        self.turns = geo.turns(row) if row['clause'] in geo.CURVES else []
        self.walls = geo.walls(row)
        self.minimum,self.contacts,self.unknown = {},{},[]
        self.previous = None
        self.frames = 0

    def step(self,t,p,command,before,current,legs):
        require(t==50*self.frames,'扫掠帧时序')
        a = self.previous or p
        if self.previous:
            motion(self.car,a,p,command)
        def check(key,item):
            lower,fraction,unknown = item
            if key not in self.minimum or lower<self.minimum[key]['lower_m']:
                self.minimum[key] = dict(ms=t,lower_m=lower)
            if fraction is not None:
                self.contacts.setdefault(key,dict(ms=t,interval_start=max(0,t-50),fraction=fraction))
            if unknown:
                self.unknown.append(dict(ms=t,key=key))
        check('boundary',static(a,p,self.shape,lambda poly: road_margin(self.turns,poly),boundary=True))
        for wall in self.walls:
            check('wall_'+str(wall['id']),static(a,p,self.shape,lambda poly:geo.clearance(wall,poly)))
        for oid,obj in before.items():
            if obj['kind']=='static':
                fixed = box(obj)
                item = static(a,p,self.shape,lambda poly:convex_polygons_distance(poly,fixed))
            else:
                item = dynamic(self.car,a,p,command,obj,legs)
                check(f'actor_{oid}_boundary',actor_boundary(obj,legs))
                for key,wall in before.items():
                    if wall['kind']=='static':
                        check(f'actor_{oid}_wall_{key}',actor_wall(obj,legs,wall))
            check('object_'+str(oid),item)
        # 本帧新增实体没有上一步轨迹。撤销前的实体仍在上面的检查范围内。
        for oid in current.keys()-before.keys():
            gap = convex_polygons_distance(ego_box(p,self.shape),box(current[oid]))
            check('object_'+str(oid),(gap,1. if not gap else None,False))
            if current[oid]['kind']!='static':
                margin = road_margin([],box(current[oid]))
                check(f'actor_{oid}_boundary',(margin,1. if margin<0 else None,False))
                for key,wall in current.items():
                    if wall['kind']=='static':
                        gap = convex_polygons_distance(box(current[oid]),box(wall))
                        check(f'actor_{oid}_wall_{key}',(gap,1. if not gap else None,False))
        self.frames += 1
        self.previous = p

    def result(self):
        require(self.frames>0,'缺少扫掠帧')
        return dict(frames=self.frames,intervals=self.frames-1,minimum=self.minimum,
                    contacts=self.contacts,unresolved=self.unknown)
