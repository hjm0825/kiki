"""Read the actual ROS message classes without launching planners or a DDS node."""
from collections import defaultdict
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest


def test_published_samples():
    root = Path(__file__).resolve().parents[2]
    prefix = root/'runs/tad-sim/modules/P1_Planning/install'
    if not (prefix/'local_setup.bash').is_file():
        pytest.skip('需要已安装的 P1 消息类型')
    subprocess.run(['bash','-ec','''
        source /opt/ros/humble/setup.bash
        COLCON_CURRENT_PREFIX="$1" source "$1/local_setup.bash"
        export PYTHONPATH="$2:$PYTHONPATH"
        exec "$3" -B "$4"
    ''','--',str(prefix),str(root),sys.executable,__file__],check=True)


def exercise():
    import base64
    import zlib
    from rclpy.serialization import deserialize_message
    from adapter import tad_ros_runtime as sdk
    from adapter.sensor_config import factory
    from adapter.adapter_core import Pose2D
    from adapter.observation import Sensor
    from adapter.weather import factory as weather_config,Weather
    from types import SimpleNamespace

    from adapter.recording import Wire
    from adapter.planning_result import summary
    from geometry_msgs.msg import PoseStamped
    from rclpy.serialization import serialize_message
    topic = '/local_planner/planning_result'
    node = Mock()
    captured = []
    recorder = Wire(node,1000)
    recorder.subscribe(sdk.PlanningResult,topic,captured.append,10)
    receive = node.create_subscription.call_args.args[2]
    result = sdk.PlanningResult(result_stage=1, error_code=-3, plan_status=7,
                                obstacle_index=-4, obstacle_distance=3.25,
                                is_bypass=False, compute_result_valid=True,compute_success=False)
    result.header.frame_id = result.local_path.header.frame_id = 'map'
    result.header.stamp = sdk.Time(sec=3,nanosec=555000000)
    result.compute_stamp = sdk.Time(sec=2,nanosec=30000000)
    pose = PoseStamped()
    pose.header.frame_id = 'map'
    for n in (0,1,2,1762):
        result.local_path.poses = [pose]*n
        raw = serialize_message(result)
        receive(raw)
        item = captured.pop()
        assert isinstance(item,sdk.PlanningResult) == (n==0)
        for k in ('result_stage','error_code','plan_status','obstacle_index','obstacle_distance',
                  'compute_result_valid','compute_success'):
            assert getattr(item,k)==getattr(result,k)
        assert item.compute_stamp.sec==2 and item.compute_stamp.nanosec==30000000
        row, = recorder.drain()['wire'][topic]
        assert row['ros_ns']==3555000000 and row['type']=='ld_decider_msgs/msg/PlanningResult'
        assert zlib.decompress(base64.b64decode(row['cdr_zlib']))==raw
        assert summary(raw[:-1],sdk.PlanningResult) is None
    pose.header.frame_id = 'odom'
    receive(serialize_message(result))
    assert captured.pop()==result
    from carla_sim_msgs.msg import ModuleHealth
    wire = Wire(None,1000)
    trajectory = sdk.TrajectoryInfos()
    wire.save('/trajectory_infos',trajectory,'S.rx')
    assert wire.drain()['safety_events']==[]
    trajectory.estop_command.command = 1
    wire.save('/trajectory_infos',trajectory,'S.rx')
    wire.save('/sim/module_health',ModuleHealth(health='FAULT'),'S.monitor')
    wire.save('/sim/tracker_status',sdk.String(data='{"fault":"bad_state"}'),'S.rx')
    assert [x['reason'] for x in wire.drain()['safety_events']]==['emergency_stop','severe','tracker_fault']
    assert not wire.drain()['safety_events']

    def brake_distance(wet):
        runtime = sdk.TadRosRuntime.__new__(sdk.TadRosRuntime)
        runtime.state = sdk.State(0.,0.,0.,1.5)
        import yaml
        runtime.spec = yaml.safe_load((Path(__file__).resolve().parents[2]/'vehicle/t100.yaml').read_text())
        cfg = weather_config()
        cfg['effects']['physics'] = True
        runtime.weather = Weather(cfg)
        status = runtime.weather.step(0,dict(quality='valid',values=dict(cfg['initial'],rain_mmh=30 if wet else 0)))
        assert status['applied_motion'] is None
        cmd = SimpleNamespace(brake=1.,throttle=0.,steer=0.)
        for _ in range(20):
            runtime._advance(cmd,.05)
        assert runtime.state.speed==0
        return runtime.state.x
    assert brake_distance(False)==pytest.approx(.375)
    assert brake_distance(True)==pytest.approx(1.5**2/(2*.25*9.80665))

    def publish(mode, x, **changes):
        runtime = sdk.TadRosRuntime.__new__(sdk.TadRosRuntime)
        runtime.state = Pose2D(10.,0.,0.)
        runtime.sim_ms = 100
        runtime.pub = defaultdict(Mock)
        runtime.spec = dict(envelope_m=dict(front=2.,rear=1.,left=1.,right=1.))
        runtime.collision = False
        runtime.sensor = Sensor(dict(factory(),mode=mode,**changes)) if mode else None
        runtime.grid_spec = runtime.sensor.view.grid if mode else sdk.GridSpec()
        obj = dict(id=123, x=x, y=0., length=2., width=2., height=1., speed=1., yaw=0.,
                   route=[[x,30.]], remove_at_ms=150)
        minimum, polys, cells = runtime._traffic(sdk._stamp(100+sdk._CLOCK_ORIGIN_MS), [obj])
        messages = {}
        for topic, pub in runtime.pub.items():
            msg, = pub.publish.call_args.args
            if mode:
                raw = zlib.decompress(base64.b64decode(runtime.observation['cdr_zlib'][topic]))
                # Compare fields at wire precision (e.g. float32 resolution).
                decoded = deserialize_message(raw,type(msg))
                assert decoded == deserialize_message(sdk.serialize_message(msg),type(msg)), topic
                msg = decoded
            assert sdk._ms(msg.header.stamp) == 100+sdk._CLOCK_ORIGIN_MS
            messages[topic] = msg
        detections = messages['/perception/prediction/objects'].objects
        grid = messages['/occupancy_grid']
        cloud = messages['/segmented_cloud_pure']
        if mode:
            from view_messages import decode
            view = decode(runtime.observation,{},100)
            assert len(view['cloud'])==cloud.width
            assert view['pose']==dict(x=10.,y=0.,yaw=0.)
            assert view['grid']['width']==grid.info.width and view['grid']['height']==grid.info.height
            restored = bytearray(len(grid.data))
            for a,b,n in view['grid']['spans']:
                restored[a:b]=bytes([n%256])*(b-a)
            assert bytes(restored)==grid.data.tobytes()
            assert [o['id'] for o in view['objects']]==[o.id for o in detections]
            for item,msg in zip(view['objects'],detections):
                assert item['prediction']==[[p.point.x,p.point.y] for p in msg.predicted_trajectory]
            broken = dict(runtime.observation['cdr_zlib'])
            broken['/segmented_cloud_pure'] = 'broken'
            stale = decode(dict(runtime.observation,cdr_zlib=broken),{},601)
            assert stale['expired'] and stale['grid']==view['grid'] and 'cloud' not in stale
            assert 'grid' not in decode(runtime.observation,{},99)
        if detections:
            a, = detections
            assert len(a.predicted_trajectory) == 101
            assert all(abs(p.point.x-(a.pose.position.x+i*.1)) < 1e-6 and p.point.y == 0.
                       for i,p in enumerate(a.predicted_trajectory))
        assert bool(detections) == bool(cloud.width) == bool(polys) == bool(cells)
        return minimum, runtime.collision, detections, grid.data.count(100), grid.data.count(-1)

    for x in (11.,16.,35.95,50.):
        truth = publish('truth', x)
        ideal = publish('ideal', x)
        missing = publish('simulated',x,miss_rate=1.)
        legacy = publish(None, x)
        assert truth[:2] == ideal[:2] == missing[:2] == legacy[:2] == (max(0,x-13.),x<=13.)
        assert len(truth[2]) == len(legacy[2]) == 1
        assert not missing[2] and not missing[3]
        if x == 50.:
            assert not ideal[2] and ideal[3:] == (0,0)
        if x == 35.95:
            assert ideal[2][0].dimensions.x == pytest.approx(.05) and ideal[3] == 40
        if x == 16.:
            assert ideal[3] == 1600 and ideal[4] > 0 and truth[4] == 0


if __name__ == '__main__':
    exercise()
