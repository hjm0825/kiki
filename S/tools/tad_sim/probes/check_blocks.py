"""只读核对隔离 faults 运行中的原始 ROS 消息、索引与控制应用。"""
from collections import Counter
import base64
import hashlib
import json
from pathlib import Path
import sys
import zlib

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from history import read_run


def inspect(root):
    from rclpy.serialization import deserialize_message
    from carla_sim_msgs.msg import ControlCommand, AppliedControl
    from nav_msgs.msg import OccupancyGrid
    from sensor_msgs.msg import PointCloud2
    from perception_fuse_msgs.msg import DetectedObjectArray
    from ld_local_decision_output_msgs.msg import LocalDecisionFrameMsg
    from ld_planning_msgs.msg import TrajectoryInfos
    from sta_nav_msgs.msg import RoutePath
    assert (root/'before.json').read_bytes()==(root/'after.json').read_bytes()
    probe = json.loads((root/'result.json').read_bytes())
    assert probe['service_stopped']
    run = read_run(root/'S/runs/tad-sim/runs',probe['faults']['token'])
    audit = run.audit()
    assert audit['status']=='verified',audit['gaps']
    classes = {'/sim/control_cmd':ControlCommand,'/sim/applied_control':AppliedControl,
               '/local_decision/local_decision_frame':LocalDecisionFrameMsg,
               '/trajectory_infos':TrajectoryInfos,'/global_route_path':RoutePath}
    sensors = {'/perception/prediction/objects':DetectedObjectArray,
               '/occupancy_grid':OccupancyGrid,'/segmented_cloud_pure':PointCloud2}
    def raw(text):
        return zlib.decompress(base64.b64decode(text,validate=True))
    frames = list(run.frames())
    seq, requests, counts, accepted = [], {}, Counter(), 0
    for i,f in enumerate(frames):
        assert f['sim_ms']==i*50
        obs = f['observation']
        if obs['state'] in ('empty','observed'):
            for name,cls in sensors.items():
                msg = deserialize_message(raw(obs['cdr_zlib'][name]),cls)
                stamp = msg.header.stamp
                assert stamp.sec*1000+stamp.nanosec/1e6==obs['sample_ms']+1000
                counts[name]+=1
        else:
            assert 'cdr_zlib' not in obs
        messages = sorted((m['sequence'],topic,m) for topic,rows in f['wire'].items() for m in rows)
        for n,topic,m in messages:
            seq.append(n)
            data = raw(m['cdr_zlib'])
            if topic not in classes:
                continue
            counts[topic]+=1
            msg = deserialize_message(data,classes[topic])
            if topic=='/sim/control_cmd':
                requests[msg.scene_epoch,msg.task_id,msg.sequence] = msg
            if topic=='/sim/applied_control':
                c=f['control']
                assert (msg.applied_frame,msg.source_sequence,msg.accepted,msg.reason)==(
                    c['frame'],c['sequence'],c['accepted'],c['reason'])
                if msg.accepted:
                    req = requests[msg.scene_epoch,msg.task_id,msg.source_sequence]
                    assert all(getattr(req,k)==getattr(msg,k) for k in ('throttle','brake','steer'))
                    stamp = req.header.stamp
                    assert stamp.sec*1000+stamp.nanosec/1e6==c['sdk_source_ms']+1000
                    accepted+=1
    assert accepted and all(counts[name] for name in classes)
    assert seq==list(range(1,len(seq)+1))
    assert counts['/sim/applied_control']==len(frames)
    for t in (1800,1650,1200,1100,0):
        assert run.at(t)['frame']['observation']==frames[t//50]['observation']
    return dict(run=run.run_id,snapshot=probe['faults']['snapshot'],frames=len(frames),
                channels=len(audit['channels']),members=sum(c['count'] for c in audit['channels']),
                events=len(run.events),wire=len(seq),messages=counts,accepted=accepted,
                unsupported=audit['unsupported'],sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                for p in run.path.glob('*.blocks')})


if __name__=='__main__':
    print(json.dumps(inspect(Path(sys.argv[1])),ensure_ascii=False,indent=2))
