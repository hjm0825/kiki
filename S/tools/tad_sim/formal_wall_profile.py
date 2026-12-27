"""离线复核 Q21.8 同一墙面的凸分块。不注册对象、不改变通用碰撞规则或 SDK。"""
import hashlib
import math

from adapter.adapter_core import (convex_polygons_distance, map_to_base,
                                  oriented_box_corners, sample_polygon_perimeter)
from adapter.visibility import (EPS, area, clip, line, paint, shadow, track_rect,
                                unblocked, value)
from formal import require
from formal_sweep import examine
from formal_taper import pieces, profile


def positive(poly):
    return [line(poly[i-1],point) for i,point in enumerate(poly)]


def contained(poly,pt):
    return all(value(edge,pt)>=-1.e-8 for edge in positive(poly))


def partition(row, walls):
    """局部米制坐标。初始几何必须逐块匹配冻结断面，拼接处只共享边。"""
    sections = profile(row)
    require(set(walls)=={'left','right'},'两侧墙体')
    parts = {}
    for side,sign in (('left',1),('right',-1)):
        require(len(walls[side])==len(sections),'墙体分段不完整')
        prior = None
        for i,(part,(a,b,u,v)) in enumerate(zip(walls[side],sections)):
            require(len(part)==4 and [tuple(p) for p in part]==[(a,sign*u),(b,sign*v),(b,sign*3.),(a,sign*3.)],
                    '变宽墙面与冻结断面不符')
            poly = list(part) if sign>0 else list(reversed(part))
            require(all(contained(poly,p) for p in poly) and
                    math.isclose(area(poly),(b-a)*(3.-(u+v)/2),abs_tol=1.e-8),'凸墙分块或面积')
            if prior is not None:
                require(convex_polygons_distance(prior,poly)==0. and not clip(poly,positive(prior)),
                        '相邻块必须共享端面且无内部重叠')
            for (other,j),before in parts.items():
                if other!=side or i!=j+1:
                    require(convex_polygons_distance(before,poly)>0.,'异侧或非相邻墙体冲突')
            parts[(side,i)] = poly
            prior = poly
    return parts


def blocks(row):
    return partition(row,pieces(row))


def margins(parts, polygon):
    """对任意外部实体均逐凸块求距，接触即为零。"""
    return {side:min(convex_polygons_distance(polygon,p) for (key,_),p in parts.items() if key==side)
            for side in ('left','right')}


def sweep(parts,start,end,shape):
    radius = math.hypot(max(shape['front'],shape['rear']),max(shape['left'],shape['right']))
    result = {}
    for (side,i),part in parts.items():
        lower,collision,unknown = examine(start,end,shape,radius,obstacle=part)
        record = result.setdefault(side,dict(lower_m=lower,contacts=[],unresolved=[]))
        record['lower_m'] = min(record['lower_m'],lower)
        if collision is not None:
            record['contacts'].append(dict(part=i,fraction=collision))
        if unknown:
            record['unresolved'].append(i)
    return result


def scan(parts, view, pose):
    """按真实凸块裁切视域、遮挡、栅格与点云。用既有矩形拟合规则测量对象框信息损失。"""
    require(view.opaque and not view.debug,'诊断须保留物理遮挡')
    local = {key:[map_to_base(p,pose) for p in part] for key,part in parts.items()}
    masks = {k:shadow(view.origin,p) for k,p in local.items() if clip(p,view.bounds[:4])}
    masks = {k:m for k,m in masks.items() if unblocked([local[k]],k,masks)}
    data = view.empty.copy()
    for m in masks.values():
        paint(data,view.grid,clip(view.extent,m),-1)
    seen,cloud = [],[]
    for key,poly in local.items():
        spans = unblocked(view.inside(poly),key,masks)
        if not spans:
            continue
        # 侧墙内缘按纵向递增求方向，右墙已调整顶点环绕方向。
        a,b = (poly[0],poly[1]) if key[0]=='left' else (poly[-1],poly[-2])
        yaw = math.atan2(b[1]-a[1],b[0]-a[0])
        center,length,girth = track_rect(spans,yaw)
        fitted = oriented_box_corners(*center,yaw,length/2,girth/2)
        actual = max(spans,key=area)
        require(all(contained(actual,p) and contained(poly,p) for p in fitted),
                '可见框越过真实墙面或可见边界')
        visible = sum(map(area,spans))
        require(EPS<visible and 0.<length*girth<=visible+1.e-8,'观察框面积或可见面积')
        for patch in spans:
            paint(data,view.grid,patch,100)
            points = sample_polygon_perimeter(patch,.1)
            require(all(contained(poly,p) and contained(patch,p) for p in points),'点云泄漏')
            cloud.extend(points)
        seen.append(dict(side=key[0],part=key[1],area_m2=visible,box_area_m2=length*girth,
                         fraction=length*girth/visible,fragments=len(spans)))
    raw = data.tobytes()
    return dict(visible=seen,occupied=raw.count(100),unknown=raw.count(255),cloud_points=len(cloud),
                grid_sha256=hashlib.sha256(raw).hexdigest())
