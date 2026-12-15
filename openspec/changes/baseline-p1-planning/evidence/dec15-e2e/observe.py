"""采集单调时钟与 ROS 消息。普通场景只订阅，无控制写入。"""
import gzip
import json
from pathlib import Path
import sys
import time

import rclpy
from rclpy.qos import qos_profile_sensor_data
from rosgraph_msgs.msg import Clock
from module_diagnostics.msg import ModuleHealth
from carla_sim_msgs.msg import AppliedControl, ControlCommand
from ld_decider_msgs.msg import PlanningInput, PlanningResult, DeciderOutput
from ld_planning_msgs.msg import TrajectoryInfos
from ld_control_feedback_msgs.msg import ControlFeedback
from rosidl_runtime_py.convert import message_to_ordereddict
from tf2_msgs.msg import TFMessage


def ms(t):
    return t.sec*1000 + t.nanosec/1e6


def capture(out, scene):
    rclpy.init(args=[])
    n = rclpy.create_node('baseline_observer')
    clock = None
    stream = gzip.open(out/'observation.jsonl.gz', 'wt', compresslevel=1)

    def emit(kind, value):
        stream.write(json.dumps([time.monotonic_ns(),clock,kind,value],
                                separators=(',',':'), ensure_ascii=False)+'\n')

    def tick(m):
        nonlocal clock
        clock = ms(m.clock)
        emit('clock', clock)

    def subscribe(cls, topic, kind, mapping):
        n.create_subscription(cls, topic, lambda m: emit(kind, mapping(m)), qos_profile_sensor_data)

    n.create_subscription(Clock, '/clock', tick, qos_profile_sensor_data)
    subscribe(ModuleHealth, '/sim/module_health', 'health', message_to_ordereddict)
    subscribe(PlanningInput, '/local_planner/planning_input', 'input',
              lambda m:[ms(m.header.stamp),m.has_curve,len(m.curve.points),m.user_task_type.type])
    subscribe(PlanningResult, '/local_planner/planning_result', 'result',
              lambda m:[ms(m.header.stamp),m.result_stage,m.compute_sequence,ms(m.compute_stamp),
                        m.goal_reached,m.error_code,len(m.local_path.poses),m.compute_success])
    subscribe(DeciderOutput, '/local_planner/decider_output', 'decision',
              lambda m:[ms(m.header.stamp),m.target_speed,m.is_stop])
    subscribe(TrajectoryInfos, '/trajectory_infos', 'trajectory',
              lambda m:[ms(m.header.stamp),m.task_type.command,len(m.trajectory.points),
                        max((abs(p.longitudinal_velocity_mps) for p in m.trajectory.points),default=None)])
    subscribe(ControlFeedback, '/control_feedback', 'feedback',
              lambda m:[ms(m.header.stamp),m.feedback])
    subscribe(TFMessage, '/tf', 'tf', lambda m:[ms(t.header.stamp) for t in m.transforms])
    subscribe(AppliedControl, '/sim/applied_control', 'applied', message_to_ordereddict)
    subscribe(ControlCommand, '/sim/control_cmd', 'control', message_to_ordereddict)
    try:
        while not (out/'observer.stop').exists():
            rclpy.spin_once(n, timeout_sec=.2)
    finally:
        stream.close()
        n.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    capture(Path(sys.argv[1]), sys.argv[2])
