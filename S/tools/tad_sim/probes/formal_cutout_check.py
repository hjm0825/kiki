"""Q22.22 切出时更远目标的可见时刻。无节点、无任务、无跟随决策。"""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from adapter.editable_world import box
from adapter.visibility import View
from first_cases import observation
from formal import PLAN, approved, digest, require
from formal_merge import Merge
from formal_native_inputs import frozen_car
from probes.formal_adjacent_view_check import capture
from probes.formal_ld_vehicle_check import ADAPTER, build, parsed
from probes.formal_merge_check import verify
from probes.isolated import ROOT
from release_store import digest_file


def rays(ego,near,far):
    # 两车完全在前视矩形内且纵向分离时，用四角射线独立判定阴影。
    def limits(obj):
        corners = box(obj)
        require(all(0<x-ego.x<25 and abs(y)<10 for x,y in corners),'前视范围')
        angles = [y/(x-ego.x) for x,y in corners]
        return min(angles),max(angles)
    require(max(x for x,y in box(near))<min(x for x,y in box(far)),'纵向顺序')
    a,b = limits(near)
    c,d = limits(far)
    return 'hidden' if a<=c and d<=b else 'full' if b<=c or a>=d else 'partial'


def trace(row,vehicle):
    p = row['params']
    require(p.get('at_m')==20 and p['speed_mps']==p.get('ahead_mps',.8)==.8,'切出标尺')
    ref = verify(row,vehicle)
    model = Merge(p,vehicle)
    view = View(observation())
    marks = dict(trigger=ref['trigger_ms'],touch=ref['events']['touch']['ms'],
                 out=ref['events']['out']['ms'],end=25000+1250*p['shift_length_m'])
    states = []
    ticks = {}
    for ms in range(0,marks['end']+51,50):
        ego = SimpleNamespace(x=10+ms*.0008,y=0.,yaw=0.,speed=.8)
        actors = model.step(ms,ego)
        if ms<24950 and ms:
            continue
        seen = view.observe(ego,actors)[0]
        ids = [a['id'] for a in seen]
        target = actors[-1]
        stage = 'absent' if len(actors)==1 else rays(ego,*actors)
        require(ids==([1,2] if stage in ('partial','full') else [1]),'目标显隐与射线不符')
        if stage=='full':
            require(all(abs(seen[1][k]-target[k])<1e-7 for k in ('x','y','width','length')),'完整外廓')
        if not states or states[-1]!=stage:
            states.append(stage)
            marks[stage] = ms
        ticks[ms] = (ego,actors,target,target['length'],seen[-1]['length'] if ids[-1]==target['id'] else 0.)
    require(model.start==25000 and states==(['hidden','partial','full'] if 'ahead_gap_m' in p else ['absent']),
            '切出可见阶段')
    return ticks,marks


def inspect(exe,folder,row,vehicle):
    ticks,marks = trace(row,vehicle)
    samples = []
    for ms in sorted(set(marks.values())|{v-50 for v in marks.values() if v}):
        path,items,record = capture(folder,ms,ms,ticks[ms],vehicle['envelope_m'])
        lines = subprocess.run([exe,path],capture_output=True,text=True,check=True).stdout.splitlines()
        require(len(lines)==len(items),'LD 数目')
        record['ld'] = [parsed(line,item,ms=ms) for line,item in zip(lines,items)]
        samples.append(record)
    return dict(observations=len(ticks),marks_ms=marks,samples=samples)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    vehicle = frozen_car()
    records = []
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        exe = build(folder)
        for i,row in enumerate(rows):
            if row['clause']=='Q22.22' and 'at_m' in row['params']:
                records.append(dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],params=row['params'],
                                    **inspect(exe,folder,row,vehicle)))
    require(len(records)==8 and sum('full' in r['marks_ms'] for r in records)==4,'组数')
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,
                adapter=digest_file(ADAPTER),scope='同速量测。目标可见不表示跟随目标切换。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
