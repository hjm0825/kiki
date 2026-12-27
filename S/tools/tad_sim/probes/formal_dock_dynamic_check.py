"""Q24.1、4–7 参考量测和条件拆分。限速取值仅作评价，不改动规划侧消息。"""
from collections import Counter
import json
from pathlib import Path
import sys

import yaml

from adapter.adapter_core import Pose2D
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_dock import line
from formal_dock_dynamic import dynamic, measure, reading
from probes.isolated import ROOT
from release_store import digest_file


def reference(row,shape):
    p = row['params']
    if 'profile' in p:
        return dynamic(p,shape)
    if 'direction' in p:
        edge = line(p['side'],.2,shape)
        return measure(Pose2D(195.,370.,0.),shape,p['side'],edge,p['direction'])
    if 'distance_fault' in p:
        fault = p['distance_fault']
        sample = {'初始缺测':reading(None),'运行中断流':reading(.2,available=False),
                  '数据过期':reading(.2,fresh=False),'异常负值':reading(-.01)}[fault]
        require(sample==dict(status=fault),'异常输入不得产生有效限速')
        return dict(sample=sample)
    if 'road_tag' in p:
        a,b = p['road_tag'],p['area_id']
        return dict(road_tag=a,area=b,conflict=bool(a and b and a!=b),actual_scene=None)
    # 不擅自指定其他约束的阈值或何时解除。
    return dict(remaining_after_dock=[p['other_constraint']],observed=False)


def check(closed,previous):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    old = json.loads(previous.read_bytes())
    require(old['plan']==PLAN and old['vehicle']==digest_file(T100),'原月台材料')
    rows = [(i,r) for i,r in enumerate(approved(closed/'S/runs/tad-sim')[0]) if r['category']=='S06']
    records = []
    require(len(rows)==len(old['conditions'])==47,'原月台范围')
    for (i,row),item in zip(rows,old['conditions']):
        require(item['cid']==digest(row) and item['condition']==row['id'] and
                item['positions']==[i*3+j for j in (1,2,3)],'月台条件漂移')
        if row['clause'] in ('Q24.2','Q24.3'):
            continue
        records.append(dict(condition=row['id'],cid=digest(row),positions=item['positions'],
                            clause=row['clause'],reference=reference(row,shape)))
    require(len(records)==25,'月台补充范围')
    return dict(plan=PLAN,source=closed.name,previous=digest_file(previous),formal_executed=0,records=records,
                counts=Counter(r['clause'] for r in records),scope='参考曲线与异常分类。未接入 P1 或判定车辆响应。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),allow_nan=False,ensure_ascii=False,indent=2))
