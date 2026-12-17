"""Full-footprint checks. All planar clips are relative to the rear axle in metres."""
from math import dist, hypot, isfinite, remainder, tau
from types import SimpleNamespace

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import box,ego_box
from site_map import bounds


def footprint(pose,shape):
    x,y,yaw=pose
    return ego_box(SimpleNamespace(x=x,y=y,yaw=yaw),shape)


def cross(a,b,p):
    return (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])


def area(poly):
    return abs(sum(cross(poly[0],a,b) for a,b in zip(poly[1:],poly[2:])))/2 if len(poly)>2 else 0.


def subtract(poly,road):
    # Each exterior half-plane keeps the portion not removed by earlier clips.
    # The final interior is covered. Retain disjoint pieces, including small holes.
    for a,b in zip(road,road[1:]+road[:1]):
        inside,outside=[],[]
        p=poly[-1]
        h=cross(a,b,p)
        for q in poly:
            g=cross(a,b,q)
            if (g<0)!=(h<0):
                t=h/(h-g)
                cut=(p[0]+t*(q[0]-p[0]),p[1]+t*(q[1]-p[1]))
                inside.append(cut)
                outside.append(cut)
            (outside if g<0 else inside).append(q)
            p,h=q,g
        if area(outside)>1e-14:
            yield outside
        if len(inside)<3:
            break
        poly=inside


def uncovered(poly,roads):
    pieces=[poly]
    for road in roads:
        pieces=[part for p in pieces for part in subtract(p,road)]
        if not pieces:
            break
    return sum(map(area,pieces))


def nearby(site,x,y,radius):
    # road_pose builds the same segment index used for planner-coordinate projection.
    site.road_pose(x,y)
    if not hasattr(site,'source'):
        for key,ax,ay,dx,dy,length,w in site._segments:
            s=(x-ax)*dx+(y-ay)*dy
            d=(y-ay)*dx-(x-ax)*dy
            if -radius<=s<=length+radius and abs(d)<=w+radius:
                yield (None,key,ax,ay,dx,dy,length,w,w,w,w)
        return
    relevant=[]
    levels=set()
    for key,ax,ay,dx,dy,length,at,total in site._segments:
        if key in site.audit['issues']:
            continue
        s=(x-ax)*dx+(y-ay)*dy
        if not -radius<=s<=length+radius:
            continue
        ref=site.source.references[key]
        stations=ref['width']['stations']
        d=(y-ay)*dx-(x-ax)*dy
        if abs(d)>radius+max(max(l,r) for _,l,r in stations):
            continue
        level=ref['level']
        if 0<=s<=length:
            l,r=bounds(stations,min(1.,(at+s)/total))
            if -r<=d<=l:
                levels.add(level)
        cuts=[0.,*(f*total-at for f,_,_ in stations if at<f*total<at+length),length]
        for a,b in zip(cuts,cuts[1:]):
            l,r=bounds(stations,min(1.,(at+a)/total))
            u,v=bounds(stations,min(1.,(at+b)/total))
            relevant.append((level,key,ax+a*dx,ay+a*dy,dx,dy,b-a,l,r,u,v))
    if len(levels)>1:
        raise ValueError('起点对应多个路层，请明确所在路面')
    for segment in relevant:
        if segment[0] in levels:
            yield segment


def triangles(site,pose,radius):
    x,y,_=pose
    previous=None
    for _,key,ax,ay,dx,dy,length,l,r,u,v in nearby(site,x,y,radius):
        a,b=ax-x,ay-y
        c,d=a+length*dx,b+length*dy
        start=[(a+dy*r,b-dx*r),(a-dy*l,b+dx*l)]
        end=[(c+dy*v,d-dx*v),(c-dy*u,d+dx*u)]
        yield [start[0],end[0],end[1],start[1]]
        # Join adjacent samples of the *same* curved reference. Never bridge a road gap.
        if previous and key is not None and key==previous[0] and dist(previous[1],(a,b))<1e-8:
            for p,q in zip(previous[2],start):
                if cross((a,b),p,q)<0:
                    p,q=q,p
                if cross((a,b),p,q)>1e-14:
                    yield [(a,b),p,q]
        previous=(key,(c,d),end)


def initial_barriers(snapshot):
    return [e['command'] for e in snapshot.get('barriers',())
            if e['at_ms']==0 and e['command']['op']=='add']


def check_actors(corners,actors):
    for actor in actors:
        if convex_polygons_distance(corners,box(actor))==0:
            raise ValueError(f"主车初始轮廓与对象 {actor['id']} 重叠")


def assess(site,pose,shape,actors=()):
    if len(pose)!=3 or not all(map(isfinite,pose)):
        raise ValueError('起点位姿无效')
    corners=footprint(pose,shape)
    x,y,_=pose
    local=[(a-x,b-y) for a,b in corners]
    radius=max(hypot(*p) for p in local)
    missing=uncovered(local,triangles(site,pose,radius))
    if missing>1e-8:
        raise ValueError(f'主车初始轮廓越界，未被可通行区域覆盖 {missing:.9g} m²')
    check_actors(corners,actors)
    if hasattr(site,'source'):
        for obj in site.source.supplement.get('buildings',[]):
            if obj['solid'] and intersects(corners,[p[:2] for p in obj['outline']]):
                raise ValueError(f"主车初始轮廓与建筑 {obj['id']} 重叠")
    return corners


def intersects(poly,outline):
    # A building can be concave, test containment in both directions and edge contact.
    def inside(p,shape):
        flag=False
        for a,b in zip(shape,shape[1:]+shape[:1]):
            if (a[1]>p[1])!=(b[1]>p[1]) and cross(a,b,p)/(b[1]-a[1])>0:
                flag=not flag
        return flag
    if inside(poly[0],outline) or inside(outline[0],poly):
        return True
    for a,b in zip(poly,poly[1:]+poly[:1]):
        for p,q in zip(outline,outline[1:]+outline[:1]):
            if (all(max(min(a[k],b[k]),min(p[k],q[k]))<=min(max(a[k],b[k]),max(p[k],q[k])) for k in (0,1))
                    and cross(a,b,p)*cross(a,b,q)<=0 and cross(p,q,a)*cross(p,q,b)<=0):
                return True
    return False


def verify_reset(start,goal,snapshot):
    if not all(map(isfinite,(*start,*goal))):
        raise ValueError('TAD Sim 初始位姿回读无效')
    if abs(remainder(start[2]-snapshot['start_pose'][2],tau))>.002:
        raise ValueError('TAD Sim 主车初始朝向与保存位姿不一致')
    for actual,key in ((start,'start_pose'),(goal,'goal_pose')):
        if dist(actual[:2],snapshot[key][:2])>.03:
            raise ValueError(f'TAD Sim 回读的 {key} 与发车快照不同')
