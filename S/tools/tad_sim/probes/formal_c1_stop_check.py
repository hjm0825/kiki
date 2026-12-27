"""隔离跟踪器输入对照。零速轨迹、轨迹断流、停车标志与独立锁定不可互代。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace as NS

from formal import PLAN,approved,digest,require
from probes.formal_c1_stream_check import check as stream,clock,fixture_node,stamp

MODES = ('zero','missing','estop','task8','task9','unsupported','ahead_stop','ahead_motion')


def exercise(values,mode,duration):
    from c1_control import tracker_node as n
    require(mode in MODES and duration in (100,500,1000,2000),'输入条件')
    node = fixture_node(values)
    moving = deepcopy(node.traj)
    samples = []
    with clock(n) as timer:
        node.now = lambda:(1000+timer.ms)/1000
        node.get_clock = lambda:NS(now=lambda:NS(to_msg=lambda:stamp(1000+timer.ms)))
        for t in range(0,500+duration+250,50):
            timer.ms = t
            wall,sim = timer.monotonic(),node.now()
            require(node.lease.receive(1,node.task,t//50+1,True,sim,sim,wall),'租约输入')
            node.odom.header.stamp = stamp(1000+t)
            node.odom_wall = wall
            active = 500<=t<500+duration
            if not active or mode!='missing':
                node.previous_traj = node.traj
                node.previous_traj_wall = getattr(node,'traj_wall',None)
                node.traj = deepcopy(moving)
                node.traj_wall = wall
                ahead = active and mode.startswith('ahead_')
                node.traj.header.stamp = stamp(1000+t+50*int(ahead))
                if active:
                    if mode=='zero':
                        for p in node.traj.trajectory.points:
                            p.longitudinal_velocity_mps = 0.
                    if mode in ('estop','ahead_stop'):
                        node.traj.estop_command.command = 1
                    if mode.startswith('task') or mode=='unsupported':
                        node.traj.task_type.command = 1 if mode=='unsupported' else int(mode[-1])
            n.TrackerNode.tick(node)
            status = json.loads(node.status_pub.items[-1].data)
            cmd = node.command_pub.items[-1]
            require(status['fault']==('unsupported task command' if mode=='unsupported' and t>=500 else '') and status['sequence']==cmd.sequence==t//50+1
                    and not node.feedback_pub.items,'意外故障、回执或序号变化'+str((mode,t,status['fault'],status['reason'],len(node.feedback_pub.items))))
            samples.append(dict(ms=t,reason=status['reason'],brake=cmd.brake,throttle=cmd.throttle,
                                target=status['target_speed']))
    verify(samples,mode,duration)
    return dict(mode=mode,duration_ms=duration,frames=len(samples),digest=digest(samples),
                changes=[r for i,r in enumerate(samples) if not i or samples[i-1]['reason']!=r['reason']],
                affected=sum(500<=r['ms']<500+duration and r['reason']!='tracking' for r in samples),
                recovery=samples[-5])


def verify(samples,mode,duration):
    require([r['ms'] for r in samples]==list(range(0,750+duration,50)),'逐步时刻')
    for r in samples:
        t = r['ms']
        expected = 'tracking'
        if 500<=t<500+duration:
            expected = dict(zero='trajectory_stop',missing='tracking' if t<=950 else 'stale_trajectory',
                estop='planner_stop',task8='planner_stop',task9='planner_stop',unsupported='unsupported task command',ahead_stop='stale_trajectory',
                ahead_motion='tracking')[mode]
        if mode=='unsupported' and t>=500:
            expected = 'unsupported task command'
        require(r['reason']==expected,'跟踪状态变化 '+str((mode,t,r)))
        if expected=='tracking':
            require(r['target']>0 and r['throttle']>0 and r['brake']==0,'运动目标未请求驱动')
        else:
            require(r['target']==0 and r['throttle']==0 and r['brake']==1,'停车请求不符')


def check(closed,ref):
    original = stream(closed)
    require(json.loads(ref.read_bytes())==original,'既有跟踪对照发生变化')
    rows,_,_,_ = approved(closed/'S/runs/tad-sim')
    samples = [exercise(original['params'],k,t) for k in MODES for t in (100,500,1000,2000)]
    records = []
    for i,row in enumerate(rows):
        p = row['params']
        if row['clause']=='Q27.4' and p['fault']=='局部规划求解失败':
            records.append(dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],
                                duration_ms=int(p['duration_s']*1000),fault_injected=False))
    require(len(records)==4 and {v['duration_ms'] for v in records}=={100,500,1000,2000},'短时对照范围')
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,stream=digest(original),
                files=original['files'],samples=samples,scope='固定里程计及有效租约，合成跟踪输入。未执行 LP 求解故障或四级事件。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve(),Path(sys.argv[2])),indent=2,ensure_ascii=False,allow_nan=False))
