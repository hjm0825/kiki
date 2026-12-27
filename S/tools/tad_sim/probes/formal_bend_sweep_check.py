"""最多 0.05 米的空间步进参照，仅复核数学弧面，无真实速度或控制。"""
import json
from pathlib import Path
import sys

import yaml

from first_trace import T100
from formal import PLAN,approved,digest,require
from formal_bend import arcs
from formal_bend_sweep import centered
from probes.isolated import ROOT
from release_store import digest_file


def check(closed,folder):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    base = folder/'bend-check-21.json'
    export = folder/'bend-export-check-4092.json'
    old = json.loads(base.read_bytes())
    current = json.loads(export.read_bytes())
    require(old['plan']==current['plan']==PLAN and current['previous']==digest_file(base) and
            old['vehicle']==digest_file(T100) and current['source']==closed.name,'弯道依据')
    rows = [r for r in approved(closed/'S/runs/tad-sim')[0] if r['clause'] in ('Q21.6','Q21.7')]
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    records = []
    for row,a,b in zip(rows,old['cases'],current['records'],strict=True):
        require(a['cid']==b['cid']==digest(row) and a['positions']==b['positions'],'条件或位置')
        result = centered(arcs(row),shape)
        records.append(dict(condition=row['id'],cid=digest(row),positions=a['positions'],
                            discrete=[v['intruding'] for v in b['samples'].values()],**result))
    require(len(records)==120,'弯道条件遗漏')
    return dict(source=closed.name,plan=PLAN,previous=digest_file(export),records=records,formal_executed=0,
                scope='解析弧面与后轴居中参考。每弯首次检出相交的区间保留一个参考姿态，不作物理运行结论。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,allow_nan=False,indent=2))
