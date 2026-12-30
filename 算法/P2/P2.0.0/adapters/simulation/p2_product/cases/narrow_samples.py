"""Preserve S03-12's actual grid and cloud only across the loss and its two bookends."""
from base64 import b64decode, b64encode
from hashlib import sha256
import zlib

import numpy as np

from formal import digest, require
from ..scenarios import STEP


def _parts(case,packet,stamp,sample):
    # The S ideal sensor captures and delivers on the same 50 ms tick.
    meta=dict(source='S.adapter.observation.Sensor',format='grid-i8+xyz-f64le/zlib-1',
              token=packet['token'],epoch=packet['epoch'],slot=case['slot'],
              case_sha256=case['case_sha256'],sensor_sha256=digest(case['sensor']),
              expected_ms=stamp,recorded_ms=packet['ms'],
              target_id=packet['formal_obstacle']['target_id'],valid=False)
    if sample is None:return meta,None
    meta.update(sample_ms=sample.ms,due_ms=sample.due,expires_ms=sample.expires,
                pose=vars(sample.pose),sample_event=sample.event,ids=[o['id'] for o in sample.objects])
    grid=case['sensor']['grid']
    cells=grid['height']*grid['width']
    cloud=np.asarray(sample.cloud,dtype='<f8')
    if (not (sample.ms==stamp==sample.due<sample.expires) or
            not isinstance(sample.grid,bytes) or len(sample.grid)!=cells or
            (cloud.size and cloud.shape!=(len(sample.cloud),3)) or not np.isfinite(cloud).all()):
        return meta,None
    raw=sample.grid+cloud.tobytes()
    meta.update(valid=True,grid=grid,grid_bytes=cells,xyz_count=len(sample.cloud),
                raw_sha256=sha256(raw).hexdigest())
    return meta,raw


def _window(case,packet,previous,current):
    ms=packet['ms']
    first=packet['formal_obstacle']['fired_ms']
    if first is None or not first<=ms<=first+case['condition']['params']['drop_frames']*STEP:
        return []
    # At the trigger the previous live delivery is still available. Save it once.
    return ([(ms-STEP,previous)] if ms==first else [])+[(ms,current)]


def capture(case,sensor,ms,pose,actors,packet):
    previous=sensor.latest
    sample,log=sensor.step(ms,pose,actors)
    for stamp,item in _window(case,packet,previous,sample):
        meta,raw=_parts(case,packet,stamp,item)
        if raw is not None:
            meta['payload']=b64encode(zlib.compress(raw,1)).decode('ascii')
        log.setdefault('s03_samples',[]).append(meta)
    return sample,log


def check(case,packet,previous,current,records):
    """Use the independently reproduced size as the decompression limit."""
    window=_window(case,packet,previous,current)
    require(type(records) is list and len(records)==len(window),'单墙漏检前后帧或样本数缺失')
    for (stamp,item),record in zip(window,records):
        expected,raw=_parts(case,packet,stamp,item)
        require(raw is not None and type(record) is dict and
                digest({k:v for k,v in record.items() if k!='payload'})==digest(expected),
                '单墙漏检的来源、时刻、目标、有效性或原始摘要漂移')
        encoded=record['payload']
        require(type(encoded) is str and len(encoded)<=2*len(raw)+128,'点云栅格压缩长度越界')
        try:
            decoder=zlib.decompressobj()
            decoded=decoder.decompress(b64decode(encoded,validate=True),len(raw)+1)
        except (ValueError,zlib.error) as exc:
            raise ValueError('点云栅格编码或压缩流损坏') from exc
        require(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail
                and decoded==raw,'点云栅格字节与独立复算不符或压缩流不完整')
