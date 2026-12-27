"""停驶信号的原始位与组合逻辑。未指定与区域颜色的对应。"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from formal import PLAN,approved,digest,require
from probes.formal_lp_takeover_check import LP,ROOT,digest_file


def verify(data):
    require(len(data)==65536*5,'输入范围')
    counts = Counter()
    for n in range(65536):
        a,b = divmod(n,256)
        x,y = (v if v in (1,2) else 0 for v in (a,b))
        risk = 1 if 1 in (x,y) else 2 if 2 in (x,y) else 0
        require(data[n*5:n*5+5]==bytes([x,y,x*10+y,risk,n%2]),'风险或急停逻辑 '+str(n))
        counts[str(risk)] += 1
    return counts


def invoke():
    require(LP.read_bytes()==(ROOT.parent/'算法/P1/src/local_path_planner/src/local_path_planner.cpp').read_bytes(),
            'LP 源码变化')
    source = LP.read_text()
    parts = []
    for fn in ('riskCallback','riskAllCallback','eStopCallback','updateRiskLevel'):
        key = 'void LocalPathPlanner::'+fn+'('
        require(source.count(key)==1,'回调不唯一')
        i = source.index(key)
        parts.append(source[i:source.index('\n}',i)+2])
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'risk.inc').write_text('\n'.join(parts))
        exe = root/'risk'
        subprocess.run(['g++','-std=c++17','-I',root,Path(__file__).with_name('formal_lp_risk.cpp'),
                        '-o',exe],check=True,timeout=60)
        raw = subprocess.run([exe],check=True,capture_output=True,timeout=15).stdout
    return dict(input_pairs=65536,diagnostic_values=65536,counts=verify(raw),trace=hashlib.sha256(raw).hexdigest())


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    records = [dict(cid=digest(r),positions=[3*i+j for j in (1,2,3)],clause=r['clause'],injected=False)
               for i,r in enumerate(rows) if r['clause'] in ('Q27.3','Q27.8','Q27.10')]
    require(len(records)==18,'对照范围')
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,lp=digest_file(LP),
                callbacks=invoke(),scope='仅回调字段。两个 8 位输入组合与一组 16 位值同步枚举，未做三路笛卡尔积。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
