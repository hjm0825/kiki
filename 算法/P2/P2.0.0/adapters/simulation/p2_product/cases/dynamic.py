"""Q22 runtime input from the original signed conditions and the measured T100 only."""
from dataclasses import asdict,replace
from functools import lru_cache
import math

from business_map import BusinessMap,canonical
from formal import digest,require
from formal_native_inputs import frozen_car
import formal_adjacent
import formal_follow
import formal_queue
import representative_s04_map as roads

from .courses import curve_layout
from .extensions import program


@lru_cache(maxsize=12)
def _road(kind):
    if kind=='right':
        base=roads.build('double')
        base.edges[roads.FOLLOW]['properties'].update(leftlanenum=0,rightlanenum=1)
        return BusinessMap(canonical(base.document),base.supplement)
    return roads.build(kind)


def _axis(row):
    p=row['params']
    if row['clause']=='Q22.7' and (p['radius_m'],p['angle_deg'])!=(15,-90):
        return curve_layout(p,frozen_car())
    if p.get('route')=='普通路口接出口':
        # A straight visit to the ordinary intersection and then the stop-controlled T exit.
        a=roads.Axis((380.,80.),('ordinary_approach','ordinary_through','stop_approach',
                                  'stop_through','priority_approach'),(5.,126.),
                     heading=math.pi,crossing=35.,stop_line=31.5)
        pos={k:dict(kind=k,road=road,pose=[*a.xy(s,0.),a.heading])
             for k,road,s in zip(('start','goal'),(a.roads[0],a.roads[-1]),a.span)}
        return _road('junction'),a,pos
    a=roads.axis(row)
    kind=roads.variant(row)
    if row['clause']=='Q22.22' and p['side']=='右':
        a=replace(a,limits=(-4.5,1.5))
        kind='right'
    return _road(kind),a,roads.positions(row)


def _junction(a,index,p):
    delta=66.*index
    stop=a.stop_line+delta
    end=a.crossing+1.5+delta
    begin=stop+p['stop_line_before_m']-p['slow_before_m']
    tag='_2' if index else ''
    return {'s04_stop_line'+tag:dict(kind='stop_line',points=[a.xy(stop,-1.5),a.xy(stop,1.5)],
                                     name='冲突区前停车线'),
            's04_slow'+tag:dict(kind='speed',speed=p['limit_mps'],
                                 points=[a.xy(s,d) for s,d in [(begin,-1.5),(end,-1.5),
                                                                (end,1.5),(begin,1.5)]])}


def _inputs(row,a):
    p=row['params']
    if formal_follow.matches(row):
        return formal_follow.inputs(row)
    if formal_queue.matches(row):
        car=frozen_car()
        draft=(formal_queue.inputs(row,car) if row['clause']=='Q22.12'
               else formal_adjacent.draft(row,car)[1])
    elif a.stop_line is not None:
        added=_junction(a,0,p)
        if p.get('route')=='普通路口接出口':
            added.update(_junction(a,1,p))
        draft=dict(added=added)
    else:
        draft={}
    return dict(barriers=[],draft=draft)


def requires_forklift(p):
    return (p.get('actor')=='叉车' or p.get('has_forklift') or 'visibility' in p
            or p.get('restriction')=='叉车占用')


def product(row,data,a,source=None):
    """Bindings for a new owner/receiver. Retain the exact original input stamp, never call
    a P1 executor for an input it declined to serve."""
    p=row['params']
    staged=program(data)
    reasons=[]
    if requires_forklift(p):
        reasons.append('S 未提供经核实的叉车包络与可独立接收的类别，通用车辆不能替代')
    if not staged['events']:
        staged['p2_world']=dict(kind='traffic',axis=asdict(a),cid=digest(row))
    if source:
        staged['source_program_sha256']=digest(source)
    return staged,reasons


def scenario(row):
    model,a,pos=_axis(row)
    data=_inputs(row,a)
    script,reasons=product(row,data,a)
    return model,pos,(a.origin,a.roads,a.span,a.limits),data,script,reasons
