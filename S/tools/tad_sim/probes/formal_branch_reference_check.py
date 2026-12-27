"""将分岔投影与试跑停车位置对应。冻结计时只回放参考输入。"""
import json
from pathlib import Path
import sys

import yaml

from first_trace import T100
from formal import PLAN,approved,digest,require
from formal_blockage import geometry
from formal_branch_reference import lanes,options,bypass,timer
from formal_scene import BUNDLE
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap


def clock(p):
    frozen = p['freeze_clock']
    require(frozen==(p['wait_reason']=='仿真暂停'),'暂停类型')
    times = [0,50]+([100]*201 if frozen else list(range(100,10150,50)))
    measured = timer((t,t>=50,frozen and t>=100) for t in times)
    require(not measured['due'] and measured['elapsed_ms']==0,'业务等待或冻结被计时')
    return dict(reason=p['wait_reason'],last_ms=times[-1],reference=measured)


def check(closed,previous):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    state = closed/'S/runs/tad-sim'
    site = SiteMap.load(state,BUNDLE)
    old = json.loads(previous.read_bytes())
    require(old['plan']==PLAN and old['bundle']==BUNDLE and geometry(site)==old['paths']
            and [r['slot'] for r in old['pilot']]==[22,23,24],'试跑路径或位置不符')
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    grid = lanes(site,shape)
    positions = {}
    for run in old['pilot']:
        s = run['stopped']
        require(abs(42-s['s_m']-shape['front']-s['front_to_fork_m'])<1e-4 and
                all(abs(old['paths'][k]['length_m']-s['s_m']-v)<1e-7
                    for k,v in s['remaining_reference_m'].items()),'试跑投影或剩余距离')
        positions[run['slot']] = s
    records = []
    for i,r in enumerate(approved(state)[0]):
        if r['clause'] not in ('Q26.1','Q26.3','Q26.8','Q26.9'):
            continue
        p = r['params']
        if 'obstacle' in p:
            ref = dict(example=bypass(shape,p['local_bypass']),pending_entity=p['obstacle'])
        elif 'route_b' in p:
            ref = {k:options(p,s) for k,s in positions.items()}
        elif 'wait_reason' in p:
            ref = clock(p)
        else:
            ref = dict(pending_fault=p['fault'],injected=False)
        records.append(dict(cid=digest(r),condition=r['id'],positions=[3*i+j for j in (1,2,3)],reference=ref))
    require(len(records)==19,'阻塞补充条件数量')
    return dict(plan=PLAN,source=closed.name,previous=digest_file(previous),formal_executed=0,
                grid=grid,stops=positions,records=records,scope='仅复用三次试跑停车投影。未判断实际合法可达或授权。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2,allow_nan=False))
