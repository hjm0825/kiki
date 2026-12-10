"""Source-owned observations. Publishing heartbeat is never work progress."""
from __future__ import annotations

import json
from collections import deque
import math
from functools import wraps
import os
import threading
import time
import uuid

from module_diagnostics.msg import DiagnosticIssue, ModuleHealth
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.clock import Clock, ClockType

from .diagnostic_health import IssueLedger, Problem, RecoveryWindow, tracker_health, MOTION_FAULT_CODES
from .diagnostic_identity import boot_id, process_info, PROCESS_MODULES


def isolated(method):
    """Observation errors must never unwind a business callback."""
    @wraps(method)
    def call(self, *args, **kwargs):
        started = time.monotonic_ns()
        try:
            return method(self, *args, **kwargs)
        except Exception as exc:
            self.error = method.__name__ + ': ' + repr(exc)
            self.errors += 1
            return [] if method.__name__ == 'snapshots' else None
        finally:
            elapsed = time.monotonic_ns() - started
            previous = self.observer_costs.get(method.__name__, (0, 0, 0))
            self.observer_costs[method.__name__] = (previous[0] + 1, previous[1] + elapsed,
                                                  max(previous[2], elapsed))
    return call


def evidence_value(value):
    """Keep nonfinite evidence explicitly tagged; never silently make it valid."""
    if isinstance(value, float) and not math.isfinite(value):
        return {'invalid_nonfinite': repr(value)}
    if isinstance(value, dict):
        return {str(k): evidence_value(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [evidence_value(v) for v in value]
    return value


def _completed_problem(module, namespace, code, reason, evidence):
    encoded = evidence_value(evidence)
    return Problem(namespace, code, reason, severity=1, scope=module,
        task_id=evidence.get('actual_task_id', ''),
        motion_id=evidence.get('motion_id', ''), actor_id=evidence.get('actor_id', 0),
        safety_action='保留原结果与后端安全动作；诊断不重试或授权',
        recovery='一次事件已记录；不表示原请求成功或后端故障解除',
        evidence=tuple((k, json.dumps(v, ensure_ascii=False, allow_nan=False))
                       for k, v in encoded.items()))


def lease_observation(module, evaluation, epoch, task_id):
    """Classify an observed original gate decision; no independent lease policy."""
    if evaluation is None:
        return None, []  # Legacy/direct fixture caller did not observe this capability.
    if (evaluation['actual_epoch'], evaluation['actual_task_id']) != (epoch, task_id):
        return 'UNKNOWN', []
    if not evaluation['required'] or evaluation['expected'] is False:
        return 'OK', []
    if evaluation['expected'] is None or not evaluation['evaluated']:
        return 'UNKNOWN', []
    if evaluation['original_valid_result'] is True:
        return 'OK', []
    if evaluation['original_valid_result'] is not False:
        return 'UNKNOWN', []
    return 'DEGRADED', [Problem('LEASE_CURRENT', 'UNAVAILABLE',
        '当前上下文请求控制，但原租约门本次判定无有效租约；不推断锁闭唯一根因',
        severity=1, scope=module + '/lease', task_id=task_id,
        occurrence_key=str(epoch),
        safety_action='保留原控制禁止/制动和租约锁闭；诊断不能续租或解除',
        recovery='原门重新有效或原上下文不再请求控制；诊断健康仍须原恢复窗口',
        evidence=(('original_gate_evaluation', json.dumps(evidence_value(evaluation),
                    ensure_ascii=False, allow_nan=False)),))]


def merge_lease_health(health, observed):
    if health == 'FAULT' or observed is None:
        return health
    if health == 'DEGRADED' or observed == 'DEGRADED':
        return 'DEGRADED'
    return 'UNKNOWN' if health == 'UNKNOWN' or observed == 'UNKNOWN' else health


def lease_evidence(evaluation):
    if evaluation is None:
        return None
    result = dict(evaluation, gate=dict(evaluation['gate']))
    # LeaseGate's reset sentinel means no receipt, not a corrupt numeric input.
    # Other nonfinite values still follow the existing UNKNOWN serialization path.
    if result['gate']['sequence'] == -1 and not result['gate']['started']:
        for name in ('stamp', 'wall'):
            if result['gate'][name] == -math.inf:
                result['gate'][name] = {'not_received': True}
    return result


class DiagnosticSource:
    """A node's diagnostic publisher; does not touch its inputs or control.

    Call observe only at a real source observation point. A separate wall timer
    publishes that evidence and its age. Missing/uninstrumented observations
    stay UNKNOWN; no heartbeat-only OK default is provided.
    """
    def __init__(self, node, process_module, *, stale_after=None, background=False, collect_resources=False):
        self.node, self.process_module = node, process_module
        self.observer_costs = {}
        self.error = ''
        self.errors = 0
        self.publisher = self.timer = None
        self.background = background
        self.stop_event = threading.Event()
        self.worker = None
        self.resource_worker = None
        self.resource_sampler = None
        self.resource_shutdown_reported = False
        self.collect_resources = collect_resources
        self.resource_state = None
        self.resource_events = []
        self.resource_revision = 0
        self.resource_exception = ''
        self.resource_observation_losses = 0
        self.resource_shutdown_clean = None
        self.identity = {}
        self.process = {'pid': os.getpid(), 'start_ticks': 0}
        self.boot = ''
        self.instance = uuid.uuid4().hex
        self.lock = threading.RLock()
        self.sequence = 0
        self.observations = {}
        self.ledgers = {}
        self.recovery = {}
        self.control_events = []
        self.control_problems = {}
        self.control_receipts = 0
        self.control_rejects = 0
        self.control_revision = 0
        self.last_control_receipt = {}
        self.lease_receipts = 0
        self.lease_rejects = 0
        self.last_lease_receipt = None
        self.current_lease_problems = {}
        self.previous_runtime = None
        self.runtime_frames = deque(maxlen=128)
        self.runtime_frame_sequence = 0
        self.tracker_receipt = None
        self.tracker_worst_receive_gap = None
        self.tracker_worst_tick_gap = None
        self.recorder_failures = {}
        self.recorder_pending = {}
        self.stale_after = stale_after or {}
        self._initialize()

    @isolated
    def _initialize(self):
        self.identity = json.loads(os.environ.get('ET7_SOURCE_IDENTITY', '{}'))
        if not isinstance(self.identity, dict):
            raise ValueError('diagnostic identity must be an object')
        self.process = process_info(os.getpid())
        self.boot = boot_id()
        self.callback_group = ReentrantCallbackGroup()
        self.publisher = self.node.create_publisher(ModuleHealth, '/sim/module_health', 100)
        if self.background:
            self.worker = threading.Thread(target=self._heartbeat, daemon=True,
                                           name='diagnostic-source-' + self.process_module)
            self.worker.start()
            self.node.context.on_shutdown(self.close)
        else:
            self.timer = self.node.create_timer(.5, self.publish,
                                          clock=Clock(clock_type=ClockType.STEADY_TIME),
                                          callback_group=self.callback_group)

        if self.collect_resources:
            if self.process_module != 'runtime' or not self.background:
                raise ValueError('resource sampling requires runtime background source')
            self.resource_worker = threading.Thread(target=self._resource_loop, daemon=True,
                                                     name='diagnostic-resources-runtime')
            self.resource_worker.start()

    def _resource_loop(self):
        from .diagnostic_resources import ResourceSampler, ResourceEvaluator, ResourceStopped
        sampler, evaluator = ResourceSampler(self.stop_event), ResourceEvaluator()
        self.resource_sampler = sampler
        while not self.stop_event.is_set():
            started = time.monotonic()
            try:
                sample = sampler.sample()
                if self.stop_event.is_set():
                    break
                evaluation = evaluator.evaluate(sample)
                self.resource_observed(sample, evaluation)
            except ResourceStopped:
                break
            except Exception as exc:
                with self.lock:
                    self.resource_exception = repr(exc)[:512]
                    self.resource_observation_losses += 1
                    self.resource_revision += 1
                    self.recovery.pop('runtime', None)
            self.stop_event.wait(max(0., 1. - (time.monotonic()-started)))

    def resource_observed(self, sample, evaluation):
        # Encoding and sensor IO are outside the shared business observation lock.
        encoded = json.dumps(dict(sample=sample, assessment_errors=evaluation['errors'],
            assessment=evaluation['health'], scope='host resources including unrelated workloads; not workload attribution',
            numeric_limits=evaluation.get('budget_version', 'resource budget unavailable'),
            numeric_windows=evaluation.get('numeric_windows'),
            acceptance_scope='CPU/RAM/VRAM pressure only; tick/RSS/log/disk final acceptance remains separate'),
            ensure_ascii=False, allow_nan=False)
        if len(encoded.encode('utf-8')) > 131072:
            raise ValueError('resource evidence exceeds bounded snapshot capability')
        with self.lock:
            if self.stop_event.is_set():
                return
            ledger = self.ledgers.setdefault('runtime:resources', IssueLedger())
            for problem in evaluation['completed']:
                ledger.completed(problem, sample['finished_ns'])
            rows = ledger.update(evaluation['active'], sample['finished_ns'])
            self.resource_events = [DiagnosticIssue(**row) for row in rows]
            self.resource_state = dict(started_ns=sample['started_ns'], finished_ns=sample['finished_ns'], health=evaluation['health'], encoded=encoded)
            self.resource_exception = ''
            self.resource_revision += 1
            if evaluation['health'] != 'OK':
                self.recovery.pop('runtime', None)

    def _heartbeat(self):
        while not self.stop_event.wait(.5):
            self.publish()

    @isolated
    def control_received(self, command, accepted, rejection, actual_epoch, actual_task):
        # Read the actual ControlGate branch. Do not re-run validation or infer
        # rejection from AppliedControl, which may still use a prior valid input.
        with self.lock:
            self.control_receipts += 1
            self.control_rejects += int(not accepted)
            self.last_control_receipt = evidence_value(dict(command.__dict__, accepted=accepted,
                rejection=rejection, actual_epoch=actual_epoch, actual_task=actual_task,
                received_monotonic_ns=time.monotonic_ns()))
            ledger = self.ledgers.setdefault('runtime:control_receive', IssueLedger())
            if not accepted or self.control_problems:
                # A reject followed by a valid input between publications must
                # still restart the continuous recovery window.
                self.recovery.pop('runtime', None)
                self.control_revision += 1
            if accepted:
                self.control_problems.clear()
            elif len(self.control_problems) >= 256:
                raise ValueError('CONTROL_REJECT_ACTIVE_OVERFLOW: evidence incomplete')
            else:
                self.control_problems[(rejection, command.task_id, command.scene_epoch)] = Problem('CONTROL_REJECT', rejection,
                '原ControlGate.receive拒绝该输入；不代表上一合法输出立即失效',
                severity=1, scope='runtime/control', task_id=command.task_id,
                occurrence_key=str(command.scene_epoch),
                evidence=(('first_rejected_receipt', json.dumps(self.last_control_receipt,
                    ensure_ascii=False, allow_nan=False)),),
                safety_action='原控制门忽略此输入；沿用既有输出与超时制动逻辑',
                recovery='控制输入流出现后续合法输入；原拒绝请求不会被重新执行')
            self.control_events = [DiagnosticIssue(**row) for row in ledger.update(
                self.control_problems.values(), time.monotonic_ns())]

    @isolated
    def lease_received(self, receipt):
        if self.process_module not in ('runtime', 'tracker'):
            raise ValueError('lease receipt source not registered')
        encoded = evidence_value(receipt)
        problem = None
        if not receipt['accepted']:
            code = receipt['original_reason']
            if code not in ('context_mismatch', 'sequence_not_increasing',
                            'non_finite', 'future_stamp', 'stale_on_arrival'):
                raise ValueError('unregistered original lease rejection')
            problem = _completed_problem(self.process_module, 'LEASE_REJECT', code,
                '原LeaseGate.receive拒绝该输入；不代表已有租约立即失效或控制被重新授权', encoded)
        with self.lock:
            self.lease_receipts += 1
            self.lease_rejects += int(not receipt['accepted'])
            # Capture can finish before a later callback while its diagnostic
            # recording runs after it. Preserve latest capture, not thread order.
            if (self.last_lease_receipt is None or
                    receipt['observed_monotonic_ns'] >= self.last_lease_receipt['observed_monotonic_ns']):
                self.last_lease_receipt = encoded
            if problem is not None:
                ledger = self.ledgers.setdefault(self.process_module + ':completed_events', IssueLedger())
                ledger.completed(problem, time.monotonic_ns())

    @isolated
    def completed_event(self, namespace, code, reason, evidence):
        """Original result history, not work completion or current health."""
        module = self.process_module
        if module not in ('scene', 'runtime', 'tracker'):
            raise ValueError('completed outcome source not registered')
        problem = _completed_problem(module, namespace, code, reason, evidence)
        with self.lock:
            ledger = self.ledgers.setdefault(module + ':completed_events', IssueLedger())
            ledger.completed(problem, time.monotonic_ns())

    def _lease_status(self, module, evaluation, epoch, task_id):
        health, problems = lease_observation(module, evaluation, epoch, task_id)
        with self.lock:
            previous_context, previous = self.current_lease_problems.get(module, (None, []))
            context = (epoch, task_id)
            if health in (None, 'UNKNOWN') and previous_context == context and previous:
                # Missing observation cannot turn a known unavailable lease into
                # a recovered history event. New contexts do not inherit it.
                return 'UNKNOWN', list(previous)
            if health not in (None, 'UNKNOWN') or previous_context != context:
                self.current_lease_problems[module] = (context, list(problems))
        return health, problems

    @isolated
    def runtime_tick(self, *, frame, sim_seconds, duration, epoch, task_id, faulted, control,
                     actual_control=None, lease_evaluation=None, stage_timing=None):
        problems = []
        lease_health, lease_problems = self._lease_status('runtime', lease_evaluation, epoch, task_id)
        problems.extend(lease_problems)
        previous = self.previous_runtime
        if previous is not None and previous[0] == epoch:
            if frame <= previous[1]:
                problems.append(Problem('RUNTIME', 'FRAME_NOT_INCREASING',
                    '实际完成CARLA帧号未递增', scope='runtime', task_id=task_id))
            if sim_seconds <= previous[2]:
                problems.append(Problem('RUNTIME', 'SIM_TIME_NOT_INCREASING',
                    '实际发布仿真时间未递增', scope='runtime', task_id=task_id))
        self.previous_runtime = (epoch, frame, sim_seconds)
        with self.lock:
            self.runtime_frame_sequence += 1
            self.runtime_frames.append(dict(sequence=self.runtime_frame_sequence,
                observed_monotonic_ns=time.monotonic_ns(), frame=frame,
                sim_seconds=sim_seconds, tick_duration_seconds=duration,
                scene_epoch=epoch, task_id=task_id, backend_safety_lock=faulted,
                gate_accepted=control.accepted, gate_reason=control.reason,
                slow_tick_stage_timing=stage_timing if duration > .1 else None))
            if faulted:
                problems.append(Problem('RUNTIME', 'SAFETY_LOCK_ACTIVE',
                    '原runtime._faulted锁有效；根因需关联原始碰撞/动态对象/上下文事件',
                    severity=1, scope='runtime', task_id=task_id,
                    safety_action='原runtime安全门制动；诊断恢复不能解除',
                    recovery='仅按原安全状态机的显式恢复流程解除'))
            health = 'FAULT' if any(p.severity >= 2 for p in problems) else ('DEGRADED' if problems else 'OK')
            health = merge_lease_health(health, lease_health)
            self.report('runtime', phase='TICK_COMPLETE', health=health, result=control.reason,
                problems=problems, task_id=task_id, actual_epoch=epoch,
                evidence=dict(frame=frame, sim_seconds=sim_seconds, tick_duration_seconds=duration,
                    backend_safety_lock=faulted, gate_accepted=control.accepted,
                    gate_source_sequence=control.source_sequence, gate_reason=control.reason,
                    gate_output=dict(throttle=control.throttle, brake=control.brake, steer=control.steer),
                    actual_control_readback_before_tick=(dict(throttle=actual_control.throttle,
                        brake=actual_control.brake, steer=actual_control.steer) if actual_control is not None else None),
                    control_receipts=self.control_receipts, control_rejects=self.control_rejects,
                    last_control_receipt=self.last_control_receipt,
                    current_lease_evaluation=lease_evidence(lease_evaluation),
                    tick_stage_timing=stage_timing),
                capabilities=('actual_tick_completion', 'simulation_time_order', 'control_receive_result',
                              'control_gate_result', 'backend_lock_observation') + (('carla_control_readback',) if actual_control is not None else ())
                              + (('original_current_lease_decision',) if lease_evaluation is not None else ()),
                limitations=('安全锁根因关联尚需原事件；锁本身不证明runtime线程损坏',))

    @isolated
    def truth_sample(self, *, epoch, task_id, sim_seconds, pose, velocity, yaw_rate,
                     published=None):
        values = dict(x=pose.x, y=pose.y, yaw=pose.yaw, vx=velocity[0], vy=velocity[1],
                      vz=velocity[2], yaw_rate=yaw_rate, sim_seconds=sim_seconds)
        valid = all(math.isfinite(value) for value in values.values())
        problems = [] if valid else [Problem('TRUTH', 'NON_FINITE_OUTPUT',
            '实际真值发布样本含非有限数；原输出未被诊断修改', scope='truth', task_id=task_id)]
        if published is not None:
            odom, location, transform, chassis = published
            q = odom.pose.pose.orientation
            quaternion = [q.x, q.y, q.z, q.w]
            stamps = [(m.header.stamp.sec, m.header.stamp.nanosec)
                      for m in published]
            frames = [m.header.frame_id for m in published]
            values.update(z=odom.pose.pose.position.z, quaternion=quaternion,
                frames=frames, stamps=stamps, child_frames=[odom.child_frame_id,
                transform.child_frame_id], chassis_speed_kmh=chassis.real_speed,
                chassis_steering_degrees=chassis.real_angle)
            if (not all(math.isfinite(v) for v in quaternion) or
                    not math.isclose(sum(v*v for v in quaternion), 1., rel_tol=1e-9, abs_tol=1e-6)):
                problems.append(Problem('TRUTH', 'INVALID_QUATERNION',
                    '实际odom四元数非有限或模平方偏离1（已批准模平方容差abs1e-6/rel1e-9）', scope='truth', task_id=task_id))
            if (frames != ['odom', 'map', 'odom', 'base_link'] or
                    odom.child_frame_id != 'base_link' or transform.child_frame_id != 'base_link'):
                problems.append(Problem('TRUTH', 'FRAME_CONTRACT_MISMATCH',
                    '实际发布坐标系与既有map/odom/base_link契约不一致', scope='truth', task_id=task_id))
            if (any(s != stamps[0] for s in stamps) or
                    not 0 <= stamps[0][1] < 1_000_000_000):
                problems.append(Problem('TRUTH', 'STAMP_CONTRACT_MISMATCH',
                    '同帧发布的odom/location/TF/chassis时间戳不一致或nanosec非法', scope='truth', task_id=task_id))
            if (not all(math.isfinite(v) for v in (odom.pose.pose.position.z,
                    chassis.real_speed, chassis.real_angle)) or
                    not math.isclose(chassis.real_speed, velocity[0]*3.6, rel_tol=1e-6, abs_tol=1e-6)):
                problems.append(Problem('TRUTH', 'CHASSIS_OUTPUT_INVALID',
                    '实际z/底盘样本非有限或底盘km/h与真值m/s转换不一致', scope='truth', task_id=task_id))
        self.report('truth', phase='PUBLISHED', health='FAULT' if problems else ('OK' if published is not None else 'UNKNOWN'),
            problems=problems, task_id=task_id, actual_epoch=epoch, evidence=values,
            capabilities=('actual_odom_pose_chassis_publish_completion', 'finite_sample_check') +
                (('actual_frame_stamp_quaternion_units',) if published is not None else ()),
            limitations=('底盘兼容字段仍为SIMULATED_PARTIAL，不证明真实底盘全部能力',
                         '该样本观测不涵盖障碍点云/栅格的完整语义；四元数模平方abs1e-6/rel1e-9及速度换算abs/rel1e-6已批准；仅数值表示一致性'))

    @isolated
    def motion_frame(self, message):
        problems, actors, unknown = [], [], []
        for item in message.objects:
            actors.append(dict(object_id=item.object_id, actor_id=item.actor_id,
                motion_id=item.motion_id, phase=item.phase, error=item.error,
                stopped=item.stopped, carla_frame=item.carla_frame,
                actual_speed=item.actual_speed_mps, reference_speed=item.reference_speed_mps))
            if item.error:
                code = item.error.split(':', 1)[0]
                if code not in MOTION_FAULT_CODES:
                    unknown.append(item.error)
                    continue
                problems.append(Problem('MOTION', code, item.error, scope=item.object_id,
                    motion_id=item.motion_id, actor_id=item.actor_id,
                    safety_action='沿用原ScenarioMotions故障停车与全场安全锁',
                    recovery='按原对象/场景恢复流程处理；不能只清诊断显示'))
        self.report('motions', phase='OBSERVING' if actors else 'IDLE',
            health='UNKNOWN' if unknown else ('FAULT' if problems else 'OK'), problems=problems,
            actual_epoch=message.scene_epoch, evidence={'actors': actors, 'unknown_errors': unknown},
            limitations=('运动错误包含未登记码，原串保留且不冒报有码异常',) if unknown else (),
            capabilities=('actual_actor_frame', 'per_actor_original_fault', 'empty_scene_idle'))

    @isolated
    def tracker_received(self, *, wall, sim, stamp, epoch, task):
        # Fixed-size source evidence. Never log, serialize or publish in the
        # odometry callback; dictionaries handed to snapshots are never mutated.
        with self.lock:
            previous = self.tracker_receipt
            receipt = dict(wall=wall, sim_time=sim, stamp=stamp, sim_age=sim-stamp,
                scene_epoch=epoch, task_id=task,
                count=1 if previous is None else previous['count']+1,
                callback_gap=None if previous is None else wall-previous['wall'],
                stamp_delta=None if previous is None else stamp-previous['stamp'],
                previous_scene_epoch=None if previous is None else previous['scene_epoch'],
                previous_task_id=None if previous is None else previous['task_id'])
            self.tracker_receipt = receipt
            if previous is not None and (self.tracker_worst_receive_gap is None
                    or receipt['callback_gap'] > self.tracker_worst_receive_gap['callback_gap']):
                self.tracker_worst_receive_gap = receipt

    @isolated
    def tracker_status(self, status, *, timing=None, lease_evaluation=None):
        health, problems = tracker_health(status)
        lease_health, lease_problems = self._lease_status('tracker', lease_evaluation,
            status['scene_epoch'], status['task_id'])
        health = merge_lease_health(health, lease_health)
        problems.extend(lease_problems)
        evidence = dict(status, current_lease_evaluation=lease_evidence(lease_evaluation))
        if timing is not None:
            tick = dict(timing, scene_epoch=status['scene_epoch'],
                        task_id=status['task_id'], sequence=status['sequence'],
                        reason=status['reason'])
            with self.lock:
                if (self.tracker_worst_tick_gap is None
                        or tick['tick_gap'] > self.tracker_worst_tick_gap['tick_gap']):
                    self.tracker_worst_tick_gap = tick
                evidence['callback_timing'] = dict(
                    latest_tick=tick, receive_at_tick=self.tracker_receipt,
                    max_receive_gap=self.tracker_worst_receive_gap,
                    max_tick_gap=self.tracker_worst_tick_gap,
                    scope='process lifetime maxima; latest snapshots, not a per-callback archive')
        self.report('tracker', phase=status['reason'], health=health, result=status['reason'],
                    problems=problems, task_id=status['task_id'], actual_epoch=status['scene_epoch'],
                    evidence=evidence, capabilities=('work_cycle_progress', 'native_tracker_status',
                    'original_input_gate_results', 'coded_source_faults')
                    + (('original_current_lease_decision',) if lease_evaluation is not None else ()),
                    limitations=('工作与输入健康不等于控制授权；规划请求精确配对能力未改变',))

    @isolated
    def scene_status(self, node, status):
        problems = []
        if status.fault_reason:
            problems.append(Problem('SCENE', 'BACKEND_FAULT_ACTIVE', status.fault_reason,
                severity=1, scope='scene', task_id=node._state.task_id,
                safety_action='原场景状态机禁止控制；诊断不解除',
                recovery='仅按原场景重置/恢复条件处理'))
        for name, ready in (('TRUTH', status.truth_ready), ('MAP', status.map_ready),
                            ('RUNTIME', status.carla_connected),
                            ('TRACKER', status.tracker_ready),
                            ('ALGORITHMS', status.algorithms_ready)):
            if not ready:
                problems.append(Problem('SCENE', name + '_DEPENDENCY_UNREADY',
                    '原SceneManager必要输入门未满足', severity=1, scope='scene',
                    task_id=node._state.task_id, occurrence_key=str(status.scene_epoch),
                    evidence=(('first_dependency_observation', json.dumps(evidence_value(dict(
                        actual_epoch=status.scene_epoch, actual_task_id=node._state.task_id,
                        reported_task_id=getattr(node, '_reported_task_id', ''),
                        dependency=name, tracker_status=getattr(node, '_tracker_status', None),
                        tracker_received_wall=getattr(node, '_tracker_wall', None))),
                        ensure_ascii=False, allow_nan=False)),)))
        self.report('scene', phase=str(status.state),
            health='DEGRADED' if problems else 'OK', problems=problems,
            task_id=node._state.task_id, actual_epoch=status.scene_epoch,
            evidence=dict(truth_age=time.monotonic()-node._odom_wall,
                map_age=time.monotonic()-node._map_wall, backend_fault=status.fault_reason,
                map_hash=status.map_hash, bundle_id=status.bundle_id,
                physical_edit=getattr(node, '_physical_edit', None),
                task_interlocked=node._task_interlocked,
                tracker_ready=status.tracker_ready,
                algorithms_endpoint_ready=status.algorithms_ready),
            capabilities=('actual_state_callback_completion', 'original_dependency_gates',
                          'backend_fault_observation'),
            limitations=('Action端点可用不证明算法工作健康；由各生产源另行观测',))

    @isolated
    def recorder_failure(self, task_id, reason):
        self.recorder_failures[task_id] = reason

    @isolated
    def recorder_poll(self, node):
        now = time.monotonic()
        rows, problems = [], []
        archive = node._archive
        if archive is not None:
            committed_at, committed_count = archive.diagnostic_committed
            rows.append(dict(kind='task', id=archive.task_id, pending=archive._queue.unfinished_tasks,
                committed_at=committed_at, committed_count=committed_count,
                writer_error=archive._writer_error, dropped=archive.dropped_records))
        motions = node._motions
        for key, item in list(motions.active.items()):
            committed = item.committed
            rows.append(dict(kind='motion', id=key[1], pending=item._queue.unfinished_tasks,
                committed_at=committed[0] if committed else item.diagnostic_started,
                committed_count=item.records, writer_error=item.error, dropped=item.dropped_records))
        for key, item in list(motions.completed.items()):
            if item.error or item.dropped_records:
                problems.append(Problem('RECORDER', 'MOTION_ARCHIVE_INCOMPLETE',
                    f'{item.error}; dropped={item.dropped_records}',
                    scope='recorder/motion', motion_id=key[1],
                    recovery='已结束档案的写盘/最终化失败仍保留；新运动不清除此证据'))
        active_keys = set()
        for row in rows:
            key = (row['kind'], row['id'])
            active_keys.add(key)
            context = dict(scope='recorder/' + row['id'],
                task_id=row['id'] if row['kind'] == 'task' else '',
                motion_id=row['id'] if row['kind'] == 'motion' else '')
            if row['writer_error'] or row['dropped']:
                problems.append(Problem('RECORDER', 'WRITE_OR_DROP_FAILURE',
                    str(row), **context, recovery='旧档案完整性不能由新档案成功恢复'))
            previous = self.recorder_pending.get(key)
            if not row['pending']:
                self.recorder_pending.pop(key, None)
            elif previous is None or previous[0] != row['committed_count']:
                self.recorder_pending[key] = (row['committed_count'], now)
            else:
                pending_seconds = now - previous[1]
                if pending_seconds > 1.0:
                    problems.append(Problem('RECORDER', 'WRITE_PROGRESS_DELAYED',
                        '待完成写入连续超过1秒没有实际flush进展', severity=1, **context))
                if pending_seconds > 3.0:
                    problems.append(Problem('RECORDER', 'WRITE_PROGRESS_STALE',
                        '待完成写入连续超过3秒没有实际flush进展', **context))
        self.recorder_pending = {k: v for k, v in self.recorder_pending.items() if k in active_keys}
        for task_id, reason in self.recorder_failures.items():
            problems.append(Problem('RECORDER', 'ARCHIVE_INCOMPLETE', reason,
                scope='recorder/archive', task_id=task_id,
                recovery='历史档案不可补报通过；修复原因后重新运行新任务'))
        for key, reason in list(motions.errors.items()):
            problems.append(Problem('RECORDER', 'MOTION_RECORD_FAILURE', reason,
                scope='recorder/motion', motion_id=key[1]))
        if motions.operation_error:
            problems.append(Problem('RECORDER', 'OPERATION_JOURNAL_FAILURE', motions.operation_error))
        bag = node._bag_process
        bag_exit = bag.poll() if bag is not None else None
        if bag is not None and bag_exit is not None:
            problems.append(Problem('RECORDER', 'ROSBAG_EXITED',
                '任务记录期间rosbag已退出: ' + str(bag_exit), task_id=archive.task_id if archive else ''))
        self.report('recorder', phase='RECORDING' if rows else 'IDLE',
            health=('FAULT' if any(p.severity >= 2 for p in problems) else
                    'DEGRADED' if problems else 'OK'), problems=problems,
            actual_epoch=node._context.scene_epoch if node._context else None,
            task_id=archive.task_id if archive else '',
            evidence=dict(archives=rows, rosbag_exit=bag_exit),
            capabilities=('actual_flush_progress', 'writer_errors_and_drops', 'rosbag_exit',
                          'per_task_and_motion_archives'),
            limitations=('flush完成不等于fsync耐久性；1秒提示与3秒异常仅适用于连续待写队列',))

    @isolated
    def report(self, module, *, problems=(), **observation):
        with self.lock:
            ledger = self.ledgers.setdefault(module, IssueLedger())
            events = ledger.update(problems, time.monotonic_ns())
            evidence = dict(observation.pop('evidence', {}) or {})
            evidence['diagnostic_history_dropped'] = ledger.history_dropped
            observation['issues'] = [DiagnosticIssue(**row) for row in events]
            observation['evidence'] = evidence
            if ledger.history_dropped:
                observation['health'] = 'UNKNOWN'
                observation['limitations'] = [*observation.get('limitations', ()),
                                              '诊断历史已达上限；证据不完整']
            self.observe(module, **observation)

    @isolated
    def observe(self, module, *, phase, health, result='', capabilities=(),
                limitations=(), evidence=None, issues=(), task_id='', motion_id='',
                actor_id=0, actual_epoch=None, related_gid=''):
        if module not in PROCESS_MODULES[self.process_module]:
            raise ValueError('logical module not owned by this process')
        if health not in ('UNKNOWN', 'OK', 'DEGRADED', 'FAULT'):
            raise ValueError('invalid diagnostic health')
        with self.lock:
            previous = self.observations.get(module, {})
            now = time.monotonic_ns()
            budget = self.stale_after.get(module)
            work_gap = (previous and budget is not None and math.isfinite(budget)
                        and now - previous['observed'] > int(budget * 1e9))
            if health != 'OK' or work_gap:
                # Even a fault resolved between two publications resets recovery.
                self.recovery.pop(module, None)
            self.observations[module] = dict(
                phase=phase, health=health, result=result, capabilities=list(capabilities),
                limitations=list(limitations), evidence=dict(evidence or {}), issues=list(issues),
                task_id=task_id, motion_id=motion_id, actor_id=actor_id,
                actual_epoch=actual_epoch, related_gid=related_gid,
                observed=now, count=previous.get('count', 0) + 1)

    @isolated
    def snapshots(self, now_ns):
        with self.lock:
            # Copy one coherent instant, then serialize without blocking the
            # business observation callbacks. Never append later control events.
            now_ns = max(now_ns, time.monotonic_ns())
            self.sequence += 1
            sequence = self.sequence
            observations = dict(self.observations)
            control_events = list(self.control_events)
            control_revision = self.control_revision
            completed_events = {module: [DiagnosticIssue(**row) for row in ledger.history]
                for key, ledger in self.ledgers.items() if key.endswith(':completed_events')
                for module in [key.split(':', 1)[0]]}
            resource_state = self.resource_state
            resource_events = list(self.resource_events)
            resource_revision = self.resource_revision
            resource_exception = self.resource_exception
            resource_losses = self.resource_observation_losses
            costs = dict(self.observer_costs)
            runtime_frames = dict(capacity=self.runtime_frames.maxlen,
                                  total_observed=self.runtime_frame_sequence,
                                  samples=list(self.runtime_frames))
            tracker_input = dict(latest_receive=self.tracker_receipt,
                                 max_receive_gap=self.tracker_worst_receive_gap)
            lease_receipts = dict(received=self.lease_receipts, rejected=self.lease_rejects,
                                  latest_receipt=self.last_lease_receipt)
        result = []
        for module in PROCESS_MODULES[self.process_module]:
            obs = observations.get(module)
            msg = ModuleHealth(
                schema_version=1,
                session_id=self.identity.get('session_id', ''),
                authority_instance=self.identity.get('authority_instance', ''),
                operation_id=self.identity.get('operation_id', ''),
                launch_id=self.identity.get('launch_id', ''),
                process_module=self.process_module, module_id=module,
                scene_epoch=self.identity.get('scene_epoch', 0),
                process_id=self.process['pid'], process_start_ticks=self.process['start_ticks'],
                host_boot_id=self.boot, source_instance_id=self.instance,
                snapshot_sequence=sequence, published_monotonic_ns=now_ns,
                work_phase='WAITING_EVIDENCE', health='UNKNOWN',
                threshold_version='ET7-20261027-APPROVED-PYTHON-RESOURCE-1',
                limitations=['尚无真实工作观测，心跳不能证明模块健康'])
            if obs is not None:
                msg.work_phase, msg.health, msg.request_result = obs['phase'], obs['health'], obs['result']
                msg.capabilities, msg.limitations = obs['capabilities'], obs['limitations']
                msg.task_id, msg.motion_id, msg.actor_id = obs['task_id'], obs['motion_id'], obs['actor_id']
                if obs['actual_epoch'] is not None:
                    msg.scene_epoch = obs['actual_epoch']
                msg.work_completed_sequence = obs['count']
                msg.work_completed_monotonic_ns = obs['observed']
                msg.related_publisher_gid = obs['related_gid']
                evidence = dict(obs['evidence'], observation_monotonic_ns=obs['observed'])
                msg.evidence_keys = list(evidence)
                msg.evidence_values = []
                for value in evidence.values():
                    try:
                        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
                    except (ValueError, TypeError):
                        encoded = json.dumps(evidence_value(value), ensure_ascii=False,
                                             allow_nan=False, default=repr)
                        if msg.health != 'FAULT':
                            msg.health = 'UNKNOWN'
                        msg.limitations = [*msg.limitations, '诊断证据含非有限数或不支持的类型']
                    msg.evidence_values.append(encoded)
                msg.issues = list(obs['issues'])
                stale = self.stale_after.get(module)
                if stale is None or not math.isfinite(stale) or stale <= 0:
                    msg.health = 'UNKNOWN'
                    msg.limitations = [*msg.limitations, '尚未声明该模块的工作观测预算']
                elif now_ns - obs['observed'] > int(stale * 1e9):
                    msg.health = 'FAULT'
                    msg.limitations = [*msg.limitations, '工作观测停更；新快照不代表工作线程前进']
            if module in ('runtime', 'tracker'):
                msg.evidence_keys = [*msg.evidence_keys, 'lease_receipts_at_snapshot']
                msg.evidence_values = [*msg.evidence_values, json.dumps(
                    lease_receipts, ensure_ascii=False, allow_nan=False)]
                msg.limitations = [*msg.limitations,
                    '租约接收后门状态仅为历史；无新接收时valid仍可关闭门，不能据此判断当前授权']
            if module == 'runtime':
                # Bounded repeated window, not an acknowledgement or durable
                # archive. Consumers detect gaps by source identity + sequence.
                msg.evidence_keys = [*msg.evidence_keys, 'runtime_frame_window']
                msg.evidence_values = [*msg.evidence_values, json.dumps(
                    evidence_value(runtime_frames), ensure_ascii=False, allow_nan=False)]
                msg.limitations = [*msg.limitations,
                    '帧耗时为原tick计时至诊断入口；最近128次完成窗口，消费者须按源与序号核验覆盖']
            original_work_fault = msg.health == 'FAULT'
            if module == 'runtime' and self.collect_resources:
                resource_unknown = (resource_state is None or resource_exception or resource_losses or
                    now_ns < resource_state['finished_ns'] or
                    resource_state['finished_ns'] < resource_state['started_ns'] or
                    now_ns - resource_state['started_ns'] > 3_000_000_000)
                msg.issues = [*msg.issues, *resource_events]
                msg.evidence_keys = [*msg.evidence_keys, 'resource_observation_losses']
                msg.evidence_values = [*msg.evidence_values, str(resource_losses)]
                if resource_losses:
                    msg.limitations = [*msg.limitations, '资源观测或提交曾失败，历史证据不完整；后续成功不消除损失，须重启建立新源']
                if resource_state is not None:
                    msg.evidence_keys = [*msg.evidence_keys, 'host_resource_observation']
                    msg.evidence_values = [*msg.evidence_values, resource_state['encoded']]
                msg.limitations = [*msg.limitations,
                    '资源为全主机观测，不归因于CARLA；已批准CPU30秒85/95%、RAM/显存5秒85/95%；完整长稳另验']
                msg.capabilities = [*msg.capabilities, 'host_thermal_flags_and_counter_changes',
                                    'approved_cpu_ram_vram_pressure_windows']
                with self.lock:
                    ledger = self.ledgers.setdefault('runtime:resource_timeout', IssueLedger())
                    problems = [Problem('RESOURCE', 'OBSERVATION_UNAVAILABLE',
                        '资源采样缺失/超出批准3秒新鲜度/历史损失或采样器异常: '+resource_exception,
                        severity=1, scope='host/resources/stream')] if resource_unknown else []
                    events = ledger.update(problems, now_ns)
                msg.issues = [*msg.issues, *[DiagnosticIssue(**row) for row in events]]
                if msg.health != 'FAULT':
                    if resource_unknown or resource_state['health'] == 'UNKNOWN':
                        msg.health = 'UNKNOWN'
                    elif resource_state['health'] == 'FAULT':
                        msg.health = 'FAULT'
                    elif resource_state['health'] == 'DEGRADED' and msg.health == 'OK':
                        msg.health = 'DEGRADED'
            if module == 'tracker':
                # Independent input receipt must remain visible even if the
                # work callback stalls. It never advances work completion.
                msg.evidence_keys = [*msg.evidence_keys, 'tracker_input_at_snapshot']
                msg.evidence_values = [*msg.evidence_values, json.dumps(
                    evidence_value(tracker_input), ensure_ascii=False, allow_nan=False)]
            # Source heartbeat can outlive its work callback. The timeout is
            # a coded observation, never a safety action or work completion.
            overdue = obs is not None and '工作观测停更；新快照不代表工作线程前进' in msg.limitations
            timeout_problems = [Problem('HEALTH', 'WORK_PROGRESS_STALE',
                '真实工作观测超过该模块声明预算', scope=module, task_id=msg.task_id)] if overdue else []
            with self.lock:
                timeout_ledger = self.ledgers.setdefault(module + ':work_timeout', IssueLedger())
                timeout_events = timeout_ledger.update(timeout_problems, now_ns)
                losses = {key: value.history_dropped for key, value in self.ledgers.items()
                          if key == module or key.startswith(module + ':')}
            msg.issues = [*msg.issues, *[DiagnosticIssue(**row) for row in timeout_events]]
            msg.issues = [*msg.issues, *completed_events.get(module, [])]
            msg.evidence_keys = [*msg.evidence_keys, 'diagnostic_history_losses', 'observer_method_cost_ns']
            msg.evidence_values = [*msg.evidence_values, json.dumps(losses), json.dumps(costs)]
            if any(losses.values()):
                # Resource-history loss cannot erase a separately observed
                # original work/backend FAULT. Other loss semantics are unchanged.
                other_loss = any(value for key,value in losses.items()
                    if key not in ('runtime:resources','runtime:resource_timeout'))
                if not original_work_fault or other_loss:
                    msg.health = 'UNKNOWN'
                msg.limitations = [*msg.limitations, '诊断历史发生丢弃；完整性不可确认']
            if self.error:
                msg.health = 'UNKNOWN'
                msg.limitations = [*msg.limitations, '诊断观测不完整: ' + self.error]
            if msg.health == 'FAULT' and not any(i.active and i.code for i in msg.issues):
                msg.health = 'UNKNOWN'
                msg.limitations = [*msg.limitations, '异常缺少可追溯活动故障码']
            with self.lock:
                if module == 'runtime':
                    msg.issues = [*msg.issues, *control_events]
                    if any(i.active for i in control_events) and msg.health == 'OK':
                        msg.health = 'DEGRADED'
                    if self.collect_resources and self.resource_revision != resource_revision and not original_work_fault:
                        msg.health = 'UNKNOWN'
                        msg.limitations = [*msg.limitations, '资源观测在快照生成期间变化；等待下一份一致观测']
                    if self.control_revision != control_revision and msg.health != 'FAULT':
                        msg.health = 'UNKNOWN'
                        msg.limitations = [*msg.limitations, '控制输入在快照生成期间变化；等待下一份一致观测']
                candidate = msg.health
                gate = self.recovery.setdefault(module, RecoveryWindow())
                msg.health = gate.evaluate(candidate, context=(msg.launch_id, msg.scene_epoch, msg.task_id),
                                           sequence=sequence, now_ns=now_ns)
            if candidate == 'OK' and msg.health != 'OK':
                msg.limitations = [*msg.limitations, '等待连续2秒且至少4份新鲜有效快照恢复窗口']
            result.append(msg)
        return result

    @isolated
    def publish(self):
        if self.publisher is None:
            return
        for message in self.snapshots(time.monotonic_ns()):
            self.publisher.publish(message)

    @isolated
    def close(self):
        with self.lock:
            self.stop_event.set()
        query_clean = self.resource_sampler.cancel() if self.resource_sampler is not None else True
        if self.worker is not None and self.worker is not threading.current_thread():
            self.worker.join(timeout=.3)
        if self.resource_worker is not None and self.resource_worker is not threading.current_thread():
            self.resource_worker.join(timeout=2.)
            self.resource_shutdown_clean = query_clean and not self.resource_worker.is_alive()
            if not self.resource_shutdown_clean:
                self.error = 'RESOURCE_SHUTDOWN_INCOMPLETE: sampler thread or owned GPU query not stopped'
                if not self.resource_shutdown_reported:
                    self.resource_shutdown_reported = True
                    import sys
                    print(self.error, file=sys.stderr, flush=True)
        if self.timer is not None:
            self.node.destroy_timer(self.timer)
