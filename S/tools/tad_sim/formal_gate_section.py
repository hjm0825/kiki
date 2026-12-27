"""用门洞轴向必经截面排除矩形外廓的所有朝向。只讨论固定平面和冻结整车外廓。"""
from collections import Counter
import math

from formal import require
from formal_door import inputs,measure


def reject(s,offset,yaw,body,walls,t,dt,h,dh):
    """车体几何中心位于 (s,t±dt)，相对门轴航向 h±dh。返回整格不可行的理由和严格余量。"""
    a,b = body
    radius = math.hypot(a,b)
    # 投影半径对转角的变化不超过角点半径乘角差。中心移动不超过 dt。
    y = offset+s*math.sin(yaw)+t*math.cos(yaw)
    over = abs(y)+a*abs(math.sin(yaw+h))+b*abs(math.cos(yaw+h))-3-dt-radius*dh
    if over>1.e-8:
        return 'road',over
    c,d = math.cos(h),math.sin(h)
    u,v = abs(c),abs(d)
    for label,mid,w in walls:
        z = t-mid
        # 在两个固定墙轴上用车体角点半径。在两个旋转车轴上另计中心连线投影和墙角投影的变化。
        fixed = dt+radius*dh
        turning = dt+(math.hypot(s,z)+math.hypot(.5,w))*dh
        overlap = min(.5+a*u+b*v-abs(s)-fixed,
                      w+a*v+b*u-abs(z)-fixed,
                      a+.5*u+w*v-abs(s*c+z*d)-turning,
                      b+.5*v+w*u-abs(z*c-s*d)-turning)
        if overlap>1.e-8:
            return label,overlap
    return None


def cover(s,offset,yaw,body,walls,*,limit=22):
    # 矩形绕几何中心旋转半圈回到相同占地。全闭区间，切分共享边界。
    stack = [(0.,.900001,0.,math.pi/2+1.e-8,0)]
    counts = Counter()
    lower = math.inf
    depth = 0
    while stack:
        t,dt,h,dh,n = stack.pop()
        reason = reject(s,offset,yaw,body,walls,t,dt,h,dh)
        if reason:
            label,margin = reason
            counts[label]+=1
            depth = max(depth,n)
            lower = min(lower,margin)
        elif n>=limit:
            return None
        elif dt>2*dh:
            stack.extend((t+sign*dt/2,dt/2,h,dh,n+1) for sign in (-1,1))
        else:
            stack.extend((t,dt,h+sign*dh/2,dh/2,n+1) for sign in (-1,1))
    return dict(section_m=s,excluded_cells=counts,max_depth=depth,minimum_proof_margin_m=lower)


def section(row,shape):
    p = row['params']
    entries = inputs(row)['barriers']
    measure(row,entries,shape)
    yaw,offset = math.radians(p['yaw_deg']),p['offset_m']
    require(row['clause']=='Q21.4' and abs(p['yaw_deg'])==45 and abs(offset)==1.5,'仅限偏移 1.5 米旋转 45 度')
    a,b = (shape['front']+shape['rear'])/2,(shape['left']+shape['right'])/2
    s = math.copysign(.8,offset*yaw)
    # 采用几何中心。起终点分别在截面两边，沿门轴向门内移动 0.31 米后的点一定还在车内。
    extent = math.hypot(max(shape['front'],shape['rear']),max(shape['left'],shape['right']))
    require(-40*math.cos(yaw)-offset*math.sin(yaw)+extent<s<
            40*math.cos(yaw)-offset*math.sin(yaw)-extent and min(a,b)>abs(s)-.49,
            '截面未必经过或不能由车内点限制横向范围')
    # measure 核对实体与路界相接，门轴 ±0.49 米处在墙体两端面之间。因此该车内点若在道路内且避开墙体，t 一定落入开口。
    walls = []
    for sign,entry in zip((1,-1),entries,strict=True):
        w = entry['command']['width']/2
        walls.append(('left' if sign==1 else 'right',sign*(.9+w),w))
    return cover(s,offset,yaw,(a,b),walls)
