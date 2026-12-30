"""Q21.15 product-only simulation adapter. No simulator or ROS imports for readback."""
from base64 import b64decode
from hashlib import sha256
import math
import struct
from time import monotonic_ns
import zlib

from ..scenarios import STEP, digest, header


def enabled(case):
    """Do not widen this path to core 1762, true wall gaps or other scenes."""
    return (case.get('category') == 'S03' and case.get('clause') == 'Q21.15'
            and case.get('source') == 'P2-Q28-R1' and case.get('layer') == '扩展'
            and case.get('condition', {}).get('cases') == ['S03-12']
            and not case.get('supplement'))


def _require(ok, why):
    if not ok:
        raise ValueError('单墙预测 · ' + why)


def source(case, context):
    """Legacy PointStamped fixtures only. SDK startup uses wall_dds.source exclusively."""
    if not enabled(case):
        return None
    from s03_static_predictions import StaticCentres
    return StaticCentres(context, case['case_sha256'], digest(case['sensor']))


# Only the fixed-width, little-endian ROS 2 PointStamped CDR for exactly "map".
# No generated serializer in the receiver or replay. Decode the captured bytes.
_POINT = struct.Struct('<4siII4sddd')
_COUNT = 101


def _decode(row, stamp, obj):
    meta = dict(id=str(obj['id']), yaw=float(obj['yaw']), length=float(obj['length']),
                width=float(obj['width']), height=float(obj['height']), count=_COUNT)
    _require(isinstance(row, dict) and set(row) == set(meta) | {'cdr_sha256','payload'}
             and digest({k:row[k] for k in meta}) == digest(meta)
             and obj['kind'] == 'static' and obj['speed'] == 0.
             and all(math.isfinite(obj[k]) for k in ('x','y','yaw','width','length','height'))
             and min(obj['width'],obj['length'],obj['height']) > 0.,
             '对象不是同一帧的可见静止轮廓')
    size = _COUNT * _POINT.size
    payload = row['payload']
    _require(type(payload) is str and len(payload) <= size * 2, '消息长度异常')
    try:
        stream = zlib.decompressobj()
        data = stream.decompress(b64decode(payload, validate=True), size+1)
    except (ValueError, zlib.error) as error:
        raise ValueError('单墙预测 · 编码或压缩流错误') from error
    _require(len(data) == size and stream.eof and not stream.unused_data and not stream.unconsumed_tail
             and sha256(data).hexdigest() == row['cdr_sha256'], 'CDR 数量、完整性或摘要不匹配')
    points = []
    for i, (fmt, sec, ns, length, frame, x, y, z) in enumerate(_POINT.iter_unpack(data)):
        _require(fmt == b'\x00\x01\x00\x00' and length == 4 and frame == b'map\x00'
                 and sec >= 1 and ns < 1_000_000_000 and ns % 1_000_000 == 0, 'CDR 表示、坐标系或时钟非法')
        t = (sec-1)*1000 + ns//1_000_000
        _require(t == stamp+i*100 and (x,y,z) == (obj['x'],obj['y'],obj['height']/2),
                 '预测点与本次采样的时刻或裁剪中心不符')
        points.append([t,x,y,z])
    return dict(id=meta['id'], height=meta['height'], points=points)


def receive(case, context, ms, sample, observed, wire):
    """Independently join S's delivery to the exact observations being sent to LD."""
    _require(enabled(case) and type(ms) is int and ms >= 0 and ms % STEP == 0
             and sample is not None and ms == sample.ms == sample.due < sample.expires
             and sample.expires == ms + case['sensor']['ttl_ms']
             and sample.expires >= ms+100 and len(sample.objects) <= 2
             and len({x['id'] for x in sample.objects}) == len(sample.objects)
             and context['scene'] == int(case['case_sha256'][:13],16)
             and context['map'] == int(case['bundle_id'][:13],16)
             and context['epoch'] == (int(context['task'][:13],16) or 1)
             and context['ego'] == 'Ego_001', '缺当前投递、来源或任务身份')
    seq = ms//STEP+1
    meta = dict(source='S.s03_static_predictions', format='geometry_msgs/msg/PointStamped.cdr-le.zlib.v1',
                context=context, case_sha256=case['case_sha256'], sensor_sha256=digest(case['sensor']),
                frame='map', sequence=seq, sample_ms=ms, due_ms=ms, delivered_ms=ms,
                expires_ms=sample.expires, event=sample.event, origin_ms=1000)
    from . import wall_array
    original=isinstance(wire,dict) and wire.get('format')==wall_array.FORMAT
    if original:
        tracks=wall_array.receive(case,context,ms,wire,sample)
    else:
        _require(isinstance(wire,dict) and set(wire) == set(meta) | {'tracks','encode_ns'}
                 and type(wire['encode_ns']) is int and wire['encode_ns'] >= 0
                 and digest({k:wire[k] for k in meta}) == digest(meta)
                 and type(wire['tracks']) is list and len(wire['tracks']) == len(sample.objects),
                 '投递身份、事件、时钟或可见目标数量不匹配')
        tracks=wire['tracks']
    _require(observed.get('complete') is True and
             digest(observed['header']) == digest(header(context,'perception',ms,seq))
             and type(observed['objects']) is list and len(observed['objects']) == len(sample.objects),
             '观测不完整、已过期或与实收对象数不符')
    result = []
    for obj, bound, row in zip(sample.objects, observed['objects'], tracks):
        _require(bound['id'] == str(obj['id']) and bound['kind'] == 'static'
                 and bound['dynamic'] is False and bound['vx'] == bound['vy'] == 0.
                 and all(bound['pose'][k] == obj[k] for k in ('x','y','yaw'))
                 and all(bound[k] == obj[k] for k in ('width','length')),
                 'P2 实收对象不是 S 裁剪到的同一个静止轮廓')
        result.append(row if original else _decode(row,ms,obj))
    return dict(header=header(context,'static_centres',ms,seq), frame='map', tracks=result)


def dispatch(scene, case, context, ms, frame, sample, observed):
    """Read the original pre-mapping publication, never regenerate it here."""
    start = monotonic_ns()
    scene['static_centres'] = receive(case,context,ms,sample,observed,frame['s03_prediction'])
    frame['s03_decode_ns'] = monotonic_ns()-start


def audit_frame(case, context, ms, frame, sample, observed):
    """Return the actual IDs checked by LD, or None for the initial C1 handshake."""
    channel = receive(case,context,ms,sample,observed,frame['s03_prediction'])
    p = frame['p2']
    scene = p['input']['scene']
    _require(type(frame.get('s03_decode_ns')) is int and frame['s03_decode_ns'] >= 0
             and p['input']['now_ms'] == ms and digest(scene['static_centres']) == digest(channel)
             and digest(scene['tracks']) == digest([
                 dict(id=x['id'],kind='unknown',occluded=False,visible_fragment=True)
                 for x in channel['tracks']]), '规划实收序列、对象、时钟或静态标识与源不一致')
    decision = p['decision']
    ld = decision.get('product',{}).get('ld')
    if ms == 0:
        permit = decision['permission']
        _require(ld is None and p['input']['receipt'] is None and permit['phase'] == 'preparing'
                 and permit['move'] is False and permit['context'] == context,
                 '首帧不是等待控制回执的停稳握手')
        return None
    _require(ld and ld.get('valid') is True and ld['source_ns'] == ms*1_000_000
             and ld['deadline_ns'] > ms*1_000_000, '缺当帧 LD 有效回执')
    rows=[]
    for track in channel['tracks']:
        points=track['points']
        rows.append(dict(id=track['id'], count=len(points), first_ms=points[0][0],
                         last_ms=points[-1][0], centre=points[0][1:]))
    receipt=dict(header=channel['header'],tracks=rows)
    _require(digest(ld['static_centres']) == digest(receipt), 'LD 消费证据缺失、错位或过期')
    return [r['id'] for r in ld['static_centres']['tracks']]
