"""按归档 ROS 原始轨迹重新投影，分列地图、局部决策、规划和执行速度。"""
from collections import Counter
import json
import math

from adapter.tracker_core import Point,State,trajectory_speed
from formal import PLAN,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def project(msg,state):
    require(msg.header.frame_id=='map','轨迹坐标系')
    points = [Point(p.pose.position.x,p.pose.position.y,p.longitudinal_velocity_mps)
              for p in msg.trajectory.points]
    require(all(math.isfinite(n) for p in points for n in (p.x,p.y,p.speed)),'轨迹非有限值')
    return trajectory_speed(points,state)


def speeds(run):
    from first_wire import LD,LP,TRAJ
    from pilot_readback import decode
    module = json.loads((run.path/'module-readback.json').read_bytes())
    require(module['token']==run.run_id and not module['differences'],'实载模块')
    params = {k:module['parameters']['local_decision_node/'+k] for k in
              ('behavior_selector.cruise_speed','constraint_builder.default_max_speed')}
    for k in ('local_path_planner/control.max_linear_drive','local_path_planner/dynamic_decision_adapter.enabled',
              'local_decision_node/dynamic_decision.authoritative_default_motion_speed',
              'local_decision_node/dynamic_decision.authoritative_obstacle_behavior'):
        params[k] = module['parameters'][k]
    states,paths,used = {},{},{}
    contexts,by_stamp = Counter(),{}

    nav,decisions,plans = Counter(),Counter(),Counter()
    maximum = None
    valid = 0
    for f in run.frames({'plan','wire:'+LD,'wire:'+LP,'wire:'+TRAJ}):
        t = f['sim_ms']
        require(t==f['sdk_ms']==50*len(states),'时钟连续')
        states[t] = State(*(f[k] for k in ('x','y','yaw','speed')))
        for topic in (LD,LP,TRAJ):
            for rec in f.get('wire',{}).get(topic,[]):
                require(rec['source']==('S.monitor' if topic==LP else 'S.rx')
                        and 0<=rec['observed_sdk_ms']<=t,'归档来源')
                m = decode(rec)
                if topic==LP:
                    n = m.nav_limit
                    nav[str((n.name,n.maxspeed))] += 1
                elif topic==LD:
                    b = m.behavior_decision
                    if b.decision_valid:
                        road = m.road_width_context
                        key = (b.behavior_type,b.allow_obstacle_avoidance,b.need_stop,b.target_lookahead_distance,
                               road.road_width_valid,road.failure_reason,road.left_available_width,
                               road.right_available_width,road.available_drivable_width,m.vehicle_state.vehicle_width)
                        contexts[str(key)] += 1
                        stamp = b.source_trajectory_stamp_ns/1e6-rec['clock_origin_ms']
                        require(stamp not in by_stamp,'同一轨迹多次有效决策')
                        by_stamp[stamp] = (b.decision_sequence,b.target_speed)
                    decisions[str((b.decision_valid,b.decision_reason,b.target_speed,m.planner_constraint.max_speed))] += 1
                else:
                    at = m.header.stamp.sec*1000+m.header.stamp.nanosec/1e6-rec['clock_origin_ms']
                    require(at==rec['sdk_ms'] and at not in paths and at not in used and at in states,'轨迹来源时间或重复')
                    paths[at] = m
        plans[f['plan_status']] += 1
        if not f['plan_valid']:
            continue
        valid += 1
        stamp = f['plan_ms']
        require(stamp in states and (stamp in paths or stamp in used) and states[stamp].speed==f['plan_speed'],'规划时刻主车状态或原轨迹缺失')
        if stamp not in used:
            used[stamp] = project(paths.pop(stamp),states[stamp])
        value = used[stamp]
        require(abs(value-f['target_speed'])<1e-9,'轨迹速度投影')
        if maximum is None or value>maximum['target_mps']:
            maximum = dict(ms=t,plan_ms=stamp,target_mps=value,ego_at_plan=states[stamp].speed,ego_now=f['speed'])
    require(len(states)==1801 and used and decisions and nav,'跟车记录缺失')
    shared = sorted(used.keys() & by_stamp.keys())
    exceed = [k for k in shared if used[k]>by_stamp[k][1]+1e-8]
    aligned = dict(shared=len(shared),higher=len(exceed),other_valid=len(by_stamp)-len(shared),
                   first_higher=[dict(ms=k,seq=by_stamp[k][0],decision=by_stamp[k][1],projected=used[k])
                                 for k in exceed[:2]])
    return dict(contexts=contexts,same_stamp=aligned,params=params,nav=nav,decisions=decisions,plans=plans,valid_frames=valid,
                used_paths=len(used),other_paths=len(paths),projection_digest=digest(used),maximum=maximum)


def check():
    folder = ROOT.parent/DOCS
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (folder/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'原试跑复核')
    root = ROOT.parent/PILOT/'runs'
    records = []
    for token,v in sorted(reviews.items(),key=lambda x:x[1]['slot']):
        if v['slot'] not in (10,11,12):
            continue
        require(not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'归档写入中')
        run = read_run(root,token)
        require(run.locked and run.status=='complete' and run.manifest['pilot']==v['config']
                and run.run_id==token and run.outcome['status']=='observed','试跑身份')
        records.append(dict(token=token,slot=v['slot'],manifest=digest_file(run.path/'manifest.json'),**speeds(run)))
    require(len(records)==3,'三份跟车试跑')
    return dict(plan=PLAN,records=records,formal_executed=0,scope='决策与道路消息分别汇总，未断言下游采用了决策限速。')


if __name__=='__main__':
    print(json.dumps(check(),ensure_ascii=False,allow_nan=False,indent=2))
