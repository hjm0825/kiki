"""Engineering navigation on a registered S directed road.

The road, sensor, objects, and source condition stay fixed. The independent
target changes the graph delivered to GP, the native scene and its identity.
"""
from copy import deepcopy
import math
import re
from types import SimpleNamespace

from adapter import editable_world
from adapter.adapter_core import convex_polygons_distance
from formal import digest
from ..scenarios import SPEC
from .graph import graph

PREFIX='S-goal-v1-'
PATTERN=re.compile(PREFIX+r'([1-9]\d{0,3})-([1-9]\d{0,8})-([0-9a-f]{64})')


def require(valid,reason):
    if not valid:
        raise ValueError(reason)


def custom(value):
    return isinstance(value,str) and value.startswith(PREFIX)


def layout(case):
    """Expose geometry only from the exact compiled source, in metres."""
    require(case.get('supported') is True and not case.get('supplement') and
            case['category'] in ('S01','S02') and case['layout']['roads']==['static'] and
            len(case['graph']['edges'])==1 and not case['program'].get('events') and
            not case['program'].get('p2_world') and case['objects'],
            '此条件不具备已核验的单向直道与固定障碍输入，请选择 S01 或 S02 静态条件')
    edge=case['graph']['edges'][0]
    a,b=[case['positions'][name]['pose'] for name in ('start','goal')]
    require(edge['source_id']=='static' and edge['from']=='A' and edge['to']=='B' and not edge['closed']
            and a[0]<b[0] and a[1]==b[1] and a[2]==b[2]==0. and
            all(z['y']==a[1] and z['yaw']==0. for z in edge['center']) and
            edge['center'][0]['x']==a[0] and edge['center'][-1]['x']==b[0] and
            min(edge['left'],edge['right'])>=1.5,'道路方向、边界或坐标基准不符')
    obstacles=[]
    for row in case['objects']:
        obj=row['command']
        require(row['at_ms']==0 and obj['op']=='add' and all(
            type(obj.get(k)) in (int,float) and math.isfinite(obj[k]) for k in ('x','y','yaw','length','width'))
            and obj['length']>0 and obj['width']>0,'目标检查需要确定的静态障碍物轮廓')
        obstacles.append(dict(id=obj['id'],corners=editable_world.box(obj)))
    base={k:v for k,v in case.items() if k!='case_sha256'}
    identity=digest(base)
    require(case.get('case_sha256',identity)==identity,'原始工程条件已改变')
    return dict(slot=case['slot'],source_sha256=identity,bundle_id=case['bundle_id'],
                road=edge['source_id'],origin=a,limit=b,left=edge['left'],right=edge['right'],
                lane_half_width=1.5,footprint=SPEC['envelope_m'],obstacles=obstacles)


def target(road,goal):
    require(isinstance(goal,dict) and set(goal)=={'x','y','yaw'} and
            all(type(n) in (int,float) and math.isfinite(n) for n in goal.values()),
            '需要本场地的有限目标坐标及航向')
    x,y,yaw=(goal[k] for k in ('x','y','yaw'))
    require(road['origin'][0]<x<=road['limit'][0] and y==road['origin'][1] and yaw==0.,
            '目标必须在起点前方、本车道中心和同一方向')
    mm=round(x*1000)
    require(mm/1000==x,'目标位置精度为毫米，请重新选点')
    body=editable_world.ego_box(SimpleNamespace(x=x,y=y,yaw=yaw),road['footprint'])
    require(all(convex_polygons_distance(body,ob['corners'])>0 for ob in road['obstacles']),
            '该目标位置的 T100 车体与场内障碍重合，原目标保留')
    return f"{PREFIX}{road['slot']}-{mm}-{road['source_sha256']}"


def configure(case,profile,model):
    match=PATTERN.fullmatch(profile)
    require(match is not None,'目标绑定格式错误')
    route=layout(case)
    x=int(match[2])/1000
    dest=dict(x=x,y=route['origin'][1],yaw=0.)
    require(target(route,dest)==profile,'选点后地图、起点、重复号或场景内容变化，请重选')
    before=deepcopy(case['positions']['goal'])
    case['positions']['goal']['pose']=[x,dest['y'],0.]
    # Leave the physical road and safety boundaries intact. Only trim the GP path.
    case['graph']=graph(model,case['category'],case['layout'],case['positions'])
    goal,=[n['pose'] for n in case['graph']['nodes'] if n['id']=='B']
    require(math.hypot(goal['x']-x,goal['y']-dest['y'])<1.e-8 and goal['yaw']==0.,
            '路线终点与本次选择有偏差')
    case.update(layer='新增',source='P2-engineering',supplement=profile,
                destination=dict(original=before,pose=dest,road=route['road'],
                                 source_sha256=route['source_sha256'],bundle_id=route['bundle_id']),
                display_id=case['display_id']+'-goal-'+match[2],
                label='自选目标 · '+case['label']+f" · X {x:.3f} m")
