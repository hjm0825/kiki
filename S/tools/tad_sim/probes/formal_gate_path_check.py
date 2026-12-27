"""S03 门洞和长直通道的离线几何见证，不输入仿真。"""
from collections import Counter
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_gate_path import solve
from formal_native_inputs import frozen_car
from formal_passage import supported
from probes.isolated import ROOT


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    car = frozen_car()
    records = []
    for i,r in enumerate(rows):
        if supported(r):
            records.append(dict(cid=digest(r),positions=[i*3+j for j in (1,2,3)],clause=r['clause'],
                                **solve(r,car)))
    require(len(records)==120,'固定门洞与长直通道范围')
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,
                counts=Counter(x['clause']+x['status'] for x in records),
                scope='离线几何参考，不含转向速率、控制或感知识别。未找到路线不推导无法通过。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
