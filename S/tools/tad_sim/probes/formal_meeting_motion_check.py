"""原始入口到目标的会车空间和相遇时序。两个主体均为参考运动。"""
from collections import Counter
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_meeting import matches
from formal_meeting_motion import exercise
from formal_native_inputs import frozen_car
from probes.isolated import ROOT


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    car = frozen_car()
    records = []
    for i,r in enumerate(rows):
        if r['cases']!=['S03-08-05'] or not matches(r):
            continue
        p = r['params']
        data = exercise(r,car)
        if p['width_m']==3.1:
            test = exercise(r,car,original=True)
            require(test['penetration_m']>0 and test['visible']==data['events']['visible'],'横移反例')
            data['early_contact'] = test
        records.append(dict(cid=digest(r),positions=[i*3+j for j in (1,2,3)],
                            width_m=p['width_m'],speed_mps=p['other_mps'],**data))
    require(len(records)==39 and {(v['width_m'],v['speed_mps']) for v in records}==
            {(w/10,s) for w in range(28,41) for s in (.5,1.,1.5)},'会车矩阵缺项')
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,
                scope='只调用运动学更新和理想感知视域。参考控制事先知道通道尺寸。没有主车规划器、控制器和实车回执。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
