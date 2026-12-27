"""手工生成 22 轮 CDR 和时钟，仅验证探针的判读函数，不启动 DDS 或读写实录。"""
import base64
from copy import deepcopy
from functools import partial
import struct
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import zlib

import monitor_probe as probe
from test_wait_observer_snapshot import Clock,load,callback,E,W
from wait_order_trace import decode,TYPES


def synthetic(late=False):
    clock=Clock()
    runtime=load(clock)()
    wire=runtime.wire
    wire.sdk_ms=40950
    obs=runtime._wait_observer
    obs.begin(41000,'pre')
    start=clock.monotonic_ns()
    offset=clock.time_ns()-start
    emitted={E:[],W:[]}
    lines=[]
    def wall():
        clock.advance(.00001)
        return clock.time_ns()
    def write(key,raw):
        wire.save(key,None,'S.monitor',raw,TYPES[key])
        clock.advance(.00001)
    def prepare(key,i):
        header=b'\x00\x01\x00\x00'
        if key==E:
            raw=header+struct.pack('<hxx',4)
        else:
            count=(i+1)//10
            raw=header+struct.pack('<iII4xddd',41,950_000_000,1,5000.,count,5000.-count)
        begin=wall()
        source=wall()
        emitted[key].append((begin,wall()))
        info=dict(source_timestamp=source,received_timestamp=source+100,publication_sequence_number=0)
        return callback(obs,key,raw,info,write=partial(write,key))

    rounds=[]
    with patch.object(probe,'time',NS(time_ns=wall)):
        if late:
            rounds.extend([[prepare(E,0)],[prepare(E,1)],[prepare(W,0)],[prepare(W,1)]])
        for i in range(2 if late else 0,22):
            error=prepare(E,i)
            probe.log_cycle(lines,i)
            rounds.append([error,prepare(W,i)])
    for i,items in enumerate(rounds):
        clock.advance(.00001)
        obs.rounds.append(items)
        obs.snapshot(0. if i else .001)
    clock.advance(.00001)
    return wire.drain()['wire'],emitted,(lines,start,clock.monotonic_ns(),[offset,offset])


def inspect_rows(rows,emitted):
    code=type('Int16',(),{})
    point=type('PointStamped',(),{})
    def deserialize(payload,cls):
        topic=E if cls is code else W
        value=decode(topic,dict(type=TYPES[topic],cdr_zlib=base64.b64encode(zlib.compress(payload))))
        return NS(data=value) if topic==E else value
    with patch.dict(sys.modules,{'geometry_msgs.msg':NS(PointStamped=point),'std_msgs.msg':NS(Int16=code),
                                'rclpy.serialization':NS(deserialize_message=deserialize)}):
        return probe.receive(rows,True,emitted)


class MonitorProbeOffline(unittest.TestCase):
    def test_complete_ready_pairs_and_independent_source_logs(self):
        rows,emitted,source=synthetic()
        original=deepcopy(rows)
        trace=inspect_rows(rows,emitted)
        self.assertTrue(trace['strict'])
        self.assertEqual(trace['order'],'EW'*22)
        self.assertEqual(trace['rounds'],[i for i in range(1,23) for _ in range(2)])
        self.assertFalse(trace['publication_sequence_available'])
        self.assertEqual(probe.source_check(rows,*source),22)
        self.assertEqual(rows,original)

    def test_independent_late_wait_is_never_resorted(self):
        rows,emitted,_=synthetic(late=True)
        trace=inspect_rows(rows,emitted)
        self.assertFalse(trace['strict'])
        self.assertEqual(trace['order'],'EEWW'+'EW'*20)

    def test_one_for_one_does_not_cancel_corrupt_sequence_or_time(self):
        rows,emitted,_=synthetic()
        for change in (lambda v:v[E].pop(),
                       lambda v:v[W][1].update(sequence=v[W][0]['sequence']),
                       lambda v:v[E][1].update(monotonic_ns=v[W][0]['monotonic_ns']),
                       lambda v:v[W][0].update(observed_sdk_ms=41000),
                       lambda v:v[E][0].pop('q26_observer'),
                       lambda v:v[W][0]['q26_observer'].update(phase='post'),
                       lambda v:v[E][0]['q26_observer'].update(source_timestamp_ns=emitted[E][1][0]),
                       lambda v:v[W][0]['q26_observer'].update(received_timestamp_ns=1),
                       lambda v:v[E][1]['q26_observer'].update(round_wall_ns=v[E][1]['q26_observer']['take_wall_ns']+1),
                       lambda v:v[E][1]['q26_observer'].update(round_clock_end_ns=v[E][1]['q26_observer']['take_mono_ns']+1),
                       lambda v:v[E][1]['q26_observer'].update(round_clock_end_ns=v[E][1]['q26_observer']['round_started_ns']-1),
                       lambda v:v[W][3]['q26_observer'].update(round=1),
                       lambda v:v[E][0]['q26_observer'].update(take_mono_ns=v[E][0]['monotonic_ns']+1)):
            bad=deepcopy(rows)
            change(bad)
            with self.assertRaises(ValueError):
                inspect_rows(bad,emitted)

    def test_generator_round_is_not_a_shared_publication_identifier(self):
        rows,emitted,source=synthetic()
        # 让异轮同序话题伪装成同一轮。顺序计数仍能通过，独立轮次复核会拒绝。
        rows[E][1]['q26_observer']['round']=1
        self.assertTrue(inspect_rows(rows,emitted)['strict'])
        with self.assertRaises(ValueError):
            probe.source_check(rows,*source)
