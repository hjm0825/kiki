"""One TAD Sim execution of the native ROS 2 navigation stack.

SDK time is the sole simulation clock. Commands from the previous observation
advance the rear axle; ROS messages and the returned state describe that same
new world frame. Each instance owns a private ROS context and process groups.
"""
from __future__ import annotations

from array import array
from . import log_tail
import base64
import zlib
from collections import deque
import fcntl
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import struct
import time

import rclpy
from rclpy.serialization import serialize_message
from action_msgs.msg import GoalStatus
from builtin_interfaces.msg import Time
from geometry_msgs.msg import PointStamped, Pose, TransformStamped
from location_msgs.msg import Location
from move_base_msgs.action import MoveBase
from nav_msgs.msg import OccupancyGrid, Odometry
from perception_fuse_msgs.msg import DetectedObjectArray, DetectedObject
from rclpy.action import ActionClient
from rclpy.context import Context
from rclpy.executors import SingleThreadedExecutor, TimeoutException
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy
from rclpy.signals import SignalHandlerOptions
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import PointCloud2, PointField
from sta_nav_msgs.msg import GeometryGraph
from std_msgs.msg import Header, String, UInt8, UInt8MultiArray, UInt16
from tf2_ros import TransformBroadcaster, StaticTransformBroadcaster
from vcu_msgs.msg import ChassisInfo
from carla_sim_msgs.msg import AppliedControl, ControlCommand, ControlLease, TaskContext, VehicleGeometry
from ld_planning_msgs.msg import TrajectoryInfos
from ld_decider_msgs.msg import PlanningResult
from ld_local_decision_output_msgs.msg import LocalDecisionFrameMsg

from .adapter_core import (ControlGate, ControlRequest, GridSpec,
                           convex_polygons_distance, map_to_base, oriented_box_corners,
                           rasterize_polygons, sample_polygon_perimeter)


from .process_evidence import evidence
from .decision_view import Outputs
from .observation import Sensor
from .weather import Weather
from .launch_parameters import WEATHER_TOPIC
from .editable_world import ego_box
from .scene_events import location_input
from .traffic_permits import TOPIC, REPLY, ORIGIN_MS, wire
from .tracker_core import LeaseGate, Point, State, trajectory_speed


def _point_cloud(stamp: Time, points: list[tuple[float, float, float]]) -> PointCloud2:
    message = PointCloud2()
    message.header = Header(stamp=stamp, frame_id="base_link")
    message.height = 1
    message.width = len(points)
    message.fields = [
        PointField(name="x", offset=0, datatype=PointField.FLOAT32, count=1),
        PointField(name="y", offset=4, datatype=PointField.FLOAT32, count=1),
        PointField(name="z", offset=8, datatype=PointField.FLOAT32, count=1),
    ]
    message.is_bigendian = False
    message.point_step = 12
    message.row_step = 12 * len(points)
    message.data = b"".join(struct.pack("<fff", *point) for point in points)
    message.is_dense = True
    return message

def _integrate_speed(initial, acceleration, dt, limit):
    """End speed and distance under constant acceleration, including a partial stop."""
    final = min(limit, max(0., initial + acceleration * dt))
    ramp = min(dt, (final - initial) / acceleration) if acceleration else 0.
    return final, (initial + final) * .5 * ramp + final * (dt - ramp)

DEFAULT_ACCEPTANCE_THRESHOLDS = {
    "final_position_m": 0.3,
    "final_heading_rad": math.radians(10.0),
    "stopped_speed_mps": 0.05,
    "stopped_hold_seconds": 1.0,
    "cross_track_error_max_m": 0.5,
    "obstacle_clearance_m": 0.5,
}

# ROS reserves timestamp zero for "uninitialized" and TF's latest sample.
_CLOCK_ORIGIN_MS = ORIGIN_MS


def _stamp(ms):
    ns = int(round(ms * 1_000_000))
    sec, nsec = divmod(ns, 1_000_000_000)
    return Time(sec=sec, nanosec=nsec)


def _ms(stamp):
    return stamp.sec * 1000 + stamp.nanosec / 1_000_000


def _pose(x, y, yaw):
    p = Pose()
    p.position.x, p.position.y = float(x), float(y)
    p.orientation.z, p.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
    return p


def _private_domain(root):
    # A worker uses only localhost DDS; cooperating runs never share a domain.
    locks = root / 'runs' / '.tad-ros-domains'
    locks.mkdir(parents=True, exist_ok=True)
    for domain in range(30, 100):
        stream = (locks / str(domain)).open('a')
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return domain, stream
        except BlockingIOError:
            stream.close()
    raise RuntimeError('No private ROS domain available for TAD Sim')


class _WaitObserver(SingleThreadedExecutor):
    """Frozen Q26.8 only. Keep one Humble ready iterator through its last handler.

    Changing spin_once's timeout between handlers discards the rest of that
    iterator. A round is an executor observation, never a P1 cycle identifier.
    """
    _topics = ('/nav_error_code', '/obstime_count')

    def __init__(self, wire, *, context):
        super().__init__(context=context)
        self._wire = wire
        self._round = 0
        self._group = self._terminal = None
        self._pair = []
        self._handed_off = False
        wire._wait_monitor = self

    def subscribe(self, cls, topic, callback, qos):
        from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
        if self._group is None:
            self._group = MutuallyExclusiveCallbackGroup()
        if len(self._pair) >= 2 or topic != self._topics[len(self._pair)]:
            raise RuntimeError('末帧监听身份、顺序或数量不符')
        self._pair.append(self._wire.node.create_subscription(
            cls, topic, callback, qos, raw=True, callback_group=self._group))

    def bind_terminal(self):
        if self._terminal is not None:
            raise RuntimeError('重复绑定末帧监听')
        self._terminal = _WaitTerminal(self)

    def prepare_terminal(self):
        self._terminal.prepare()

    def start_terminal(self):
        self._terminal.start()

    def finish_terminal(self, stamp):
        return self._terminal.finish(stamp)

    def cancel_terminal(self):
        if self._terminal is not None:
            self._terminal.stop()

    def can_execute(self, entity):
        # 交接前已耗尽主就绪轮。构造主等待集时排除原两条订阅及其 QoS
        # 事件。不能先创建 handler 再跳过它，否则实体将一直处于已领取状态。
        if self._handed_off and entity.callback_group is self._group:
            return False
        return super().can_execute(entity)

    def begin(self, sim_ms, phase):
        self._target_ms = int(sim_ms)
        self._phase = phase

    def _begin_round(self, timeout):
        self._round += 1
        self._timeout_ns = int(timeout * 1e9)
        self._started = time.monotonic_ns()
        self._round_wall = time.time_ns()
        self._clock_end = time.monotonic_ns()

    def snapshot(self, timeout):
        # _wait_for_ready_callbacks yields one ready set. Its public wrapper
        # will start another wait on exhaustion, even with identical arguments.
        if not self._handed_off:
            self._begin_round(timeout)
        ready = self._wait_for_ready_callbacks(timeout_sec=timeout)
        while True:
            try:
                handler, _, _ = next(ready)
            except (StopIteration, TimeoutException):
                return
            handler()
            error = handler.exception()
            if error is not None:
                raise error

    def _take_subscription(self, sub):
        if sub.topic_name not in self._topics:
            return super()._take_subscription(sub)
        if self._handed_off:
            raise RuntimeError('主执行器不得重复取走已交接的末帧监听')
        return self._take_monitor(sub)

    def _take_monitor(self, sub):
        # The Humble default discards the second member of take_message.
        # Observe that same take, without a second reader or a second take.
        with sub.handle:
            pair = sub.handle.take_message(sub.msg_type, sub.raw)
            if pair is None:
                return None
            mono, wall = time.monotonic_ns(), time.time_ns()
            raw, info = pair
            return raw, dict(source_timestamp_ns=info.get('source_timestamp'),
                             received_timestamp_ns=info.get('received_timestamp'),
                             publication_sequence_number=info.get('publication_sequence_number'),
                             take_mono_ns=mono, take_wall_ns=wall, round=self._round,
                             phase=self._phase, timeout_ns=self._timeout_ns,
                             round_started_ns=self._started, round_wall_ns=self._round_wall,
                             round_clock_end_ns=self._clock_end, sim_ms=self._target_ms)

    async def _execute_subscription(self, sub, msg):
        if sub.topic_name not in self._topics or msg is None:
            return await super()._execute_subscription(sub, msg)
        raw, timing = msg
        before = self._wire.sequence
        await super()._execute_subscription(sub, raw)
        rows = self._wire.rows.get(sub.topic_name)
        if (not rows or self._wire.sequence != before+1 or rows[-1]['sequence'] != before+1
                or rows[-1]['source'] != 'S.monitor' or 'q26_observer' in rows[-1]):
            raise RuntimeError('暂停观测未能唯一对应原始监听回调')
        self._attach_timing(sub, rows[-1], timing)

    def _attach_timing(self, sub, row, timing):
        # Graph evidence at callback time is not a per-message writer ID.
        timing['publishers_at_callback'] = [
            [p.node_namespace, p.node_name, p.topic_type, bytes(p.endpoint_gid).hex()]
            for p in self._wire.node.get_publishers_info_by_topic(sub.topic_name)]
        row['q26_observer'] = timing


class TadRosRuntime:
    def __init__(self, project_root, map_file, run_dir, start_pose, goal_pose,
                 vehicle_spec, scene_epoch, session_dir, start_speed=0., waypoints=(), binding=None, business_id=None,
                 world=None, tuning_enabled=False, recording=False, pilot=False, formal_logs=False, formal_cid=None):
        self.formal_logs = formal_logs
        self.business_id = business_id
        self.binding = binding
        self.root, self.run_dir = Path(project_root).resolve(), Path(run_dir).resolve()
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.spec = vehicle_spec
        self.state = State(*map(float, start_pose), speed=start_speed)
        self.session_dir = Path(session_dir)
        self.route = deque([*waypoints, goal_pose])
        self.start, self.goal = tuple(start_pose), tuple(self.route.popleft())
        self.epoch = int(scene_epoch)
        from .traffic_map import project
        self.legacy = binding is None and world is None
        self.replies, self.vehicle_states, self.route_samples = [], [], []
        self.last_vehicle_state = None
        self.nav_request = None
        elements = (world or {}).get('program', {}).get('elements', {})
        self.pilot_inputs = {k:v for k,v in elements.items() if pilot and v.get('enabled',True)}
        self.occupied_since = None
        from .editable_world import Owner
        self.representative=None
        self.lp_restart=None
        if formal_cid is not None:
            from representative_cases import by_cid, blockers, driver
            from formal import require
            selected=by_cid(formal_cid)
            require(formal_logs and recording and binding and world and not pilot and not tuning_enabled and
                    business_id==driver(selected).hashes(selected)[0] and not blockers(selected),
                    '后段运行缺失正式身份或混入额外动作')
            program=world['program']
            if selected['category']=='S04':
                require(program['formal_s04']['cid']==formal_cid,'S04 程序身份')
                from representative_s04_world import Owner
            elif selected['category']=='S03':
                import representative_s03 as s03
                require(s03.trigger(selected)==program.get('formal_obstacle') and
                        ('formal_walls' in program)==('s03_walls' in s03.inputs(selected)),
                        '窄通道程序身份')
                if 'formal_walls' in program:
                    require(program['formal_walls']['cid']==formal_cid,'解析墙程序身份')
                    from representative_walls import Owner
            else:
                from representative_business_runtime import Runtime
                self.representative=Runtime(selected)
                if selected['clause']=='Q27.6':
                    from representative_lp_restart import CID,Restart
                    require(formal_cid==CID,'非冻结 LP 重启条件')
                    self.lp_restart=Restart()
        if self.representative:
            from representative_business_runtime import project as project_selected
            map_file, self.traffic_map = project_selected(selected,Path(map_file),self.run_dir,elements)
        else:
            map_file, self.traffic_map = project(Path(map_file), self.run_dir, elements, pilot=pilot)
        self.owner = None
        if world is not None:
            self.owner = Owner(self.run_dir.name,self.epoch,self.spec['envelope_m'],**world)
        self.segment_number = 1
        self.task = f'{self.run_dir.name}/1'
        self.control_node = None
        self.retried = False
        self.links_since = self.link_ids = None
        self.attempt_ms = self.first_plan_ms = None
        self.ready_deadline_ms = None
        self.cancel_future = None
        self.stage_received = self.moved = False
        self.frame, self.sim_ms, self.lease_seq = 0, None, 0
        self.previous_control_stamp_ms = None
        self.history = deque(maxlen=128)
        self.gate = ControlGate()
        self.control_loss=None
        if self.representative and self.representative.clause=='Q27.10':
            from representative_control_loss import Link
            self.control_loss=Link(formal_cid,self.gate.timeout_seconds)
        self.lease = LeaseGate(self.epoch, self.task)
        self.goal_future = self.goal_handle = self.result_future = None
        self.navigation_feedback = None
        self.task_start_ms = None
        self.arrived, self.failed, self.collision = False, '', False
        self.algorithm_failure = None
        self.seen_map, self.tracker, self.plan = False, {}, None
        self.pending_plans, self.compute_results = {}, {}
        self.perception_sample = None
        self.perception_subscribers = []
        self.decisions = deque(maxlen=16)
        self.outputs = Outputs(_CLOCK_ORIGIN_MS) if binding else None
        self.wall_start = None
        self.last_lease_ms = -math.inf
        self.sensor = Sensor(binding['observation']) if binding else None
        self.weather = Weather(binding['weather']) if binding and binding.get('weather') else None
        self.weather_log = None
        self.grid_spec = self.sensor.view.grid if self.sensor else GridSpec()
        self.domain, self.lock = _private_domain(self.root)
        self.processes_verified = False
        self.ctx, self.node, self.executor = Context(), None, None
        self.children = []
        self.log = (self.run_dir / 'native-planning.log').open('a', buffering=1)
        self.traffic_log = log_tail.open_log(self.log.name,formal_logs) if self.traffic_map is not None or binding else None
        self.last_traffic_check = None
        try:
            # A dedicated worker process owns the context and its launch children.
            os.environ['ROS_LOCALHOST_ONLY'] = '1'
            rclpy.init(args=[], context=self.ctx, domain_id=self.domain,
                       signal_handler_options=SignalHandlerOptions.NO)
            self.node = Node('tad_t100_runtime', context=self.ctx)
            self.wire = None
            if recording:
                from .recording import Wire
                self.wire = Wire(self.node,_CLOCK_ORIGIN_MS,
                                 decision_projection=bool(formal_logs and formal_cid is not None))
            self._wait_observer = None
            if formal_logs and recording and self.representative and self.representative.clause=='Q26.8':
                from representative_freeze import CID
                if self.representative.cid != CID:
                    raise RuntimeError('暂停观测条件身份不符')
                self._wait_observer = _WaitObserver(self.wire, context=self.ctx)
            self.executor = self._wait_observer or SingleThreadedExecutor(context=self.ctx)
            self.executor.add_node(self.node)
            if self._wait_observer is not None:
                self._wait_observer.bind_terminal()
            if self.owner:
                from .tuning import Tuning
                self.tuning = Tuning(self.node, self.run_dir.name, self.epoch, binding, tuning_enabled)
            self._interfaces()
            self._launch(Path(map_file).resolve())
        except BaseException:
            self.close()
            raise

    def _launch(self, map_file):
        from .launch_parameters import configure
        self.map_file = map_file
        if not map_file.is_file():
            raise FileNotFoundError(map_file)
        env = dict(os.environ, PLANNING_SIM_ROOT=str(self.root), PLANNING_SIM_VEHICLE='t100',
                   ROS_DOMAIN_ID=str(self.domain), ROS_LOG_DIR=str(self.run_dir / 'roslog'))
        for name in ('glog', 'roslog'):
            (self.run_dir / name).mkdir(exist_ok=True)
        launch = ['ros2', 'launch', os.environ['T100_MODULE_NAME'].lower(), 'planning.launch.py',
                  f'map_file:={map_file}', f'log_root:={self.run_dir}/glog',
                  f'scene_epoch:={self.epoch}', f'vehicle_spec:={self.root}/vehicle/t100.yaml']
        launch = configure(launch, self.run_dir, 'planning', self.binding)
        self.children.append(subprocess.Popen(launch,env=env,stdin=subprocess.DEVNULL,
                                              stdout=self.log,stderr=subprocess.STDOUT,start_new_session=True))
        handoff = self.session_dir/'control-start.json'
        tmp = handoff.with_suffix('.pending')
        tmp.write_text(json.dumps(dict(domain=self.domain, epoch=self.epoch,run_id=self.run_dir.name)))
        tmp.replace(handoff)
        (self.run_dir/'planning-registration.json').write_text(json.dumps(dict(
            registration=os.environ['T100_MODULE_NAME'], pid=self.children[0].pid,command=launch)))

    def _send(self, topic, msg):
        self.pub[topic].publish(msg)
        if getattr(self,'wire',None):
            self.wire.save(topic,msg,'S.tx')

    def _interfaces(self):
        n = self.node
        durable = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.pub = {}
        channels = [
            ('/clock', Clock), ('/chassis/odom', Odometry), ('/pose', Location),
            ('/chassis_info', ChassisInfo), ('/occupancy_grid', OccupancyGrid),
            ('/segmented_cloud_pure', PointCloud2), ('/perception/prediction/objects', DetectedObjectArray),
            ('/locate_type', UInt8), ('/chassis/state', UInt8MultiArray),
            ('/up_control_stop', UInt8), ('/up_control_stop_all', UInt8), ('/trouble/diagnose', UInt16),
            ('/sim/control_lease', ControlLease), ('/sim/applied_control', AppliedControl),
            ('/crosscheck_control', PointStamped), (TOPIC, PointStamped),
        ]
        if self.representative and self.representative.conflict:
            from formal_permit_conflict import GLOBAL
            channels.append((GLOBAL,PointStamped))
        if 'q24_dock' in self.pilot_inputs or (
                self.representative and self.representative.clause.startswith('Q24.')):
            from std_msgs.msg import Float64
            from .traffic_map import DISTANCE_TOPIC
            channels.append((DISTANCE_TOPIC, Float64))
        if self.weather and self.weather.effects['algorithm']:
            from ld_local_decision_output_msgs.msg import EnvironmentContextMsg
            channels.append((WEATHER_TOPIC, EnvironmentContextMsg))
        for topic, cls in channels:
            self.pub[topic] = n.create_publisher(cls, topic, 10)
        for topic, cls in [('/sim/task_context', TaskContext), ('/sim/vehicle_geometry', VehicleGeometry)]:
            self.pub[topic] = n.create_publisher(cls, topic, durable)
        subscribe = self.wire.subscribe if self.wire else n.create_subscription
        self.map_subscription = subscribe(GeometryGraph, '/json_route_map', self._on_map, 1)
        self.display_wire = None
        if self.sensor:
            # Register before the first route publication. Off retains only the latest display.
            from .recording import Wire
            from nav_msgs.msg import Path as GlobalPath
            from ld_local_decision_output_msgs.msg import ObstacleMapContextMsg
            self.display_wire = self.wire or Wire(n,_CLOCK_ORIGIN_MS)
            for cls,topic in ((GlobalPath,'/move_base/GlobalPlanner/plan'),
                              (GlobalPath,'/local_planner/narrow_route_plan'),
                              (GlobalPath,'/local_planner/narrow_fused_static_plan'),
                              (ObstacleMapContextMsg,'/perception/obstacle_map')):
                self.display_wire.monitor(cls,topic)
        if self.owner:
            from sta_ui_msgs.msg import VehicleState
            subscribe(VehicleState, '/vehicle_state', self._vehicle_state, 10)
            for topic in ('/ui/pause','/ui/continue'):
                self.pub[topic]=n.create_publisher(PointStamped, topic, 10)
        if self.traffic_map is not None:
            from sta_nav_msgs.msg import RoutePath
            subscribe(PointStamped, REPLY, self._on_permit, 10)
            subscribe(RoutePath, '/global_route_path', self._route_sample, 10)
        n.create_subscription(DetectedObjectArray, '/perception/prediction/objects',
                              self._read_perception, 1)
        subscribe(ControlCommand, '/sim/control_cmd', self._on_control, 10)
        subscribe(String, '/sim/tracker_status', self._on_tracker, 10)
        if self.representative and self.representative.switch:
            from representative_localization import TOPIC as change_topic,observe,verify_source
            def on_change(msg):
                sources=observe(self)
                self.wire.rows[change_topic][-1]['publishers_at_callback']=sources
                verify_source(sources)
                self.representative.switch.receive(self.sim_ms,msg.data)
            subscribe(String,change_topic,on_change,10)
            self.locate_owner_seen=False
        subscribe(TrajectoryInfos, '/trajectory_infos', self._on_plan, 10)
        subscribe(PlanningResult, '/local_planner/planning_result', self._on_compute, 10)
        subscribe(LocalDecisionFrameMsg, '/local_decision/local_decision_frame',
                              self._on_decision, 10)
        self.action = ActionClient(n, MoveBase, '/move_base_action')
        self.tf = TransformBroadcaster(n)
        self.static_tf = StaticTransformBroadcaster(n)
        transform = TransformStamped()
        transform.header.frame_id, transform.child_frame_id = 'map', 'odom'
        transform.transform.rotation.w = 1.
        self.static_tf.sendTransform(transform)
        geometry = VehicleGeometry(wheelbase_m=float(self.spec['dimensions']['wheelbase_m']),
                                   max_steer_rad=math.radians(self.spec['equivalent_front_steer_limit_deg']),
                                   speed_kmh=[0.], steer_fraction=[1.])
        self._send('/sim/vehicle_geometry', geometry)

    def _on_permit(self, msg):
        stamp = msg.header.stamp
        raw = dict(header=dict(frame_id=msg.header.frame_id,stamp=dict(sec=stamp.sec,nanosec=stamp.nanosec)),
                   point=dict(x=msg.point.x,y=msg.point.y,z=msg.point.z))
        self.replies.append(dict(raw=raw,observed_ms=self.sim_ms,monotonic_ns=time.monotonic_ns()))

    def _terminal_wait_checks(self, extra):
        # Q26.1 最后一步没有下一步可接收已就绪的回调。先封一次日志读界，
        # 再沿用执行器的零超时收取。原判仍由实录、原始回调和双日志决定。
        if not (self.formal_logs and self.representative and self.representative.clause=='Q26.1'
                and self.task_start_ms is not None and self.sim_ms-self.task_start_ms==180000
                and not self.arrived and not self.failed):
            return None
        if self.wire is None or self.traffic_log is None or not self.owner:
            raise RuntimeError('正式等待末帧缺少监视、原始日志或交通世界')
        offset=self.traffic_log.tell()
        checks=self._traffic_checks()
        end=self.traffic_log.tell()
        before=self.wire.sequence
        start_ns=time.monotonic_ns()
        self._drain_ready()
        end_ns=time.monotonic_ns()
        # Humble 每次只处理一次就绪快照。首轮有新消息时，在同一步内
        # 再取一次快照。记录分界，不按目标话题或预期条数循环等待。
        second=None
        if self.wire.sequence>before:
            second=dict(offset_before=end,sequence_before=self.wire.sequence,first_end_ns=end_ns)
            checks.extend(self._traffic_checks())
            end=self.traffic_log.tell()
            second['start_ns']=time.monotonic_ns()
            self._drain_ready()
            end_ns=time.monotonic_ns()
        # 不重复执行任务推进或重发租约。标明本步判定后才返回、未记录的动作结果。
        unrecorded=bool(self.result_future is not None and self.result_future.done()
                        and self.result_future is not getattr(self,'recorded_result',None))
        extra['wait_terminal_drain']=dict(ms=self.sim_ms,dispatch_ms=self.task_start_ms,
            offset_before=offset,offset_after=end,sequence_before=before,sequence_after=self.wire.sequence,
            start_ns=start_ns,end_ns=end_ns,second=second,result_unrecorded=unrecorded)
        return checks

    def _traffic_checks(self):
        # P1 emits both glog and RCLCPP records. Retain the latter with byte offsets.
        records=[]
        stream=self.traffic_log
        while True:
            offset=stream.tell()
            line=stream.readline()
            if not line.endswith(b'\n'):
                stream.seek(offset)
                break
            if b'[INFO]' not in line or b'[move_base]:' not in line:
                continue
            body=line.split(b'[move_base]:',1)[1].strip()
            delay = re.fullmatch(rb'wait for ([0-9]+[.][0-9]+) seconds to go',body)
            if delay:
                kind='timed_wait'
            elif body.startswith(b'setcontrolplan, start control, path '):
                kind='control_plan'
            elif body.startswith(b'robot_area_id'):
                kind='area'
            elif body in (b'traffic allow run',b'instop point no traffic allow'):
                kind='allow' if body==b'traffic allow run' else 'wait'
            else:
                continue
            item=dict(offset=offset,line=line.decode(errors='replace').strip(),kind=kind,read_ms=self.sim_ms)
            records.append(item)
            if delay:
                item['duration_ms']=round(float(delay[1])*1000)
            if kind in ('wait','allow'):
                self.last_traffic_check=item
        return records

    def _signal(self, raw, topic=TOPIC):
        msg = PointStamped(header=Header(stamp=Time(**raw['header']['stamp']),frame_id=raw['header']['frame_id']))
        msg.point.x, msg.point.y, msg.point.z = (raw['point'][k] for k in 'xyz')
        self._send(topic,msg)

    def _vehicle_state(self, msg):
        self.last_vehicle_state = dict(ros_ms=_ms(msg.header.stamp),run_state=msg.run_state,
                                       observed_ms=self.sim_ms, speed_line=msg.speed_line)
        self.vehicle_states.append(self.last_vehicle_state)

    def _route_sample(self, msg):
        self.route_samples.append(dict(ros_ms=_ms(msg.header.stamp), curves=[
            dict(id=c.id,start=[c.points[0].x,c.points[0].y],end=[c.points[-1].x,c.points[-1].y])
            for c in msg.curves if c.points]))

    def _on_map(self, msg):
        if msg.edges:
            if self.business_id or self.traffic_map is not None:
                from site_map import SiteMap, graph_diff, planner_graph
                from .traffic_map import compare
                graph = planner_graph(msg)
                diff = {}
                if self.business_id:
                    site = SiteMap.load(self.root/'runs/tad-sim', self.business_id)
                    diff = graph_diff(site.source, graph)
                compare(msg, self.traffic_map, graph, diff)
                (self.run_dir/'map-readback.json').write_text(json.dumps(
                    dict(bundle_id=self.business_id, graph=graph, differences=diff), ensure_ascii=False))
                if diff:
                    raise ValueError('P1 地图服务返回了不同的路网 '+', '.join(diff))
            self.seen_map = True
            self.node.destroy_subscription(self.map_subscription)

    def _read_perception(self, msg):
        self.perception_sample = dict(sdk_ms=_ms(msg.header.stamp) - _CLOCK_ORIGIN_MS,
                                      frame=msg.header.frame_id, objects=[
            dict(id=obj.id, x=obj.pose.position.x, y=obj.pose.position.y,
                 vx=obj.velocity.linear.x, vy=obj.velocity.linear.y)
            for obj in msg.objects])

    def _on_tracker(self, msg):
        self.tracker = json.loads(msg.data)
        if self.outputs:
            self.outputs.tracker(self.tracker)

    def _on_control(self, msg):
        if self.sim_ms is None:
            return
        # Raw CDR is recorded by Wire before this callback. Only the formal
        # C1 → actuator loss condition may interrupt delivery to ControlGate.
        if self.control_loss and self.control_loss.withhold(msg,self):
            return
        accepted = self.gate.receive(ControlRequest(msg.scene_epoch, msg.task_id, msg.sequence,
                          _ms(msg.header.stamp) / 1000, msg.throttle, msg.brake, msg.steer),
                          scene_epoch=self.epoch, task_id=self.task,
                          now_sim=(self.sim_ms + _CLOCK_ORIGIN_MS) / 1000, now_monotonic=time.monotonic())
        if accepted:
            self.previous_control_stamp_ms = _ms(msg.header.stamp) - _CLOCK_ORIGIN_MS
        if self.control_loss:
            self.control_loss.received(msg,self,self.previous_control_stamp_ms,accepted)

    def _on_decision(self, msg):
        decision = msg.behavior_decision
        self.decisions.append((round(msg.header.timestamp * 1000) - _CLOCK_ORIGIN_MS, decision))
        if self.outputs:
            self.outputs.receive(msg)

    def _on_compute(self, result):
        if self.lp_restart is not None and self.lp_restart.defer_output('/local_planner/planning_result', self._apply_compute, result):
            return
        self._apply_compute(result)

    def _apply_compute(self, result):
        if result.result_stage != PlanningResult.CONTROL_STAGE or not result.compute_result_valid:
            return
        stamp = _ms(result.compute_stamp) - _CLOCK_ORIGIN_MS
        self.compute_results[stamp] = result
        self._match_plan(stamp)

    def _on_plan(self, msg):
        if self.lp_restart is not None:
            from representative_lp_restart import publishers
            self.wire.rows['/trajectory_infos'][-1]['publishers_at_callback']=publishers(self.node)
            if self.lp_restart.defer_output('/trajectory_infos', self._apply_plan, msg):
                return
        self._apply_plan(msg)

    def _apply_plan(self, msg):
        stamp = _ms(msg.header.stamp) - _CLOCK_ORIGIN_MS
        if self.task_start_ms is None or stamp < self.task_start_ms:
            return
        self.pending_plans[stamp] = msg
        self._match_plan(stamp)

    def _match_plan(self, stamp):
        # The native planner publishes its computation result and trajectory on two
        # independent DDS topics. Only join messages from the same simulation step.
        for cache in (self.pending_plans, self.compute_results):
            for key in list(cache):
                if key < stamp - 500:
                    del cache[key]
        if stamp not in self.compute_results or stamp not in self.pending_plans:
            return
        result = self.compute_results.pop(stamp)
        msg = self.pending_plans.pop(stamp)
        if self.plan and stamp < self.plan['plan_ms']:
            return
        recorded = next((state for t, state in reversed(self.history) if t <= stamp), None)
        status, points, target = 'missing', [], None
        behavior = next((d for t, d in reversed(self.decisions) if 0 <= stamp-t <= 500), None)
        dynamic_stop = (behavior is not None and behavior.decision_valid and behavior.need_stop
                        and bool(behavior.target_obstacle_id))
        grid_stop = result.plan_status == 1 and result.obstacle_index >= 0 and result.obstacle_distance >= 0
        obstacle_stop = ((dynamic_stop or grid_stop) and result.error_code in
                         (PlanningResult.ERROR_NONE, PlanningResult.ERROR_OBSTACLE_STOP))
        protective = (msg.task_type.command or (msg.estop_command.command and not obstacle_stop)
                      or (not result.compute_success and not obstacle_stop)
                      or result.error_code == PlanningResult.ERROR_EMERGENCY_STOP)
        if protective:
            status = 'protective'
        elif msg.header.frame_id == 'map' and len(msg.trajectory.points) >= 2 and recorded:
            points = [Point(p.pose.position.x, p.pose.position.y, p.longitudinal_velocity_mps)
                      for p in msg.trajectory.points]
            if all(math.isfinite(v) for p in points for v in (p.x, p.y, p.speed)):
                try:
                    target = trajectory_speed(points, recorded)
                    status = 'valid'
                except ValueError:
                    pass
        self.plan = dict(plan_ms=stamp, plan_speed=recorded.speed if recorded else None,
                         plan_valid=status == 'valid', plan_status=status, target_speed=target,
                         trajectory=[[p.x, p.y] for p in points] if status == 'valid' else [])

    def _spin(self, duration, *, terminal=False):
        until = time.monotonic() + duration
        observer = getattr(self, '_wait_observer', None)
        if terminal:
            # 交接耗时占用原 2 ms，不在交接之后重开正等待预算。
            observer.start_terminal()
        if observer is not None:
            while (remaining := until - time.monotonic()) > 0:
                observer.snapshot(min(.005, remaining))
            return
        while time.monotonic() < until:
            self.executor.spin_once(timeout_sec=min(.005, max(0., until - time.monotonic())))

    def _drain_ready(self):
        observer = getattr(self, '_wait_observer', None)
        if observer is not None:
            return observer.snapshot(0.)
        # With real SDK, IPC and desktop overhead can consume the whole 50ms
        # pacing interval. Independently service every already-ready DDS topic,
        # retaining one timeout value so rclpy's ready iterator visits them all.
        while True:
            try:
                handler, _, _ = self.executor.wait_for_ready_callbacks(timeout_sec=0.)
            except TimeoutException:
                return
            handler()
            error = handler.exception()
            if error is not None:
                raise error

    def _on_navigation_feedback(self, msg):
        if self.wire:
            self.wire.save('/move_base_action/feedback',msg,'S.rx')
        self.navigation_feedback = int(msg.feedback.statecode)

    def _stage_event(self, event, **values):
        with (self.run_dir/'navigation-stages.jsonl').open('a') as stream:
            stream.write(json.dumps(dict(sdk_ms=self.sim_ms, task=self.task, event=event, **values))+'\n')

    def _stage_links_ready(self):
        if self.control_node is None:
            registration = self.run_dir/'control-registration.json'
            if not registration.is_file() or not self.tracker:
                return False
            self.control_node = json.loads(registration.read_text())['registration'].lower()
        topic = '/local_planner/planning_input'
        writers = self.node.get_publishers_info_by_topic(topic)
        readers = self.node.get_subscriptions_info_by_topic(topic)
        ids = (tuple(bytes(e.endpoint_gid) for e in writers if e.node_name == 'move_base'),
               tuple(bytes(e.endpoint_gid) for e in readers if e.node_name == self.control_node))
        current = self.tracker.get('task_id') == self.task and self.tracker.get('scene_epoch') == self.epoch
        if not (all(ids) and current and self.tracker.get('geometry_ready') and self.tracker.get('odom_stamp') is not None):
            self.links_since = self.link_ids = None
            return False
        if self.link_ids != ids:
            self.link_ids, self.links_since = ids, time.monotonic()
        return time.monotonic()-self.links_since >= .5

    def _new_attempt(self):
        # A completed or canceled action's lease cannot be renewed. The next
        # action must also receive an acknowledgment of the new task context.
        suffix = f'{self.segment_number}' + ('-retry' if self.retried else '')
        self.task = f'{self.run_dir.name}/{suffix}'
        self.last_vehicle_state = self.last_traffic_check = None
        self.lease.reset(self.epoch,self.task)
        self.gate.reset()
        self.previous_control_stamp_ms = self.navigation_feedback = None
        self.goal_future = self.goal_handle = self.result_future = self.cancel_future = None
        self.links_since = self.link_ids = self.attempt_ms = self.first_plan_ms = None
        self.stage_received = self.moved = False
        self.ready_deadline_ms = None

    def _check_stage(self):
        if self.stage_received or self.result_future is None or self.failed:
            return
        if self.cancel_future is not None:
            if self.cancel_future.done() and not self.cancel_future.result().goals_canceling:
                self.failed = '阶段消息缺失，原生规划拒绝取消未起步的任务'
            elif self.cancel_future.done() and self.result_future.done():
                if self.result_future.result().status != GoalStatus.STATUS_CANCELED:
                    self.failed = '阶段消息缺失，原生规划未确认旧任务已取消'
                else:
                    self._stage_event('canceled')
                    self.retried = True
                    self._new_attempt()
            elif time.monotonic() >= self.cancel_deadline:
                self.failed = '阶段消息缺失，等待原生规划取消超时'
            return
        if self.result_future.done():
            return
        stage = self.tracker.get('stage_stamp')
        if (self.tracker.get('task_id') == self.task and self.tracker.get('scene_epoch') == self.epoch
                and stage is not None and stage*1000 >= self.attempt_ms+_CLOCK_ORIGIN_MS-1):
            self.stage_received = True
            self._stage_event('controller_received_curve', stage_stamp=stage)
            return
        self.moved |= abs(self.state.speed)>.05 or math.dist(self.dispatch_xy,(self.state.x,self.state.y))>.02
        if self.first_plan_ms is None and self.plan and self.plan['plan_valid'] and self.plan['plan_ms'] >= self.attempt_ms:
            self.first_plan_ms = self.sim_ms
        if self.first_plan_ms is None or self.sim_ms-self.first_plan_ms < 2000:
            if self.sim_ms-self.attempt_ms >= 45000:
                self.failed = '等待原生规划阶段或控制器回执超时'
            return
        if self.retried or self.moved:
            self.failed = '控制器未收到本段原生规划阶段，无法安全继续'
        else:
            self._stage_event('cancel_missing_curve')
            self.cancel_future = self.goal_handle.cancel_goal_async()
            self.cancel_deadline = time.monotonic()+10

    def _task_tick(self, stamp):
        # DDS readiness depends on the clock and odometry published by Step.
        # Native map initialization and pauses do not advance this budget.
        if self.ready_deadline_ms is None:
            self.ready_deadline_ms = self.sim_ms + 45_000
        if (self.goal_future is None and not self.failed and self.seen_map
                and self.action.server_is_ready() and self._stage_links_ready()):
            if self.binding and not self.processes_verified:
                from .module_readback import readback
                start = time.monotonic()
                readback(self)
                self.wall_start += time.monotonic()-start
                self.processes_verified = True
                # Refresh the tracker and lease on a fresh step after synchronous checks.
                return 'module-readback'
            request = MoveBase.Goal(actiontype=10, start=_pose(*self.start), goal=_pose(*self.goal))
            self.goal_future = self.action.send_goal_async(request, feedback_callback=self._on_navigation_feedback)
            if self.wire:
                self.wire.save('/move_base_action/goal',request,'S.tx')
            self.attempt_ms = self.sim_ms
            self.dispatch_xy = (self.state.x,self.state.y)
            self._stage_event('dispatched', publisher='move_base', subscriber=self.control_node)
            if self.task_start_ms is None:
                self.task_start_ms = self.sim_ms
        if self.goal_handle is None and self.sim_ms >= self.ready_deadline_ms:
            self.failed = '等待本段规划或控制器通信就绪超时'
        if self.goal_future and self.goal_future.done() and self.goal_handle is None:
            self.goal_handle = self.goal_future.result()
            if self.goal_handle.accepted:
                self.result_future = self.goal_handle.get_result_async()
            else:
                self.failed = '原生规划拒绝任务'
                self.algorithm_failure = self.failed
        self._check_stage()
        if self.result_future and self.result_future.done() and self.cancel_future is None and not (self.failed or self.arrived):
            reply = self.result_future.result()
            if self.wire and self.result_future is not getattr(self,'recorded_result',None):
                self.wire.save('/move_base_action/result',reply,'S.rx')
                self.recorded_result = self.result_future
            if reply.status != GoalStatus.STATUS_SUCCEEDED or not reply.result.finsh:
                reason = ('全局规划未找到可行路线' if self.navigation_feedback == 21
                          else '原生导航失败')
                self.failed = f'{reason} (action status {reply.status}, feedback {self.navigation_feedback})'
                self.algorithm_failure = self.failed
            elif abs(self.state.speed) < DEFAULT_ACCEPTANCE_THRESHOLDS['stopped_speed_mps']:
                pos = math.hypot(self.state.x-self.goal[0], self.state.y-self.goal[1])
                yaw = abs(math.remainder(self.state.yaw-self.goal[2], math.tau))
                if (pos <= DEFAULT_ACCEPTANCE_THRESHOLDS['final_position_m'] and
                        yaw <= DEFAULT_ACCEPTANCE_THRESHOLDS['final_heading_rad']):
                    if self.route:
                        self.segment_number += 1
                        self.retried = False
                        self.start = (self.state.x,self.state.y,self.state.yaw)
                        self.goal = tuple(self.route.popleft())
                        self._new_attempt()
                    else:
                        self.arrived = True
                else:
                    self.failed = f'停稳位置或朝向超差 ({pos:.3f} m, {math.degrees(yaw):.2f}°)'
        active = bool(self.goal_handle and self.goal_handle.accepted and self.cancel_future is None and not (self.failed or self.arrived))
        if self.sim_ms - self.last_lease_ms < 100:
            return
        self.last_lease_ms = self.sim_ms
        context = TaskContext(scene_epoch=self.epoch, task_id=self.task, control_allowed=active)
        context.goal.header = Header(stamp=stamp, frame_id='map')
        context.goal.pose = _pose(*self.goal)
        context.phase_code = (TaskContext.SUCCEEDED if self.arrived else TaskContext.FAILED if self.failed
                              else TaskContext.CONTROLLER_ACTIVE if active else TaskContext.IDLE)
        context.header = context.goal.header
        self._send('/sim/task_context',context)
        self.lease_seq += 1
        grant = ControlLease(header=Header(stamp=stamp, frame_id='base_link'), scene_epoch=self.epoch,
                             task_id=self.task, sequence=self.lease_seq, enabled=active)
        self._send('/sim/control_lease',grant)
        now = _ms(stamp)/1000
        self.lease.receive(self.epoch, self.task, self.lease_seq, active, now, now, time.monotonic())
        if active and self.legacy:
            for topic, value in (('/crosscheck_control',1),(TOPIC,48)):
                raw=wire(value,int(self.sim_ms))
                self._signal(raw,topic)
                self.fixed_inputs.append(dict(topic=topic,raw=raw))

    def _pilot_business(self, extra, traffic):
        from .traffic_map import DISTANCE_TOPIC, dock_input, side_observation
        shape = self.spec['envelope_m']
        ms = int(self.sim_ms)
        if 'q24_dock' in self.pilot_inputs:
            from std_msgs.msg import Float64
            sample = dock_input(self.pilot_inputs['q24_dock'], self.state, shape)
            self._send(DISTANCE_TOPIC, Float64(data=sample['input_m']))
            extra['pilot_business'] = dict(sample, topic=DISTANCE_TOPIC, sent_ms=ms)
        elif 'q25_area' in self.pilot_inputs:
            sample = side_observation(self.pilot_inputs['q25_area'], self.state, shape, traffic)
            if not sample['occupied']:
                self.occupied_since = None
            elif self.occupied_since is None:
                self.occupied_since = ms
            extra['pilot_business'] = dict(sample, sdk_ms=ms, occupied_since_ms=self.occupied_since,
                occupied_ms=0 if self.occupied_since is None else ms-self.occupied_since)

    def _weather_input(self, extra, native):
        ms = int(self.sim_ms)
        status = extra['weather'] = self.weather.step(ms,native)
        self.sensor.weather = self.weather.sensor
        if WEATHER_TOPIC not in self.pub:
            return
        from ld_local_decision_output_msgs.msg import EnvironmentContextMsg
        tx = status['algorithm']
        msg = EnvironmentContextMsg(**tx['message'])
        self.pub[WEATHER_TOPIC].publish(msg)
        tx.update(sent_ms=ms, topic=WEATHER_TOPIC,
                  cdr=base64.b64encode(serialize_message(msg)).decode())
        # This log has neither SDK timestamps nor query IDs. Retain original lines,
        # never assign a callback to this publication just because it was read now.
        if self.weather_log is None:
            path = self.run_dir/'glog/LOCAL_DECISION.INFO'
            if not path.is_file():
                return
            self.weather_log = path.open('rb')
        stream = self.weather_log
        while True:
            offset = stream.tell()
            line = stream.readline()
            if not line.endswith(b'\n'):
                stream.seek(offset)
                break
            if any(key in line for key in (b'OnEnvironment:',b'[EnvRisk]',b'[EnvAdjust]',b'env_severe=1')):
                tx['feedback'].append(dict(offset=offset,read_ms=ms,line=line.decode(errors='replace').strip()))

    def _advance(self, cmd, dt):
        s, cfg = self.state, self.spec['kinematics']
        if cmd.brake > 0:
            a = -cmd.brake * cfg['brake_deceleration_mps2']
        elif cmd.throttle > 0:
            a = cmd.throttle * cfg['drive_acceleration_mps2']
        else:
            a = -cfg['coasting_deceleration_mps2']
        if self.weather and self.weather.physics:
            limit = self.weather.physics['longitudinal_limit_mps2']
            a = min(limit,max(-limit,a))
        v, ds = _integrate_speed(s.speed, a, dt, cfg['maximum_speed_mps'])
        # Tracker control is normalized right-positive; the business map is ENU.
        angle = -cmd.steer * math.radians(self.spec['equivalent_front_steer_limit_deg'])
        curvature = math.tan(angle) / self.spec['dimensions']['wheelbase_m']
        delta = ds * curvature
        chord = ds if abs(delta) < 1.e-8 else ds * math.sin(delta / 2) / (delta / 2)
        self.state = State(s.x + chord * math.cos(s.yaw + delta/2),
                           s.y + chord * math.sin(s.yaw + delta/2),
                           math.remainder(s.yaw + delta, math.tau), v)
        return v * curvature, (v-s.speed)/dt if dt else 0., -math.degrees(angle)

    def _truth(self, stamp, yaw_rate, steer_deg):
        s = self.state
        selected = getattr(self,'representative',None)
        loc = selected.location(int(self.sim_ms),s) if selected and selected.clause.startswith('Q27.') else None
        suppressed = loc['suppressed'] if loc else ()
        odom = Odometry(header=Header(stamp=stamp, frame_id='odom'), child_frame_id='base_link')
        odom.pose.pose = _pose(s.x, s.y, s.yaw)
        odom.twist.twist.linear.x, odom.twist.twist.angular.z = s.speed, yaw_rate
        if '/chassis/odom' not in suppressed:
            self._send('/chassis/odom',odom)
        if '/pose' not in suppressed:
            msg=Location(header=Header(stamp=stamp, frame_id='map'), pose=odom.pose.pose)
            if loc and 'x_dev' in loc:
                msg.x_dev=loc['x_dev']
            self._send('/pose',msg)
        trans = TransformStamped(header=odom.header, child_frame_id='base_link')
        trans.transform.translation.x, trans.transform.translation.y = s.x, s.y
        trans.transform.rotation = odom.pose.pose.orientation
        if '/tf' not in suppressed:
            self.tf.sendTransform(trans)
            if loc is not None:
                from tf2_msgs.msg import TFMessage
                self.wire.save('/tf',TFMessage(transforms=[trans]),'S.tx')
        chassis = ChassisInfo(header=Header(stamp=stamp, frame_id='base_link'), vcu_status='SIMULATED_PARTIAL',
                              real_speed=s.speed*3.6, real_angle=steer_deg, left_wheel_speed=s.speed*3.6,
                              right_wheel_speed=s.speed*3.6)
        self._send('/chassis_info',chassis)
        location = loc['input'] if loc else location_input(self.pilot_inputs, s)
        if '/locate_type' not in suppressed:
            self._send('/locate_type',UInt8(data=location['code'] if location else 0))
        for topic in ('/up_control_stop', '/up_control_stop_all'):
            self._send(topic,UInt8(data=0))
        self._send('/chassis/state',UInt8MultiArray(data=[1]))
        if not selected or selected.clause not in ('Q27.8','Q27.10'):
            self._send('/trouble/diagnose',UInt16(data=0))
        return location

    def _representative_inputs(self,extra):
        inputs=self.representative.step(int(self.sim_ms),self.state,world=extra['world'])
        extra['representative_business']=inputs
        if 'emergency' in inputs:
            from representative_emergency import TOPIC,request
            self._send(TOPIC,UInt16(data=inputs['emergency']['diagnose']))
            if inputs['emergency']['attempt']:
                active=bool(self.goal_handle and self.goal_handle.accepted and not self.failed and not self.arrived
                            and self.cancel_future is None and not (self.result_future and self.result_future.done()))
                extra['ordinary_continue']=request(self,active)
        if inputs.get('global_permit'):
            signal=inputs['global_permit']
            self._signal(signal['raw'],signal['topic'])
        if 'dock' in inputs:
            dock=inputs['dock']
            if dock['input_m'] is not None:
                from std_msgs.msg import Float64
                self._send(dock['topic'],Float64(data=float(dock['input_m'])))
        if 'location' in inputs and inputs['location']['input']!=extra.get('location_input'):
            raise ValueError('定位开关和实际输入不一致')

    def _traffic(self, stamp, traffic):
        s = self.state
        ego = ego_box(s, self.spec['envelope_m'])
        polygons, cloud, clearances = [], [], []
        for obj in traffic:
            if 'analytic_wall' in obj:
                from representative_s03_geometry import clearance
                if not self.sensor or obj['kind']!='static' or obj['speed']!=0.:
                    raise ValueError('解析墙需要冻结的静态真值与传感器')
                clearances.append(clearance(obj['analytic_wall'],ego))
                continue
            x, y, yaw = float(obj['x']), float(obj['y']), float(obj['yaw'])
            length, width, height = float(obj['length']), float(obj['width']), float(obj['height'])
            speed = float(obj['speed'])
            if not math.isfinite(speed) or not math.isfinite(height) or height <= 0:
                raise ValueError('invalid dimensions or speed for scene object')
            box = oriented_box_corners(x, y, yaw, length/2, width/2)
            clearances.append(convex_polygons_distance(ego, box))
            if not self.sensor:
                local = [map_to_base(p, s) for p in box]
                polygons.append(local)
                cloud.extend((a,b,min(1.,height/2)) for a,b in sample_polygon_perimeter(local, .1))
        minimum = min(clearances, default=None)
        self.collision |= minimum == 0.
        sample_ms = self.sim_ms
        if self.sensor:
            sample, self.observation = self.sensor.step(int(self.sim_ms), s, traffic)
            selected = getattr(self,'representative',None)
            if selected and selected.clause=='Q25.7':
                sample = selected.sample(int(self.sim_ms),sample)
                self.observation['original_objects']=self.observation['objects']
                self.observation['objects']=sample.objects
            if sample is None:
                return minimum, [], []
            traffic, polygons, cloud = sample.objects, sample.polygons, sample.cloud
            sample_ms, s = sample.ms, sample.pose
            stamp = _stamp(sample_ms + _CLOCK_ORIGIN_MS)
        detections = DetectedObjectArray(header=Header(stamp=stamp, frame_id='map'))
        for obj in traffic:
            x, y, yaw = float(obj['x']), float(obj['y']), float(obj['yaw'])
            length, width, height = float(obj['length']), float(obj['width']), float(obj['height'])
            speed = float(obj['speed'])
            det = DetectedObject(header=detections.header, id=int(obj['id']), label=obj.get('kind','vehicle'), valid=True,
                                 pose_reliable=True, velocity_reliable=True, space_frame='map', heading=yaw)
            det.pose = _pose(x,y,yaw)
            det.pose.position.z = height / 2
            det.dimensions.x, det.dimensions.y, det.dimensions.z = length, width, height
            vx, vy = speed*math.cos(yaw), speed*math.sin(yaw)
            det.velocity.linear.x, det.velocity.linear.y = vx, vy
            for i in range(101):
                dt = i*.1
                p = PointStamped(header=Header(stamp=_stamp(sample_ms+_CLOCK_ORIGIN_MS+i*100), frame_id='map'))
                p.point.x, p.point.y, p.point.z = x+vx*dt, y+vy*dt, height/2
                det.predicted_trajectory.append(p)
            detections.objects.append(det)
        grid = OccupancyGrid(header=Header(stamp=stamp, frame_id='base_link'))
        cfg = self.grid_spec
        grid.info.resolution, grid.info.width, grid.info.height = cfg.resolution, cfg.width, cfg.height
        grid.info.origin = _pose(cfg.origin_x,cfg.origin_y,0)
        grid.data = array('b', sample.grid if self.sensor else rasterize_polygons(polygons, cfg))
        messages = {'/perception/prediction/objects': detections, '/occupancy_grid': grid,
                    '/segmented_cloud_pure': _point_cloud(stamp, cloud)}
        for topic, message in messages.items():
            if self.sensor:
                self.pub[topic].publish(message)  # already serialized in observation.cdr_zlib
            else:
                self._send(topic,message)
        if self.sensor:
            self.observation.update(cloud_points=len(cloud), occupied=sample.grid.count(100),
                                    unknown=sample.grid.count(255), cdr_zlib={
                topic: base64.b64encode(zlib.compress(serialize_message(message), 1)).decode('ascii')
                for topic, message in messages.items()})
        grid_evidence = []
        for item in traffic:
            x, y = map_to_base((item['x'], item['y']), s)
            col = math.floor((x-cfg.origin_x)/cfg.resolution)
            row = math.floor((y-cfg.origin_y)/cfg.resolution)
            idx = row*cfg.width+col
            occupied = grid.data[idx] if 0 <= col < cfg.width and 0 <= row < cfg.height else None
            grid_evidence.append(dict(id=item['id'], local_x=x, local_y=y,
                                      cell_col=col, cell_row=row, occupancy=occupied))

        return minimum, [[list(p) for p in poly] for poly in polygons], grid_evidence

    def _navigation(self, requests, active):
        commands=[]
        for request in requests:
            op=request.get('navigation')
            result=dict(request=request,sent_ms=None,error=None)
            commands.append(result)
            if (request.get('scene_epoch')!=self.epoch or request.get('task')!=self.task
                    or op not in ('pause','continue') or not active):
                result['error']='导航请求目标已失效'
            elif self.nav_request and self.nav_request['task']==self.task and self.nav_request['op']==op:
                result['error']='相同导航操作已下发'
            elif op=='continue' and (not self.nav_request or self.nav_request['task']!=self.task):
                result['error']='本任务没有可解除的导航暂停请求'
            elif any(r['sent_ms'] is not None for r in commands):
                result['error']='本步已有导航操作'
            else:
                raw=wire(0,int(self.sim_ms))
                topic='/ui/'+op
                self._signal(raw,topic)
                result.update(sent_ms=self.sim_ms,raw=raw,topic=topic)
                self.nav_request=dict(task=self.task,op=op,sent_ms=self.sim_ms)
        return commands

    def step(self, sim_ms, traffic, manual=(), navigation=(),patch=None,tuning=(),native_weather=None):
        if self.representative is not None and (navigation or manual or tuning or patch):
            raise ValueError('冻结的代表场景不接受脚本外操作')
        if self.lp_restart is not None:
            self.lp_restart.check_child()
        sim_ms = float(sim_ms)
        if not math.isfinite(sim_ms) or sim_ms < 0 or (self.sim_ms is not None and sim_ms <= self.sim_ms):
            raise ValueError('nonmonotonic SDK step')
        if any(p.poll() is not None for p in self.children):
            raise RuntimeError(f'Native planner exited; see {self.log.name}')
        if self.lp_restart is not None:
            self.lp_restart.begin_frame()
        if self.wall_start is None:
            self.wall_start = time.monotonic() - sim_ms/1000
        # The tracker runs its safety watchdog on elapsed wall time. Pace the SDK
        # when it runs unbounded so native executors can consume the current frame.
        until = self.wall_start + sim_ms/1000
        observer = getattr(self, '_wait_observer', None)
        if observer is not None:
            observer.begin(sim_ms, 'pre')
        self._spin(max(.001, until - time.monotonic()))
        self._drain_ready()
        prev = self.sim_ms if self.sim_ms is not None else sim_ms
        now = (prev + _CLOCK_ORIGIN_MS)/1000
        wall = time.monotonic()
        lease_age = dict(sim_ms=(now-self.lease.stamp)*1000 if math.isfinite(self.lease.stamp) else None,
                         wall_ms=(wall-self.lease.wall)*1000 if math.isfinite(self.lease.wall) else None,
                         wall_only_expired=self.lease._only_wall_expired(now,wall),
                         confirming_renewal=self.lease.confirming_renewal)
        active = bool(self.goal_handle and self.goal_handle.accepted and not self.failed and not self.arrived)
        cmd = self.gate.output(scene_epoch=self.epoch, task_id=self.task, now_sim=now, now_monotonic=wall,
                               control_allowed=active and self.stage_received and self.lease.valid(now,wall))
        source_ms = self.previous_control_stamp_ms if cmd.accepted else None
        self.sim_ms = sim_ms
        self.frame += 1
        if self.display_wire:
            self.display_wire.sdk_ms = sim_ms
        if self.wire:
            self.wire.sdk_ms = sim_ms
            # 正式暂停场景的两路观测始终在首个 SDK 步登记。动态发现可能
            # 相隔多步才看到第二个发布者。记录真实收取顺序，不重排消息。
            if self.frame==1 and self.formal_logs and self.representative and self.representative.clause=='Q26.8':
                from representative_freeze import CID
                from std_msgs.msg import Int16
                if self.representative.cid!=CID or sim_ms!=0:
                    raise RuntimeError('暂停观测必须从冻结条件首帧开始')
                self.wire.monitor(Int16,'/nav_error_code')
                self.wire.monitor(PointStamped,'/obstime_count')
            if self.frame % (20 if self.task_start_ms is not None else 4) == 1:
                self.wire.discover(self.pub)
        yaw_rate, acceleration, steer_deg = self._advance(cmd, (sim_ms-prev)/1000)
        stamp = _stamp(sim_ms + _CLOCK_ORIGIN_MS)
        self._send('/clock',Clock(clock=stamp))
        self.history.append((sim_ms, self.state))
        location = self._truth(stamp, yaw_rate, steer_deg)
        self.fixed_inputs = []
        extra = dict(traffic_input_source='legacy_fixed' if self.legacy else 'scene',
                     fixed_inputs=self.fixed_inputs)
        if location:
            extra['location_input'] = location
        if self.owner:
            extra['tuning'] = self.tuning.step(int(sim_ms), self.processes_verified, tuning, self.state.speed)
            nav_commands=self._navigation(navigation,active and self.cancel_future is None and
                                           not (self.result_future and self.result_future.done()))
            channels={'perception':self.sensor.apply}
            if self.weather:
                channels['weather']=lambda t,event,cmd:self.weather.apply(t,event,cmd,native_weather)
            packet=self.owner.step(int(sim_ms),self.state,traffic,manual,self.replies,self._signal,patch,channels,
                                   dispatch_ms=self.task_start_ms)
            self.replies=[]
            traffic=[*traffic,*packet['entities']]
            extra['world']=packet
        if self.pilot_inputs:
            self._pilot_business(extra, traffic)
        if self.representative:
            self._representative_inputs(extra)
            if self.representative.switch and not self.locate_owner_seen and self.state.x>=178.:
                from representative_localization import observe
                sources=observe(self)
                if sources:
                    extra['locate_publishers']=sources
                    self.locate_owner_seen=True
            if self.representative.clause=='Q27.9':
                from representative_old_plan import request
                op=extra['representative_business']['old_plan']['op']
                if op is not None:
                    nav_commands=request(self,op,active and self.cancel_future is None and
                                         not (self.result_future and self.result_future.done()))
        if self.control_loss:
            self._send('/trouble/diagnose',UInt16(data=self.control_loss.button(int(sim_ms),cmd)))
        if self.lp_restart is not None:
            extra['lp_restart']=self.lp_restart.step(self)
        if self.weather:
            self._weather_input(extra,native_weather)
        clearance, polygons, cells = self._traffic(stamp, traffic)
        if self.sensor:
            extra['observation'] = self.observation
        if self.owner and packet['ego_contacts']:
            self.collision=True
            clearance=0.
        applied = AppliedControl(header=Header(stamp=stamp,frame_id='base_link'), scene_epoch=self.epoch,
                                 task_id=self.task, source_sequence=cmd.source_sequence, applied_frame=self.frame,
                                 throttle=cmd.throttle, brake=cmd.brake, steer=cmd.steer,
                                 accepted=cmd.accepted, reason=cmd.reason)
        self._send('/sim/applied_control',applied)
        terminal = observer is not None and observer._terminal is not None
        elapsed = sim_ms-self.task_start_ms if terminal and self.task_start_ms is not None else None
        if observer is not None:
            observer.begin(sim_ms, 'post')
        if elapsed == 180000:
            # 首次发任务和重派分支会查询同一节点的图，不能与监听交接重叠。
            if self.goal_future is None or self.lp_restart is not None:
                raise RuntimeError('末帧存在重新派发或规划进程切换，无法独立监听')
            self._spin(.002, terminal=True)
        else:
            self._spin(.002)
        self._drain_ready()
        if getattr(self.lp_restart, 'held', None):
            self.lp_restart.end_frame(self, extra['lp_restart'], self.wire.rows, final=False)
        applied_task = self.task
        tick=self._task_tick(stamp)
        terminal_checks=self._terminal_wait_checks(extra)
        if 'location' in extra.get('representative_business',{}):
            extra['lease_readback_step']=tick=='module-readback'
        if self.algorithm_failure:
            extra['algorithm_failure'] = self.algorithm_failure
        if self.outputs:
            extra['outputs'] = self.outputs.sample(self,cmd,steer_deg)
            extra['outputs']['applied_task'] = applied_task
            if self.task != applied_task:
                extra['outputs']['tracker'] = None
        if self.owner:
            self.owner.permits.receive(self.replies,'after')
            self.replies=[]
            checks = terminal_checks
            if checks is None:
                checks = self._traffic_checks() if self.traffic_log else []
            if self.task != applied_task:
                self.last_traffic_check = None
            extra['navigation'] = dict(states=self.vehicle_states, latest=self.last_vehicle_state,
                                       routes=self.route_samples, task=self.task,
                                       active=bool(self.goal_handle and self.goal_handle.accepted and
                                                   self.cancel_future is None and not (self.failed or self.arrived)),
                                       requested=self.nav_request if self.nav_request and
                                       self.nav_request['task']==self.task else None,commands=nav_commands,
                                       checks=checks,
                                       last_check=self.last_traffic_check)
            self.vehicle_states, self.route_samples = [], []
            if self.formal_logs:
                extra['planning_log_read']=log_tail.receipt(self.traffic_log)
            extra['monotonic_ns']=time.monotonic_ns()
            # 此处已确定原截止，之后不得重读或把迟到的处理写回该帧。
            if elapsed == 180000:
                extra['wait_terminal_listener'] = observer.finish_terminal(extra['monotonic_ns'])
            elif elapsed == 179950:
                observer.prepare_terminal()
        if self.task_start_ms is not None and not self.processes_verified:
            name = os.environ['T100_MODULE_NAME']
            prefix = self.root/'runs/tad-sim/modules'/name/'install'
            nodes = evidence(self.children[0].pid, prefix)
            if len(nodes) == 5:
                (self.run_dir/'planning-processes.json').write_text(json.dumps(nodes, ensure_ascii=False))
                self.processes_verified = True
        plan = self.plan
        if plan is None or not 0 <= sim_ms-plan['plan_ms'] <= 500:
            reason = 'missing' if self.plan else 'waiting'
            plan = dict(plan_ms=None, target_speed=None, plan_speed=None, plan_valid=False,
                        plan_status=reason, trajectory=[])
        if self.frame % 20 == 1:
            readers = self.node.get_subscriptions_info_by_topic('/perception/prediction/objects')
            self.perception_subscribers = sorted({reader.node_name for reader in readers})
        if self.wire:
            extra.update(self.wire.drain())
            if self.lp_restart is not None:
                self.lp_restart.end_frame(self, extra['lp_restart'], extra['wire'])
            if self.control_loss:
                extra['control_link']=self.control_loss.drain()
        elif self.display_wire:
            extra['wire'] = self.display_wire.drain()['wire']
        return dict(x=self.state.x,y=self.state.y,yaw=self.state.yaw,speed=self.state.speed,
                    yaw_rate=yaw_rate,acceleration=acceleration,collision=self.collision,
                    arrived=self.arrived,failed=self.failed,task_start_ms=self.task_start_ms,
                    clearance=clearance,grid_polygons=polygons,grid_samples=cells,
                    perception_rx=self.perception_sample, perception_subscribers=self.perception_subscribers,
                    control=dict(sequence=cmd.source_sequence,throttle=cmd.throttle,brake=cmd.brake,
                                 steer=cmd.steer,accepted=cmd.accepted,reason=cmd.reason,frame=self.frame,
                                 source_ms=source_ms,lease_age=lease_age),
                    tracker_reason=self.tracker.get('reason'), **extra, **plan)

    def close(self):
        observer = getattr(self, '_wait_observer', None)
        cleanup_error = None
        if observer is not None:
            try:
                observer.cancel_terminal()
            except Exception as exc:
                # 仍要清理本实例启动的原生进程组。
                cleanup_error = exc
        if getattr(self,'lp_restart',None) is not None:
            self.lp_restart.close()
        # Launch process groups belong only to this runtime. Descendants may
        # outlive ros2 launch, so signal the owned group for cleanup as well.
        for sig, timeout in ((signal.SIGINT, 6.), (signal.SIGTERM, 2.), (signal.SIGKILL, 1.)):
            active = []
            for child in self.children:
                try:
                    os.killpg(child.pid, sig)
                    active.append(child)
                except ProcessLookupError:
                    pass
            deadline = time.monotonic() + timeout
            for child in active:
                try:
                    child.wait(timeout=max(0., deadline-time.monotonic()))
                except subprocess.TimeoutExpired:
                    pass
            if not active:
                break
        self.children.clear()
        if cleanup_error and observer._terminal.thread.is_alive():
            raise cleanup_error  # 不销毁仍在监听线程使用中的节点和上下文。
        if self.executor is not None:
            self.executor.shutdown()
        if self.node is not None:
            self.node.destroy_node()
        if self.ctx.ok():
            self.ctx.shutdown()
        if self.traffic_log:
            self.traffic_log.close()
        if self.weather_log:
            self.weather_log.close()
        self.log.close()
        self.lock.close()
        if cleanup_error:
            raise cleanup_error


class _WaitTerminal:
    """正式 Q26.8 的最后一次 post。只有两条原订阅可以交接，主线程独立封时。"""

    def __init__(self, observer):
        import threading
        self.obs, self.wire = observer, observer._wire
        self.lock = threading.Lock()
        self.activate = threading.Event()
        self.thread = self.guard = None
        self.start_ns = self.first_wait_ns = self.cut = self.failure = None
        self.first_wait_return_ns = None
        self.accepted = []
        self.issued = {}
        self.rounds = 0

    def _available(self):
        obs = self.obs
        if obs.get_nodes() != [self.wire.node] or obs._group is None:
            raise RuntimeError('监听节点或回调组不符')
        current = [s for s in self.wire.node.subscriptions if s.topic_name in obs._topics]
        if (current != obs._pair or tuple(s.topic_name for s in current) != obs._topics
                or any(not s.raw or s.callback_group is not obs._group
                       or not obs.can_execute(s) for s in current)):
            raise RuntimeError('末帧须独占两条原始监听')
        with obs._tasks_lock:
            if any(getattr(info.source_entity, 'callback_group', None) is obs._group
                   and not (task.done() or task.cancelled())
                   for task, info in obs._pending_tasks.items()):
                raise RuntimeError('末帧交接前还有未完成的监听回调')

    def prepare(self):
        # 提前准备线程和私有唤醒句柄。此时不进入 ROS 等待，不读任何消息。
        import threading
        from rclpy.guard_condition import GuardCondition
        if self.thread is not None:
            raise RuntimeError('重复准备末帧监听')
        self._available()
        self.thread = threading.Thread(target=self._run, name='Q26.8-monitor', daemon=True)
        self.guard = GuardCondition(None, self.obs._group, context=self.obs.context)
        self.thread.start()

    def start(self):
        obs = self.obs
        if self.failure is not None:
            raise RuntimeError('末帧监听准备失败') from self.failure
        if (self.start_ns is not None or self.cut is not None or not self.thread
                or not self.thread.is_alive() or obs._phase != 'post'
                or self.wire.sdk_ms != obs._target_ms or getattr(self.wire, '_terminal_order', None)):
            raise RuntimeError('末帧监听未准备、重复启动或帧不符')
        self._available()
        self.before = self.wire.sequence
        self.initial_round = obs._round
        self.start_ns = time.monotonic_ns()
        self.wire._terminal_order = self
        obs._handed_off = True
        self.activate.set()

    def reserve(self, topic):
        import threading
        listener = threading.current_thread() is self.thread
        if (topic in self.obs._topics) != listener:
            raise RuntimeError('末帧监听和普通通道写入者错配')
        with self.lock:
            now = time.monotonic_ns()
            self.wire.sequence += 1
            seq = self.wire.sequence
        if listener:
            if topic in self.issued:
                raise RuntimeError('同一监听回调发生重复写入')
            self.issued[topic] = now, seq
        return now, seq

    def _receive(self, sub):
        # 使用与原执行器相同的 take 和原始同步回调。不可让主执行器
        # 创建第二个 handler，也不借用它的 guard、计时器或任务队列。
        obs, topic = self.obs, sub.topic_name
        if sub._executor_event or not obs._group.beginning_execution(sub):
            raise RuntimeError('末帧订阅已被占用')
        try:
            if self.cut is not None:
                return
            pair = obs._take_monitor(sub)
            if pair is None:
                return
            raw, timing = pair
            n = len(self.wire.rows.get(topic, ()))
            sub.callback(raw)
            timing['wire_end_ns'] = time.monotonic_ns()
            rows = self.wire.rows[topic]
            row = rows[-1]
            if (len(rows) != n+1 or row['source'] != 'S.monitor' or 'q26_observer' in row
                    or self.issued.pop(topic, None) != (row['monotonic_ns'], row['sequence'])):
                raise RuntimeError('末帧监听的取数与原始录制未唯一对应')
            # 图查询失败时仍要在异常日志保留这次 take 的双钟和原始字节。
            row['q26_observer'] = timing
            obs._attach_timing(sub, row, timing)
            timing['graph_end_ns'] = time.monotonic_ns()
        finally:
            obs._group.ending_execution(sub)
        timing['callback_end_ns'] = time.monotonic_ns()
        self.accepted.append(row)

    def _run(self):
        try:
            from contextlib import ExitStack
            from rclpy.impl.implementation_singleton import rclpy_implementation as impl
            obs = self.obs
            with ExitStack() as stack:
                # 在前一帧分配空等待集。交接前不把任何订阅放进第二个集合，
                # 不取数据、不触碰轮号，末帧 pre 仍由原执行器接收。
                stack.enter_context(obs.context.handle)
                watch = impl.WaitSet(2, 1, 0, 0, 0, 0, obs.context.handle)
                clear, add, wake = watch.clear_entities, watch.add_subscription, watch.add_guard_condition
                wait, ready_entities = watch.wait, watch.get_ready_entities
                begin, receive = obs._begin_round, self._receive
                self.activate.wait()
                if self.cut is not None:
                    return
                stack.enter_context(self.guard.handle)
                for sub in obs._pair:
                    stack.enter_context(sub.handle)
                first, second = obs._pair
                a, b = first.handle, second.handle
                signal = self.guard.handle
                while self.cut is None:
                    clear()
                    add(a)
                    add(b)
                    wake(signal)
                    # 单次上限只约束独立等待线程。主线程沿用原正等待、
                    # 最后一轮零等待和原日志读界，封时后由专用 guard 唤醒。
                    begin(.002 if self.rounds else 0.)
                    self.rounds += 1
                    if self.first_wait_ns is None:
                        self.first_wait_ns = time.monotonic_ns()
                    wait(obs._timeout_ns)
                    if self.first_wait_return_ns is None:
                        self.first_wait_return_ns = time.monotonic_ns()
                    if self.cut is not None:
                        break
                    ready = ready_entities('subscription')
                    for sub in (first, second):
                        if sub.handle.pointer in ready and self.cut is None:
                            receive(sub)
        except BaseException as error:
            self.failure = error

    def stop(self):
        if self.guard is None:
            return
        if self.cut is None:
            self.cut = time.monotonic_ns()
        self.activate.set()
        try:
            self.guard.trigger()
        finally:
            if self.thread.ident is not None:
                self.thread.join(timeout=1.)
                if self.thread.is_alive():
                    raise RuntimeError('末帧监听未退出，保留占用句柄并阻断录制')
            self.guard.destroy()
            self.guard = None
            self.obs._handed_off = False

    def finish(self, stamp):
        if self.cut is not None or self.start_ns is None or not self.obs._handed_off:
            raise RuntimeError('末帧监听未交接或已结束')
        self.cut = stamp
        try:
            self.stop()
            receipt = self._receipt(stamp)
        except Exception as exc:
            if self.thread.is_alive():
                raise RuntimeError(f'原截止 {stamp}，末帧监听未退出，禁止归帧') from exc
            # 仅供异常原文追查。保留原始两路 CDR、时钟及序号，禁止 drain。
            evidence = {k: self.wire.rows.get(k, []) for k in self.obs._topics}
            raise RuntimeError(f'{exc}，原截止 {stamp}，未归帧监听原件 {json.dumps(evidence)}') from exc
        self.wire._terminal_order = None
        return receipt

    def _receipt(self, stamp):
        if self.failure is not None:
            raise RuntimeError('末帧监听异常') from self.failure
        if (not self.first_wait_return_ns
                or not self.start_ns < self.first_wait_ns < self.first_wait_return_ns < stamp
                or self.issued or self.rounds != self.obs._round-self.initial_round):
            raise RuntimeError('末帧监听没有可核的窗内等待或尚有未完成记录')
        last, seq = self.start_ns, self.before
        for row in self.accepted:
            q = row['q26_observer']
            if not (last < q['take_mono_ns'] <= row['monotonic_ns'] < q['wire_end_ns']
                    < q['graph_end_ns'] < q['callback_end_ns'] < stamp
                    and seq < row['sequence'] <= self.wire.sequence):
                raise RuntimeError('末帧监听实收或完成跨过原截止，不得写回末帧')
            last, seq = q['callback_end_ns'], row['sequence']
        return dict(ms=self.obs._target_ms, start_ns=self.start_ns, first_wait_ns=self.first_wait_ns,
                    first_wait_return_ns=self.first_wait_return_ns,
                    cut_ns=stamp, returned_ns=time.monotonic_ns(), rounds=self.rounds,
                    round_before=self.initial_round, sequence_before=self.before,
                    sequence_after=self.wire.sequence, sequences=[r['sequence'] for r in self.accepted])
