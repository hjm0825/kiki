"""Q21.8 同一侧墙分块的离线几何方案，保留接缝处外部接触并复算遮挡。"""
import argparse
import json
from pathlib import Path

import yaml

from adapter.adapter_core import Pose2D, oriented_box_corners
from adapter.visibility import View
from first_cases import observation
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_taper import matches, profile
from formal_wall_profile import blocks, margins, scan, sweep
from probes.isolated import ROOT
from release_store import digest_file


def verify(row,shape,view):
    parts = blocks(row)
    sections = profile(row)
    joins = []
    for left,right in zip(sections,sections[1:]):
        s,h = left[1],min(left[3],right[2])
        for name,sign in [('left',1),('right',-1)]:
            touch = oriented_box_corners(s,sign*(h-.01),0.,.01,.01)
            beyond = oriented_box_corners(s,sign*(h+.2),0.,.01,.01)
            open_ = oriented_box_corners(s,sign*(h-.02),0.,.01,.01)
            require(margins(parts,touch)[name]==0 and margins(parts,beyond)[name]==0 and
                    margins(parts,open_)[name]>0,'接缝处漏碰撞或误报可用空间')
        joins.append(s)
    lower = dict(left=100.,right=100.)
    # 相邻样点 0.075 m，对应 50 ms 和 1.5 m/s。起点车头在入口前，终点车尾在出口后。
    previous = Pose2D(37.5,0.,0.)
    intervals = 600
    for i in range(1,intervals+1):
        after = Pose2D(37.5+i*.075,0.,0.)
        evidence = sweep(parts,previous,after,shape)
        for side,v in evidence.items():
            require(not v['contacts'] and not v['unresolved'] and v['lower_m']>0,
                    '参考直行擦碰或未决扫掠')
            lower[side] = min(lower[side],v['lower_m'])
        previous = after
    w = min(row['params']['widths_m'])
    require(all(abs(lower[k]-(w/2-shape[k]))<1.e-8 for k in lower),'实际扫掠下界与恒宽段解析值不一致')
    views = []
    for s in sorted({10.,38.,46.,50.,55.,60.,65.,75.,83.,90.,*joins}):
        obs = scan(parts,view,Pose2D(s,0.,0.))
        if s in (10.,90.):
            require(not obs['visible'] and not obs['occupied'] and not obs['cloud_points'],'视野外泄漏')
        else:
            require({p['side'] for p in obs['visible']}=={'left','right'} and obs['occupied']>0
                    and obs['cloud_points']>0,'左右墙项、占用或点云缺失')
        views.append(dict(s_m=s,**obs))
    return dict(joins=joins,parts=len(parts),lower_m=lower,intervals=intervals,views=views)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅核实已关闭的来源')
    state = closed/'S/runs/tad-sim'
    ledger = digest_file(state/'batches.sqlite')
    rows = approved(state)[0]
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    view = View(observation())
    cases = [dict(cid=digest(r),condition=r['id'],positions=[i*3+j for j in (1,2,3)],
                  **verify(r,shape,view)) for i,r in enumerate(rows) if matches(r)]
    require(len(cases)==50 and len({n for v in cases for n in v['positions']})==150
            and ledger==digest_file(state/'batches.sqlite'),'墙体范围或台账变化')
    return dict(plan=PLAN,source=closed.name,ledger=ledger,vehicle=digest_file(T100),records=cases,
                formal_executed=0,placement_approved=False,
                note='同一固定侧墙的几何参照，未改变原生接收逻辑或真实库。矩形观察框只能表达可见片段的部分面积。')


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('closed',type=Path)
    print(json.dumps(check(p.parse_args().closed.resolve(strict=True)),ensure_ascii=False,allow_nan=False))
