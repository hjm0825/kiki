"""单独观察真实调度函数。消息仅为内存字段容器，未初始化 ROS 或进程。"""
import ast
from collections import defaultdict
import math
from pathlib import Path
from types import SimpleNamespace as Data
from unittest.mock import Mock


class Task(Data):
    IDLE, FAILED, SUCCEEDED, CONTROLLER_ACTIVE = range(4)

    def __init__(self, **kwargs):
        super().__init__(goal=Data(), **kwargs)


def run(root: Path):
    from tracker_core import LeaseGate
    source = root / 'adapter/tad_ros_runtime.py'
    tree = ast.parse(source.read_text(encoding='utf8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'TadRosRuntime')
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in {'_task_tick', '_check_stage'}]
    helpers = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {'_ms', '_pose', '_stamp'}]
    assert len(helpers) == 3 and len(methods) == 2
    clock = Data(monotonic=Mock(return_value=100.0))
    env = dict(time=clock, math=math, TaskContext=Task, ControlLease=Data, Header=Data, Time=Data,
               Pose=lambda: Data(position=Data(), orientation=Data()))
    exec(compile(ast.Module(body=helpers + methods, type_ignores=[]), str(source), 'exec'), env)
    runtime = type('DeadlineOnly', (), {m.name: env[m.name] for m in methods})()
    runtime.__dict__.update(
        seen_map=False, ready_deadline_ms=None, failed='', arrived=False,
        goal_handle=None, goal_future=None, result_future=None, stage_received=False,
        cancel_future=None, last_lease_ms=-math.inf, task='offline', epoch=1, lease_seq=0,
        pub=defaultdict(Mock), goal=(1., 0., 0.), lease=LeaseGate(1, 'offline'))
    first_ms = 1750
    records = []
    for offset, wall in [(0, 250), (0, 550), (50, 550), (44999, 550), (45000, 550)]:
        clock.monotonic.return_value = wall
        runtime.sim_ms = first_ms + offset
        runtime._task_tick(env['_stamp'](runtime.sim_ms))
        records.append(dict(elapsed_ms=offset, wall_s=wall, deadline_ms=runtime.ready_deadline_ms,
                            failed=runtime.failed, lease_enabled=runtime.lease.enabled))
        assert runtime.ready_deadline_ms == first_ms + 45000
        assert runtime.failed == ('' if offset < 45000 else '等待本段规划或控制器通信就绪超时')
        assert not runtime.lease.enabled
    return records
