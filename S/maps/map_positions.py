"""Map revision comparison and reference-line coordinates in local metres."""
from copy import deepcopy
import math

from adapter.adapter_core import convex_polygons_distance, oriented_box_corners
from business_map import number
from road_export import sampled
from site_map import bounds


WORLD_KINDS={'building','wall','platform','equipment'}
ROAD_KINDS={'start','goal','waypoint','vehicle','barrier','stop','sign'}


def differences(old,new):
    def compare(before,after):
        return dict(added=sorted(after.keys()-before.keys()),removed=sorted(before.keys()-after.keys()),
                    changed={k:{f:dict(before=before[k].get(f),after=after[k].get(f))
                                for f in sorted(before[k].keys()|after[k].keys())
                                if before[k].get(f)!=after[k].get(f)}
                             for k in sorted(before.keys()&after.keys()) if before[k]!=after[k]})
    def roads(model):
        return {k:dict(properties=model.edges[k]['properties'],geometry=r['points'],
                       simulation=model.supplement.get('references',{}).get(k,{})) for k,r in model.references.items()}
    def buildings(model):
        return {v['id']:v for v in model.supplement.get('buildings',[])}
    return dict(roads=compare(roads(old),roads(new)),buildings=compare(buildings(old),buildings(new)),
                changed_nodes=sorted(k for k in old.nodes.keys()|new.nodes.keys() if old.nodes.get(k)!=new.nodes.get(k)),
                other_changes=sorted(k for k in old.supplement.keys()|new.supplement.keys()
                                     if k not in ('references','buildings') and
                                     old.supplement.get(k)!=new.supplement.get(k)))


def segments(ref):
    points=sampled(ref)
    at=0.
    for a,b in zip(points,points[1:]):
        dx,dy=b[0]-a[0],b[1]-a[1]
        length=math.hypot(dx,dy)
        if length:
            yield at,length,a,dx/length,dy/length
            at+=length


def frame_at(ref,s):
    if not number(s) or s<0:
        raise ValueError('沿路纵距无效')
    for at,length,a,c,sn in segments(ref):
        if s<=at+length+1e-7:
            return a[0]+(s-at)*c,a[1]+(s-at)*sn,math.atan2(sn,c)
    raise ValueError('纵距超过新版路段长度')


def locate(model,anchor):
    key=anchor['road']
    if key not in model.references:
        raise ValueError('路段删除或拆分，须重新指定参考线')
    ref=model.references[key]
    x,y,yaw=frame_at(ref,anchor['s'])
    d,relative=anchor['d'],anchor['relative_yaw']
    if not number(d) or not number(relative):
        raise ValueError('道路偏移或相对朝向无效')
    return [x-d*math.sin(yaw),y+d*math.cos(yaw),math.remainder(yaw+relative,math.tau)]


def project(model,pose,road=None):
    x,y,yaw=pose
    if not all(number(v) for v in pose):
        raise ValueError('对象位姿无效')
    matches=[]
    for k,ref in model.references.items():
        if road is not None and k!=road:
            continue
        pieces=list(segments(ref))
        total=sum(p[1] for p in pieces)
        if not total or not ref['width']['stations']:
            continue
        for at,length,a,c,sn in pieces:
            ds=(x-a[0])*c+(y-a[1])*sn
            if not -1e-7<=ds<=length+1e-7:
                continue
            d=(y-a[1])*c-(x-a[0])*sn
            s=at+max(0.,min(length,ds))
            left,right=bounds(ref['width']['stations'],min(1.,s/total))
            if -right-1e-7<=d<=left+1e-7:
                matches.append(dict(road=k,s=s,d=d,relative_yaw=math.remainder(yaw-math.atan2(sn,c),math.tau)))
    if not matches:
        raise ValueError('对象越界或所选参考线无有效投影')
    matches.sort(key=lambda a:abs(a['d']))
    best=matches[0]
    if any((other['road']!=best['road'] or abs(other['s']-best['s'])>.001)
           and abs(abs(other['d'])-abs(best['d']))<1e-6 for other in matches[1:]):
        raise ValueError('道路匹配不唯一，请指定参考线和纵距')
    return best


def position(model,item):
    result=deepcopy(item)
    kind=item['kind']
    if kind not in WORLD_KINDS|ROAD_KINDS:
        raise ValueError('对象类型不支持定位')
    mode=item.get('mode','world' if kind in WORLD_KINDS else 'road')
    result['mode']=mode
    if mode=='road':
        anchor=item.get('anchor') or project(model,item['pose'],item.get('road'))
        result['anchor']=anchor
        result['pose']=locate(model,anchor)
    elif mode=='world':
        result.pop('anchor',None)
        if len(item['pose'])!=3 or not all(map(number,item['pose'])):
            raise ValueError('世界位姿无效')
    else:
        raise ValueError('定位模式无效')
    result.pop('road',None)
    return result


def relocate(old,new,objects):
    output,conflicts,footprints={},[],{}
    for key,item in objects.items():
        try:
            obj=position(old,item)
            if obj['mode']=='road':
                road=obj['anchor']['road']
                a,b=old.references[road],new.references.get(road)
                if not b or any(a[f]!=b[f] for f in ('start','end','surface','level')):
                    raise ValueError('路段删除、拆分或连接归属改变，须重新定位')
                if a['direction']!=b['direction']:
                    raise ValueError('通行方向改变，须确认')
                obj=position(new,obj)
                if obj['kind'] in ROAD_KINDS:
                    project(new,obj['pose'],road)
            elif obj['kind'] in ROAD_KINDS:
                project(new,obj['pose'])
            output[key]=obj
            if 'length' in obj or 'width' in obj:
                footprints[key]=oriented_box_corners(*obj['pose'],obj['length']/2,obj['width']/2)
        except (ValueError,KeyError,TypeError) as exc:
            conflicts.append(dict(object=key,error=str(exc)))
    for i,key in enumerate(footprints):
        for other in list(footprints)[:i]:
            if not convex_polygons_distance(footprints[key],footprints[other]):
                conflicts.append(dict(object=key,other=other,error='对象轮廓重叠'))
    return output,conflicts
