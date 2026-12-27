"""单弯和反向双弯的几何参考，未启动仿真。"""
from collections import Counter
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_native_inputs import frozen_car
from formal_bend import matches
from formal_bend_offset import solve
from probes.isolated import ROOT


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    car = frozen_car()
    records = []
    for i,r in enumerate(rows):
        if matches(r):
            p = r['params']
            records.append(dict(cid=digest(r),positions=[i*3+j for j in (1,2,3)],clause=r['clause'],
                                R=p['radius_m'],W=p['width_m'],sign=p['turns_deg'][0],**solve(r,car)))
    require(len(records)==120,'弯道范围')
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,
                counts=Counter(r['clause'] for r in records if 'cells' in r),
                scope='仅检验后轴从入口至出口两条有限曲墙，未含进出直道、整车驶出或实机控制。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
