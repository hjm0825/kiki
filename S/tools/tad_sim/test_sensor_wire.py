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
