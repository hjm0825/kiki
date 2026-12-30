"""Strict, ROS-free reader for the S03 static DetectedObjectArray wire subset.

The received bytes are authoritative. Validate every field, including sections
which must remain empty. Never re-create predicted samples from world geometry.
"""
from base64 import b64decode
from hashlib import sha256
import math
import re
import struct
import zlib

from ..scenarios import STEP, digest

FORMAT = 'S.ros2.DetectedObjectArray.cdr-le.zlib.v2'
TOPIC = '/perception/prediction/objects'
TYPE = 'perception_fuse_msgs/msg/DetectedObjectArray'
SCHEMA_SHA256 = 'dadd95317efaa1e78157cd1c8330958e794bc910b9dc3b1f2efb4902f47b77df'
LIMIT = 16384
CHANNEL = 'S.DDS.DetectedObjectArray/P2.SDK/LD'
LEGACY = 'S.local.PointStamped.CDR/P2.SDK/LD'


def check(ok, why):
    if not ok:
        raise ValueError('单墙原始数组 · '+why)


def run_hash(case, context):
    return digest(dict(case_sha256=case['case_sha256'], sensor_sha256=digest(case['sensor']),
                       context=context, schema_sha256=SCHEMA_SHA256))


def inspect_binding(binding, case, context, *, domain=156):
    expected = dict(format=FORMAT, topic=TOPIC, type=TYPE, run_sha256=run_hash(case,context),
                    schema_sha256=SCHEMA_SHA256, domain=domain, localhost=True)
    check(isinstance(binding,dict) and set(binding)==set(expected)|{'graph','clock','publisher','subscriber'}
          and digest({k:binding[k] for k in expected})==digest(expected)
          and re.fullmatch(r'time:\[[0-9]+\]', binding['clock']), '运行、话题、时钟或接口不匹配')
    token = context['task']
    graph = binding['graph']
    check(re.fullmatch('[0-9a-f]{32}',token) and set(graph)=={'publisher','subscriber'},'端点不完整')
    for role, name in (('publisher','s03_visible_'), ('subscriber','p2_observed_')):
        pid, peer = binding[role], graph[role]
        check(set(pid)=={'pid','start_ticks'} and type(pid['pid']) is int and pid['pid']>1
              and type(pid['start_ticks']) is int and pid['start_ticks']>0
              and set(peer)=={'node','gid'} and peer['node']==name+token
              and re.fullmatch('[0-9a-f]{32}(?:[0-9a-f]{16})?',peer['gid'])
              and int(peer['gid'],16)>0,'进程代次或图端点无效')
    check(graph['publisher']['gid'] != graph['subscriber']['gid']
          and binding['publisher']['pid'] != binding['subscriber']['pid']
          and binding['publisher']['start_ticks'] >= binding['subscriber']['start_ticks'],
          '收发端必须为本次不同进程')
    return digest(binding)


class Reader:
    def __init__(self, data):
        check(0 < len(data) <= LIMIT and data[:4]==b'\x00\x01\x00\x00','CDR 端序或封装不符')
        self.body = memoryview(data)[4:]
        self.at = 0

    def take(self, alignment, fmt):
        # XCDR1 alignment is relative to the byte just after encapsulation.
        start = (self.at+alignment-1) & -alignment
        self.at = start+struct.calcsize('<'+fmt)
        check(self.at<=len(self.body), 'CDR 字段被截断')
        return struct.unpack_from('<'+fmt, self.body, start)

    def zeros(self, alignment, fmt):
        check(not any(self.take(alignment,fmt)), '出现未授权的数据字段')

    def string(self, literal):
        check(self.take(4,'I')==(len(literal)+1,) and
              self.take(1,str(len(literal)+1)+'s')==(literal+b'\0',), '字符串不符')

    def stamp(self, ms):
        sec, nano = self.take(4,'iI')
        check(sec>=1 and nano<1_000_000_000 and nano%1_000_000==0, '原始时钟不合法')
        actual = (sec-1)*1000 + nano//1_000_000
        check(actual==ms,'源时间、预测步长或时间零点不符')
        self.string(b'map')
        return actual

    def empty_header(self):
        self.zeros(4,'iI')
        self.string(b'')

    def extras(self):
        self.zeros(8,'15d')  # variance, velocity, acceleration
        self.empty_header()  # PointCloud2
        self.zeros(4,'III')  # height, width, fields[]
        self.zeros(1,'B')
        self.zeros(4,'III')  # point_step, row_step, data[]
        self.zeros(1,'B')
        self.empty_header()  # PolygonStamped
        self.zeros(4,'I')    # polygon.points[]
        self.zeros(4,'iI')   # LaneArray: id, lanes[]
        check(self.take(1,'3B')==(1,1,0),'姿态或速度不可靠')
        self.string(b'')
        self.zeros(4,'iiiif')
        self.empty_header()  # Image
        self.zeros(4,'II')
        self.string(b'')
        self.zeros(1,'B')
        self.zeros(4,'II')
        self.zeros(1,'2B')   # indicator and behavior
        self.zeros(4,'I')    # user_defined_info[]

    def track(self, ms, obj):
        check(obj['kind']=='static' and obj['speed']==0. and type(obj['id']) is int
              and 0<obj['id']<1<<32 and all(math.isfinite(obj[k]) for k in
                                             ('x','y','yaw','length','width','height'))
              and min(obj['length'],obj['width'],obj['height'])>0, '可见对象或尺寸无效')
        self.stamp(ms)
        ident, = self.take(4,'I')
        check(ident==obj['id'],'目标编号不符')
        self.string(b'static')
        self.zeros(4,'5f')  # score, RGBA
        check(self.take(1,'B')==(1,),'无效目标')
        yaw = obj['yaw']
        check(self.take(4,'f') == struct.unpack('<f',struct.pack('<f',yaw)),'航向不符')
        self.string(b'map')
        centre = self.take(8,'3d')
        orientation = self.take(8,'4d')
        dims = self.take(8,'3d')
        check(centre==(obj['x'],obj['y'],obj['height']/2.) and
              orientation==(0.,0.,math.sin(yaw/2.),math.cos(yaw/2.)) and
              dims==(obj['length'],obj['width'],obj['height']), '裁剪目标的姿态或外形不匹配')
        self.extras()
        check(self.take(4,'I')==(101,),'预测点数不符')
        points = []
        for i in range(101):
            source = self.stamp(ms+100*i)
            xyz = self.take(8,'3d')
            check(xyz==centre,'可见静止中心发生漂移')
            points.append([source,*xyz])
        return dict(id=str(ident),height=dims[2],points=points)


def decode(data, ms, objects):
    check(type(ms) is int and ms>=0 and ms%STEP==0 and len(objects)<=2
          and len({x['id'] for x in objects})==len(objects),'时刻或对象数量不符')
    stream = Reader(data)
    stream.stamp(ms)
    check(stream.take(4,'I')==(len(objects),),'原始消息和可见目标数不符')
    tracks = [stream.track(ms,obj) for obj in objects]
    check(stream.at==len(stream.body),'CDR 末尾有额外内容')
    return tracks


def recover(payload, proof):
    check(type(payload) is str and 0<len(payload)<=2*LIMIT, '压缩载荷超出范围')
    try:
        stream = zlib.decompressobj()
        data = stream.decompress(b64decode(payload,validate=True), LIMIT+1)
    except (ValueError,zlib.error) as e:
        raise ValueError('单墙原始数组 · 压缩数据错误') from e
    check(len(data)<=LIMIT and stream.eof and not stream.unused_data and not stream.unconsumed_tail
          and type(proof['bytes']) is int and len(data)==proof['bytes']
          and sha256(data).hexdigest()==proof['cdr_sha256'], 'DDS 实收与源字节摘要不符')
    return data


def receive(case, context, ms, wire, sample, *, domain=156):
    check(isinstance(wire,dict) and set(wire)=={'format','binding','submitted_ns','received_ns',
          'proof','event','payload','encode_ns'} and wire['format']==FORMAT and
          wire['event']==sample.event and type(wire['encode_ns']) is int,
          '来源格式或采样事件不符')
    binding = inspect_binding(wire['binding'],case,context,domain=domain)
    proof = wire['proof']
    check(set(proof)=={'sequence','binding_sha256','sample_ms','expires_ms','started_ns',
                      'encoded_ns','published_ns','bytes','cdr_sha256','cpu_ns','rss_bytes'}
          and proof['binding_sha256']==binding and type(proof['sequence']) is int
          and proof['sequence']==ms//STEP+1 and type(proof['sample_ms']) is int
          and proof['sample_ms']==ms and type(proof['expires_ms']) is int
          and proof['expires_ms']==sample.expires and sample.ms==ms==sample.due<sample.expires
          and sample.expires==ms+case['sensor']['ttl_ms'] and sample.expires>=ms+100,
          '私有回执与投递时间或身份不符')
    times = [wire['submitted_ns'],proof['started_ns'],proof['encoded_ns'],
             proof['published_ns'],wire['received_ns']]
    check(all(type(x) is int and x>0 for x in times) and times==sorted(times)
          and times[-1]-times[0]<STEP*1_000_000 and wire['encode_ns']==times[2]-times[1]
          and all(type(proof[k]) is int and proof[k]>0 for k in ('cpu_ns','rss_bytes')),
          '收发顺序、时限或发布进程资源无效')
    return decode(recover(wire['payload'],proof),ms,sample.objects)
