"""Drawing geometry derived solely from the loaded business map and OpenDRIVE lane convention."""

from bisect import bisect_right
import math

from .contract import ensure, number


def drawing(ref, props, path):
    ensure(len(path) > 1 and all(len(p) >= 2 and number(p[0]) and number(p[1]) for p in path),
           '参考线缺失或坐标无效')
    widths = ref['width']['stations']
    ensure(len(widths) >= 2 and widths[0][0] == 0 and widths[-1][0] == 1 and
           all(a[0] < b[0] for a,b in zip(widths,widths[1:])), '道路宽度来源缺失')
    lengths = [0.]
    for a,b in zip(path,path[1:]):
        length = math.hypot(a[0]-b[0], a[1]-b[1])
        ensure(length > 0, '零长道路线段')
        lengths.append(lengths[-1]+length)
    total = lengths[-1]
    stops = [s[0]*total for s in widths]
    count = props['leftlanenum'] + props['rightlanenum'] + 1
    ensure(type(count) is int and 0 < count <= 100, '车道数无效')
    marks = [(i+1,m) for i,m in enumerate(ref['markings'] or [])
             if i < count and m in {'broken','solid','solid broken','solid solid','broken broken','broken solid'}]
    lanes = [[] for _ in marks]
    left, right = [], []
    # Insert taper breakpoints even on a single straight segment. The source
    # generator uses linear interpolation by travelled distance, not by vertex.
    for distance in sorted(set(lengths + stops)):
        i = min(len(path)-2, bisect_right(lengths, distance)-1)
        j = min(len(widths)-2, bisect_right(stops, distance)-1)
        u = (distance-lengths[i])/(lengths[i+1]-lengths[i])
        v = (distance-stops[j])/(stops[j+1]-stops[j])
        a,b = path[i], path[i+1]
        x,y = (a[k]+(b[k]-a[k])*u for k in (0,1))
        theta = math.atan2(b[1]-a[1], b[0]-a[0])
        wl,wr = (widths[j][k]*(1-v)+widths[j+1][k]*v for k in (1,2))

        def at(offset):
            return [round(x-math.sin(theta)*offset,4),round(y+math.cos(theta)*offset,4)]
        left.append(at(wl))
        right.append(at(-wr))
        for lane,(index,_) in zip(lanes, marks, strict=True):
            lane.append(at(wl-index*(wl+wr)/count))
    return dict(id=ref['id'], left=left, right=right, junction=ref.get('junction'),
                marks=[dict(points=points,kind=mark[1]) for points,mark in zip(lanes,marks,strict=True)])


def site_layer(site):
    from road_export import sampled
    src = site.source
    roads = []
    issues = []
    for key,ref in src.references.items():
        try:
            roads.append(drawing(ref, src.edges[key]['properties'], sampled(ref)))
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            issues.append(str(key)+' · '+str(exc))
    buildings = []
    for building in src.supplement.get('buildings',[]):
        points = building['outline']
        if len(points) >= 3 and all(len(pt)>=2 and all(number(x) for x in pt[:2]) for pt in points):
            buildings.append(dict(points=points, solid=building.get('solid')))
    controls = []
    junctions = (src.document.get('s_yard') or {}).get('junctions') or {}
    for key, junction in junctions.items():
        pt = junction.get('center') or []
        if junction.get('kind') == 'controlled' and len(pt) >= 2 and all(number(x) for x in pt[:2]):
            controls.append(dict(key=key,point=pt[:2]))
    return dict(bundle_id=site.bundle.identity, source=src.source_sha256, supplement=src.supplement_sha256,
                roads=roads, controls=controls, buildings=buildings, issues=issues)
