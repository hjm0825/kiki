"""Q21.1–5 的前进参考路线。仅检验几何与转向角，不推断算法义务或整车动力学。"""
import math

from adapter.adapter_core import Pose2D,convex_polygons_distance
from adapter.editable_world import box,ego_box
from formal import require
from formal_passage import Passage,inputs
from formal_sweep import examine

BOUNDS = (150.,250.,367.,373.)
START = Pose2D(160.,370.,0.)
GOAL = Pose2D(240.,370.,0.)


def advance(p,length,angle):
    mid = p.yaw+angle/2
    chord = length*math.sin(angle/2)/(angle/2) if angle else length
    return Pose2D(p.x+chord*math.cos(mid),p.y+chord*math.sin(mid),p.yaw+angle)


def shift(dx,dy):
    # 两个等半径反向圆弧。每段的弦沿起终点连线，末航向回到道路方向。
    require(dx>0,'换位空间')
    if not dy:
        return [(dx,0.)]
    a = 2*math.atan2(dy,dx)
    length = math.hypot(dx,dy)/2*a/(2*math.sin(a/2))
    return [(length,a),(length,-a)]


def segments(offset,heading,before,after,radius,lateral):
    c,s = math.cos(heading),math.sin(heading)
    anchor = Pose2D(200.-lateral*s,370.+offset+lateral*c,heading)
    arc = radius*abs(heading)
    a = advance(advance(anchor,-before,0.),-arc,-heading)
    b = advance(advance(anchor,after,0.),arc,-heading)
    require(190.<a.x<=b.x<210.,'门洞附近曲线范围')
    return [*shift(30.,a.y-370.),(a.x-190.,0.),(arc,heading),(before+after,0.),
            (arc,-heading),(210.-b.x,0.),*shift(30.,370.-b.y)]


def poses(path,rmin):
    p = START
    yield p
    for length,angle in path:
        require(math.isfinite(length) and math.isfinite(angle) and length>=rmin*abs(angle),
                '后退或转向超限')
        steps = max(1,math.ceil(length/.074),math.ceil(abs(angle)/.05))
        for i in range(1,steps+1):
            q = advance(p,length*i/steps,angle*i/steps)
            yield q
        p = q
    require(math.dist((p.x,p.y,p.yaw),(GOAL.x,GOAL.y,GOAL.yaw))<1e-8,'参考终点错误')


def clear_at(p,shape,walls):
    poly = ego_box(p,shape)
    return all(367<y<373 for _,y in poly) and all(convex_polygons_distance(poly,w)>1e-7 for w in walls)


def certify(path,rmin,shape,walls):
    radius = math.hypot(max(shape['front'],shape['rear']),max(shape['left'],shape['right']))
    it = poses(path,rmin)
    last = next(it)
    lower = [math.inf]*3
    require(len(walls)==2,'两侧墙体')
    for n,p in enumerate(it,1):
        for j,w in enumerate([*walls,None]):
            if w is not None:
                # 轴对齐包围区间足以排除远处的墙，后轴 x 在本段单调前进。
                require(abs(last.yaw)<1.5 and abs(p.yaw)<1.5 and last.x<=p.x,'前进方向')
                gap = max(min(x for x,_ in w)-p.x,last.x-max(x for x,_ in w))-radius
                if gap>1.:
                    lower[j] = min(lower[j],gap)
                    continue
            bound,hit,unknown = examine(last,p,shape,radius,obstacle=w,bounds=None if w else BOUNDS)
            if hit is not None or unknown or bound<=1e-8:
                return None
            lower[j] = min(lower[j],bound)
        last = p
    return dict(intervals=n,lower_m=dict(left=lower[0],right=lower[1],road=lower[2]),
                length_m=sum(v[0] for v in path),segments=path)


def candidates(p,rmin,shape,walls):
    yield [(80.,0.)]
    offset = p.get('offset_m',0.)
    yaw = p.get('yaw_deg',0.)
    if not offset and not yaw:
        return
    sign = 1 if yaw>=0 else -1
    for deg in range(0,int(abs(yaw))+1,2):
        h = math.radians(sign*deg)
        c,s = math.cos(h),math.sin(h)
        for lateral in (0.,-.05,.05,-.1,.1):
            center = Pose2D(200.-lateral*s,370.+offset+lateral*c,h)
            if not clear_at(center,shape,walls):
                continue
            for before,after in [(1.8,1.4),(1.1,.6),(.6,.3),(.3,0.),(0.,0.),(1.8,0.),(0.,1.4)]:
                path = segments(offset,h,before,after,rmin+.01,lateral)
                a = START
                valid = True
                for length,angle in path:
                    if length and not clear_at(advance(a,length/2,angle/2),shape,walls):
                        valid = False
                        break
                    a = advance(a,length,angle)
                    if not clear_at(a,shape,walls):
                        valid = False
                        break
                if valid:
                    yield path
                if not h:
                    break


def solve(row,car):
    shape = car['envelope_m']
    rmin = car['dimensions']['wheelbase_m']/math.tan(math.radians(car['equivalent_front_steer_limit_deg']))
    entries = inputs(row)['barriers']
    gate = Passage(row,entries,shape)
    walls = [box(e['command']) for e in entries]
    p = row['params']
    diameter = min(shape['front']+shape['rear'],shape['left']+shape['right'])
    if p['width_m']<diameter and not gate.axis.yaw:
        # 对贯通两侧路界的正置墙，在墙体中截面上取内切圆圆心的必经点。
        mid = gate.axis.x+gate.depth/2
        require(all(min(x for x,_ in w)<mid<max(x for x,_ in w) for w in walls)
                and max(y for _,y in walls[0])>=373. and min(y for _,y in walls[1])<=367.
                and math.isclose(min(y for _,y in walls[0])-max(y for _,y in walls[1]),p['width_m'])
                and START.x+shape['front']<mid<GOAL.x-shape['rear'],'未形成贯穿路界的必经截面')
        return dict(status='截面不足',diameter_m=diameter,shortfall_m=diameter-p['width_m'],section_x=mid)
    for path in candidates(p,rmin,shape,walls):
        result = certify(path,rmin,shape,walls)
        if result:
            return dict(status='参考路线',minimum_radius_m=rmin,**result)
    return dict(status='未找到参考路线')
