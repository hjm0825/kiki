"""根据关闭台账的专项索引生成报告对照，不读取运行中的批次。"""
from collections import Counter
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_s03_comparison import matrix
from probes.isolated import ROOT


def check(closed,path):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    obj = json.loads(path.read_bytes())
    require(obj['plan']==PLAN and obj['source']==closed.name,'专项索引来源')
    records = matrix(rows,obj['records'])
    counts = Counter(k for v in records for k,cids in v['comparisons'].items() for _ in cids)
    return dict(plan=PLAN,source=closed.name,index=digest(obj),records=records,formal_executed=0,
                links=counts,scope='只读对照关系。原始、补测、诊断各自独立。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve(),Path(sys.argv[2])),ensure_ascii=False,indent=2))
