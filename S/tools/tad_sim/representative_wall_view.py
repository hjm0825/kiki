"""有限墙面的理想传感器。连续射线先求解析交集，分片仅用于栅格、点云及可见内接框。"""
from functools import lru_cache
import math

import numpy as np

from adapter.adapter_core import map_to_base,sample_polygon_perimeter
from adapter.visibility import (EPS,area,clip,paint,shadow,track_rect,unblocked,world_point)
from formal import require


def _pack(view,pose,obj,yaw,centre,length,width,parts,targets,polygons,cloud):
    x,y=world_point(centre,pose)
    require(length>0 and width>0 and all(map(math.isfinite,(x,y,length,width,yaw))), '墙面观测框无效')
    targets.append(dict(id=obj['id'],kind='static',x=x,y=y,yaw=yaw+pose.yaw,
                        length=length,width=width,height=obj['height'],speed=0.))
    for part in parts:
        polygons.append(part)
        cloud.extend((u,v,min(1.,obj['height']/2)) for u,v in sample_polygon_perimeter(part,.1))


def _taper(view,pose,objects):
    # 变宽墙的凸块各自有冻结的实体编号。沿用普通物体的有序遮挡和内接规则。
    boxes={o['id']:[map_to_base(pt,pose) for pt in o['analytic_wall']['points']] for o in objects}
    masks={k:shadow(view.origin,b) for k,b in boxes.items() if clip(b,view.bounds)}
    masks={k:m for k,m in masks.items() if unblocked([boxes[k]],k,masks)}
    data=view.empty.copy()
    for mask in masks.values():
        paint(data,view.grid,clip(view.extent,mask),-1)
    targets,polygons,cloud=[],[],[]
    for obj in objects:
        k=obj['id']
        parts=unblocked(view.inside(boxes[k]),k,masks)
        if not parts:
            continue
        for p in parts:
            paint(data,view.grid,p,100)
        yaw=obj['yaw']-pose.yaw
        _pack(view,pose,obj,yaw,*track_rect(parts,yaw),parts,targets,polygons,cloud)
    return targets,polygons,cloud,data.tobytes()


def _sector(pose,wall):
    x,y,a=wall['start']
    s=wall['sign']
    r=s*wall['radius_m']
    centre=map_to_base((x-r*math.sin(a),y+r*math.cos(a)),pose)
    u,v=math.cos(a-pose.yaw),math.sin(a-pose.yaw)
    # 局部两轴分别指向出口与入口的径向端面。
    return centre,((u,v),(s*v,-s*u)),wall['radii_m']


def _angles(view,sectors):
    """射线分界包含所有端面、切线、距离裁剪点和圆弧切片。各片归属原墙。"""
    corners=np.asarray(view.extent)
    edges=[np.arctan2(corners[:,1],corners[:,0]),np.linspace(-math.pi,math.pi,9)]
    theta=np.linspace(0.,math.pi/2,193)
    for (x,y),(u,v),radii in sectors:
        a,b=np.cos(theta),np.sin(theta)
        dx,dy=a*u[0]+b*v[0],a*u[1]+b*v[1]
        d=math.hypot(x,y)
        critical=[]
        for r in radii:
            edges.append(np.arctan2(y+r*dy,x+r*dx))
            if d>r:
                span=math.asin(r/d)
                critical.extend(math.atan2(y,x)+s*span for s in (-1,1))
            for z in (corners[:,0].min(),corners[:,0].max()):
                if abs(z-x)<r:
                    delta=math.sqrt(r*r-(z-x)**2)
                    critical.extend(math.atan2(y+s*delta,z) for s in (-1,1))
            for z in (corners[:,1].min(),corners[:,1].max()):
                if abs(z-y)<r:
                    delta=math.sqrt(r*r-(z-y)**2)
                    critical.extend(math.atan2(z,x+s*delta) for s in (-1,1))
        for i,j in (u,v):
            for p,q in zip(corners,np.roll(corners,-1,axis=0)):
                if p[0]==q[0] and abs(i)>1e-12:
                    t=(p[0]-x)/i
                elif p[1]==q[1] and abs(j)>1e-12:
                    t=(p[1]-y)/j
                else:
                    continue
                if radii[0]<=t<=radii[1]:
                    critical.append(math.atan2(y+j*t,x+i*t))
        edges.append(np.arctan2(np.sin(critical),np.cos(critical)))
    values=np.sort(np.concatenate(edges))
    values=values[np.r_[True,np.diff(values)>1.e-10]]
    values[-1]=math.pi
    return values


def _interval(sector,dx,dy,limit):
    """与两个半平面和外圆盘求交，再扣除内圆盘，仅保留射线首先击中的连续实体。"""
    (x,y),axes,(small,big)=sector
    along=x*dx+y*dy
    square=(x*dy-y*dx)**2
    root=np.sqrt(np.maximum(0.,big*big-square))
    near=np.maximum(0.,along-root)
    far=np.minimum(limit,along+root)
    for i,j in axes:
        slope=i*dx+j*dy
        offset=i*x+j*y
        parallel=np.abs(slope)<1.e-14
        t=offset/np.where(parallel,1.,slope)
        near=np.where((slope>0)&~parallel,np.maximum(near,t),near)
        far=np.where((slope<0)&~parallel,np.minimum(far,t),far)
        if offset>0:
            far[parallel]=-1.
    hollow=square<small**2
    root=np.sqrt(np.maximum(0.,small**2-square))
    # 靠近一侧的内弧端点命中时，不能透过实体观察本墙的另一段。
    before=near<along-root
    far=np.where(hollow&before,np.minimum(far,along-root),far)
    near=np.where(hollow&~before,np.maximum(near,along+root),near)
    return near,far


def _slices(view,sectors):
    cuts=_angles(view,sectors)
    a,b=cuts[:-1],cuts[1:]
    rays=np.stack([a+1e-12,b-1e-12,(a+b)*.5],axis=1)
    dx,dy=np.cos(rays),np.sin(rays)
    limit=np.full_like(dx,np.inf)
    for u,v,w in view.bounds:
        slope=u*dx+v*dy
        limit=np.minimum(limit,w/np.where(slope<0,-slope,1e-20))
    owner=np.full(len(a),-1,dtype=np.int16)
    front=limit.copy()
    back=limit.copy()
    for j,sector in enumerate(sectors):
        near,far=_interval(sector,dx,dy,limit)
        hit=(far[:,2]>near[:,2]+EPS)&(near[:,2]<front[:,2])
        owner[hit]=j
        front[hit]=near[hit]
        back[hit]=far[hit]
    # 在相切的精确方向上两根可能因舍入重合。零宽端部不允许负厚度。
    p=np.minimum(front[:,:2],limit[:,:2])
    q=np.maximum(p,back[:,:2])
    direction=np.stack([dx[:,:2],dy[:,:2]],axis=2)
    left,right=(p[:,:,None]*direction),(q[:,:,None]*direction)
    quads=np.stack((left[:,0],right[:,0],right[:,1],left[:,1]),axis=1)
    return cuts,owner,quads


@lru_cache(maxsize=2)
def _centres(resolution,width,height,x0,y0):
    x,y=np.meshgrid(x0+(np.arange(width)+.5)*resolution,y0+(np.arange(height)+.5)*resolution)
    angles=np.arctan2(y.ravel(),x.ravel())
    order=np.argsort(angles)
    return order,angles[order],x.ravel()[order],y.ravel()[order]


def _shadows(view,cuts,owner,quads,data):
    """中心线遮挡。内缘与外缘间的格子随后按正面积相交覆盖为占用。"""
    cfg=view.grid
    order,angles,x,y=_centres(cfg.resolution,cfg.width,cfg.height,cfg.origin_x,cfg.origin_y)
    count=np.diff(np.searchsorted(angles,cuts))
    index=np.repeat(np.arange(len(owner)),count)
    u,v=quads[:,0].T
    s,t=quads[:,3].T
    # 向右的有向边为近侧弦的外部半平面。
    a,b=t-v,u-s
    blocked=(owner[index]>=0)&(a[index]*x+b[index]*y>=(a*u+b*v)[index])
    data.ravel()[order[blocked]]=-1


def _occupied(q,cfg,data):
    """按每片的实际相交行批量执行 visibility.paint 的正面积覆盖规则。"""
    if not len(q):
        return
    cells=(q-np.array([cfg.origin_x,cfg.origin_y]))/cfg.resolution
    rounded=np.rint(cells)
    cells=np.where(np.abs(cells-rounded)*cfg.resolution<1.e-8,rounded,cells)
    lo=np.maximum(0,np.floor(cells[:,:,1].min(axis=1)+EPS).astype(int))
    hi=np.minimum(cfg.height,np.ceil(cells[:,:,1].max(axis=1)-EPS).astype(int))
    sizes=np.maximum(0,hi-lo)
    idx=np.repeat(np.arange(len(sizes)),sizes)
    rows=np.arange(len(idx))+(lo-sizes.cumsum()+sizes)[idx]
    left=np.full(len(idx),np.inf)
    right=-left
    for j in range(4):
        x,y=cells[:,j-1].T
        u,v=cells[:,j].T
        low=np.minimum(y,v)[idx]
        high=np.maximum(y,v)[idx]
        slope=((u-x)/np.where(v!=y,v-y,1.))[idx]
        valid=(rows+1>=low)&(rows<=high)&(low!=high)
        for bound in (np.maximum(rows,low),np.minimum(rows+1,high)):
            edge=x[idx]+(bound-y[idx])*slope
            np.minimum(left,edge,out=left,where=valid)
            np.maximum(right,edge,out=right,where=valid)
    start=np.clip(np.floor(left+EPS),0,cfg.width).astype(int)
    stop=np.clip(np.ceil(right-EPS),0,cfg.width).astype(int)
    lengths=np.maximum(0,stop-start)
    offsets=rows*cfg.width+start-lengths.cumsum()+lengths
    active=np.repeat(offsets,lengths)
    data.ravel()[active+np.arange(len(active))]=100


def _contiguous(q):
    """跨实体或径向跳变必须断开，网格的内部接缝不进入点云。"""
    gap=np.max(np.abs(q[:-1,[3,2]]-q[1:,[0,1]]),axis=(1,2))
    for run in np.split(q,np.flatnonzero(gap>1.e-4)+1):
        yield run


def _core(q):
    """从可见带中取凸内核。以极角为界缩小带宽，保证内接框不会越过近、远边。"""
    near=np.concatenate((q[:,0],q[-1:,3]))
    far=np.concatenate((q[:,1],q[-1:,2]))
    middle=(near+far)*.5
    delta=middle[-1]-middle[0]
    normal=np.array([delta[1],-delta[0]])
    size=math.hypot(*normal)
    if size>EPS:
        normal/=size
        if normal@middle[0]<0:
            normal=-normal
        # 四边形两条边是径向线段，另外两条是平行支撑线。
        a,b=(near@normal).max(),(far@normal).min()
        rays=middle[[0,-1]]
        projections=rays@normal
        if b-a>EPS and projections.min()>EPS and a>=0:
            rays=rays/projections[:,None]
            pad=min(.0001,(b-a)*.05)
            lo,hi=a+pad,b-pad
            candidate=[lo*rays[0],hi*rays[0],hi*rays[1],lo*rays[1]]
            if area(candidate)>EPS:
                yield candidate
                return
    if len(q)>1:
        half=len(q)//2
        yield from _core(q[:half])
        yield from _core(q[half:])
    elif area(q[0])>EPS:
        yield list(q[0])


def _curves(view,pose,objects):
    sectors=[_sector(pose,o['analytic_wall']) for o in objects]
    cuts,owner,q=_slices(view,sectors)
    visible=[j for j in range(len(objects)) if np.any(owner==j)]
    # 隐藏面不能影响已见框的分片、采样顺序和线束数。
    if len(visible)<len(objects) and visible:
        objects=[objects[j] for j in visible]
        cuts,owner,q=_slices(view,[sectors[j] for j in visible])
    data=view.empty.copy()
    if not visible:
        return [],[],[],data.tobytes()
    _shadows(view,cuts,owner,q,data)
    _occupied(q[owner>=0],view.grid,data)
    targets,polygons,cloud=[],[],[]
    for j,obj in enumerate(objects):
        parts=[]
        best=None
        for run in _contiguous(q[owner==j]):
            boundary=np.concatenate((run[:,0],run[-1:,[3,2]].reshape(2,2),run[::-1,1]))
            if area(boundary)<=EPS:
                continue
            parts.append(boundary.tolist())
            for candidate in _core(run):
                if best is None or area(candidate)>area(best):
                    best=candidate
        if best is None:
            continue
        # 框的航向取自当前可见凸片，禁止泄漏未见的墙体中心或全长。
        axis=best[2]-best[1]
        yaw=math.atan2(axis[1],axis[0])
        _pack(view,pose,obj,yaw,*track_rect([best],yaw),parts,targets,polygons,cloud)
    return targets,polygons,cloud,data.tobytes()


def observe(view,pose,traffic,perturb):
    require(view.opaque and view.origin==(0.,0.) and len(view.bounds)==4 and not view.exclusions and
            not perturb and len({o['id'] for o in traffic})==len(traffic) and
            all(o.get('analytic_wall') and o['source']=='S' and o['kind']=='static' and o['speed']==0.
                for o in traffic),'解析墙要求无扰动、无遮挡例外且无混合对象')
    kinds={o['analytic_wall']['kind'] for o in traffic}
    require(kinds in ({'polygon'},{'sector'}),'解析墙类型或混合场景')
    return (_taper if kinds=={'polygon'} else _curves)(view,pose,traffic)
