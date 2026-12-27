"""Q22.19–20 双车同帧感知及 LD 目标转换。主车静止，仅比较可见输入。"""
import base64
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import zlib

from adapter.visibility import View
from first_cases import observation
from formal import PLAN,approved,digest,require
from formal_native_inputs import frozen_car
from formal_overtake import Trial
from probes.formal_ld_vehicle_check import ADAPTER,TOPIC,build,parsed
from probes.formal_overtake_check import sample
from probes.formal_wall_gap_check import runtime,wire
from probes.isolated import ROOT
from release_store import digest_file
from view_messages import decode


def coverage(x,length):
    return max(0.,min(25.,x+length/2)-max(-5.,x-length/2))


def window(row,vehicle):
    trial = Trial(row,vehicle)
    view = View(observation())
    key = 2 if row['clause']=='Q22.19' else 3
    ticks = []
    marks = dict(initial=0)
    for ms in range(0,20001,50):
        pose = sample(trial.start,ms,False)
        actors = trial.step(ms,pose)
        target = actors[key]
        seen,_,_,_ = view.observe(pose,list(actors.values()))
        obj = next((v for v in seen if v['id']==target['id']),None)
        length = target['length']
        visible = coverage(target['x']-pose.x,length)
        actual = obj['length'] if obj else 0.
        require(0<=actual<=visible+1e-7,'可见长度越界')
        if visible>1e-8:
            marks.setdefault('in_range',ms)
        if obj:
            marks.setdefault('detected',ms)
        ticks.append((pose,list(actors.values()),target,visible,actual))
        if actual>=length-1e-7:
            marks['full'] = ms
            break
    require(marks.keys()=={'initial','in_range','detected','full'} and
            marks['in_range']<=marks['detected']<=marks['full'],'观察窗口不全')
    return ticks,marks


def capture(d,index,t,tick,shape):
    from adapter.tad_ros_runtime import TadRosRuntime
    pose,entities,target,visible,actual = tick
    node = runtime(shape)
    frames = {k:[] for k in (TOPIC,'/occupancy_grid','/segmented_cloud_pure')}
    node.pub = {k:NS(publish=v.append) for k,v in frames.items()}
    node.state,node.sim_ms = pose,t
    TadRosRuntime._traffic(node,None,entities)
    obs = node.observation
    require(not node.collision and all(len(v)==1 for v in frames.values()),'碰撞或话题消息数')
    fields = {k:wire(k,t,obs['cdr_zlib'][k],v[0])[0] for k,v in frames.items()}
    raw = zlib.decompress(base64.b64decode(obs['cdr_zlib'][TOPIC],validate=True))
    path = d/str(index)
    path.write_bytes(raw)
    items = decode(obs,{},t)['objects']
    by_id = {o['id']:o for o in items}
    require(len(items)==len(by_id) and set(by_id)=={a['id'] for a in entities if a!=target or actual>0},
            '前车或邻车漏报')
    obj = by_id.get(target['id'])
    require(not obj or (abs(obj['length']-actual)<1e-7 and obj['kind']=='vehicle'),'感知截长')
    return path,items,dict(ms=t,fields=fields,id=target['id'],geometry_m=visible,observed_m=actual,
        true_center_m=target['x'],center_shift_m=obj['x']-target['x'] if obj else None)


def inspect(exe,d,row,vehicle):
    ticks,marks = window(row,vehicle)
    times = sorted({v-offset for v in marks.values() for offset in (0,50) if v>=offset})
    captures = [capture(d,i,t,ticks[t//50],vehicle['envelope_m']) for i,t in enumerate(times)]
    proc = subprocess.run([exe,*[path for path,_,_ in captures]],capture_output=True,text=True,check=True)
    lines = iter(proc.stdout.splitlines())
    evidence = []
    for _,items,record in captures:
        results = [parsed(next(lines),v,ms=record['ms']) for v in items]
        target = next((r for r in results if r['id']==str(record['id'])),None)
        if target:
            speed = (target['last'][0]-target['first'][0])/10
            p = row['params']
            expected = p['rear_mps'] if 'rear_mps' in p else -p['oncoming_mps']
            require(math.isclose(speed,expected,abs_tol=1e-7),'预测速度或方向')
        evidence.append(dict(record,converted=target,all_ids=[r['id'] for r in results]))
    require(next(lines,None) is None,'多余 LD 目标')
    isolated = []
    view = View(observation())
    for pose,entities,obj,visible,actual in ticks:
        seen,_,_,_ = view.observe(pose,[obj])
        alone = seen[0]['length'] if seen else 0.
        require(abs(alone-visible)<1e-7 and actual<=alone+1e-7,'移除前车后仍有几何偏差')
        isolated.append(alone)
    partial = [i*50 for i,r in enumerate(ticks) if isolated[i]-r[-1]>1e-7]
    first_full = next(i*50 for i,length in enumerate(isolated) if length>=ticks[0][2]['length']-1e-7)
    # 同位姿和同一目标单独进入序列化，区分裁切与前车遮挡。
    controls = []
    for ms in sorted({0,first_full}):
        pose,_,obj,visible,_ = ticks[ms//50]
        path,items,record = capture(d,'alone',ms,(pose,[obj],obj,visible,isolated[ms//50]),vehicle['envelope_m'])
        if items:
            line, = subprocess.run([exe,path],capture_output=True,text=True,check=True).stdout.splitlines()
            record['converted'] = parsed(line,items[0],ms=ms)
        else:
            record['converted'] = None
        controls.append(record)
    return dict(steps=len(ticks),marks=marks,samples=evidence,alone=controls,alone_full_ms=first_full,
                reduced_frames=len(partial),reduced_ms=partial,
                max_reduction_m=max(isolated[i]-r[-1] for i,r in enumerate(ticks)))


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    vehicle = frozen_car()
    records = []
    with TemporaryDirectory() as tmp:
        d = Path(tmp)
        exe = build(d)
        for i,r in enumerate(rows):
            if r['clause'] in ('Q22.19','Q22.20'):
                p = r['params']
                records.append(dict(cid=digest(r),positions=[3*i+j for j in (1,2,3)],clause=r['clause'],
                    gap_m=p.get('rear_gap_m',p.get('head_gap_m')),speed=p.get('rear_mps',p.get('oncoming_mps')),
                    **inspect(exe,d,r,vehicle)))
    require(len(records)==30,'邻车范围')
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,
                adapter=digest_file(ADAPTER),scope='主车固定，按 50 ms 推进前车及邻车至观测全长。无实际订阅或决策。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
