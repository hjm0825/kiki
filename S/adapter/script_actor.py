"""Temporary S participants. Routes stay in the script, outside sensor objects."""
import math


# The native namespaces use the first three quarters of uint32 (see native_scene).
BASE = {'vehicle': 3 << 30, 'pedestrian': 7 << 29}


def number(x):
    return type(x) in (int,float) and math.isfinite(x)


def validate(cmd):
    op=cmd.get('op')
    if not isinstance(cmd['kind'],str) or cmd['kind'] not in BASE or type(cmd.get('id')) is not int or not 0<cmd['id']<1<<29:
        raise ValueError('临时脚本类型或编号无效')
    fields={'add':{'x','y','yaw','length','width','height','speed','route'},
            'move':{'x','y','yaw'},'script':{'speed','route'} & cmd.keys(),'remove':set()}
    if not isinstance(op,str) or op not in fields or cmd.keys()-{'kind','id','op'}!=fields[op] or op=='script' and not fields[op]:
        raise ValueError('临时脚本动作字段不符')
    for key in fields[op]-{'route'}:
        if not number(cmd[key]) or (key in ('width','height','length') and cmd[key]<=0):
            raise ValueError('临时脚本尺寸或位姿无效')
    if cmd.get('speed',0)<0:
        raise ValueError('脚本速度不能为负')
    if 'route' in cmd:
        pts=cmd['route']
        if not isinstance(pts,list) or not pts or any(
                not isinstance(p,list) or len(p)!=2 or not all(map(number,p)) for p in pts):
            raise ValueError('脚本路线需要米制目标点')
    return cmd


def public(obj):
    return {k:v for k,v in obj.items() if k!='route'}


def apply(cmd,old,ms):
    if cmd['op']=='add':
        obj=dict(id=BASE[cmd['kind']]+cmd['id'],script_id=cmd['id'],source='S',
                 created_ms=ms,source_ms=ms,**{k:v for k,v in cmd.items() if k not in ('id','op')})
    else:
        obj=dict(old,**{k:v for k,v in cmd.items() if k not in ('id','op','kind')})
    return obj


def advance(old,ms,segments=None):
    # Follow the configured polyline at constant speed until the last point.
    obj=dict(old,source_ms=ms)
    budget=remaining=(ms-old['source_ms'])*.001*old['speed']
    for index,(x,y) in enumerate(old['route']):
        dx,dy=x-obj['x'],y-obj['y']
        distance=math.hypot(dx,dy)
        if not math.isfinite(distance):
            raise ValueError('脚本路线距离无效')
        if distance>0 and remaining:
            obj['yaw']=math.atan2(dy,dx)
            if segments is not None:
                start=1-remaining/budget
                end=min(1.,start+distance/budget)
                segments.append((start,end,obj['x'],obj['y'],obj['yaw'],dx*budget/distance,dy*budget/distance))
        # Repeated metre offsets on large map coordinates accumulate rounding error.
        if distance>remaining and (not remaining or distance-remaining>1e-8):
            ratio=remaining/distance
            obj.update(x=obj['x']+ratio*dx,y=obj['y']+ratio*dy,route=old['route'][index:])
            break
        obj.update(x=x,y=y)
        remaining=max(0.,remaining-distance)
    else:
        obj.update(speed=0.,route=[])
    if segments is not None and (not segments or segments[-1][1]<1):
        segments.append((segments[-1][1] if segments else 0.,1.,obj['x'],obj['y'],obj['yaw'],0.,0.))
    return obj


def overlap_time(a,b,leg,other):
    """Intersect the four projected time intervals for two translating rectangles."""
    lo,hi=max(leg[0],other[0]),min(leg[1],other[1])
    if lo>hi:
        return None
    dx=leg[2]-leg[0]*leg[5]-other[2]+other[0]*other[5]
    dy=leg[3]-leg[0]*leg[6]-other[3]+other[0]*other[6]
    vx,vy=leg[5]-other[5],leg[6]-other[6]
    def radius(obj,angle):
        return (obj['length']*abs(math.cos(angle))+obj['width']*abs(math.sin(angle)))/2
    for angle in (leg[4],leg[4]+math.pi/2,other[4],other[4]+math.pi/2):
        c,s=math.cos(angle),math.sin(angle)
        r=radius(a,angle-leg[4])+radius(b,angle-other[4])
        d,v=c*dx+s*dy,c*vx+s*vy
        if v==0:
            if abs(d)>r:
                return None
            continue
        t1,t2=(-r-d)/v,(r-d)/v
        lo,hi=max(lo,min(t1,t2)),min(hi,max(t1,t2))
        if lo>hi:
            return None
    return lo


def first_contact(a,b,paths):
    def xy(leg,t):
        return [leg[2]+(t-leg[0])*leg[5],leg[3]+(t-leg[0])*leg[6]]
    for leg in paths[a['id']]:
        for other in paths[b['id']]:
            t=overlap_time(a,b,leg,other)
            if t is not None:
                return dict(fraction=t,actor_xy=xy(leg,t),other_xy=xy(other,t))
