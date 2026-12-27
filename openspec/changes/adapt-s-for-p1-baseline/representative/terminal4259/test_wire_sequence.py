"""直接取生产类的 AST。仅使用内存消息与两条受事件控制的执行流，不加载 ROS。"""
import ast
import base64
from contextlib import nullcontext
from hashlib import sha256
from itertools import count
import json
from pathlib import Path
import threading
from types import SimpleNamespace as NS
import zlib

import pytest


S = Path(__file__).resolve().parents[5] / 'S'
OLD = S / 'runs/s-q11-qiys2knz/S/adapter/recording.py'
E, W = '/nav_error_code', '/obstime_count'
STOP = '/trajectory_infos'
HEALTH = '/diagnostics/module_health'
TRACKER = '/sim/tracker_status'


class Single:
    def __init__(self, *, context):
        self._tasks_lock = threading.Lock()
        self._pending_tasks = {}

    def can_execute(self, entity):
        return not entity._executor_event


def load(old=False):
    ticks = count(100)
    env = dict(time=NS(monotonic_ns=lambda:next(ticks),time_ns=lambda:next(ticks)+10_000),
               SingleThreadedExecutor=Single,base64=base64,json=json,
               zlib=NS(compress=zlib.compress),serialize_message=lambda msg:msg.binary,
               QoSProfile=lambda depth:NS(depth=depth,reliability=0,durability=0),
               DurabilityPolicy=NS(TRANSIENT_LOCAL=1),ReliabilityPolicy=NS(BEST_EFFORT=1))
    files = [(OLD if old else S/'adapter/recording.py', ['Wire'])]
    if not old:
        files.append((S/'adapter/tad_ros_runtime.py', ['_WaitObserver','_WaitTerminal']))
    for source,names in files:
        raw = source.read_bytes()
        if old:
            assert sha256(raw).hexdigest()=='c5a654bfbf65850e67edaa7519be2fb565bc62bb6d6511c526bca71bc325fa19'
        cls = [n for n in ast.parse(raw).body if isinstance(n,ast.ClassDef) and n.name in names]
        assert [c.name for c in cls]==names
        exec(compile(ast.Module(body=cls,type_ignores=[]), str(source), 'exec'),env)
    return env


def message():
    return NS(header=NS(stamp=NS(sec=41,nanosec=950_000_000)),
              estop_command=NS(command=1), binary=b'raw emergency')


def ordinary(old):
    ns=load(old)
    callbacks={}
    def subscribe(cls,topic,callback,qos,*,raw):
        assert raw and qos.depth==100
        callbacks[topic]=callback
    wire=ns['Wire'](NS(create_subscription=subscribe),1000)
    wire.sdk_ms=40950
    wire.monitor(bytes,E)
    wire.monitor(bytes,W)
    callbacks[E](b'first')
    wire.save(STOP,message(),'S.rx')
    wire.save('/json_route_map',message(),'S.rx')
    wire.save('/clock',NS(header=NS(timestamp=41.95)),'S.tx',b'clock','sample/msg/Clock')
    wire.save(HEALTH,NS(health='OK',issues=[NS(active=True,severity=2)]),'S.rx',b'fault','health')
    callbacks[W](b'last')
    packet=wire.drain()
    assert '_wait_monitor' not in vars(wire) and '_terminal_order' not in vars(wire)
    assert packet['wire'][STOP][0]['sdk_ms']==40950
    assert packet['wire']['/json_route_map'][0]['clock']=='unverified'
    assert [x['sequence'] for x in packet['safety_events']]==[2,5]
    # 普通路径序列化失败仍在分配全局序号之前。
    with pytest.raises(AttributeError):
        wire.save('/invalid',NS(),'S.tx')
    assert wire.sequence==6
    return packet,wire.drain()


def test_non_terminal_recording_matches_4259():
    assert ordinary(False)==ordinary(True)


class Group:
    active=None
    def beginning_execution(self,sub):
        if self.active is not None:
            return False
        self.active=sub
        return True

    def ending_execution(self,sub):
        assert self.active is sub
        self.active=None


class Handle(nullcontext):
    def __init__(self,topic):
        super().__init__()
        self.topic=topic

    def take_message(self,cls,raw):
        assert cls is bytes and raw
        return self.topic.encode(),dict(source_timestamp=2,received_timestamp=3)


def setup_pair():
    ns=load()
    node=NS(subscriptions=[],get_publishers_info_by_topic=lambda name:[])
    wire=ns['Wire'](node,1000)
    wire.sdk_ms=41000
    obs=ns['_WaitObserver'](wire,context=None)
    obs._group=Group()
    obs.get_nodes=lambda:[node]
    def register(cls,topic,callback,qos):
        sub=NS(topic_name=topic,msg_type=cls,raw=True,callback=callback,handle=Handle(topic),
               callback_group=obs._group,_executor_event=False)
        node.subscriptions.append(sub)
        obs._pair.append(sub)
    obs.subscribe=register
    for k in (E,W):
        wire.monitor(bytes,k)
    obs.bind_terminal()
    obs.begin(wire.sdk_ms,'post')
    return ns,wire,obs,obs._terminal


def test_busy_and_pending_rejected_without_consuming_other_tasks():
    _,wire,obs,order=setup_pair()
    sub=obs._pair[0]
    other=NS(callback_group=Group(),_executor_event=False)
    class Task:
        def done(self):
            return False
        def cancelled(self):
            return False
    task=Task()
    info=NS(source_entity=other)
    obs._pending_tasks[task]=info
    order._available()
    assert not task.done() and list(obs._pending_tasks)==[task]
    info.source_entity=sub
    with pytest.raises(RuntimeError,match='未完成'):
        order._available()
    obs._pending_tasks.clear()
    sub._executor_event=True
    with pytest.raises(RuntimeError,match='独占'):
        order._available()
    sub._executor_event=False
    obs._handed_off=True
    assert not obs.can_execute(sub) and obs.can_execute(other)
    with pytest.raises(RuntimeError,match='主执行器'):
        obs._take_subscription(sub)
    assert obs._group.beginning_execution(obs._pair[1])
    with pytest.raises(RuntimeError,match='占用'):
        order._receive(sub)
    obs._group.ending_execution(obs._pair[1])
    assert not wire.rows and wire.sequence==0


@pytest.mark.parametrize('late',[False,True])
def test_ordinary_serialization_overlaps_real_listener_compression(late):
    ns,wire,obs,order=setup_pair()
    go,blocked,resume=threading.Event(),threading.Event(),threading.Event()
    order.guard=NS(trigger=lambda:None,destroy=lambda:None)
    clock=ns['time'].monotonic_ns

    def serialize(msg):
        # 普通安全事件先占用序号 1，尚未完成序列化时监听可以接收 E 和 W。
        assert wire.sequence==1 and not order.lock.locked()
        go.set()
        assert blocked.wait(2)
        return msg.binary

    def compress(raw,level):
        assert level==1 and not order.lock.locked()
        if raw==W.encode():
            # W 已取号，尚未完成压缩时让主线程写入另外两个安全事件。
            blocked.set()
            assert resume.wait(2)
        return zlib.compress(raw,level)

    ns['serialize_message']=serialize
    ns['zlib'].compress=compress
    def listener():
        try:
            assert go.wait(2)
            with pytest.raises(RuntimeError,match='错配'):
                order.reserve(STOP)
            obs._begin_round(0.)
            order.rounds=1
            order.first_wait_ns=clock()
            order.first_wait_return_ns=clock()
            for sub in obs._pair:
                order._receive(sub)
        except BaseException as exc:
            order.failure=exc
            blocked.set()

    order.thread=threading.Thread(target=listener,daemon=True)
    order.thread.start()
    try:
        order.start()
        with pytest.raises(RuntimeError,match='错配'):
            order.reserve(E)
        wire.save(STOP,message(),'S.rx')
        if order.failure:
            raise order.failure
        assert wire.sequence==3 and not wire.rows.get(W)
        wire.save(HEALTH,NS(health='FAULT'),'S.monitor',b'health','test/msg/Health')
        wire.save(TRACKER,NS(data='{"fault":true}'),'S.rx',b'status','test/msg/Status')
        with pytest.raises(RuntimeError,match='未交还'):
            wire.drain()
        early_cut=clock()
    finally:
        resume.set()
        go.set()
        order.thread.join(2)
    assert not order.thread.is_alive() and obs._group.active is None
    if order.failure:
        raise order.failure
    if late:
        with pytest.raises(RuntimeError,match='跨过原截止'):
            obs.finish_terminal(early_cut)
        with pytest.raises(RuntimeError,match='未交还'):
            wire.drain()
        assert wire.sequence==5 and wire.rows[W][0]['q26_observer']['callback_end_ns']>early_cut
        return
    cut=clock()
    receipt=obs.finish_terminal(cut)
    assert receipt['sequences']==[2,3] and receipt['sequence_after']==5
    packet=wire.drain()
    events=packet['safety_events']
    assert [(e['sequence'],e['reason']) for e in events]==[
        (1,'emergency_stop'),(4,'severe'),(5,'tracker_fault')]
    topics=[STOP,E,W,HEALTH,TRACKER]
    rows=[packet['wire'][k][0] for k in topics]
    assert [r['sequence'] for r in rows]==[1,2,3,4,5]
    assert packet['wire_status']['last_sequence']==5
    assert [zlib.decompress(base64.b64decode(r['cdr_zlib'])) for r in rows]==[
        message().binary,E.encode(),W.encode(),b'health',b'status']
    assert all(a['monotonic_ns']<b['monotonic_ns'] for a,b in zip(rows,rows[1:]))
    for topic,row in zip(topics,rows):
        assert ('q26_observer' in row)==(topic in (E,W))
        if topic in (E,W):
            q=row['q26_observer']
            assert q['take_mono_ns']<=row['monotonic_ns']<q['callback_end_ns']<cut
    assert not wire.drain()['wire']
