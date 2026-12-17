"""Derive OpenDRIVE from business references, keeping the source graph as the planner input."""
from collections import defaultdict
from copy import deepcopy
import math
from xml.etree import ElementTree as ET

from business_map import number

GENERATOR = 'business-road-v1'


def child(parent, tag, **attrs):
    return ET.SubElement(parent, tag, {k: str(v) for k, v in attrs.items()})


def sampled(ref):
    points = ref['points']
    if ref['geometry'] == 'LineString':
        return points
    degree = len(points)-1
    coeff = [math.comb(degree, i) for i in range(degree+1)]
    result = []
    for n in range(1001):
        t = n/1000.
        weight = [a*(1-t)**(degree-i)*t**i for i, a in enumerate(coeff)]
        pt = [sum(w*p[k] for w,p in zip(weight, points)) for k in range(3)]
        if not result or math.dist(result[-1][:2], pt[:2]) >= .05 or n == 1000 and pt != result[-1]:
            result.append(pt)
    return result


def cubic(geom, points, theta):
    # Transform the Bezier basis to OpenDRIVE's local power basis.
    a, b, c, d = points
    args = {}
    for key, (x, y) in [('U', (math.cos(theta), math.sin(theta))),
                        ('V', (-math.sin(theta), math.cos(theta)))]:
        p, q, r, s = [x*u+y*v for u, v, _ in (a,b,c,d)]
        for k,v in zip('abcd', (0., 3*(q-p), 3*(p-2*q+r), s-3*r+3*q-p)):
            args[k+key] = v
    child(geom, 'paramPoly3', pRange='normalized', **args)


def plan_view(road, ref):
    points = sampled(ref)
    lengths = [math.dist(a[:2], b[:2]) for a, b in zip(points, points[1:])]
    length = sum(lengths)
    if not length or not all(lengths):
        raise ValueError(f"{ref['id']} 中有零长度几何")
    road.set('length', str(length))
    plan = child(road, 'planView')
    elevation = child(road, 'elevationProfile')
    along = 0.
    bezier = ref['geometry'] == 'MultiPoint' and len(ref['points']) == 4
    for index, (a, b, ds) in enumerate(zip(points, points[1:], lengths)):
        dx, dy = b[0]-a[0], b[1]-a[1]
        if bezier and index == 0:
            cp = ref['points'][1]
            theta = math.atan2(cp[1]-a[1], cp[0]-a[0])
            geom = child(plan, 'geometry', s=0, x=a[0], y=a[1], hdg=theta, length=length)
            cubic(geom, ref['points'], theta)
        elif not bezier:
            geom = child(plan, 'geometry', s=along, x=a[0], y=a[1], hdg=math.atan2(dy,dx), length=ds)
            child(geom, 'line')
        if index == 0 or a[2] != b[2] or points[index-1][2] != a[2]:
            child(elevation, 'elevation', s=along, a=a[2], b=(b[2]-a[2])/ds, c=0, d=0)
        along += ds
    child(road, 'lateralProfile')
    return length


def widths(parent, tag, stations, length, value):
    for first, second in zip(stations, stations[1:]):
        pos = first[0]*length
        slope = (value(second)-value(first))/((second[0]-first[0])*length)
        child(parent, tag, **{'s' if tag=='laneOffset' else 'sOffset': pos},
              a=value(first), b=slope, c=0, d=0)


def section(road, ref, props, length, links):
    lanes = child(road, 'lanes')
    stations = ref['width']['stations']
    if not stations:
        raise ValueError(f"{ref['id']} 缺宽，无法生成原生道路")
    left, right = props['leftlanenum'], props['rightlanenum']
    count = 1+left+right
    widths(lanes, 'laneOffset', stations, length, lambda p:p[1])
    section = child(lanes, 'laneSection', s=0)
    center = child(child(section, 'center'), 'lane', id=0, type='none', level='false')
    child(center, 'link')
    child(center, 'roadMark', sOffset=0, type='none', laneChange='none')
    group = child(section, 'right')
    for i in range(count):
        lane = child(group, 'lane', id=-1-i, type='driving', level='false')
        link = child(lane, 'link')
        if i == left:
            for kind, target in links.items():
                child(link, kind, id=target)
        widths(lane, 'width', stations, length, lambda p:(p[1]+p[2])/count)
        marks = ref['markings']
        mark = marks[i] if isinstance(marks, list) and i < len(marks) else 'none'
        if mark not in ('none','solid','broken','solid solid','solid broken','broken solid','broken broken'):
            raise ValueError(f"{ref['id']} 标线格式错误")
        child(lane, 'roadMark', sOffset=0, type=mark, weight='standard', color='white',
              width=.0 if mark=='none' else .15, laneChange='none')
        if ref['material']:
            child(lane, 'material', sOffset=0, surface=ref['material'])
        child(lane, 'speed', sOffset=0, max=ref['maxspeed'], unit='m/s')
    return -1-left


def export(model):
    origin = model.supplement.get('origin', [121., 31.])
    if (not isinstance(origin, list) or len(origin)!=2 or not all(map(number, origin))
            or abs(origin[0])>180 or abs(origin[1])>=90):
        raise ValueError('无效的投影原点')
    crs = (f'+proj=tmerc +lat_0={origin[1]} +lon_0={origin[0]} +k=1 '
           '+x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs')
    root = ET.Element('OpenDRIVE')
    refs = model.references
    ids = {key: i for i,key in enumerate(sorted(refs),1)}
    junctions = {k: i for i,k in enumerate(sorted({r['junction'] for r in refs.values() if r['junction']}),1)}
    points = [p for ref in refs.values() for p in ref['points']]
    margin = max((max(row[1:]) for ref in refs.values() for row in ref['width']['stations']),default=0)
    header = child(root, 'header', revMajor=1, revMinor=4, name='business', version='1.00', date='',
                   north=max(p[1] for p in points)+margin, east=max(p[0] for p in points)+margin,
                   south=0, west=0)
    child(header, 'geoReference').text = crs
    issues = deepcopy(model.issues)
    incoming, outgoing = defaultdict(list), defaultdict(list)
    base_lane, mapping = {}, {}
    for key,ref in refs.items():
        if not ref['width']['projected'] or ref['start'] not in model.nodes or ref['end'] not in model.nodes:
            raise ValueError(f'{key} 缺失必要的宽度或节点信息')
        if not number(ref['maxspeed']) or ref['maxspeed'] <= 0:
            raise ValueError(f'{key} 限速无效')
        if ref['direction'] != 108:
            issues.setdefault(key, []).append('原生单向车道未证明源方向编码可等价执行')
        if ref['curbs'] or any(any(v for k,v in d.items() if k!='code') for d in ref['permissions'].values()):
            issues.setdefault(key, []).append('路缘或跨线、借道授权需核对独立执行通道')
        incoming[ref['end']].append(key)
        outgoing[ref['start']].append(key)
        base_lane[key] = -1-model.edges[key]['properties']['leftlanenum']
    connects = []
    for key, ident in ids.items():
        ref = refs[key]
        junction = ref['junction']
        road = child(root,'road',id=ident, name=key, junction=junctions.get(junction,-1))
        link = child(road,'link')
        links = {}
        neighbors = {'predecessor': incoming[ref['start']], 'successor': outgoing[ref['end']]}
        for side, near in neighbors.items():
            if not near:
                continue
            groups = {refs[n]['junction'] for n in near}
            if not junction and None not in groups and len(groups)==1:
                child(link,side,elementType='junction',elementId=junctions[next(iter(groups))])
            elif len(near)==1 and groups == {None}:
                other = near[0]
                child(link,side,elementType='road',elementId=ids[other],
                      contactPoint='end' if side=='predecessor' else 'start')
                links[side] = base_lane[other]
            else:
                issues.setdefault(key, []).append(f'{side} 多分支未明确路口连接边')
        if junction:
            if set(links) != {'predecessor','successor'}:
                issues.setdefault(key, []).append('路口连接边两端不完整')
            else:
                connects.append((junction,neighbors['predecessor'][0],key))
        length = plan_view(road, ref)
        lane = section(road, ref, model.edges[key]['properties'], length, links)
        mapping[key] = dict(road=ident, lane=lane, length=length, **neighbors,
                            junction=junctions.get(junction,-1), direction=ref['direction'])
    for name, ident in junctions.items():
        junction = child(root, 'junction', name=name, id=ident)
        for i, (group, parent, key) in enumerate(connects):
            if name == group:
                link = child(junction, 'connection', id=i, incomingRoad=ids[parent],
                             connectingRoad=ids[key], contactPoint='start')
                child(link, 'laneLink', **{'from':base_lane[parent], 'to':base_lane[key]})
    return ET.tostring(root, encoding='utf-8', xml_declaration=True), dict(
        generator=GENERATOR, crs=crs, origin=origin, local_only='origin' not in model.supplement,
        mapping=mapping, issues=issues)
