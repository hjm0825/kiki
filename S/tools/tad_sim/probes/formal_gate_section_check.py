"""只读核对偏移 1.5 米且转角 45 度的四组门洞。"""
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_gate_section import section
from formal_native_inputs import frozen_car
from probes.isolated import ROOT


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    shape = frozen_car()['envelope_m']
    records = []
    for i,r in enumerate(rows):
        p = r['params']
        if r['clause']=='Q21.4' and abs(p['offset_m'])==1.5 and abs(p['yaw_deg'])==45:
            result = section(r,shape)
            require(result is not None,"不能排除全部位姿")
            records.append(dict(cid=digest(r),positions=[3*i+j for j in (1,2,3)],offset=p['offset_m'],
                                yaw=p['yaw_deg'],proof=result))
    require(len(records)==4 and {(v['offset'],v['yaw']) for v in records}==
            {(d,h) for d in (-1.5,1.5) for h in (-45,45)},'旋转与偏移组合')
    return dict(plan=PLAN,source=closed.name,formal_executed=0,records=records,
                scope='仅核对冻结矩形在连续平面运动中的必经截面，未检查 P1 停车、识别或 SDK。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
