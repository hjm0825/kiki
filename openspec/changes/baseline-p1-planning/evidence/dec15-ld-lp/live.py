"""P1+C1 直线任务，按 S 运动学推进并记录 Action、指令、控制授权、位置和反馈。"""
import json
import sys
from pathlib import Path
import subprocess
import copy
import yaml
from adapter import tad_ros_runtime as sim
from ld_control_feedback_msgs.msg import ControlFeedback
from ld_decider_msgs.msg import PlanningInput, DeciderOutput

root = Path(__file__).resolve().parents[5] / 'S'
spec = yaml.safe_load((root / 'vehicle/t100.yaml').read_text())
sim._private_domain = lambda _: (162, open('domain.lock', 'a'))


def fixture():
    positions = [[0.,0.],[4.,0.],[8.,0.]]
    features = [dict(geometry=dict(type='Point',coordinates=p), properties=dict(id=k,name=k,yaw=0.))
                for k,p in zip('ABC',positions)]
    for i,name in enumerate(('AB','BC')):
        attr = dict(id=name, name=name, startid=name[0], endid=name[1], direct=108, chassistype=20,
                    linetype='normal', maxspeed=1., minspeed=0, maxtheta=1, mintheta=-1, selftheta=.5,
                    slowdis=2, followdis=.4, obsvalue=200, obstype=0, plantype=0, controltype=0,
                    leftlanenum=0, rightlanenum=0, runtype=0, xytolerance=.2, thtolerance=.2, lanewidth=3.5)
        features.append(dict(geometry=dict(type='LineString',coordinates=positions[i:i+2]),properties=attr))
    Path('map.json').write_text(json.dumps(dict(features=features)))


def run(case):
    out = Path(case)
    out.mkdir()
    r = sim.TadRosRuntime(root,'map.json',out,(0,0,0),(8,0,0),spec,162,out)
    try:
        cmd=['ros2','launch','c1_control','control.launch.py','task_id:='+case,'scene_epoch:=162']
        r.children.append(subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=r.log,stderr=subprocess.STDOUT,
                                          start_new_session=True))
        (out/'control-registration.json').write_text(json.dumps(dict(registration='C1_Control',
            pid=r.children[-1].pid,command=cmd)))
        events=[]
        def record(tag,m,*data):
            events.append([tag, int(sim._ms(m.header.stamp)-1000), *data])
        r.node.create_subscription(ControlFeedback,'/control_feedback',lambda m:record('feedback',m,m.feedback),20)
        r.node.create_subscription(PlanningInput,'/local_planner/planning_input',
            lambda m:record('input',m,m.user_task_type.type,m.has_curve),20)
        r.node.create_subscription(sim.TrajectoryInfos,'/trajectory_infos',
            lambda m:record('traj',m,m.task_type.command,len(m.trajectory.points),
                            round(max((abs(p.longitudinal_velocity_mps) for p in m.trajectory.points),default=0.),5)),20)
        r.node.create_subscription(sim.ControlLease,'/sim/control_lease',lambda m:record('lease',m,m.enabled),20)
        pause=r.node.create_publisher(sim.PointStamped,'/pause_point',10)
        if case=='repeated':
            latest={}
            for cls,tag in [(PlanningInput,'planning_input'),(DeciderOutput,'decider_output')]:
                r.node.create_subscription(cls,'/local_planner/'+tag,
                    lambda m,k=tag:latest.__setitem__(k,m),10)
            inp=r.node.create_publisher(PlanningInput,'/local_planner/planning_input',10)
            dec=r.node.create_publisher(DeciderOutput,'/local_planner/decider_output',10)
        action=trigger=finished=None
        rows=[]
        with open(case+'.jsonl','w') as log:
            for ms in range(0,36000,50):
                frame=r.step(ms,[])
                speed=frame['speed']
                if trigger is None and speed>.4 and r.goal_handle:
                    trigger=ms
                    if case=='repeated':
                        cancel=copy.deepcopy(latest['planning_input'])
                        cancel.has_curve=False
                        cancel.user_task_type.type=2
                        late=copy.deepcopy(latest['decider_output'])
                        dec.publish(late)
                        events.append(['old_decider',ms,int(sim._ms(late.header.stamp)-1000)])
                    elif case=='cancel':
                        r.goal_handle.cancel_goal_async()
                        events.append(['cancel',ms])
                    else:
                        pause.publish(sim.PointStamped())
                        events.append(['pause',ms])
                elif trigger and case=='pause' and ms-trigger==1800:
                    pause.publish(sim.PointStamped())
                    events.append(['resume',ms])
                if case=='repeated' and trigger:
                    if ms-trigger in (50,200):
                        cancel.header.stamp=sim._stamp(ms+1000)
                        inp.publish(cancel)
                        events.append(['inject_cancel',ms])
                    if ms-trigger in (100,250):
                        dec.publish(late)
                        events.append(['old_decider',ms,int(sim._ms(late.header.stamp)-1000)])
                    if ms-trigger==450:
                        r.goal_handle.cancel_goal_async()
                        events.append(['cancel',ms])
                if r.result_future and r.result_future.done() and finished is None:
                    result=r.result_future.result()
                    action=[result.status,result.result.finsh]
                    events.append(['action',ms,*action])
                    finished=ms
                c=frame['control']
                row=[ms,round(frame['x'],6),round(speed,6),c['accepted'],frame['tracker_reason'],events.copy()]
                events.clear()
                rows.append(row)
                print(json.dumps(row,separators=(',',':')),file=log,flush=True)
                if finished and ms-finished>2000:break
        key=[e for row in rows for e in row[-1] if e[0] in ('action','feedback','cancel','pause','resume')]
        print(case,key,rows[-1][:3],r.failed,flush=True)
        if not action or not trigger:raise RuntimeError('Action not observed')
    finally:
        r.close()


fixture()
for case in sys.argv[1:] or ['cancel','pause','repeated']:
    run(case)
