"""Q21.8 成对核验实体断面、实际首帧放置以及 T100 几何参照。"""
import argparse
from collections import Counter
import json
from pathlib import Path

import yaml

from adapter.adapter_core import Pose2D, convex_polygons_distance
from adapter.editable_world import ego_box
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_narrow import ORIGIN, ROAD
from formal_scene import BUNDLE
from formal_taper import candidate, matches, pieces, profile, stations, verify, width
from pilot import geometry, positions
from probes.formal_placement import exercise
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap


def reference(row, shape):
    """后轴居中，前角出窄段而后角未出的有限位置。只用于检验量测器。"""
    layout = pieces(row)
    section = profile(row)
    narrow = min(section[0],section[-1],key=lambda s:s[2])
    s = narrow[1]
    poly = ego_box(Pose2D(s,0.,0.),shape)
    marks = stations(row,poly)
    clearance = {k:min(convex_polygons_distance(poly,p) for p in v) for k,v in layout.items()}
    require(marks['whole_front_out'] and not marks['whole_tail_out'] and
            not marks['whole_out'] and all(abs(clearance[k]-max(0.,narrow[2]-shape[k]))<1.e-8
            for k in ('left','right')), '车尾扫掠参考姿态或净距')
    return dict(axle_s_m=s,clearance_m=clearance,**marks)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅检查已关闭的正式来源')
    state = closed/'S/runs/tad-sim'
    ledger = digest_file(state/'batches.sqlite')
    rows = approved(state)[0]
    site = SiteMap.load(state,BUNDLE)
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    pairs = {}
    records = []
    for i,row in enumerate(rows):
        if not matches(row):
            continue
        geometry(site,row)
        start = positions(row)['start']['pose']
        require(start==[ORIGIN[0]+10,ORIGIN[1],0.] and positions(row)['goal']['pose']==[ORIGIN[0]+90,ORIGIN[1],0.],
                '变宽通道实际起终点')
        p = row['params']
        key = (min(p['widths_m']),p['transition_m'])
        who, = row['cases']
        siblings = pairs.setdefault(key,{})
        require(who not in siblings,'相同宽度和长度的方向重复')
        items = candidate(row)
        measured = verify(row,items)
        run = exercise(items,start,shape)
        stations_m = sorted({40.,80.,60.,*p['transition_bounds_m'],
                             *(station/4 for station in range(160,321))})
        values = [width(measured['profile'],s) for s in stations_m]
        siblings[who] = dict(cid=digest(row),widths=values)
        records.append(dict(condition=row['id'],cid=digest(row),case=who,positions=[3*i+j for j in (1,2,3)],
                            barriers=items,measured=measured,reference=reference(row,shape),
                            placement=run,stations_m=stations_m,widths_m=values))
    paired = []
    for (w,d),items in sorted(pairs.items()):
        require(set(items)=={'S03-05','S03-06'},'缺少相反方向')
        ab,ba = items['S03-05'],items['S03-06']
        require(len(ab['widths'])==len(ba['widths'])==161 and ab['widths'][0]==w and ab['widths'][-1]==3
                and max(abs(a-b) for a,b in zip(ab['widths'],reversed(ba['widths'])))<1.e-10,
                '前后对调后的断面不一致')
        paired.append(dict(narrow_m=w,transition_m=d,widening=ab['cid'],narrowing=ba['cid']))
    counts = Counter(r['case'] for r in records)
    require(counts=={'S03-05':25,'S03-06':25} and len(paired)==25 and
            len({s for v in records for s in v['positions']})==150 and
            ledger==digest_file(state/'batches.sqlite'),'成对条件、位置或原台账变化')
    return dict(plan=PLAN,source=closed.name,ledger=ledger,bundle=BUNDLE,origin=ORIGIN,road=ROAD,
                vehicle=digest_file(T100),groups=counts,paired=paired,records=records,
                accepted=sum(v['placement']['accepted'] for v in records),formal_executed=0,
                note='过渡段采用连接两端的直线。逐断面复核真实路界内占用。独立矩形首帧结果不代表所有墙体表达。')


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.closed.resolve(strict=True)),ensure_ascii=False,allow_nan=False))
