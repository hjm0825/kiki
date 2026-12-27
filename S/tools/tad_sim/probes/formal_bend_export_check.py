"""真实导出器、独立小地图。参考车身姿态沿导出切向，不代表 P1 规划结果。"""
from collections import Counter
import json
from pathlib import Path
import sys

import yaml

from adapter.adapter_core import Pose2D
from adapter.editable_world import ego_box
from first_trace import T100
from formal import PLAN,approved,digest,require
from formal_bend import arcs
from formal_bend_export import check as export
from probes.isolated import ROOT
from release_store import digest_file


def sample(turns,poses,shape,parts):
    minima = [{} for a in turns]
    overlaps = 0
    for i,pose in enumerate(poses):
        poly = ego_box(pose,shape)
        active = 0
        for j,arc in enumerate(turns):
            margin = arc.measure(poly)
            if margin is None:
                continue
            active += 1
            for key,v in margin.items():
                if key not in minima[j] or v<minima[j][key]['m']:
                    minima[j][key] = dict(m=v,index=i)
        require(active,'后轴沿参考线时车身不在任何弯段')
        overlaps += int(active==2)
    require(len(poses)==1+1000*len(turns)*parts and (overlaps>0)==(len(turns)==2),'接缝跨段或样本数')
    return dict(samples=len(poses),overlaps=overlaps,minimum=minima,
                intruding=any(v['m']<0 for m in minima for v in m.values()))


def check(closed,previous):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    base = json.loads(previous.read_bytes())
    require(base['plan']==PLAN and base['vehicle']==digest_file(T100),'车型或冻结条件')
    rows = approved(closed/'S/runs/tad-sim')[0]
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    routes = {}
    cache = {}
    records = []
    for i,row in enumerate(rows):
        if row['clause'] not in ('Q21.6','Q21.7'):
            continue
        old = base['cases'][len(records)]
        require(old['cid']==digest(row) and old['positions']==[3*i+k for k in (1,2,3)],'历史条件或位置')
        turns = arcs(row,Pose2D(150.,150.,0.))
        name = str(old['radius_m'])+'_'+str(old['turns_deg'])
        if name not in routes:
            stats = []
            for k in (1,2,4):
                poses = []
                stats.append(export(row,k,poses))
                cache[name,k] = poses
            require(stats[2]['curve_m']<stats[1]['curve_m']<stats[0]['curve_m'],'分段曲线误差')
            routes[name] = stats
        samples = {k:sample(turns,cache[name,k],shape,k) for k in (1,2,4)}
        records.append(dict(cid=digest(row),condition=row['id'],positions=old['positions'],route=name,
                            width_m=old['width_m'],samples=samples))
    require(len(routes)==24 and len(records)==120,'转向和半径组合或条件遗漏')
    return dict(plan=PLAN,source=closed.name,previous=digest_file(previous),routes=routes,records=records,
                intruding={k:sum(r['samples'][k]['intruding'] for r in records) for k in (1,2,4)},
                scope='未发布的独立参考线。6米投影与解析墙面分开。离散位姿不证明连续安全。',formal_executed=0)


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,allow_nan=False,indent=2))
