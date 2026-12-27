"""核对 S 弯两侧首次可见采样及左右镜像。"""
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_bend import arcs
from formal_bend_sight import reference
from formal_bend_sweep import sides
from probes.isolated import ROOT
from release_store import digest_file


def check(closed,previous):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    old = json.loads(previous.read_bytes())
    require(old['plan']==PLAN and old['source']==closed.name,'弯道预检来源')
    records = []
    mirrors = {}
    for i,row in enumerate(approved(closed/'S/runs/tad-sim')[0]):
        if row['clause']!='Q21.7':
            continue
        turns = arcs(row)
        p = row['params']
        ref = reference(turns)
        first = ref['first_visible']
        require(set(first)=={'左','右'},'首弯内缺少一侧目标采样')
        # 另一算法将视线段裁到圆心扇区，分别检查终点前与终点。
        for item in first.values():
            a,b = item['origin'],item['target']
            end = [v+(w-v)*.999999 for v,w in zip(a,b)]
            require(not any(sides(arc,[a,end,end]) for arc in turns) and
                    sides(turns[1],[a,b,b]),'有限线段与圆弧独立复算不符')
        key = (p['radius_m'],p['width_m'])
        sign = turns[0].sign
        order = ('左','右') if sign==1 else ('右','左')
        frames = [first[s]['frame'] for s in order]
        require(sign not in mirrors.setdefault(key,{}) and old['records'][len(records)+60]['cid']==digest(row),
                '镜像或历史编号')
        mirrors[key][sign] = frames
        records.append(dict(cid=digest(row),condition=row['id'],positions=[3*i+j for j in (1,2,3)],
                            radius_m=p['radius_m'],width_m=p['width_m'],turns=p['turns_deg'],**ref))
    require(len(records)==60 and len(mirrors)==30 and all(v[1]==v[-1] for v in mirrors.values()),'左右镜像可见帧')
    return dict(plan=PLAN,source=closed.name,previous=digest_file(previous),records=records,formal_executed=0,
                scope='自首弯入口起，后轴按1米每秒沿中心线。目标离散，方向按行驶方向。未接入真实感知。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2,allow_nan=False))
