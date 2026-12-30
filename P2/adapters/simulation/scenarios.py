"""Frozen MVP inputs. Scene truth and future controls never enter planning messages."""
import hashlib
import json
import math
from pathlib import Path

import yaml

from adapter import editable_world
from first_cases import observation
from road_export import sampled
from .topology import disconnected

PROJECT = Path(__file__).resolve().parents[3]
S = PROJECT / 'S'
STEP = 50
PLANNER = 'P2MVP_Planning'
CONTROLLER = 'C1MVP_Control'
SITE = '29ddafbb287de23f7422e23318850c2c272265fae6acd26e4f3a7e5e760865cf'
NAMES = dict(zip((f'M{i:02}' for i in range(1,13)), (
    '直道到达','弯道到达','目标不可达','单静障绕行','障碍封路停车','动态横穿停车',
    '取消任务','暂停恢复','多重停因解除','数据过期','规划超时','模块退出')))
ACTIONS = {
    'M07': [(5000,'operator','cancel','cancel')],
    'M08': [(5000,'operator','pause','user'), (10000,'operator','resume','user')],
    'M09': [(5000,'operator','pause','user'), (5500,'supervisor','pause','upstream'),
            (9000,'operator','resume','user'), (12000,'supervisor','resume','upstream')],
}
FAULTS = {'M10':'stale_perception','M11':'planner_timeout','M12':'planner_exit'}
SPEC = yaml.safe_load((S/'vehicle/t100.yaml').read_bytes())


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',',':'),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def vehicle():
    return dict(**SPEC['envelope_m'], wheelbase=SPEC['dimensions']['wheelbase_m'],
                steer_limit_rad=math.radians(SPEC['equivalent_front_steer_limit_deg']),
                max_speed=SPEC['kinematics']['maximum_speed_mps'],
                brake_mps2=SPEC['kinematics']['brake_deceleration_mps2'])


def pose(x, y, yaw):
    return dict(x=float(x), y=float(y), yaw=float(yaw))


def xyz(p):
    return [p[k] for k in ('x','y','yaw')]


def header(c, source, ms, sequence, ttl=100):
    return dict(context=c,source=source,instance=c['task'],sequence=sequence,
                stamp_ms=ms,expires_ms=ms+ttl,version=1)


def context(token, case, build):
    # Bind revisions to the frozen inputs. The full digests stay in the manifest.
    return dict(ego='Ego_001',task=token,epoch=int(token[:13],16) or 1,stage=1,
                map=int(SITE[:13],16),scene=int(digest(case)[:13],16),
                vehicle=int(digest(vehicle())[:13],16),route=1,segment=1,
                composition=int(build[:13],16))


def graph(site, case_id):
    """Export the certified directed subgraph only, splitting ends at the clicked poses."""
    if site.bundle.identity != SITE or case_id not in NAMES:
        raise ValueError('场地或场景未冻结')
    nodes, edges = {}, []
    def road(key, u, v, begin=None, end=None):
        ref = site.source.references[key]
        stations = ref['width']['stations']
        if ref['direction']!=108 or len({tuple(p[1:]) for p in stations})!=1:
            raise ValueError('当前接入只支持已验证的定宽正向边')
        left,right = stations[0][1:]
        grant = ref['permissions']['forward']
        pts = [p[:2] for p in sampled(ref)]
        if begin is not None:
            pts[0] = begin
        if end is not None:
            pts[-1] = end
        center = []
        for i, (x,y) in enumerate(pts):
            a,b = pts[max(0,i-1)],pts[min(len(pts)-1,i+1)]
            center.append(pose(x,y,math.atan2(b[1]-a[1],b[0]-a[0])))
        for name,p in ((u,center[0]),(v,center[-1])):
            if name in nodes and math.dist(xyz(nodes[name])[:2],xyz(p)[:2])>1e-6:
                raise ValueError('路线端点不连续')
            nodes[name]=p
        edges.append(dict(id=key, **{'from':u,'to':v}, center=center,left=left,right=right,
                          speed_limit=ref['maxspeed'],closed=False,
                          borrow_left=grant['borrow_left'] and grant['cross_left'],
                          borrow_right=grant['borrow_right'] and grant['cross_right']))
    if case_id=='M02':
        road('north','A','C',[380.,330.])
        road('bend_0','C','D')
        road('east_in','D','B',end=[410.,300.])
    elif case_id=='M03':
        # The one-way ordinary_in spur has no incoming edge. Prove that on the entire site below.
        road('static','A','C',[140.,330.])
        road('ordinary_in','D','B',end=[345.,45.])
    else:
        road('static','A','B',[140.,330.],[220.,330.])
    return dict(nodes=[dict(id=n,pose=p) for n,p in nodes.items()],edges=edges)


def scenario(site, case_id):
    g=graph(site,case_id)
    proof=disconnected(site,'static','ordinary_in') if case_id=='M03' else None
    objects=[]
    if case_id in ('M04','M05'):
        full=case_id=='M05'
        objects.append(dict(at_ms=0,command=dict(op='add',id=1,x=180.,y=331.5 if full else 330.,
                            yaw=0.,length=2.,width=6. if full else 2.,height=1.)))
    if case_id=='M06':
        objects.append(dict(at_ms=12000,command=dict(op='add',id=6,kind='pedestrian',
                            x=160.,y=324.,yaw=math.pi/2,length=.6,width=.6,height=1.75,
                            speed=1.,route=[[160.,337.]])))
    for event in objects:
        editable_world.validate(event['command'])
    return dict(case_id=case_id,topology_proof=proof,label=NAMES[case_id],graph=g,objects=objects,
                sensor=observation(),step_ms=STEP,seed=55,timeout_ms=180000,
                commands=[dict(at_ms=t,source=s,command=a,cause=k) for t,s,a,k in ACTIONS.get(case_id,[])],
                fault=dict(at_ms=5000,kind=FAULTS[case_id]) if case_id in FAULTS else None)
