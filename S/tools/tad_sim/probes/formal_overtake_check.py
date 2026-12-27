"""参考姿态驱动的超车位置事件。核验实际净距、成对输入与可见车身，不模拟主车判断。"""
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import yaml

from adapter.editable_world import box, ego_box
from adapter.visibility import View
from first_cases import observation
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_overtake import Trial, matches
from probes.isolated import ROOT
from release_store import digest_file


def sample(start,ms,moving):
    if not moving:
        return SimpleNamespace(x=start,y=0.,yaw=0.,speed=0.)
    t = ms/1000
    # 局部量测曲线只用于激发几何条件。斜率给出后轴实际航向。
    phase = min(1,t/5)*math.pi
    dy = 1.5*math.pi/5*math.sin(phase)
    return SimpleNamespace(x=start+t,y=1.5*(1-math.cos(phase)),yaw=math.atan2(dy,1.),speed=math.hypot(1.,dy))


def extent(poly):
    xs,ys = zip(*poly)
    return min(xs),max(xs),min(ys),max(ys)


def check_row(row,vehicle):
    trial = Trial(row,vehicle)
    p = row['params']
    moving = bool(trial.phase)
    shape = vehicle['envelope_m']
    view = View(observation())
    record = {}
    low = final = None
    prior = None
    for ms in range(0,90001,50):
        state = sample(trial.start,ms,moving)
        actors = trial.step(ms,state)
        leader = actors[1]
        require(all('route' not in a and a['source_ms']==ms for a in actors.values()),'脚本未来信息或时钟')
        if prior:
            for key,old in prior.items():
                obj = actors[key]
                dx = obj['x']-old['x']
                if obj['speed'] or key!=3:
                    require(abs(dx-.05*old['speed']*math.cos(old['yaw']))<1e-8,'前车速度积分')
                if key==3 and old['speed'] and not obj['speed']:
                    record['opposite_reached_road_end_ms'] = ms
        if not ms or trial.trigger==ms:
            rear,front,right,left = extent(ego_box(state,shape))
            tail,head,_,_ = extent(box(leader))
            seen,_,_,_ = view.observe(state,list(actors.values()))
            lengths = {a['id']:a['length'] for a in seen}
            if not ms:
                require(abs(tail-front-p.get('gap_m',5))<1e-8,'初始前车净距')
                record.update(initial=digest(actors),start_m=trial.start,initial_seen_m=lengths)
                if 'rear_gap_m' in p:
                    other = actors[2]
                    gap = rear-extent(box(other))[1]
                    covered = min(other['length'],max(0.,5-shape['rear']-p['rear_gap_m']))
                    require(abs(gap-p['rear_gap_m'])<1e-8 and
                            abs(lengths.get(other['id'],0)-covered)<1e-8,'后车覆盖或初距')
                    record['rear_visible_m'] = covered
                if 'ahead_gap_m' in p:
                    require(abs(extent(box(actors[2]))[0]-head-p['ahead_gap_m'])<1e-8,'前方回归空间')
            else:
                record.update(trigger_ms=ms,trigger_seen_m=lengths,ego_extent=[rear,front,right,left],
                              lead_extent=[tail,head])
                if 'at_m' in p:
                    start = trial.start+shape['front']+p['gap_m']+leader['length']/2
                    require(prior[1]['x']-start<p['at_m']<=leader['x']-start,'实测里程首次越界')
                if 'behind_lead_gap_m' in p:
                    require(right>1.5 and front>tail and rear<head and actors[3]['created_ms']==actors[4]['created_ms']==ms
                            and abs(tail-extent(box(actors[4]))[1]-p['behind_lead_gap_m'])<1e-8,'两车同帧投放或后方净距')
            if 3 in actors:
                gap = extent(box(actors[3]))[0]-front
                require(abs(gap-p['head_gap_m'])<1e-8 and actors[3]['yaw']==math.pi,'对向车头净距或方向')
                record['opposite_gap_m'] = gap
        if 'low_mps' in p and leader['speed']==p['low_mps']:
            low = ms if low is None else low
            final = ms
        if trial.speeds and trial.trigger is not None and ms==trial.trigger+50:
            key = 2 if 'target_gap_m' in p else 1
            require(abs(abs(actors[key]['speed']-prior[key]['speed'])-p['accel_mps2']*.05)<1e-8,'首次变速')
            record['change_ms'] = ms
        prior = actors
    require((trial.trigger is not None)==(moving or 'at_m' in p),'多余或未发生的参考触发')
    if 'low_mps' in p:
        require(final-low==p['hold_s']*1000 and leader['speed']==1.5,'低速计时或恢复')
        record.update(low_ms=low,last_low_ms=final)
    if 'ahead_gap_m' in p:
        gap = extent(box(actors[2]))[0]-extent(box(leader))[1]
        require(abs(gap-p.get('target_gap_m',p['ahead_gap_m']))<1e-8 and actors[2]['speed']==.4,'最终回归空间')
        record['final_gap_m'] = gap
    if 'target_mps' in p:
        require(leader['speed']==p['target_mps'],'前车末速')
    return record


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows,scope,*_ = approved(closed/'S/runs/tad-sim')
    car = yaml.safe_load(T100.read_bytes())
    records,pairs = [],defaultdict(list)
    for i,row in enumerate(rows):
        if not matches(row):
            continue
        require(digest(row) not in scope,'禁止沿用静障借道例外')
        result = check_row(row,car)
        if row['clause'] in ('Q22.15','Q22.18'):
            params = dict(row['params'])
            allowed = params.pop('overtake')
            pairs[digest(params)].append((allowed,digest(result)))
        records.append(dict(condition=row['id'],positions=[i*3+j for j in (1,2,3)],clause=row['clause'],
                            cid=digest(row),**result))
    require(len(records)==153 and len(pairs)==29 and all(len(v)==2 and {a for a,b in v}=={True,False}
            and len({b for a,b in v})==1 for v in pairs.values()),'许可对照的数量或脚本不同')
    return dict(plan=PLAN,vehicle=digest_file(T100),source=closed.name,formal_executed=0,
                scope='局部测量条件与脚本，未判定道路权限、连续安全和 P1 行为',
                groups=Counter(r['clause'] for r in records),records=records)


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),allow_nan=False,ensure_ascii=False,indent=2))
