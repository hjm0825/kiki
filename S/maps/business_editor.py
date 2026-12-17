"""Edits to a private graph copy. Only named endpoints confer connectivity."""
from collections import defaultdict
from copy import deepcopy
import math

from business_map import BusinessMap, canonical, number, xyz
from city_map import NORMAL_EDGE


def topology(model):
    adjacent, incoming, outgoing = defaultdict(set), defaultdict(set), defaultdict(set)
    for ref in model.references.values():
        a,b = ref['start'],ref['end']
        if a not in model.nodes or b not in model.nodes:
            continue
        for direction,start,end in [('forward',a,b),('reverse',b,a)]:
            if ref['permissions'][direction]['code']:
                adjacent[start].add(end)
                adjacent[end].add(start)
                outgoing[start].add(end)
                incoming[end].add(start)
    remaining = set(adjacent)
    groups = []
    while remaining:
        pending = [min(remaining)]
        connected = set()
        while pending:
            node = pending.pop()
            if node not in remaining:
                continue
            remaining.remove(node)
            connected.add(node)
            pending.extend(adjacent[node]-connected)
        groups.append(sorted(connected))
    return dict(components=groups, isolated=sorted(model.nodes.keys()-adjacent.keys()),
                entrances=sorted(outgoing.keys()-incoming.keys()), exits=sorted(incoming.keys()-outgoing.keys()),
                disconnected=len(groups)!=1 or bool(model.nodes.keys()-adjacent.keys()))


def arc(a, via, b):
    """Circle through three points, subdivided into cubic spans of at most 90 degrees."""
    bx,by = b[0]-a[0],b[1]-a[1]
    vx,vy = via[0]-a[0],via[1]-a[1]
    det = 2*(bx*vy-by*vx)
    if abs(det)<1e-10:
        raise ValueError('圆弧需要三个不共线的点')
    cx = a[0]+((bx*bx+by*by)*vy-(vx*vx+vy*vy)*by)/det
    cy = a[1]+(bx*(vx*vx+vy*vy)-vx*(bx*bx+by*by))/det
    radius = math.hypot(cx-a[0],cy-a[1])
    start,mid,end = [math.atan2(y-cy,x-cx) for x,y,*_ in (a,via,b)]
    sweep = (end-start)%math.tau
    if (mid-start)%math.tau > sweep:
        sweep -= math.tau
    n = max(1,math.ceil(abs(sweep)/(math.pi/2)))
    step = sweep/n
    size = 4/3*radius*math.tan(step/4)

    def point(i, tangent):
        t = start+i*step
        return [cx+radius*math.cos(t)-tangent*math.sin(t),
                cy+radius*math.sin(t)+tangent*math.cos(t),a[2]+(b[2]-a[2])*i/n]

    result = []
    for i in range(n):
        p,q = point(i,size),point(i+1,-size)
        dz = (b[2]-a[2])/n/3
        p[2] += dz
        q[2] -= dz
        result.append([point(i,0),p,q,point(i+1,0)])
    result[0][0], result[-1][-1] = a,b
    return result


def apply(model, changes):
    doc,extra = deepcopy(model.document),deepcopy(model.supplement)
    features = doc['features']
    lookup = {f['properties']['id']:f for f in features}

    def add(ident, kind, coords, **props):
        if not isinstance(ident,str) or not ident.strip() or ident in lookup:
            raise ValueError(f'新要素编号为空或重复 {ident}')
        feature = dict(type='Feature',properties=dict(id=ident,name=ident,**props),
                       geometry=dict(type=kind,coordinates=coords))
        lookup[ident] = feature
        features.append(feature)

    def node(ident, pos=None):
        if ident not in lookup and pos is not None:
            add(ident,'Point',xyz(pos,ident),yaw=0.)
        if ident not in lookup or lookup[ident]['geometry']['type']!='Point':
            raise ValueError(f'未找到节点 {ident}')
        value = xyz(lookup[ident]['geometry']['coordinates'],ident)
        if pos is not None and value!=xyz(pos,ident):
            raise ValueError(f'{ident} 已有不同坐标，请明确移动节点或另取编号')
        return value

    if not isinstance(changes, list) or not changes:
        raise ValueError('缺少地图编辑操作')
    for action in changes:
        op, key = action['op'], action['id']
        if op == 'elements':
            extra['elements']=deepcopy(action['elements'])
        elif op == 'building':
            buildings = extra.setdefault('buildings',[])
            buildings[:] = [b for b in buildings if b['id']!=key]
            if not action.get('delete'):
                buildings.append(dict(id=key,outline=action['outline'],solid=action['solid']))
        elif op == 'move_node':
            node(key)
            position = xyz(action['point'],key)
            lookup[key]['geometry']['coordinates'] = position
            for item in features:
                props = item['properties']
                for name,idx in [('startid',0),('endid',-1)]:
                    if props.get(name)==key:
                        item['geometry']['coordinates'][idx] = position
                        props.pop('s_arc',None)
        elif op == 'draw':
            a,b = node(action['start'],action.get('a')),node(action['end'],action.get('b'))
            shape = action['shape']
            opts = dict(NORMAL_EDGE, direct=action['direct'], lanewidth=action['width'],
                        maxspeed=action['speed'], roadwidth=action['width'])
            if shape == 'arc':
                via = xyz(action['via'],key)
                spans = arc(a,via,b)
                opts['s_arc'] = dict(id=key,start=a,via=via,end=b,spans=len(spans))
            elif shape == 'line':
                spans = [[a,b]]
            elif shape == 'bezier':
                if not action['controls']:
                    raise ValueError('贝塞尔曲线缺少控制点')
                spans = [[a,*[xyz(p,key) for p in action['controls']],b]]
            else:
                raise ValueError('未知道路线形')
            prev = action['start']
            for index, span in enumerate(spans,1):
                last = index == len(spans)
                end = action['end'] if last else f'{key}_p{index}'
                if not last:
                    add(end,'Point',span[-1],yaw=math.atan2(span[-1][1]-span[-2][1],span[-1][0]-span[-2][0]))
                add(key if index==1 else f'{key}_{index}', 'LineString' if shape=='line' else 'MultiPoint',
                    span,startid=prev,endid=end,**opts)
                prev = end
        elif op in ('edit','drop'):
            if key not in lookup or lookup[key]['geometry']['type'] not in ('LineString','MultiPoint'):
                raise ValueError(f'未找到参考线 {key}')
            item = lookup[key]
            if op == 'drop':
                features.remove(lookup.pop(key))
                extra.get('references',{}).pop(key,None)
                continue
            props = item['properties']
            patch = action.get('properties',{})
            if patch.keys()-{'lanewidth','maxspeed','leftlanenum','rightlanenum','direct','obstype','name'}:
                raise ValueError('未知道路编辑属性')
            props.update(patch)
            if patch.keys() & {'lanewidth','leftlanenum','rightlanenum'}:
                props['roadwidth'] = props['lanewidth']*(1+props['leftlanenum']+props['rightlanenum'])
            if 'controls' in action:
                coords = item['geometry']['coordinates']
                controls = [xyz(p,key) for p in action['controls']]
                props.pop('s_arc',None)
                item['geometry'] = dict(type='MultiPoint' if controls else 'LineString',
                                        coordinates=[coords[0],*controls,coords[-1]])
            if 'simulation' in action:
                spec = extra.setdefault('references',{}).setdefault(key,{})
                for name,value in action['simulation'].items():
                    if value is None:
                        spec.pop(name,None)
                    else:
                        spec[name] = value
        else:
            raise ValueError(f'未知编辑操作 {op}')
    result = BusinessMap(model.raw if doc==model.document else canonical(doc),extra)
    for key,ref in result.references.items():
        if ref['width']['projected'] is None and key not in model.issues:
            raise ValueError(f'{key} 车道宽度或计数无效')
        if not number(ref['maxspeed']) or ref['maxspeed']<=0:
            raise ValueError(f'{key} 限速无效')
    return result
