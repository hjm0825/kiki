"""重用既有 C1 回调夹具，读取 LP 实际发布的直线样本，单次 tick，不外推实车。"""
from pathlib import Path
import json
import math
import re
import sys
from types import SimpleNamespace as NS
import yaml

base = Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'lp'))
from verify import Clock, load_tracker, stamp, pose

spec = yaml.safe_load((base.parents[4]/'S/vehicle/t100.yaml').read_text())
Tracker, phases = load_tracker()


def tick(f, invalid=False):
    Clock.ms = 1000
    tracker = Tracker()
    header = NS(stamp=stamp(1000), frame_id='map')
    goal = pose(f['goal'])
    points = [NS(pose=pose(x, y=y), longitudinal_velocity_mps=v) for x,y,v in f['points']]
    if invalid:
        points[2].longitudinal_velocity_mps = float('nan')
    tracker.on_geometry(NS(wheelbase_m=spec['dimensions']['wheelbase_m'],
        max_steer_rad=math.radians(spec['equivalent_front_steer_limit_deg']), speed_kmh=[0.],steer_fraction=[1.]))
    tracker.on_task_context(NS(scene_epoch=tracker.epoch, task_id=tracker.task,goal=NS(header=header,pose=goal),
        control_allowed=True,phase_code=phases['CONTROLLER_ACTIVE']))
    tracker.on_stage(NS(header=header,user_task_type=NS(type=0),has_curve=True,
                        curve=NS(points=[p.pose.position for p in points])))
    tracker.on_lease(NS(header=header,scene_epoch=tracker.epoch,task_id=tracker.task,sequence=1,enabled=True,suspended=False))
    tracker.on_odom(NS(header=NS(stamp=header.stamp,frame_id='odom'),child_frame_id='base_link',
                       pose=NS(pose=pose(0)),twist=NS(twist=NS(linear=NS(x=.3)))))
    tracker.on_traj(NS(header=NS(stamp=header.stamp,frame_id=f['frame']),
        task_type=NS(command=f['task']),chassis_type=NS(type=f['chassis']),
        run_direction_type=NS(type=f['direction']),destination_info=NS(command=f['destination'],position=goal),
        estop_command=NS(command=f['estop']),trajectory=NS(points=points)))
    tracker.tick()
    status = json.loads(tracker.sent_messages['/sim/tracker_status'][-1].data)
    cmd = tracker.sent_messages['/sim/control_cmd'][-1]
    return dict(reason=status['reason'],target=status['target_speed'],throttle=cmd.throttle,brake=cmd.brake)


out = Path(sys.argv[1])
rows = {}
curvature = {}
for f in map(json.loads,(out/'samples.jsonl').read_text().splitlines()):
    if f['name'] in ('left','right','low'):
        pts = f['points']
        peak = 0.
        for a,b,c in zip(pts,pts[1:],pts[2:]):
            u,v = b[0]-a[0], b[1]-a[1]
            x,y = c[0]-b[0], c[1]-b[1]
            length = math.hypot(u,v)*math.hypot(x,y)*math.hypot(x+u,y+v)
            if length>1e-12:
                peak = max(peak,2*abs(x*v-u*y)/length)
        curvature[f['name']] = dict(first=pts[0],last=pts[-1],max_k=peak)
    if f['name'] in ['follow','zero','stop','restore','normal','reverse','cancel_first','pause','short',
                     'geometry','inside_timeout','takeover','ld_bad_path','ld_severe','ld_stale_perception']:
        rows.setdefault(f['name'],[]).append(tick(f))
    if f['name']=='normal':
        rows['invalid_nan']=[tick(f,True)]
offsets={}
for line in (out/'lp.log').read_text(errors='replace').splitlines():
    match=re.search(r'PROBE_START (\w+) ',line)
    if match:
        key=match[1]
    match=re.search(r'check offset[12]:\s*([-.0-9]+)',line)
    if match:
        offsets.setdefault(key,[]).append(float(match[1]))
(out/'control.json').write_text(json.dumps(dict(tracker=rows,candidates=offsets,published=curvature),indent=2)+'\n')
