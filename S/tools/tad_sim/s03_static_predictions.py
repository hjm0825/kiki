"""S03-12: publish visible static centres only, after S's sensor clipping and loss.

Uses the standard PointStamped sequence of S/adapter/tad_ros_runtime.py::_traffic.
This local simulation channel is neither a DetectedObjectArray nor a DDS topic.
No truth entities, trigger parameters or prior object geometry enter this producer.
"""
from base64 import b64encode
from hashlib import sha256
from math import isfinite
from time import monotonic_ns
import zlib

from adapter.traffic_permits import ORIGIN_MS


class StaticCentres:
    def __init__(self, context, case_sha256, sensor_sha256):
        # Resolve type support during reset, before the first measured tick.
        from geometry_msgs.msg import PointStamped
        from rclpy.serialization import serialize_message
        self._point = PointStamped
        self._encode = serialize_message
        self.context = dict(context)
        self.case = case_sha256
        self.sensor = sensor_sha256
        self.next_ms = 0
        self.sequence = 0
        if ORIGIN_MS != 1000 or len(self._encode(PointStamped())) < 32:
            raise ValueError('S 预测时钟或 PointStamped 类型支持不符')

    def _object(self, obj, stamp):
        if (obj['kind'] != 'static' or type(obj['id']) is not int or obj['id'] <= 0
                or obj['speed'] != 0 or not all(isfinite(obj[k]) for k in
                    ('x','y','yaw','length','width','height'))
                or min(obj['length'],obj['width'],obj['height']) <= 0):
            raise ValueError('S03-12 只能发布真实裁剪到的静止目标')
        # A clipped static centre is held at this measurement for this one
        # horizon. Recreate the message from the next delivery, never coast.
        msg = self._point()
        msg.header.frame_id = 'map'
        msg.point.x = float(obj['x'])
        msg.point.y = float(obj['y'])
        msg.point.z = float(obj['height']) / 2.
        payload = bytearray()
        for i in range(101):
            seconds, rest = divmod(stamp + ORIGIN_MS + i * 100, 1000)
            msg.header.stamp.sec = seconds
            msg.header.stamp.nanosec = rest * 1_000_000
            payload.extend(self._encode(msg))
        return dict(id=str(obj['id']), yaw=float(obj['yaw']), length=float(obj['length']),
                    width=float(obj['width']), height=float(obj['height']), count=101,
                    cdr_sha256=sha256(payload).hexdigest(),
                    payload=b64encode(zlib.compress(payload, 1)).decode('ascii'))

    def publish(self, ms, sample, delivery):
        start = monotonic_ns()
        if (type(ms) is not int or self.next_ms != ms or sample is None
                or sample.ms != ms or sample.due != ms or sample.expires <= ms
                or delivery.get('source') != 'S' or delivery.get('delivered_ms') != ms
                or delivery.get('sample_ms') != ms or delivery.get('expires_ms') != sample.expires
                or delivery.get('sample_event') != sample.event
                or delivery.get('objects') != sample.objects
                or delivery.get('state') != ('observed' if sample.objects else 'empty')
                or (delivery.get('capture') or {}).get('ids') != [o['id'] for o in sample.objects]
                or len(sample.objects) > 2 or len({o['id'] for o in sample.objects}) != len(sample.objects)):
            raise ValueError('S 预测缺少本拍唯一且仍有效的可见目标投递')
        tracks = [self._object(o, ms) for o in sample.objects]
        self.sequence += 1
        self.next_ms += 50
        return dict(source='S.s03_static_predictions', format='geometry_msgs/msg/PointStamped.cdr-le.zlib.v1',
                    context=dict(self.context), case_sha256=self.case, sensor_sha256=self.sensor,
                    frame='map', sequence=self.sequence, sample_ms=sample.ms, due_ms=sample.due,
                    delivered_ms=ms, expires_ms=sample.expires, event=sample.event, origin_ms=ORIGIN_MS,
                    tracks=tracks, encode_ns=monotonic_ns()-start)
