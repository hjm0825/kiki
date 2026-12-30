"""One isolated ROS 2 publisher per S03-12 SDK reset.

Only the current clipped, delivered sensor objects can cross the private
request socket. The reply carries proofs and timings, never a prediction.
DetectedObjectArray itself travels on the original S topic via ROS 2.
"""
import ctypes
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import signal
import socket
import sys
from time import monotonic_ns, process_time_ns, sleep

TOPIC = '/perception/prediction/objects'
TYPE = 'perception_fuse_msgs/msg/DetectedObjectArray'
FORMAT = 'S.ros2.DetectedObjectArray.cdr-le.zlib.v2'
MESSAGE_NAMES = ('DTLane', 'DetectedObject', 'DetectedObjectArray', 'Lane',
                 'LaneArray', 'WayPoint', 'WayPointState')
VISIBLE = {'id', 'kind', 'x', 'y', 'yaw', 'length', 'width', 'height', 'speed'}
ORIGIN_MS = 1000
STEP = 50


def require(ok, message):
    if not ok:
        raise ValueError('S03 DDS: '+message)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                             allow_nan=False, ensure_ascii=False).encode()).hexdigest()


def send(sock, value):
    raw = json.dumps(value, separators=(',', ':'), allow_nan=False).encode()
    require(0 < len(raw) < 8192 and sock.send(raw) == len(raw), 'short private write')


def receive(sock):
    raw = sock.recv(8192)
    require(0 < len(raw) < 8192, 'EOF or oversized private packet')
    return json.loads(raw)


def interfaces():
    """Reject a legacy module overlay or a generated library from another prefix."""
    import perception_fuse_msgs
    from perception_fuse_msgs.msg import DetectedObjectArray
    from rclpy.type_support import check_for_type_support
    prefix = Path(os.environ['P2_CONTROL_PREFIX']).resolve(strict=True)
    check_for_type_support(DetectedObjectArray)
    require(Path(perception_fuse_msgs.__file__).resolve().is_relative_to(prefix),
            'message package from another prefix')
    loaded = [Path(module.__file__).resolve() for name, module in list(sys.modules.items())
              if name.startswith('perception_fuse_msgs.') and getattr(module, '__file__', '')]
    require(loaded and all(path.is_relative_to(prefix) for path in loaded),
            'generated type support from another prefix')
    root = prefix/'share/perception_fuse_msgs/msg'
    return digest({name: sha256((root/(name+'.msg')).read_bytes()).hexdigest()
                   for name in MESSAGE_NAMES})


def graph(node, token, *, assembling=False):
    """Humble exposes endpoint GIDs on its graph, not on the raw callback."""
    result = {}
    for role, name, query in (
            ('publisher', 's03_visible_'+token, node.get_publishers_info_by_topic),
            ('subscriber', 'p2_observed_'+token, node.get_subscriptions_info_by_topic)):
        endpoints = query(TOPIC)
        if assembling and (not endpoints or
                           len(endpoints) == 1 and endpoints[0].node_name == '_NODE_NAME_UNKNOWN_'):
            return None
        require(len(endpoints) == 1, 'missing or additional '+role)
        peer = endpoints[0]
        gid = bytes(peer.endpoint_gid)
        require(peer.node_name == name and peer.node_namespace == '/' and peer.topic_type == TYPE
                and len(gid) in (16, 24) and any(gid), 'wrong graph endpoint '+role)
        result[role] = dict(node=name, gid=gid.hex())
    require(result['publisher']['gid'] != result['subscriber']['gid'], 'duplicate graph GID')
    return result


def domain():
    require(os.getenv('ROS_LOCALHOST_ONLY') == '1' and os.getenv('ROS_DOMAIN_ID') in ('155', '156')
            and not any(os.getenv(key) for key in
                        ('ROS_DISCOVERY_SERVER', 'FASTDDS_DEFAULT_PROFILES_FILE',
                         'FASTRTPS_DEFAULT_PROFILES_FILE', 'CYCLONEDDS_URI')),
            'private DDS environment required')
    return int(os.environ['ROS_DOMAIN_ID'])


def identity(pid):
    raw = (Path('/proc')/str(pid)/'stat').read_bytes()
    fields = raw[raw.rindex(b')')+2:].split()
    require(pid > 1 and fields[0] not in (b'Z', b'X') and int(fields[19]) > 0,
            'retired process')
    return dict(pid=pid, start_ticks=int(fields[19]))


def stamp(message, ms):
    seconds, millis = divmod(ms+ORIGIN_MS, 1000)
    message.header.stamp.sec = seconds
    message.header.stamp.nanosec = millis * 1_000_000
    message.header.frame_id = 'map'


class Encoder:
    """The static subset of S/adapter/tad_ros_runtime.py::_traffic, after Sensor.step."""
    def __init__(self):
        from geometry_msgs.msg import PointStamped
        from perception_fuse_msgs.msg import DetectedObject, DetectedObjectArray
        from rclpy.serialization import serialize_message
        self.serialize = serialize_message
        self.array = DetectedObjectArray()
        # Preallocate empty message storage. Every observed value is overwritten
        # every tick. Neither missing IDs nor old coordinates are carried forward.
        self.buffers = []
        for _ in range(2):
            det = DetectedObject(label='static', valid=True, pose_reliable=True,
                                 velocity_reliable=True, space_frame='map')
            det.predicted_trajectory = [PointStamped() for _ in range(101)]
            self.buffers.append(det)

    def encode(self, ms, objects):
        require(type(ms) is int and ms >= 0 and ms % STEP == 0
                and type(objects) is list and len(objects) <= 2
                and len({o['id'] for o in objects}) == len(objects), 'invalid sample')
        stamp(self.array, ms)
        self.array.objects = self.buffers[:len(objects)]
        for det, obj in zip(self.array.objects, objects):
            require(set(obj) == VISIBLE and obj['kind'] == 'static'
                    and type(obj['id']) is int and 0 < obj['id'] < 1 << 32
                    and all(type(obj[k]) in (float, int) and math.isfinite(obj[k])
                            for k in VISIBLE-{'id', 'kind'})
                    and obj['speed'] == 0 and min(obj[k] for k in ('length','width','height')) > 0,
                    'not a visible stationary object')
            stamp(det, ms)
            det.id = obj['id']
            x, y, z = float(obj['x']), float(obj['y']), obj['height']/2.
            yaw = float(obj['yaw'])
            det.heading = yaw
            det.pose.position.x, det.pose.position.y, det.pose.position.z = x, y, z
            det.pose.orientation.z = math.sin(yaw / 2)
            det.pose.orientation.w = math.cos(yaw / 2)
            det.dimensions.x = float(obj['length'])
            det.dimensions.y = float(obj['width'])
            det.dimensions.z = float(obj['height'])
            det.velocity.linear.x = obj['speed'] * math.cos(yaw)
            det.velocity.linear.y = obj['speed'] * math.sin(yaw)
            for index, point in enumerate(det.predicted_trajectory):
                stamp(point, ms + 100*index)
                point.point.x, point.point.y, point.point.z = x, y, z
        return self.serialize(self.array)


def serve(sock):
    # Host acquisition can identify this child and its parent by kernel start tick.
    # The inherited private socket also reaches EOF if the SDK disappears.
    parent = os.getppid()
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    require(parent > 1 and prctl(1, signal.SIGTERM, 0, 0, 0) == 0
            and prctl(15, b's03_dds_pub', 0, 0, 0) == 0 and os.getppid() == parent,
            'publisher lifetime is not bound to SDK')
    init = receive(sock)
    token = init['token']
    require(set(init) == {'token','run_sha256','schema_sha256'}
            and re.fullmatch('[0-9a-f]{32}',token) and re.fullmatch('[0-9a-f]{64}',init['run_sha256'])
            and interfaces() == init['schema_sha256'], 'unbound request or schema')
    from rclpy.context import Context
    from rclpy.node import Node
    from rclpy.qos import QoSProfile
    from perception_fuse_msgs.msg import DetectedObjectArray
    encoder = Encoder()
    ros = Context()
    domain_id = domain()
    ros.init(args=[], domain_id=domain_id, initialize_logging=False)
    node = None
    try:
        node = Node('s03_visible_'+token, context=ros, use_global_arguments=False,
                    enable_rosout=False, start_parameter_services=False)
        pub = node.create_publisher(DetectedObjectArray, TOPIC, QoSProfile(depth=2))
        end = monotonic_ns()+8_000_000_000
        peers = None
        while monotonic_ns() < end:
            if pub.get_subscription_count() == 1:
                peers = graph(node, token, assembling=True)
                if peers is not None:
                    break
            sleep(.01)
        require(peers is not None, 'single subscriber unavailable at Reset')
        binding = dict(format=FORMAT, run_sha256=init['run_sha256'], schema_sha256=init['schema_sha256'],
                       publisher=identity(os.getpid()), subscriber=identity(parent), graph=peers,
                       topic=TOPIC, type=TYPE, domain=domain_id, localhost=True,
                       clock=os.readlink('/proc/self/ns/time'))
        fingerprint = digest(binding)
        send(sock, binding)
        done = 0
        while True:
            item = receive(sock)
            start = monotonic_ns()
            if item == dict(stop=done, binding_sha256=fingerprint):
                require(graph(node,token) == peers, 'endpoint changed before Stop')
                send(sock, dict(stopped=done,binding_sha256=fingerprint,stopped_ns=monotonic_ns()))
                break
            ms = done*STEP
            require(set(item) == {'sequence','binding_sha256','sample_ms','expires_ms','objects'}
                    and item['binding_sha256'] == fingerprint and item['sample_ms'] == ms
                    and item['sequence'] == done+1 and item['expires_ms'] >= ms+100
                    and graph(node,token) == peers and pub.get_subscription_count() == 1,
                    'missing, extra, stale or misbound sample')
            payload = encoder.encode(ms, item['objects'])
            encoded = monotonic_ns()
            pub.publish(payload)
            sent = monotonic_ns()
            done += 1
            send(sock, dict(sequence=done, binding_sha256=fingerprint, sample_ms=ms,
                            expires_ms=item['expires_ms'], started_ns=start, encoded_ns=encoded,
                            published_ns=sent, bytes=len(payload), cdr_sha256=sha256(payload).hexdigest(),
                            cpu_ns=process_time_ns(),
                            rss_bytes=int(Path('/proc/self/statm').read_text().split()[1])
                            * os.sysconf('SC_PAGE_SIZE')))
    finally:
        if node is not None:
            node.destroy_node()
        if ros.ok():
            ros.shutdown()


if __name__ == '__main__':
    with socket.socket(fileno=int(sys.argv[1])) as channel:
        serve(channel)
