"""S-side ROS evidence. Never treat a recorder callback as an algorithm receipt."""
import base64
from functools import lru_cache
import hashlib
import json
import struct
import time
from types import SimpleNamespace
import zlib

from rclpy.serialization import deserialize_message, serialize_message
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rosidl_runtime_py.utilities import get_message


_LD = 'ld_local_decision_output_msgs/msg/LocalDecisionFrameMsg'
_CELLS = 'ld_local_decision_output_msgs/ObstacleMapCellMsg'
_LD_LAYOUT = '8c7d1edef3bf78f16d0a9168074e8f82ceceab0b7bd9b2362b5a4546acc2366c'
_WIDTH = {'int8':1,'boolean':1,'int32':4,'uint64':8,'double':8}


@lru_cache(maxsize=1)
def _layout(cls):
    """Pin ordered fields, including all nested message definitions."""
    types = {}
    def visit(name, msg):
        if name in types:
            return
        fields = types[name] = msg.get_fields_and_field_types()
        for kind in fields.values():
            member = kind.removeprefix('sequence<').removesuffix('>')
            if '/' in member:
                visit(member,get_message(member))
    if cls is not get_message(_LD):
        return None
    visit(_LD,cls)
    signature = hashlib.sha256(json.dumps(types,separators=(',',':')).encode()).hexdigest()
    return types if signature==_LD_LAYOUT else None


def _cell_range(data, types):
    """Walk little-endian CDR1 from its alignment origin, never by byte search."""
    ranges = []
    def skip(kind, pos):
        if kind in _WIDTH:
            size = _WIDTH[kind]
            if size==1 and kind=='boolean' and data[pos]>1:
                raise ValueError
            return ((pos+size-1) & -size)+size
        if kind in types:
            for field in types[kind].values():
                pos = skip(field,pos)
            return pos
        start = (pos+3) & -4
        count, = struct.unpack_from('<I',data,start)
        pos = start+4
        if count>len(data)-pos:
            raise ValueError
        if kind=='string':
            if not count or data[pos+count-1]!=0:
                raise ValueError
            return pos+count
        if not kind.startswith('sequence<'):
            raise ValueError
        member = kind[9:-1]
        if member==_CELLS:
            if count<2:
                raise ValueError
            # The first row/col pair may start 4 bytes off an 8-byte boundary.
            # Each subsequent cell adds 48 bytes, preserving all tail alignment.
            first = skip(member,pos)
            end = first+(count-1)*48
            if end>len(data):
                raise ValueError
            for offset in (19,3,2,1):
                values = data[first-offset:end:48].tobytes()
                if values.count(0)+values.count(1)!=count:
                    raise ValueError
            ranges.append((start,first,end))
            return end
        if count and member in _WIDTH and member!='boolean':
            return skip(member,pos)+(count-1)*_WIDTH[member]
        for _ in range(count):
            pos = skip(member,pos)
        return pos
    if skip(_LD,0)!=len(data) or len(ranges)!=1:
        raise ValueError
    return ranges[0]


def decision_fields(raw, cls):
    """Extract callback fields only. The entire map stays in the original wire record."""
    if raw[:4]!=b'\x00\x01\x00\x00':
        return None
    try:
        types = _layout(cls)
        if not types:
            return None
        start,first,end = _cell_range(memoryview(raw)[4:],types)
        packet = raw[:4+start]+struct.pack('<I',1)+raw[8+start:4+first]+raw[4+end:]
        msg = deserialize_message(packet,cls)
        # Never expose a partial map, even if the callback gains new consumers.
        return SimpleNamespace(**{k:getattr(msg,k) for k in types[_LD] if k!='obstacle_map_context'})
    except (AttributeError,ImportError,IndexError,KeyError,RuntimeError,ValueError,struct.error):
        return None


class Wire:
    def __init__(self, node, origin_ms, *, decision_projection=False):
        self.node, self.origin = node, origin_ms
        self.decision_projection = decision_projection
        self.rows = {}
        self.safety = []
        self.watched = set()
        self.unsupported = {}
        self.since = {}
        self.sequence = 0
        self.sdk_ms = None

    def save(self, topic, msg, source, raw=None, typename=None):
        # 仅 Q26.8 末步交接期间有第二个写入者。把全局序号和入口时刻一并
        # 确定。同一通道始终只有一个所有者，编码和压缩不占用该临界区。
        order = getattr(self, '_terminal_order', None)
        if order is None:
            wall = time.monotonic_ns()
        else:
            wall, sequence = order.reserve(topic)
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
        if order is None:
            self.sequence += 1
            sequence = self.sequence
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
            self.safety.append(dict(reason=reason,topic=topic,sequence=sequence))
        # /json_route_map has a wall-clock header even when use_sim_time is set.
        # Only convert channels with a known simulation-clock contract.
        simulated = ros_ns is not None and (source=='S.tx' or topic in (
            '/sim/control_cmd','/trajectory_infos','/local_decision/local_decision_frame',
            '/ui/traffic_state/reply','/vehicle_state'))
        self.rows.setdefault(topic, []).append(dict(
            sequence=sequence, source=source, type=typename, monotonic_ns=wall,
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
            if self.decision_projection and topic=='/local_decision/local_decision_frame' and typename==_LD:
                msg = decision_fields(raw,cls)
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
        monitor = getattr(self, '_wait_monitor', None)
        if monitor is not None and topic in monitor._topics:
            monitor.subscribe(cls, topic, observe, qos)
        else:
            self.node.create_subscription(cls,topic,observe,qos,raw=True)

    def drain(self):
        if getattr(self, '_terminal_order', None) is not None:
            raise RuntimeError('末帧两路监听还未交还录制器')
        rows, self.rows = self.rows, {}
        safety, self.safety = self.safety, []
        return dict(wire=rows, safety_events=safety, wire_status=dict(unsupported=self.unsupported,
                    watched=sorted(self.watched), monitor_since_ms=self.since, last_sequence=self.sequence))
