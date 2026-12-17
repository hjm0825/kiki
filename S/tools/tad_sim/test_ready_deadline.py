"""Run the real adapter readiness transition with the shipped ROS message types."""
from collections import defaultdict
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock, patch

import pytest


def test_slow_reset_and_pause_do_not_consume_readiness_budget(tmp_path):
    root = Path(__file__).resolve().parents[2]
    prefix = next((root/'runs/tad-sim/modules').glob('P*_Planning/install/local_setup.bash'), None)
    if prefix is None or not Path('/opt/ros/humble/setup.bash').is_file():
        pytest.skip('需要已安装的 ROS 及规划包提供原生消息类型')
    subprocess.run(['bash','-c','''
        set -e
        source /opt/ros/humble/setup.bash
        COLCON_CURRENT_PREFIX="${1%/*}" source "$1"
        export PYTHONPATH="$2:$PYTHONPATH"
        exec "$3" "$4" "$5"
    ''','--',str(prefix),str(root),sys.executable,__file__,str(tmp_path)],check=True)


def exercise(directory):
    from adapter import tad_ros_runtime as sdk
    overrides = dict(Node=Mock(), SingleThreadedExecutor=Mock())
    with patch.multiple(sdk, **overrides), patch.object(sdk.rclpy, 'init'), \
            patch.object(sdk.TadRosRuntime, '_interfaces'), patch.object(sdk.TadRosRuntime, '_launch'), \
            patch.object(sdk.time, 'monotonic', return_value=100.) as wall:
        runtime = sdk.TadRosRuntime(directory, directory/'map', directory/'run', (0,0,0), (1,0,0),
                                    {}, 1, directory/'session')
        try:
            runtime.pub = defaultdict(Mock)
            first_ms = 1750
            wall.return_value += 150  # Traffic.Reset has not supplied a single SDK step yet.
            def tick(sdk_ms):
                runtime.sim_ms = sdk_ms
                runtime._task_tick(sdk._stamp(sdk_ms + sdk._CLOCK_ORIGIN_MS))
            tick(first_ms)
            assert not runtime.failed
            wall.return_value += 300  # Native pause: only the wall clock moves.
            tick(first_ms + 50)
            assert not runtime.failed
            for elapsed in range(100, 45_000, 50):
                tick(first_ms + elapsed)
            assert not runtime.failed
            tick(first_ms + 45_000)
            assert runtime.failed == '等待本段规划或控制器通信就绪超时'
            assert not runtime.lease.enabled
            runtime.failed=''
            runtime.goal_handle=Mock(accepted=True)
            runtime._check_stage=Mock()
            runtime.fixed_inputs=[]
            tick(first_ms+45_100)
            assert [(i['topic'],i['raw']['point']['x']) for i in runtime.fixed_inputs]==[
                ('/crosscheck_control',1.),('/ui/traffic_state',48.)]
            runtime.legacy=False
            runtime.fixed_inputs=[]
            tick(first_ms+45_200)
            assert not runtime.fixed_inputs
            for topic in ('/crosscheck_control','/ui/traffic_state'):
                runtime.pub[topic].publish.assert_called_once()
        finally:
            runtime.close()


if __name__ == '__main__':
    exercise(Path(sys.argv[1]))
