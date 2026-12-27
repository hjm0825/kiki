"""隔离检查末帧异常退出。以同一调用栈模拟交错，不启动线程、ROS 或原生进程。"""
import ast
import base64
import builtins
import itertools
import json
from pathlib import Path
import struct
import threading
from types import SimpleNamespace as NS
import unittest
import zlib


ADAPTER = Path(__file__).resolve().parents[5] / 'S/adapter'
E, W = '/nav_error_code', '/obstime_count'
RAW = bytes.fromhex('0001000004000000')


def load(name, classes):
    path = ADAPTER / name
    body = [v for v in ast.parse(path.read_text()).body
            if isinstance(v, ast.ClassDef) and v.name in classes]
    for v in body:
        if classes[v.name]:
            v.body = [f for f in v.body if isinstance(f, ast.FunctionDef) and f.name in classes[v.name]]
    return compile(ast.Module(body=body, type_ignores=[]), str(path), 'exec')


RUNTIME = load('tad_ros_runtime.py', {'_WaitTerminal': None, '_WaitObserver': None,
                                      'TadRosRuntime': {'close'}})
WIRE = load('recording.py', {'Wire': {'__init__', 'save', 'drain'}})


def post_dispatch():
    """直接执行 step 中从交接条件到第一次 post 收取的原始语句。"""
    path = ADAPTER / 'tad_ros_runtime.py'
    runtime, = [c for c in ast.parse(path.read_text()).body
                if isinstance(c, ast.ClassDef) and c.name == 'TadRosRuntime']
    step, = [m for m in runtime.body if isinstance(m, ast.FunctionDef) and m.name == 'step']
    start, = [i for i, n in enumerate(step.body)
              if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == 'terminal']
    end = next(i for i, n in enumerate(step.body) if i > start and ast.unparse(n) == 'self._drain_ready()')
    return compile(ast.Module(body=step.body[start:end+1], type_ignores=[]), str(path), 'exec')


POST = post_dispatch()


class Handle:
    def __init__(self, pointer):
        self.pointer = pointer
        self.depth = 0
        self.entries = self.takes = 0

    def __enter__(self):
        self.entries += 1
        self.depth += 1
        return self

    def __exit__(self, *args):
        self.depth -= 1

    def take_message(self, cls, raw):
        if self.depth < 1 or not raw or self.pointer not in (E, W):
            raise AssertionError('无效取数')
        self.takes += 1
        payload = RAW if self.pointer == E else RAW[:4]+struct.pack('<iII4xddd', 183, 200000000, 1, 5000., 0., 5000.)
        return payload, dict(source_timestamp=800, received_timestamp=900)


class Executor:
    def __init__(self, *, context):
        self.context = context
        self._tasks_lock = threading.Lock()
        self._pending_tasks = {}

    def can_execute(self, sub):
        return not sub._executor_event

    def get_nodes(self):
        return [self._wire.node]

    async def _execute_subscription(self, sub, raw):
        sub.callback(raw)


class ListenerCleanup(unittest.TestCase):
    def setUp(self):
        self.events = events = []
        self.now = itertools.count(1000).__next__
        self.trigger_error = self.blocked = False
        self.wait_ops = []
        self.on_activation = self.on_join = self.on_wait = self.alloc_error = None
        self.current = None
        case = self

        class Thread:
            ident = None
            live = False

            def __init__(self, *, target, name, daemon):
                self.target = target
                case.assertTrue(daemon)

            def start(self):
                self.ident, self.live = 1, True

            def is_alive(self):
                return self.live

            def join(self, timeout=None):
                case.assertIsNotNone(timeout)
                case.assertTrue(0 < timeout < 20)
                events.append('join')
                if case.on_join:
                    hook, case.on_join = case.on_join, None
                    hook()
                if not case.blocked:
                    self.live = False

        class Guard:
            def __init__(self, callback, group, *, context):
                case.assertIsNone(callback)
                self.handle = Handle('private')
                case.guard = self

            def trigger(self):
                events.append('trigger')
                if case.trigger_error:
                    raise OSError('guard fault')

            def destroy(self):
                case.assertFalse(case.term.thread.is_alive())
                case.assertEqual(self.handle.depth, 0)
                events.append('destroy')

        class Watch:
            def __init__(self, *args):
                case.assertEqual(args, (2, 1, 0, 0, 0, 0, case.context.handle))
                case.assertIs(case.current, case.term.thread)
                case.assertGreater(case.context.handle.depth, 0)
                case.wait_ops.append('create')
                if case.alloc_error:
                    raise case.alloc_error

            def clear_entities(self):
                case.wait_ops.append('clear')
                self.handles = []

            def add_subscription(self, handle):
                case.wait_ops.append(handle.pointer)
                self.handles.append(handle.pointer)

            def add_guard_condition(self, handle):
                case.wait_ops.append('guard')
                case.assertIs(handle, case.guard.handle)

            def wait(self, timeout):
                case.wait_ops.append('wait')
                case.assertEqual(self.handles, [E, W])
                case.assertEqual(timeout, 0)
                case.assertNotIn('wait', events)
                events.append('wait')
                if case.on_wait:
                    case.on_wait()

            def get_ready_entities(self, kind):
                case.assertEqual(kind, 'subscription')
                case.wait_ops.append('ready')
                return [E]

        bindings = {
            'threading': NS(Lock=threading.Lock, Event=threading.Event, Thread=Thread,
                            current_thread=lambda: self.current),
            'rclpy.guard_condition': NS(GuardCondition=Guard),
            'rclpy.impl.implementation_singleton': NS(rclpy_implementation=NS(WaitSet=Watch)),
        }

        def imports(name, *args):
            if name in bindings:
                return bindings[name]
            if name.startswith('rclpy'):
                raise AssertionError(name)
            return builtins.__import__(name, *args)

        scope = dict(__builtins__=dict(vars(builtins), __import__=imports),
                     SingleThreadedExecutor=Executor, json=json, base64=base64, zlib=zlib,
                     time=NS(monotonic_ns=self.now, time_ns=self.now, monotonic=lambda: 1.),
                     signal=NS(SIGINT='INT', SIGTERM='TERM', SIGKILL='KILL'),
                     os=NS(killpg=lambda pid, sig: events.append((pid, sig))),
                     subprocess=NS(TimeoutExpired=TimeoutError))
        exec(WIRE, scope)
        exec(RUNTIME, scope)
        self.context = NS(handle=Handle('ctx'), ok=lambda: True,
                          shutdown=lambda: events.append('ctx'))
        self.node = NS(destroy_node=lambda: events.append('node'),
                       get_publishers_info_by_topic=lambda topic: [])
        self.wire = scope['Wire'](self.node, 1000)
        self.wire.sdk_ms = 182250
        obs = self.obs = scope['_WaitObserver'](self.wire, context=self.context)
        obs._group = NS(beginning_execution=lambda sub: events.append('enter') is None,
                        ending_execution=lambda sub: events.append('exit'))
        obs._pair = self.node.subscriptions = [
            NS(topic_name=t, callback_group=obs._group, raw=True, _executor_event=False,
               handle=Handle(t), msg_type=bytes, callback=self.save) for t in (E, W)]
        obs._pair[1].callback = lambda raw: self.wire.save(W, None, 'S.monitor', raw,
                                                          'geometry_msgs/msg/PointStamped')
        obs.bind_terminal()
        self.term = obs._terminal
        self.term.activate.wait = self.activation
        obs.begin(self.wire.sdk_ms, 'post')
        obs.prepare_terminal()
        self.runtime = rt = scope['TadRosRuntime']()
        rt._wait_observer, rt.node, rt.ctx = obs, self.node, self.context
        rt.executor = NS(shutdown=lambda: events.append('executor'))
        rt.children = [NS(pid=71, wait=lambda timeout: events.append('child_wait'))]
        rt.traffic_log = rt.weather_log = None
        rt.log = NS(close=lambda: events.append('log'))
        rt.lock = NS(close=lambda: events.append('lock'))

    def save(self, raw):
        self.wire.save(E, None, 'S.monitor', raw, 'std_msgs/msg/Int16')

    def activation(self):
        self.wait_ops.append('activation')
        if self.on_activation:
            # 模拟工作线程阻塞在 activate.wait() 时，主线程尚未结束 pre。
            self.current = None
            try:
                self.on_activation()
            finally:
                self.current = self.term.thread
        self.assertTrue(self.term.activate.is_set(), '未通知，不允许直接进入等待集')
        return True

    def run_listener(self):
        self.current = self.term.thread
        self.current.target()
        self.current.live = False
        self.current = None
        for handle in (self.context.handle, self.guard.handle, *(s.handle for s in self.obs._pair)):
            self.assertEqual(handle.depth, 0)

    def run_fault(self):
        self.obs.start_terminal()
        self.run_listener()
        self.assertEqual(self.events.count('enter'), 1)
        self.assertEqual(self.events.count('exit'), 1)

    def one_callback(self):
        self.obs.start_terminal()
        self.obs._begin_round(0.)
        self.term.rounds = 1
        self.term.first_wait_ns = self.now()
        self.term.first_wait_return_ns = self.now()
        self.current = self.term.thread
        self.term._receive(self.obs._pair[0])
        self.current = None
        return self.term.accepted[0]

    def assert_blocked(self):
        before = self.wire.rows
        with self.assertRaises(RuntimeError):
            self.wire.drain()
        self.assertIs(self.wire.rows, before)

    def assert_rejected(self, stamp):
        with self.assertRaises(RuntimeError) as raised:
            self.obs.finish_terminal(stamp)
        msg = str(raised.exception)
        self.assertIn(str(stamp), msg)
        self.assertIn(E, msg)
        self.assertIn(self.wire.rows[E][0]['cdr_zlib'], msg)
        self.assert_blocked()
        self.assertFalse(self.obs._handed_off)
        self.assertEqual(self.events[-3:], ['trigger', 'join', 'destroy'])
        self.runtime.close()
        self.assertEqual(self.events.count('destroy'), 1)
        self.assertEqual(self.events[-5:], ['executor', 'node', 'ctx', 'log', 'lock'])

    def test_callback_error_is_not_a_valid_empty_round(self):
        def callback(raw):
            self.save(raw)
            raise ValueError('callback fault')
        self.obs._pair[0].callback = callback
        self.run_fault()
        self.assertEqual(str(self.term.failure), 'callback fault')
        self.assertFalse(self.term.accepted)
        self.assert_rejected(self.now())

    def test_take_exception_returns_group_without_fabricating_a_callback(self):
        def take(cls, raw):
            raise ValueError('take fault')
        self.obs._pair[0].handle.take_message = take
        self.run_fault()
        self.assertEqual(str(self.term.failure), 'take fault')
        with self.assertRaises(RuntimeError):
            self.obs.finish_terminal(self.now())
        self.assertFalse(self.wire.rows)
        self.assertEqual(self.wire.sequence, 0)
        self.assert_blocked()
        self.runtime.close()
        self.assertEqual(self.events.count('destroy'), 1)

    def test_graph_fault_leaves_partial_take_evidence(self):
        def graph(topic):
            raise ValueError('graph fault')
        self.node.get_publishers_info_by_topic = graph
        self.run_fault()
        self.assertEqual(str(self.term.failure), 'graph fault')
        self.assert_rejected(self.now())
        meta = self.wire.rows[E][0]['q26_observer']
        self.assertEqual(meta['source_timestamp_ns'], 800)
        self.assertGreater(meta['wire_end_ns'], self.wire.rows[E][0]['monotonic_ns'])
        self.assertNotIn('publishers_at_callback', meta)
        self.assertNotIn('graph_end_ns', meta)
        self.assertNotIn('callback_end_ns', meta)

    def test_every_callback_uses_fresh_public_graph_query(self):
        queried = []
        def graph(topic):
            queried.append((topic, self.now()))
            return [NS(node_namespace='/', node_name='move_base', topic_type='std_msgs/msg/Int16',
                       endpoint_gid=bytes([len(queried)])*24)]
        self.node.get_publishers_info_by_topic = graph
        a = self.one_callback()
        self.obs._begin_round(.002)
        self.term.rounds += 1
        self.current = self.term.thread
        self.term._receive(self.obs._pair[0])
        self.current = None
        self.assertEqual([name for name, _ in queried], [E, E])
        self.assertIs(a, self.term.accepted[0])
        for n, (row, (_, stamp)) in enumerate(zip(self.term.accepted, queried), 1):
            q = row['q26_observer']
            self.assertTrue(q['wire_end_ns'] < stamp < q['graph_end_ns'])
            self.assertEqual(q['publishers_at_callback'],
                             [['/', 'move_base', 'std_msgs/msg/Int16', bytes([n]).hex()*24]])
        self.assertEqual(self.obs.finish_terminal(self.now())['sequences'], [1, 2])
        self.runtime.close()

    def test_graph_still_running_preserves_live_handles_and_stops_children(self):
        def graph(topic):
            # 模拟另一个线程在查询未返回时封时、尝试回收并关闭实例。
            self.blocked = True
            stamp = self.now()
            with self.assertRaises(RuntimeError) as failed:
                self.obs.finish_terminal(stamp)
            self.assertIn(str(stamp), str(failed.exception))
            self.assertNotIn('cdr_zlib', str(failed.exception))
            self.assert_blocked()
            with self.assertRaises(RuntimeError):
                self.runtime.close()
            self.assertEqual([x for x in self.events if isinstance(x, tuple)],
                             [(71, 'INT'), (71, 'TERM'), (71, 'KILL')])
            self.assertFalse({'destroy', 'executor', 'node', 'ctx'} & set(self.events))
            self.assertTrue(self.term.thread.is_alive())
            self.assertIs(self.term.guard, self.guard)
            self.assertGreater(self.guard.handle.depth, 0)
            self.assertTrue(self.obs._handed_off)
            self.blocked = False
            return []
        self.node.get_publishers_info_by_topic = graph
        self.run_fault()
        self.assertIsNone(self.term.failure)
        self.runtime.close()
        self.assertEqual(self.events.count('destroy'), 1)
        self.assertEqual(self.events[-5:], ['executor', 'node', 'ctx', 'log', 'lock'])
        self.assert_blocked()

    def test_trigger_error_after_receive_blocks_drain(self):
        self.one_callback()
        self.trigger_error = True
        self.assert_rejected(self.now())

    def test_trigger_error_before_handoff_preserves_cleanup(self):
        self.trigger_error = True
        with self.assertRaisesRegex(OSError, 'guard fault'):
            self.runtime.close()
        self.assertEqual(self.events[:3], ['trigger', 'join', 'destroy'])
        self.assertIn((71, 'INT'), self.events)
        self.assertEqual(self.events[-5:], ['executor', 'node', 'ctx', 'log', 'lock'])
        self.assertNotIn('wait', self.events)

    def test_close_prepared_listener_without_start_or_wait(self):
        self.on_join = self.run_listener
        self.runtime.close()
        self.assertIsNone(self.term.failure)
        self.assertEqual(self.wait_ops, ['create', 'activation'])
        self.assertEqual([s.handle.entries for s in self.obs._pair], [0, 0])
        self.assertEqual(self.guard.handle.entries, 0)
        self.assertTrue(self.term.activate.is_set())
        self.assertFalse(self.term.thread.is_alive())
        self.assertNotIn('wait', self.events)
        self.assertEqual(self.events[:3], ['trigger', 'join', 'destroy'])
        self.assertFalse(self.wire.drain()['wire'])

    def test_preallocated_empty_set_leaves_both_pre_callbacks_with_main(self):
        obs, wire = self.obs, self.wire
        stop_after_take = ValueError('post callback fault')

        def main_pre():
            self.assertEqual(self.wait_ops, ['create', 'activation'])
            self.assertEqual([s.handle.entries for s in obs._pair], [0, 0])
            self.assertEqual(self.guard.handle.entries, 0)
            self.assertEqual((obs._round, self.term.rounds), (0, 0))
            self.assertFalse(self.term.activate.is_set())
            self.assertFalse(obs._handed_off)
            wire.sdk_ms = 182200
            obs.begin(182250, 'pre')
            obs._begin_round(.005)
            for sub in obs._pair:
                self.assertTrue(obs.can_execute(sub))
                pair = obs._take_subscription(sub)
                with self.assertRaises(StopIteration):
                    obs._execute_subscription(sub, pair).send(None)
                row, = wire.rows[sub.topic_name]
                q = row['q26_observer']
                self.assertEqual((q['round'], q['phase'], q['sim_ms'], row['observed_sdk_ms']),
                                 (1, 'pre', 182250, 182200))
                self.assertNotIn('wire_end_ns', q)
                self.assertNotIn('graph_end_ns', q)
            self.assertEqual([s.handle.takes for s in obs._pair], [1, 1])
            self.assertEqual(self.wait_ops, ['create', 'activation'])
            wire.sdk_ms = 182250
            obs.begin(182250, 'post')
            obs.start_terminal()
            # 第一条 post 数据触发可识别故障，检查出错前的两条 pre 没有再被消费。
            def fault(raw):
                raise stop_after_take
            obs._pair[0].callback = fault

        self.on_activation = main_pre
        self.run_listener()
        self.assertIs(self.term.failure, stop_after_take, repr(self.term.failure))
        self.assertEqual((self.term.before, self.term.initial_round, obs._round), (2, 1, 2))
        self.assertEqual(self.wait_ops, ['create', 'activation', 'clear', E, W, 'guard', 'wait', 'ready'])
        self.assertEqual([s.handle.takes for s in obs._pair], [2, 1])
        self.assertEqual([wire.rows[t][0]['sequence'] for t in (E, W)], [1, 2])
        self.assert_rejected(self.now())

    def _reprepare(self):
        # 离开 setUp 的正常准备，改用没有持有任何外部实体的新监听对象。
        self.term.stop()
        self.events.clear()
        thread, guard = type(self.term.thread), type(self.guard)
        self.term = self.obs._terminal = type(self.term)(self.obs)
        return thread, guard

    def _assert_setup_failure(self, kind, method, failure, expected):
        from unittest.mock import patch
        with patch.object(kind, method, side_effect=failure):
            with self.assertRaises(type(failure)) as raised:
                try:
                    self.obs.prepare_terminal()
                finally:
                    self.runtime.close()
        self.assertIs(raised.exception, failure)
        self.assertIsNone(self.term.guard)
        self.assertFalse(self.obs._handed_off)
        self.assertFalse(self.wait_ops)
        self.assertEqual(self.events.count('destroy'), expected)
        self.assertNotIn('join', self.events)
        self.assertIn((71, 'INT'), self.events)
        self.assertEqual(self.events[-5:], ['executor', 'node', 'ctx', 'log', 'lock'])

    def test_thread_constructor_failure_does_not_acquire_guard(self):
        thread, _ = self._reprepare()
        self._assert_setup_failure(thread, '__init__', MemoryError('thread allocation'), 0)
        self.assertIsNone(self.term.thread)

    def test_guard_failure_never_starts_worker(self):
        _, guard = self._reprepare()
        self._assert_setup_failure(guard, '__init__', OSError('guard allocation'), 0)
        self.assertTrue(self.term.thread is None or self.term.thread.ident is None)

    def test_thread_start_failure_still_frees_guard(self):
        thread, _ = self._reprepare()
        self._assert_setup_failure(thread, 'start', RuntimeError('thread start'), 1)
        self.assertIsNone(self.term.thread.ident)

    def test_preallocation_failure_preserves_cause_and_does_not_claim_topics(self):
        self.alloc_error = MemoryError('WaitSet allocation failed')
        self.run_listener()
        self.assertEqual(self.wait_ops, ['create'])
        self.assertIs(self.term.failure, self.alloc_error)
        with self.assertRaises(RuntimeError) as failure:
            self.obs.start_terminal()
        self.assertIs(failure.exception.__cause__, self.alloc_error)
        self.assertFalse(self.obs._handed_off)
        self.assertFalse(self.term.activate.is_set())
        self.assertTrue(all(self.obs.can_execute(s) for s in self.obs._pair))
        self.assertEqual([s.handle.entries for s in self.obs._pair], [0, 0])
        self.assertIsNone(self.term.start_ns)
        self.runtime.close()
        self.assertEqual(self.events.count('destroy'), 1)

    def test_awakened_after_cut_does_not_wait_or_take(self):
        self.obs.start_terminal()
        self.on_join = self.run_listener
        stamp = self.now()
        with self.assertRaises(RuntimeError) as failed:
            self.obs.finish_terminal(stamp)
        self.assertIn(str(stamp), str(failed.exception))
        self.assertIsNone(self.term.failure)
        self.assertEqual(self.wait_ops, ['create', 'activation'])
        self.assertEqual([s.handle.entries for s in self.obs._pair], [0, 0])
        self.assertEqual(self.guard.handle.entries, 0)
        self.assertEqual((self.obs._round, self.term.rounds, self.wire.sequence), (0, 0, 0))
        self.assertIsNone(self.term.first_wait_ns)
        self.assert_blocked()
        self.runtime.close()
        self.assertEqual(self.events.count('destroy'), 1)

    def test_wait_return_after_cut_never_consumes_ready_entity(self):
        def cut_in_wait():
            self.blocked = True
            with self.assertRaises(RuntimeError):
                self.obs.finish_terminal(self.now())
            self.blocked = False
        self.on_wait = cut_in_wait
        self.obs.start_terminal()
        self.run_listener()
        self.assertIsNone(self.term.failure)
        self.assertTrue(self.term.first_wait_ns < self.term.cut < self.term.first_wait_return_ns)
        self.assertEqual(self.wait_ops, ['create', 'activation', 'clear', E, W, 'guard', 'wait'])
        self.assertEqual([sub.handle.takes for sub in self.obs._pair], [0, 0])
        self.assert_blocked()
        self.runtime.close()
        self.assertEqual(self.events.count('destroy'), 1)

    def test_post_handoff_requires_existing_goal_and_no_lp_restart(self):
        calls = []
        rt = self.runtime
        rt._spin = lambda seconds, *, terminal=False: calls.append((seconds, terminal))
        rt._drain_ready = lambda: calls.append('drain')

        def dispatch(start, goal, restart, obs):
            calls.clear()
            rt.task_start_ms, rt.goal_future, rt.lp_restart = start, goal, restart
            exec(POST, dict(self=rt, sim_ms=182250, observer=obs))
            return calls

        for goal, restart in ((None, None), (object(), object())):
            with self.assertRaises(RuntimeError):
                dispatch(2250, goal, restart, self.obs)
            self.assertEqual(calls, [])
        ordinary = [(.002, False), 'drain']
        self.assertEqual(dispatch(None, None, None, self.obs), ordinary)
        self.assertEqual(dispatch(2300, None, None, self.obs), ordinary)
        self.assertEqual(dispatch(2250, None, object(), None), ordinary)
        self.assertEqual(dispatch(2250, object(), None, self.obs), [(.002, True), 'drain'])
        self.runtime.close()

    def test_unfinished_group_event_rejects_handoff_before_activation(self):
        event = NS(callback_group=self.obs._group)
        class Pending:
            def done(self):
                return False

            def cancelled(self):
                return False
        self.obs._pending_tasks[Pending()] = NS(source_entity=event)
        with self.assertRaises(RuntimeError):
            self.obs.start_terminal()
        self.assertFalse(self.term.activate.is_set())
        self.assertFalse(self.obs._handed_off)
        self.runtime.close()
        self.assertEqual(self.events.count('destroy'), 1)

    def test_only_private_group_leaves_main_wait_set(self):
        sub = self.obs._pair[0]
        event = NS(callback_group=self.obs._group, _executor_event=False)
        ordinary = NS(callback_group=object(), _executor_event=False)
        self.assertTrue(self.obs.can_execute(sub) and self.obs.can_execute(event))
        self.obs.start_terminal()
        self.assertFalse(self.obs.can_execute(sub))
        self.assertFalse(self.obs.can_execute(event))
        self.assertTrue(self.obs.can_execute(ordinary))
        with self.assertRaises(RuntimeError):
            self.obs._take_subscription(sub)
        self.assertFalse(self.wire.rows)
        self.runtime.close()
        self.assert_blocked()

    def test_no_wait_return_before_deadline_stays_unverified(self):
        self.obs.start_terminal()
        self.obs._begin_round(0.)
        self.term.rounds = 1
        self.term.first_wait_ns = self.now()
        stamp = self.term.first_wait_return_ns = self.now()
        with self.assertRaises(RuntimeError):
            self.obs.finish_terminal(stamp)
        self.assert_blocked()
        self.runtime.close()
        self.assertEqual(self.events.count('destroy'), 1)

    def test_crossing_deadline_keeps_original_row(self):
        row = self.one_callback()
        stamp = row['q26_observer']['callback_end_ns']
        self.assertLess(row['monotonic_ns'], stamp)
        self.assert_rejected(stamp)

    def test_wire_and_graph_must_complete_in_order(self):
        row = self.one_callback()
        q = row['q26_observer']
        stamp = self.now()
        order = [q['take_mono_ns'], row['monotonic_ns'], q['wire_end_ns'],
                 q['graph_end_ns'], q['callback_end_ns'], stamp]
        self.assertTrue(all(a < b for a, b in zip(order, order[1:])))
        for key, value in (('wire_end_ns', row['monotonic_ns']),
                           ('graph_end_ns', q['wire_end_ns']),
                           ('graph_end_ns', q['callback_end_ns'])):
            with self.subTest(key=key, value=value):
                saved = q[key]
                q[key] = value
                with self.assertRaises(RuntimeError):
                    self.term._receipt(stamp)
                q[key] = saved
        self.assertEqual(self.obs.finish_terminal(stamp)['cut_ns'], stamp)
        self.runtime.close()

    def test_only_successful_join_and_receipt_release_recording(self):
        row = self.one_callback()
        self.assert_blocked()
        stamp = self.now()
        receipt = self.obs.finish_terminal(stamp)
        self.assertEqual(receipt['cut_ns'], stamp)
        self.assertEqual(receipt['sequences'], [row['sequence']])
        self.assertEqual(self.wire.drain()['wire'][E], [row])
        self.runtime.close()
        self.assertEqual(self.events.count('destroy'), 1)


if __name__ == '__main__':
    unittest.main()
