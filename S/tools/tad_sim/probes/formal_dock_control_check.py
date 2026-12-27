"""Q24.2 从试跑记录重投影轨迹和控制目标，不假设控制积分步长等于仿真步长。"""
from collections import Counter
import json
from pathlib import Path
import sys

from adapter.tracker_core import State
from formal import PLAN,digest,require
from formal_dock_control import measure,precision
from formal_gate import DOCS,PILOT,REVIEWS
from history import read_run
from probes.formal_dock_check import stats
from probes.isolated import ROOT
from release_store import digest_file


def compare(run,entry):
    from first_wire import TRAJ
    from pilot_readback import decode
    states,paths,series = {},{},[]
    kinds = {k:Counter() for k in ('planner','tracker')}
    examples = {}
    for f in run.frames({'decision','world','control','plan','motion','wire:'+TRAJ}):
        t = f['sim_ms']
        require(t==f['sdk_ms']==len(states)*50,'时钟不连续')
        states[t] = State(*(f[k] for k in ('x','y','yaw','speed')))
        for rec in f.get('wire',{}).get(TRAJ,[]):
            msg = decode(rec)
            at = msg.header.stamp.sec*1000+msg.header.stamp.nanosec/1e6-rec['clock_origin_ms']
            require(rec['source']=='S.rx' and at==rec['sdk_ms'] and at not in paths
                    and at in states and rec['observed_sdk_ms']<=t,'轨迹时刻、重复或来源')
            paths[at] = msg
        if 185<=f['x']<=205:
            require(f['pilot_business']['input_m']==entry['nominal_m'],'中心段距离')
            point = measure(f,states,paths,run.run_id)
            series.append(point)
            for k,at,odom in [('planner',point['plan_ms'],point['plan_ms']),
                              ('tracker',point['trajectory_ms'],point['odom_ms'])]:
                require(paths[at].trajectory.points[0].get_fields_and_field_types()['longitudinal_velocity_mps']
                        in ('float','float32'),'轨迹速度并非单精度')
                kind = precision(paths[at],states[odom],entry['limit_mps'])
                kinds[k][kind] += 1
                examples.setdefault(k+' '+kind,point)
        for old in list(paths):
            if old<t-1500:
                del paths[old]
    values = {k:stats([(s['ms'],s[k]) for s in series]) for k in ('speed','planner','initial','tracker','odom')}
    require(values['speed']==entry['central_speed'] and values['planner']==entry['central_target']
            and len(states)==entry['frames'],'原中心段对照')
    limit = entry['limit_mps']
    high = {k:sum(s[k]>limit for s in series) for k in values}
    peak = max(series,key=lambda s:abs(s['tracker']-s['initial']))
    return dict(slot=entry['slot'],token=run.run_id,cid=entry['cid'],limit=limit,values=values,above=high,
                same_path=sum(s['same_path'] for s in series),frames=len(series),
                odom_minus_trajectory_ms=Counter(str(s['odom_ms']-s['trajectory_ms']) for s in series),
                changed=sum(abs(s['tracker']-s['initial'])>1e-8 for s in series),
                precision=kinds,examples=examples,peak=peak,peak_speed=max(series,key=lambda s:s['speed']),series_digest=digest(series))


def check(previous):
    old = json.loads(previous.read_bytes())
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (ROOT.parent/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS and old['plan']==PLAN and old['formal_executed']==0,'原试跑')
    root = ROOT.parent/PILOT/'runs'
    records = []
    for e in old['pilot']:
        token = e['token']
        require(digest(reviews[token])==e['review_digest'] and
                not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑关闭或身份')
        run = read_run(root,token)
        require(run.locked and run.status=='complete' and e['manifest']==digest_file(run.path/'manifest.json')
                and e['cid']==run.manifest['pilot']['condition_sha256'],'试跑清单')
        records.append(compare(run,e))
    require([v['slot'] for v in records]==[16,17,18],'试跑范围')
    return dict(plan=PLAN,previous=digest_file(previous),records=records,formal_executed=0,
                scope='月台中央 20 m，按控制状态和轨迹重算目标。未重演闭环，未归因于单一模块。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,allow_nan=False,indent=2))
