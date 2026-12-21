"""按实录相邻位姿复核定曲率车身扫掠。下界只用于排除碰撞，不把近似包络当作接触。"""
import math
from types import SimpleNamespace

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import ego_box
from first_trace import hull, sweep


def midpoint(a,b):
    turn=math.remainder(b.yaw-a.yaw,math.tau)
    k=math.tan(turn/4)/2
    return SimpleNamespace(x=(a.x+b.x)/2+(b.y-a.y)*k,
                           y=(a.y+b.y)/2-(b.x-a.x)*k,yaw=a.yaw+turn/2)


def examine(a,b,shape,radius,*,obstacle=None,bounds=None):
    """返回经验证的违规采样分数，或已证实安全的下界。无结论时显式保留不确定。"""
    if (obstacle is None)==(bounds is None):
        raise ValueError('须指定唯一的对象或路界')
    def margin(poly):
        if obstacle is not None:
            return convex_polygons_distance(poly,obstacle)
        x0,x1,y0,y1=bounds
        return min(min(x-x0,x1-x,y-y0,y1-y) for x,y in poly)
    def unsafe(n):
        return n<=0 if obstacle is not None else n<0
    budget=256
    def inspect(u,v,p,q,lo,hi,depth):
        nonlocal budget
        budget-=1
        _,error=sweep(u,v,radius)
        lower=margin(hull([*p,*q]))-error
        if not unsafe(lower):
            return lower,None,False
        if unsafe(margin(p)):
            return lower,lo,False
        if unsafe(margin(q)):
            return lower,hi,False
        if depth>=18 or budget<=0:
            return lower,None,True
        mid=midpoint(u,v)
        points=ego_box(mid,shape)
        h=(lo+hi)/2
        if unsafe(margin(points)):
            return lower,h,False
        left=inspect(u,mid,p,points,lo,h,depth+1)
        if left[1] is not None:
            return lower,left[1],False
        right=inspect(mid,v,points,q,h,hi,depth+1)
        if right[1] is not None:
            return lower,right[1],False
        return min(left[0],right[0]),None,left[2] or right[2]
    return inspect(a,b,ego_box(a,shape),ego_box(b,shape),0.,1.,0)
