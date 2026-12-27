"""弧形内外墙面与定曲率运动。弓高外包只用于排除，接触须有具体姿态。"""
from math import ceil,hypot,pi

from adapter.editable_world import ego_box
from first_trace import hull,sweep
from formal import require
from formal_sweep import midpoint


def sides(arc,poly,epsilon=1e-10):
    """有限扇区内径向区间覆盖墙面才算相交。整个车身在圆外不自动判擦碰。"""
    m = arc.measure(poly)
    if m is None:
        return set()
    return {side for side,other in (('inner_m','outer_m'),('outer_m','inner_m'))
            if m[side]<=epsilon and m[other]<=arc.width+epsilon}


def interval(a,b,shape,arc,depth=12):
    radius = hypot(max(shape['left'],shape['right']),max(shape['front'],shape['rear']))
    budget = 256
    def check(u,v,p,q,lo,hi,n):
        nonlocal budget
        budget -= 1
        _,error = sweep(u,v,radius)
        # 弓高在世界坐标两个方向分别扩展，先扩展再裁剪，防止漏过弧端。
        delta = error+1.e-10
        cover = hull([(x+dx,y+dy) for x,y in p+q for dx in (-delta,delta) for dy in (-delta,delta)])
        if not sides(arc,cover):
            return None
        mid = midpoint(u,v)
        points = ego_box(mid,shape)
        center = (lo+hi)/2
        for poly,fraction in ((p,lo),(points,center),(q,hi)):
            hits = sides(arc,poly,-1e-10)
            if hits:
                return dict(status='相交',sides=sorted(hits),fraction=fraction)
        if not n or budget<=0:
            return dict(status='未决',interval=[lo,hi])
        left = check(u,mid,p,points,lo,center,n-1)
        if left and left['status']=='相交':
            return left
        return check(mid,v,points,q,center,hi,n-1) or left
    return check(a,b,ego_box(a,shape),ego_box(b,shape),0.,1.,depth)


def centered(turns,shape):
    """每弯均分，最大步进 0.05 米。衔接点强制分步，转向不代表 C1 实际输入。"""
    hits,unknown = {},{}
    step = 0
    previous = turns[0].start
    for arc in turns:
        n = ceil(pi*arc.radius/2/.05)
        for i in range(1,n+1):
            current = arc.pose((pi/2)*(i/n))
            step += 1
            for j,wall in enumerate(turns):
                report = interval(previous,current,shape,wall)
                if report:
                    group = hits if report['status']=='相交' else unknown
                    group.setdefault(j+1,dict(step=step,**report))
            previous = current
    require(step>0,'无弯道步')
    return dict(steps=step,first_contact_interval=hits,first_unresolved=unknown)
