"""S-side ROS evidence. Never treat a recorder callback as an algorithm receipt."""
import base64
import time
import zlib

from rclpy.serialization import deserialize_message, serialize_message
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rosidl_runtime_py.utilities import get_message


class Wire:
    def __init__(self, node, origin_ms):
        self.node, self.origin = node, origin_ms
        self.rows = {}
        self.safety = []
        self.watched = set()
        self.unsupported = {}
        self.since = {}
        self.sequence = 0
        self.sdk_ms = None

    def save(self, topic, msg, source, raw=None, typename=None):
        wall = time.monotonic_ns()
        header = getattr(msg, 'header', None)
        stamp = getattr(header, 'stamp', None)
        if stamp is None and hasattr(header, 'timestamp'):
            ros_ns = round(header.timestamp*1e9)
        elif stamp is not None and hasattr(stamp,'sec'):
            ros_ns = stamp.sec*10**9 + stamp.nanosec
        else:
            ros_ns = None
        if raw is None:
            raw = serialize_message(msg)
        if typename is None:
            cls = type(msg)
            typename = '/'.join([*cls.__module__.split('.')[:2],cls.__name__])
        self.sequence += 1
        reason = None
        if topic=='/trajectory_infos' and msg.estop_command.command==1:
            reason = 'emergency_stop'
        elif topic in ('/sim/module_health','/diagnostics/module_health'):
            health = msg
            if health is not None and (health.health=='FAULT' or
                    any(issue.active and issue.severity>=2 for issue in health.issues)):
                reason = 'severe'
        elif topic=='/sim/tracker_status':
            import json
            if json.loads(msg.data).get('fault'):
                reason = 'tracker_fault'
        if reason:
            self.safety.append(dict(reason=reason,topic=topic,sequence=self.sequence))
        # /json_route_map has a wall-clock header even when use_sim_time is set.
        # Only convert channels with a known simulation-clock contract.
        simulated = ros_ns is not None and (source=='S.tx' or topic in (
            '/sim/control_cmd','/trajectory_infos','/local_decision/local_decision_frame',
            '/ui/traffic_state/reply','/vehicle_state'))
        self.rows.setdefault(topic, []).append(dict(
            sequence=self.sequence, source=source, type=typename, monotonic_ns=wall,
            observed_sdk_ms=self.sdk_ms, ros_ns=ros_ns, clock_origin_ms=self.origin,
            clock='simulation' if simulated else 'unverified' if ros_ns is not None else 'raw_only',
            sdk_ms=ros_ns/1e6-self.origin if simulated else None,
            cdr_zlib=base64.b64encode(zlib.compress(raw,1)).decode('ascii')))

    def subscribe(self, cls, topic, callback, depth):
        self.watched.add(topic)
        typename = '/'.join([*cls.__module__.split('.')[:2],cls.__name__])
        from .planning_result import summary
        def receive(raw):
            msg = summary(raw,cls) if (topic=='/local_planner/planning_result'
                    and typename=='ld_decider_msgs/msg/PlanningResult') else None
            if msg is None:
                msg = deserialize_message(raw,cls)
            self.save(topic,msg,'S.rx',raw,typename)
            callback(msg)
        return self.node.create_subscription(cls,topic,receive,depth,raw=True)

    def monitor(self, cls, topic):
        typename = '/'.join([*cls.__module__.split('.')[:2],cls.__name__])
        self._observe(cls,topic,typename,[QoSProfile(depth=10)])
        self.watched.add(topic)
        self.since[topic] = self.sdk_ms

    def discover(self, publishers):
        # Only the run's private ROS domain. Keep optional debug channels in
        # serialized form. A type missing in the installed release is a gap.
        for topic, types in self.node.get_topic_names_and_types():
            if (topic in self.watched or topic in publishers or topic in self.unsupported or topic in
                    ('/parameter_events','/rosout','/tf','/tf_static') or '/_action/' in topic):
                continue
            if len(types)!=1:
                self.unsupported[topic] = types
                continue
            writers = self.node.get_publishers_info_by_topic(topic)
            if not writers:
                continue
            try:
                cls = get_message(types[0])
                self._observe(cls,topic,types[0],[w.qos_profile for w in writers])
            except (ImportError, AttributeError, ValueError, SyntaxError, RuntimeError) as exc:
                self.unsupported[topic] = dict(types=types,error=str(exc))
                continue
            self.since[topic] = self.sdk_ms
            self.watched.add(topic)
            self.unsupported.pop(topic,None)

    def _observe(self, cls, topic, typename, profiles):
        def observe(raw):
            msg = deserialize_message(raw,cls) if topic in ('/sim/module_health','/diagnostics/module_health') else None
            self.save(topic,msg,'S.monitor',raw,typename)
        qos = QoSProfile(depth=100)
        if all(p.durability==DurabilityPolicy.TRANSIENT_LOCAL for p in profiles):
            qos.durability = DurabilityPolicy.TRANSIENT_LOCAL
        if any(p.reliability==ReliabilityPolicy.BEST_EFFORT for p in profiles):
            qos.reliability = ReliabilityPolicy.BEST_EFFORT
        self.node.create_subscription(cls,topic,observe,qos,raw=True)

    def drain(self):
        rows, self.rows = self.rows, {}
        safety, self.safety = self.safety, []
        return dict(wire=rows, safety_events=safety, wire_status=dict(unsupported=self.unsupported,
                    watched=sorted(self.watched), monitor_since_ms=self.since, last_sequence=self.sequence))
