"""Q21.6–7 解析几何与现有地图导出器的离线对照。不修改地图，不派车。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET

import yaml

from adapter.adapter_core import map_to_base
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_bend import arcs, centered, matches
from pilot_yard import _turn
from release_store import digest_file
from road_export import plan_view, sampled


def export_probe(radius):
    """试跑地图的单段三次曲线与等半径圆弧在第一象限的误差，长度和半径分列。"""
    points=_turn((0.,0.),(radius,0.),(radius,radius))
    ref=dict(points=[[*p,0.] for p in points],geometry='MultiPoint')
    road=ET.Element('road')
    plan_view(road,ref)
    geom,=road.findall('planView/geometry')
    curve=geom.find('paramPoly3')
    require(curve is not None and curve.get('pRange')=='normalized'
            and all(float(geom.get(k))==0 for k in ('x','y','hdg')),'导出曲线类型或局部原点')
    def point(t):
        return tuple(sum(float(curve.get(k+axis))*t**i for i,k in enumerate('abcd')) for axis in 'UV')
    def radial(q):
        return math.hypot(q[0],q[1]-radius)-radius
    samples=sampled(ref)
    require(math.dist(point(0),(0.,0.))<1e-10 and math.dist(point(1),(radius,radius))<1e-10
            and abs(sum(math.dist(a,b) for a,b in zip(samples,samples[1:]))-float(geom.get('length')))<1e-9,
            '端点或计划线导出长度')
    errors=[radial(point(i/1000)) for i in range(1001)]
    return dict(radius_m=radius,analytic_m=radius*math.pi/2,exported_m=float(geom.get('length')),
                sampled_vertices=len(samples),xodr_samples=len(errors),
                radial_min_m=min(errors),radial_max_m=max(errors),
                vertex_max_abs_m=max(abs(radial(p)) for p in samples))


def check(state):
    rows,candidates,*_=approved(state)
    vehicle=yaml.safe_load(T100.read_bytes())
    shape=vehicle['envelope_m']
    minimum=vehicle['dimensions']['wheelbase_m']/math.tan(math.radians(vehicle['equivalent_front_steer_limit_deg']))
    cases=[]
    singles={}
    for i,row in enumerate(rows):
        if not matches(row):
            continue
        cid=digest(row)
        require(cid not in candidates,'弯道不适用左借例外')
        parts=arcs(row)
        first=parts[0]
        r,w,sign=first.radius,first.width,first.sign
        joins=[]
        for a,b in zip(parts,parts[1:]):
            for d in (-w/2,0.,w/2):
                prev,nxt=a.pose(math.pi/2,d),b.pose(0,d)
                gap=math.dist((prev.x,prev.y),(nxt.x,nxt.y))
                require(gap<1e-9 and prev.yaw==nxt.yaw and a.sign==-b.sign,'中心线或内外侧墙面不相切')
                joins.append(dict(offset_m=d,gap_m=gap,yaw_rad=prev.yaw))
        end=parts[-1].pose(math.pi/2)
        actual=map_to_base((end.x,end.y),first.start)
        expect=(len(parts)*r,sign*len(parts)*r)
        require(math.dist(actual,expect)<1e-9 and end.yaw==(sign*math.pi/2 if len(parts)==1 else 0.),
                '弯道出口位置或方向')
        notes=[centered(a,shape) for a in parts]
        if len(parts)==1:
            singles[r,w,sign]=cid
        cases.append(dict(cid=cid,condition=row['id'],clause=row['clause'],positions=[3*i+j for j in (1,2,3)],
                          radius_m=r,width_m=w,turns_deg=row['params']['turns_deg'],arc_length_m=len(parts)*r*math.pi/2,
                          exit=[end.x,end.y,end.yaw],joints=joins,centered=notes))
    pairs=set()
    for case in cases:
        if len(case['turns_deg'])==2:
            ids=[singles[case['radius_m'],case['width_m'],t//90] for t in case['turns_deg']]
            case['single_cids']=ids
            pairs.add(tuple(ids))
    counts=Counter(c['clause'] for c in cases)
    require(counts=={'Q21.6':60,'Q21.7':60} and len(pairs)==len(singles)==60
            and len({n for c in cases for n in c['positions']})==360,'弧形和 S 形对照覆盖')
    radii=sorted({r for r,w,s in singles})
    table=[round(1000*min(c['centered'][0]['outer_m'] for c in cases if
           c['clause']=='Q21.6' and c['width_m']==1.8 and c['radius_m']==r)) for r in radii]
    require(table==[-139,-47,4,37,82,106],'与 Q21.6 的 T100 参考值不一致')
    return dict(plan=PLAN,vehicle=digest_file(T100),formal_executed=0,groups=counts,
                scope='局部几何参考，未部署弯道或验证实际通行',minimum_rear_radius_m=minimum,
                outer_mm_at_1_8_m=table,export_comparison=[export_probe(r) for r in radii],cases=cases)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    out=parser.parse_args().closed.resolve(strict=True)
    require((out/'before.json').read_bytes()==(out/'after.json').read_bytes(),'仅核对已退出的来源')
    print(json.dumps(check(out/'S/runs/tad-sim'),ensure_ascii=False,allow_nan=False))
