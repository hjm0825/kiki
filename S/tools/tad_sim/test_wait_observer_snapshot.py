"""离线执行适配器的原始方法，模拟 Humble 的单轮迭代器，不初始化 ROS。"""
import ast
import asyncio
import base64
from collections import deque
from contextlib import nullcontext
from functools import partial
from types import MethodType,SimpleNamespace as NS
import sys
import unittest
from unittest.mock import patch
import zlib

import test_terminal_wait as existing
from representative_freeze import CID

E='/nav_error_code'
W='/obstime_count'
OTHER='/ordinary'


class Clock:
    def __init__(self):
        self.now=1000.
        self.mono_reads=self.wall_reads=0

    def monotonic(self):
        return self.now

    def advance(self,dt):
        self.now+=dt

    def monotonic_ns(self):
        self.mono_reads+=1
        return round(self.now*10**9)

    def time_ns(self):
        self.wall_reads+=1
        return 1_798_260_000_000_000_000+round(self.now*10**9)


class Single:
    """显式提供就绪快照和空等。每次 next 只产出该快照的一个处理器。"""
    def __init__(self,*,context):
        self.clock=context
        self.requested=[]
        self.rounds=deque()
        self.ordinary=[]

    def _wait_for_ready_callbacks(self,*,timeout_sec):
        self.requested.append((self.clock.now,timeout_sec))
        if len(self.requested)>100:
            raise AssertionError('未按 deadline 退出')
        if not self.rounds:
            self.clock.advance(timeout_sec)
            raise TimeoutError
        for handler in self.rounds.popleft():
            yield handler,None,None

    def _take_subscription(self,sub):
        self.ordinary.append(('take',sub.topic_name))
        value=sub.handle.take_message(sub.msg_type,sub.raw)
        return value[0] if value is not None else None

    async def _execute_subscription(self,sub,msg):
        self.ordinary.append(('execute',sub.topic_name))
        if msg:
            sub.callback(msg)


def endpoint(topic):
    return [NS(node_namespace='/',node_name='monitor_probe_source',
               topic_type='std_msgs/msg/Int16' if topic==E else 'geometry_msgs/msg/PointStamped',
               endpoint_gid=bytes([1 if topic==E else 2])*24)]


def load(clock):
    source=existing.SOURCE
    tree=ast.parse(source.read_text())
    classes={n.name:n for n in tree.body if isinstance(n,ast.ClassDef)}
    observer=classes['_WaitObserver']
    runtime=classes['TadRosRuntime']
    init=next(n for n in runtime.body if isinstance(n,ast.FunctionDef) and n.name=='__init__')
    body=next(x.body for x in ast.walk(init) if isinstance(x,ast.Try)
              and any(isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=='self._wait_observer' for n in x.body))
    i=next(i for i,n in enumerate(body) if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=='self._wait_observer')
    j=next(i for i,n in enumerate(body) if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=='self.executor')
    setup=compile(ast.Module(body=body[i:j+1],type_ignores=[]),str(source),'exec')
    runtime.body=[n for n in runtime.body if isinstance(n,ast.FunctionDef) and n.name in ('_spin','_drain_ready')]
    ns=dict(time=clock,TimeoutException=TimeoutError,SingleThreadedExecutor=Single,base64=base64,zlib=zlib)
    exec(compile(ast.Module(body=[observer,runtime],type_ignores=[]),str(source),'exec'),ns)
    wire=existing.load_methods(existing.ADAPTER/'recording.py','Wire',('__init__','save','drain'),ns)
    def initialise(formal=True,recording=True,clause='Q26.8',cid=CID):
        s=ns['TadRosRuntime']()
        s.representative=NS(clause=clause,cid=cid) if clause else None
        s.wire=wire(NS(get_publishers_info_by_topic=endpoint),1000)
        s.ctx=clock
        exec(setup,ns,dict(self=s,formal_logs=formal,recording=recording))
        return s
    return initialise


class Handle(nullcontext):
    def __init__(self,pair):
        super().__init__()
        self.pair=pair
        self.calls=0

    def take_message(self,typ,raw):
        self.calls+=1
        assert raw is True and typ is bytes
        return self.pair


def handler(fn,exc=None):
    item=partial(fn)
    item.exception=lambda:exc
    return item


def callback(observer,name,payload=b'wire',info=None,*,write=None,elapsed=.00001):
    def receive(data):
        observer.clock.advance(elapsed)
        if write:
            write(data)
        else:
            observer._wire.save(name,None,'S.monitor',data,'test/msg/Wire')
    if info is None:
        info=dict(source_timestamp=10,received_timestamp=11,publication_sequence_number=17)
    sub=NS(topic_name=name,raw=True,msg_type=bytes,callback=receive,
           handle=Handle(None if payload is None else (payload,info)))
    def execute():
        taken=observer._take_subscription(sub)
        asyncio.run(observer._execute_subscription(sub,taken))
    result=handler(execute)
    result.sub=sub
    return result


class WaitObserverSnapshot(unittest.TestCase):
    def setUp(self):
        self.clock=Clock()
        self.make=load(self.clock)
        self.runtime=self.make()
        self.observer=self.runtime._wait_observer
        self.observer.begin(41000,'pre')
        self.runtime.wire.sdk_ms=40950

    def test_only_recorded_formal_q268_on_the_frozen_condition(self):
        for args in (dict(formal=False),dict(recording=False),dict(clause='Q26.1'),dict(clause=None)):
            s=self.make(**args)
            self.assertIsNone(s._wait_observer)
            self.assertIs(type(s.executor),Single)
        with self.assertRaisesRegex(RuntimeError,'条件身份不符'):
            self.make(cid='unrelated')
        self.assertIs(self.runtime.executor,self.observer)

    def test_deadline_uses_remaining_time_and_empty_drain_is_one_nonblocking_snapshot(self):
        self.runtime._spin(.012)
        waits=[d for _,d in self.observer.requested]
        self.assertEqual(len(waits),3)
        self.assertAlmostEqual(sum(waits),.012)
        self.assertTrue(all(0<d<=.005 for d in waits))
        for started,d in self.observer.requested:
            self.assertLessEqual(started+d,1000.012+1.e-10)
        now=self.clock.now
        self.runtime._spin(0)
        self.runtime._drain_ready()
        self.assertEqual(self.observer.requested[-1],(now,0.))
        self.assertEqual(len(self.observer.requested),4)
        self.assertEqual(self.clock.now,now)
        self.assertEqual(self.clock.mono_reads,8)
        self.assertEqual(self.clock.wall_reads,4)

    def test_handlers_can_overshoot_but_no_new_positive_wait_after_deadline(self):
        calls=[]
        def work(n,dt):
            calls.append(n)
            self.clock.advance(dt)
        self.observer.rounds.extend([[handler(partial(work,1,.0015)),handler(partial(work,2,.0003))],
                                    [handler(partial(work,3,.0001))],[handler(partial(work,4,.0001))]])
        self.runtime._spin(.001)
        self.assertEqual(calls,[1,2])
        self.assertAlmostEqual(self.clock.now-1000.,.0018)
        self.assertEqual(len(self.observer.requested),1)
        self.runtime._drain_ready()
        self.assertEqual(calls,[1,2,3])
        self.assertEqual(self.observer.requested[-1][1],0.)
        self.assertEqual(len(self.observer.rounds),1)

    def test_next_positive_wait_consumes_the_residual_not_the_initial_duration(self):
        self.observer.rounds.append([handler(partial(self.clock.advance,.0006))])
        self.runtime._spin(.001)
        self.assertEqual(len(self.observer.requested),2)
        self.assertAlmostEqual(self.observer.requested[-1][1],.0004)
        self.assertAlmostEqual(self.clock.now,1000.001)

    def test_executor_timeout_is_distinct_from_callback_timeout_and_other_errors(self):
        self.observer.snapshot(.001)
        for error in (TimeoutError('callback timeout'),RuntimeError('callback failed')):
            self.observer.rounds.append([handler(lambda:None,exc=error)])
            with self.assertRaises(type(error)) as caught:
                self.observer.snapshot(0.)
            self.assertIs(caught.exception,error)
        def direct():
            raise TimeoutError('handler itself')
        self.observer.rounds.append([handler(direct)])
        with self.assertRaisesRegex(TimeoutError,'handler itself'):
            self.observer.snapshot(0.)

    def test_both_topics_share_one_round_only_when_actually_ready(self):
        jobs=[callback(self.observer,E,b'E'),callback(self.observer,OTHER,b'O'),
              callback(self.observer,W,b'W',info={})]
        self.observer.rounds.append(jobs)
        self.observer.snapshot(.001)
        data=self.runtime.wire.drain()['wire']
        self.assertEqual([j.sub.handle.calls for j in jobs],[1,1,1])
        self.assertEqual([data[k][0]['sequence'] for k in (E,OTHER,W)],[1,2,3])
        self.assertNotIn('q26_observer',data[OTHER][0])
        self.assertIn(('take',OTHER),self.observer.ordinary)
        self.assertNotIn(('take',E),self.observer.ordinary)
        self.assertEqual(self.clock.wall_reads,3)
        self.assertEqual(self.clock.mono_reads,7)  # 快照双单调钟、2 次附加 take、3 次原始 Wire.save
        for key in (E,W):
            rec=data[key][0]
            self.assertEqual(zlib.decompress(base64.b64decode(rec['cdr_zlib'])),b'E' if key==E else b'W')
            m=rec['q26_observer']
            self.assertEqual((m['round'],m['phase'],m['sim_ms'],m['timeout_ns']),(1,'pre',41000,1_000_000))
            self.assertEqual(rec['observed_sdk_ms'],40950)
            self.assertLessEqual(m['round_started_ns'],m['round_clock_end_ns'])
            self.assertLessEqual(m['round_clock_end_ns'],m['take_mono_ns'])
            self.assertLessEqual(m['round_wall_ns'],m['take_wall_ns'])
            self.assertLess(m['take_mono_ns'],rec['monotonic_ns'])
        meta=data[E][0]['q26_observer']
        self.assertEqual((meta['source_timestamp_ns'],meta['received_timestamp_ns'],
                          meta['publication_sequence_number']),(10,11,17))
        self.assertIsNone(data[W][0]['q26_observer']['publication_sequence_number'])
        for topic in (E,W):
            p,=endpoint(topic)
            for rec in data[topic]:
                self.assertEqual(rec['q26_observer']['publishers_at_callback'],
                                 [['/',p.node_name,p.topic_type,p.endpoint_gid.hex()]])
        self.assertIsNone(data[W][0]['q26_observer']['source_timestamp_ns'])

    def test_one_round_clock_triplet_even_on_timeout_or_multiple_handlers(self):
        seen=[]
        mono,wall=self.clock.monotonic_ns,self.clock.time_ns
        def read(name,fn):
            self.clock.advance(1.e-6)
            seen.append(name)
            return fn()
        self.clock.monotonic_ns=partial(read,'mono',mono)
        self.clock.time_ns=partial(read,'wall',wall)
        self.observer.snapshot(0.)
        self.assertEqual(seen,['mono','wall','mono'])
        seen.clear()
        self.observer.rounds.append([callback(self.observer,E),callback(self.observer,W)])
        self.observer.snapshot(0.)
        self.assertEqual(seen,['mono','wall','mono']*3)
        data=self.runtime.wire.drain()['wire']
        a,b=(data[k][0]['q26_observer'] for k in (E,W))
        for field in ('round_started_ns','round_wall_ns','round_clock_end_ns','round'):
            self.assertEqual(a[field],b[field])
        self.assertEqual(a['round'],2)
        wall_as_mono=a['round_wall_ns']-1_798_260_000_000_000_000
        self.assertLess(a['round_started_ns'],wall_as_mono)
        self.assertLess(wall_as_mono,a['round_clock_end_ns'])
        self.assertLess(a['round_clock_end_ns'],a['take_mono_ns'])
        self.assertLess(a['take_mono_ns'],b['take_mono_ns'])

    def test_not_ready_is_not_an_event_and_late_data_are_not_reordered(self):
        before=callback(self.observer,W,payload=None)
        self.observer.rounds.extend([[callback(self.observer,E),before],
                                     [callback(self.observer,E),callback(self.observer,W)],
                                     [callback(self.observer,W)]])
        self.observer.snapshot(0.)
        self.assertEqual(self.runtime.wire.sequence,1)
        self.assertEqual(before.sub.handle.calls,1)
        self.observer.begin(41000,'post')
        self.runtime.wire.sdk_ms=41000
        self.observer.snapshot(0.)
        self.observer.snapshot(0.)
        data=self.runtime.wire.drain()['wire']
        rows=sorted((v['sequence'],key,v['q26_observer']['round'],v['q26_observer']['phase'])
                    for key,stream in data.items() for v in stream)
        self.assertEqual(rows,[(1,E,1,'pre'),(2,E,2,'post'),(3,W,2,'post'),(4,W,3,'post')])

    def test_cannot_attach_to_wrong_source_missing_or_double_callback(self):
        for bad in ('none','twice','wrong-topic','wrong-source','pre-tagged'):
            runtime=self.make()
            obs=runtime._wait_observer
            obs.begin(50,'post')
            def wrong(raw):
                if bad=='none':
                    return
                for _ in range(2 if bad=='twice' else 1):
                    runtime.wire.save(W if bad=='wrong-topic' else E,None,
                                      'S.rx' if bad=='wrong-source' else 'S.monitor',raw,'test/msg/Wire')
                if bad=='pre-tagged':
                    runtime.wire.rows[E][-1]['q26_observer']={}
            obs.rounds.append([callback(obs,E,write=wrong)])
            with self.assertRaisesRegex(RuntimeError,'唯一对应'):
                obs.snapshot(0.)

    def step(self,ms,*,early=False):
        h=existing.DeadlineDrain()
        s=h.fixture(clause='Q26.8',start=2250,delta=ms-2250)
        observer=self.make()._wait_observer
        s.representative.cid=CID
        s.executor=s._wait_observer=observer
        observer._wire=s.wire
        s._spin=MethodType(type(self.runtime)._spin,s)
        type(s).step.__globals__.update(time=self.clock,QoSProfile=NS,
                                      PointStamped=type('PointStamped',(),{'__module__':'geometry_msgs.msg'}))
        s.node=NS(get_subscriptions_info_by_topic=lambda topic:[])
        s.wire.node=NS(get_topic_names_and_types=lambda:[],get_publishers_info_by_topic=endpoint)
        s.wire._observe=lambda cls,k,typ,profiles:h.events.append(('subscribe',k))
        if ms==0:
            s.frame,s.sim_ms,s.task_start_ms,s.pub=0,None,None,{}
        s.wire.sdk_ms=s.sim_ms
        rounds=[]
        seen=set()
        snapshot=observer.snapshot
        def inject(timeout):
            phase=observer._phase
            rounds.append((phase,timeout))
            if phase not in seen:
                seen.add(phase)
                if ms or phase=='post':
                    observer.rounds.append([callback(observer,E),callback(observer,W)])
            snapshot(timeout)
        observer.snapshot=inject
        if early:
            def fail(stamp):
                s.failed='synthetic_early_end'
                h.events.append(('tick',stamp))
            s._task_tick=fail
        with patch.dict(sys.modules,{'std_msgs.msg':NS(Int16=type('Int16',(),{'__module__':'std_msgs.msg'}))}):
            frame=s.step(ms,[])
        self.assertEqual([p for p,t in rounds if t==0.],['pre','post'])
        self.assertEqual([item[0] for item in h.sent],['/clock','/sim/applied_control'])
        self.assertEqual(h.events.count(('tick',ms+1000)),1)
        self.assertNotIn('wait_terminal_drain',frame)
        return frame,h

    def test_initial_registration_first_data_and_no_repeated_clock(self):
        frame,h=self.step(0)
        subscriptions=[v for v in h.events if isinstance(v,tuple) and v[0]=='subscribe']
        self.assertEqual(subscriptions,[('subscribe',E),('subscribe',W)])
        self.assertEqual(frame['wire_status']['monitor_since_ms'],{E:0.,W:0.})
        for name in (E,W):
            item,=frame['wire'][name]
            self.assertEqual(item['q26_observer']['phase'],'post')
            self.assertEqual(item['observed_sdk_ms'],0.)

    def test_observer_also_active_outside_pause_on_early_and_normal_last_step(self):
        for ms,early in ((5000,True),(40900,False),(41000,False),(182250,False)):
            with self.subTest(ms=ms,early=early):
                frame,h=self.step(ms,early=early)
                self.assertEqual(bool(frame['failed']),early)
                self.assertEqual(h.events.count('read'),1)
                for name in (E,W):
                    before,after=frame['wire'][name]
                    a,b=before['q26_observer'],after['q26_observer']
                    self.assertEqual((a['phase'],b['phase']),('pre','post'))
                    self.assertEqual((a['sim_ms'],b['sim_ms']),(ms,ms))
                    self.assertEqual((before['observed_sdk_ms'],after['observed_sdk_ms']),(ms-50,ms))
                    self.assertLess(a['round'],b['round'])
                    self.assertLess(after['monotonic_ns'],frame['monotonic_ns'])
                self.assertEqual([q['sequence'] for q in frame['wire'][E]],[101,103])
                self.assertEqual([q['sequence'] for q in frame['wire'][W]],[102,104])
