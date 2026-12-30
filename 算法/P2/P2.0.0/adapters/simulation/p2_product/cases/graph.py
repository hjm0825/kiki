"""Extract a directed, versioned view at the actual clicked endpoints on S maps."""
import math
from collections import Counter

from formal import require
from road_export import sampled
from site_map import bounds
from pilot_yard import ROUTES


def _pose(x, y, yaw):
    return dict(x=float(x), y=float(y), yaw=float(yaw))


def _at(points, cumulative, at):
    for i in range(1, len(points)):
        lo, hi = cumulative[i-1], cumulative[i]
        if lo-1e-8 <= at <= hi+1e-8:
            t = min(1., max(0., (at-lo)/(hi-lo)))
            return [a+t*(b-a) for a, b in zip(points[i-1], points[i])]
    raise ValueError('场地图参考线越界')


def _station(points, cumulative, p):
    best = None
    for i in range(1, len(points)):
        x,y = points[i-1]
        dx,dy = points[i][0]-x, points[i][1]-y
        ds = cumulative[i]-cumulative[i-1]
        t = min(1., max(0., ((p[0]-x)*dx+(p[1]-y)*dy)/(ds*ds)))
        key = math.dist(p[:2], (x+t*dx,y+t*dy)), cumulative[i-1]+t*ds
        if best is None or key<best:
            best = key
    require(best and best[0] < 1e-4, '实测落点未对齐指定参考线')
    return best[1]


def _part(ref, start, goal):
    points = [list(p[:2]) for p in sampled(ref)]
    cumulative = [0.]
    for a,b in zip(points,points[1:]):
        step=math.dist(a,b)
        require(math.isfinite(step) and step>1e-6,'道路几何退化')
        cumulative.append(cumulative[-1]+step)
    total = cumulative[-1]
    u = 0. if start is None else _station(points,cumulative,start)
    v = total if goal is None else _station(points,cumulative,goal)
    require(v-u>1e-6, '起终点相反或执行段退化')
    out = [_at(points,cumulative,u)]
    out.extend(p for p,s in zip(points,cumulative) if u+1e-6<s<v-1e-6)
    out.append(_at(points,cumulative,v))
    center=[]
    for i,(x,y) in enumerate(out):
        a,b=out[max(0,i-1)],out[min(i+1,len(out)-1)]
        center.append(_pose(x,y,math.atan2(b[1]-a[1],b[0]-a[0])))
    profile=ref['width']['stations']
    stations=[[0.,*bounds(profile,u/total)]]
    stations.extend([(f*total-u)/(v-u),left,right] for f,left,right in profile if u<f*total<v)
    stations.append([1.,*bounds(profile,v/total)])
    require(all(math.isfinite(w) and w>0 for r in stations for w in r[1:]),'参考线缺少有效宽度')
    return center,stations,[u/total,v/total]


def graph(model, category, layout, positions):
    """No nearest-road guessing. Repeated ordered visits retain the original edge ID."""
    series=tuple(layout['roads'])
    branches=[series]
    if category=='S08':
        require(series==ROUTES['A'],'主线与试验场不一致')
        branches=list(ROUTES.values())
    nodes, edges, seen = {}, [], {}
    for path in branches:
        counts=Counter()
        source_node='A'
        for i,key in enumerate(path):
            counts[key]+=1
            ident = key if counts[key]==1 else f'{key}@visit{counts[key]}'
            ref=model.references[key]
            require(ref['direction']==108 and ref['maxspeed']>0.,'试验参考线方向或速度不符 '+key)
            if i:
                require(model.references[path[i-1]]['end']==ref['start'],'业务参考线未显式连通 '+key)
            start = positions['start']['pose'] if i==0 else None
            goal = positions['goal']['pose'] if i==len(path)-1 else None
            target='B' if goal else (ref['end'] if len(branches)>1 else f'n{i+1}')
            if ident in seen:
                require(seen[ident]==(source_node,target),'分支共用道路拓扑不一致')
                source_node=target
                continue
            center,widths,fraction = _part(ref,start,goal)
            for node,p in ((source_node,center[0]), (target,center[-1])):
                if node in nodes:
                    require(math.hypot(nodes[node]['x']-p['x'],nodes[node]['y']-p['y'])<=1e-6,
                            '道路接缝不连续 '+ident)
                else:
                    nodes[node]=p
            grants = ref['permissions']['forward']
            require(grants['code']==3,'不符合 T100 正向执行能力')
            edges.append(dict(id=ident,source_id=key,occurrence=counts[key],**{'from':source_node,'to':target},
                              center=center,left=widths[0][1],right=widths[0][2],widths=widths,fraction=fraction,
                              speed_limit=ref['maxspeed'],closed=False,
                              borrow_left=grants['borrow_left'] and grants['cross_left'],
                              borrow_right=grants['borrow_right'] and grants['cross_right']))
            seen[ident]=(source_node,target)
            source_node=target
    require(positions['start']['road']==series[0] and positions['goal']['road']==series[-1],
            '起终点道路与场景不一致')
    for key,name in (('A','start'),('B','goal')):
        nodes[key]['yaw']=positions[name]['pose'][2]
    return dict(nodes=[dict(id=k,pose=v) for k,v in nodes.items()],edges=edges)


def opposite(g,model,row):
    """Two distinct directed references share one surface. Never infer right of way
    from physical width; availability of the opposing strip is separately authorized."""
    ref=model.references['pilot_follow']
    other=model.references['s04_opposite']
    own,=g['edges']
    require(ref['surface']==other['surface']=='pilot_follow' and
            ref['direction']==other['direction']==108 and own['source_id']=='pilot_follow' and
            ref['points']==[[150.,400.,0.],[350.,400.,0.]] and
            other['points']==[[350.,403.,0.],[150.,403.,0.]] and
            ref['width']['stations']==other['width']['stations']==[[0.,1.5,1.5],[1.,1.5,1.5]],
            '借用对向车道的几何、方向、路面或宽度未核实')
    p=row['params']
    require(own['borrow_left'] and all(p.get(k) is True for k in ('borrow','overtake','occupy_opposite')),
            '缺独立借道、超车或对向占道许可')
    own.update(lane_left=1.5,lane_right=1.5,left=4.5,widths=[[0.,4.5,1.5],[1.,4.5,1.5]],
               opposite=dict(source_id='s04_opposite',surface=other['surface'],points=other['points'],
                             widths=other['width']['stations'],direction=other['direction'],
                             own_permissions=ref['permissions']['forward']))
