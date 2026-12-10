"""Read-only health policy and bounded event history; never grants control."""
from collections import deque
from dataclasses import dataclass
import uuid


@dataclass(frozen=True)
class Problem:
    namespace: str
    code: str
    reason: str
    severity: int = 2
    safety_action: str = '仅观测；不改变控制许可或后端安全锁'
    recovery: str = '必要源证据恢复且连续满足已声明健康预算'
    scope: str = ''
    task_id: str = ''
    motion_id: str = ''
    actor_id: int = 0
    cause_event_id: str = ''
    occurrence_key: str = ''
    # Already JSON-encoded source evidence, immutable for the first occurrence.
    evidence: tuple = ()


class IssueLedger:
    """Full current set plus bounded recovery history, with explicit loss count.

    Multiple modules/actors/codes coexist. Recovery closes one exact event only;
    a new task/epoch/launch owns a new ledger and never inherits prior validity.
    """
    def __init__(self, history_limit=256):
        self.active = {}
        self.history = deque(maxlen=history_limit)
        self.history_dropped = 0

    def update(self, problems, now_ns):
        current = {}
        for problem in problems:
            key = (problem.namespace, problem.code, problem.scope, problem.task_id,
                   problem.motion_id, problem.actor_id, problem.occurrence_key)
            event = dict(self.active.get(key) or dict(
                event_id=uuid.uuid4().hex, code_namespace=problem.namespace,
                code=problem.code, detected_monotonic_ns=now_ns,
                scope=problem.scope, task_id=problem.task_id, motion_id=problem.motion_id,
                actor_id=problem.actor_id, cause_event_id=problem.cause_event_id,
                evidence_keys=[k for k, _ in problem.evidence],
                evidence_values=[v for _, v in problem.evidence]))
            event.update(reason=problem.reason, severity=problem.severity, active=True,
                         safety_action=problem.safety_action, recovery_condition=problem.recovery)
            current[key] = event
        for key, event in self.active.items():
            if key not in current:
                recovered = dict(event, active=False,
                    evidence_keys=[*event['evidence_keys'], 'recovered_monotonic_ns'],
                    evidence_values=[*event['evidence_values'], str(now_ns)])
                if len(self.history) == self.history.maxlen:
                    self.history_dropped += 1
                self.history.append(recovered)
        self.active = current
        return [*current.values(), *self.history]

    def completed(self, problem, now_ns):
        """Record a finished event; inactive does not imply a fault recovered."""
        if len(self.history) == self.history.maxlen:
            self.history_dropped += 1
        self.history.append(dict(
            event_id=uuid.uuid4().hex, code_namespace=problem.namespace,
            code=problem.code, reason=problem.reason, severity=problem.severity,
            active=False, detected_monotonic_ns=now_ns, scope=problem.scope,
            task_id=problem.task_id, motion_id=problem.motion_id,
            actor_id=problem.actor_id, cause_event_id=problem.cause_event_id,
            safety_action=problem.safety_action, recovery_condition=problem.recovery,
            evidence_keys=[k for k, _ in problem.evidence],
            evidence_values=[v for _, v in problem.evidence]))


class RecoveryWindow:
    """Candidate: 2 seconds and >=4 fresh unique snapshots before OK.

    This state is diagnostic only and cannot reset business failures. A changed
    context or any invalid evidence restarts recovery; repeated snapshots do not
    count. Callers must check source/work freshness before calling this policy.
    """
    def __init__(self, seconds=2.0, samples=4, max_gap_seconds=1.5):
        self.duration_ns = int(seconds * 1e9)
        self.samples = samples
        self.max_gap_ns = int(max_gap_seconds * 1e9)
        self.context = None
        self.since = None
        self.count = 0
        self.last_sequence = 0
        self.last_time = None

    def evaluate(self, candidate, *, context, sequence, now_ns):
        if context != self.context:
            self.context = context
            self.since = self.last_time = None
            self.count = self.last_sequence = 0
        if (sequence <= self.last_sequence or
                (self.last_time is not None and now_ns < self.last_time)):
            self.since, self.count = None, 0
            return 'UNKNOWN'
        if self.last_time is not None and now_ns - self.last_time > self.max_gap_ns:
            self.since, self.count = None, 0
        self.last_sequence, self.last_time = sequence, now_ns
        if candidate != 'OK':
            self.since, self.count = None, 0
            return candidate
        if self.since is None:
            self.since = now_ns
        self.count += 1
        if now_ns - self.since < self.duration_ns or self.count < self.samples:
            return 'UNKNOWN'
        return 'OK'


def tracker_health(status):
    """Classify actual tracker branch results without reevaluating its inputs."""
    phase = status.get('reason', '')
    scope = dict(scope='tracker', task_id=status.get('task_id', ''))
    fault = status.get('fault')
    if fault:
        return 'FAULT', [Problem('TRACKER', 'SOURCE_FAULT', str(fault), **scope,
            safety_action='原tracker保持制动并保留故障锁；诊断不清除',
            recovery='按原任务/重置流程清除故障后，真实输入和工作周期恢复')]
    dependencies = {
        'stale_state': ('TRUTH_STALE', '实际控制周期未得到满足原0.5秒安全门的真值'),
        'no_vehicle_geometry': ('GEOMETRY_MISSING', '任务有许可但车辆几何尚不可用'),
        'stale_trajectory': ('TRAJECTORY_STALE', '任务有许可但轨迹未通过原新鲜度门'),
    }
    if phase in dependencies:
        code, reason = dependencies[phase]
        return 'DEGRADED', [Problem('TRACKER', code, reason, severity=1, **scope,
            safety_action='原tracker该分支输出制动；不另发控制')]
    if phase in ('waiting_stage_trajectory', 'waiting_stage_state'):
        # Work executes, but exact request/result correspondence is not proven.
        return 'UNKNOWN', []
    if phase in ('no_task_lease', 'canceled', 'planner_stop', 'stage_arrived',
                 'tracking', 'trajectory_stop', 'empty_trajectory'):
        # A planner stop or an empty plan is a request outcome, not tracker damage.
        return 'OK', []
    return 'UNKNOWN', []


# These prefixes are actual MotionProgress.fault call sites, not a regex-derived
# claim that every uppercase token has a defined diagnostic meaning.
MOTION_FAULT_CODES = frozenset({
    'MOTION_DRIVE_NOT_READY', 'MOTION_RECORDING_NOT_READY', 'MOTION_RECORDING_LOST',
    'MOTION_EXECUTION_FAILED', 'MOTION_ACTOR_LOST', 'MOTION_SUPPORT_FAILED',
    'MOTION_ROUTE_DEVIATION', 'MOTION_NO_PROGRESS', 'MOTION_ENDPOINT_MISSED',
    'MOTION_STOP_TIMEOUT', 'SCENE_FAULT', 'SCENE_AUTHORITY_LOST',
})
