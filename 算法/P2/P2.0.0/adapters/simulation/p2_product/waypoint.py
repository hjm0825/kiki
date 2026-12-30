"""A stop destination may be passed earlier on the same directed edge."""
import math


def via_pose(case):
    positions=case['positions']
    via=positions.get('via')
    if not via or case.get('clause')!='Q23.5':
        return None
    if via['order']!=1 or via['kind']!='waypoint':
        raise ValueError('未知途经点顺序或类型')
    x,y,yaw=via['pose']
    if not all(math.isfinite(v) for v in (x,y,yaw)):
        raise ValueError('途经点姿态不合法')
    edges=case['graph']['edges']
    # Only a contiguous, directed, unique visit sequence is accepted.
    if not edges or edges[0]['from']!='A' or edges[-1]['to']!='B' or any(
            a['to']!=b['from'] for a,b in zip(edges,edges[1:])):
        raise ValueError('重入路线不连续')
    found=[]
    for i,e in enumerate(edges[:-1]):
        if e['id']!=via['road']:continue
        for a,b in zip(e['center'],e['center'][1:]):
            u,v=b['x']-a['x'],b['y']-a['y']
            d=math.hypot(u,v)
            if d<=0:continue
            t=((x-a['x'])*u+(y-a['y'])*v)/(d*d)
            if (0<=t<=1 and math.hypot(a['x']+t*u-x,a['y']+t*v-y)<=.03 and
                abs(math.remainder(math.atan2(v,u)-yaw,math.tau))<=math.radians(8)):
                found.append(i)
    if len(set(found))!=1:raise ValueError('无法绑定途经点至唯一有向路段')
    return dict(x=x,y=y,yaw=yaw)
