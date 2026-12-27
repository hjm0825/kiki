"""Run the actual terminal step and wire methods with a fake zero-time ROS executor."""
import ast
import base64
import io
import itertools
import math
from pathlib import Path
import re
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import zlib

HERE = Path(__file__).resolve().parent
ADAPTER = next(d / 'S' / 'adapter' for d in (HERE, *HERE.parents)
               if (d / 'S' / 'adapter' / 'recording.py').is_file())
SOURCE = HERE / 'tad_ros_runtime.py'
if not SOURCE.is_file():
    SOURCE = ADAPTER / SOURCE.name


def load_methods(file, cls, names, ns):
    tree = ast.parse(file.read_text())
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
    node.body = [n for n in node.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in node.body} == set(names)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(file), 'exec'), ns)
    return ns[cls]


class DeadlineDrain(unittest.TestCase):
    def fixture(self, log=b'[move_base-3] I...\n', rows=(), delta=180000, start=2300,
                clause='Q26.1', formal=True, failed='', arrived=False, error=None,
                second_rows=(), during=b''):
        now = NS(monotonic=lambda: 1000., monotonic_ns=itertools.count(1000000).__next__)
        ns = dict(time=now, math=math, re=re, base64=base64, zlib=zlib,
                  TimeoutException=TimeoutError, _CLOCK_ORIGIN_MS=1000, _stamp=lambda ms: ms,
                  Clock=NS, Header=NS, AppliedControl=NS,
                  log_tail=NS(receipt=lambda stream: dict(offset=stream.tell())))
        wire = load_methods(ADAPTER / 'recording.py', 'Wire',
                            ('__init__', 'save', 'drain', 'monitor', 'discover'), ns)(None, 1000)
        runtime = load_methods(SOURCE, 'TadRosRuntime',
                               ('step', '_drain_ready', '_traffic_checks', '_terminal_wait_checks'), ns)
        s = runtime()
        self.ms = (start or 0) + delta
        self.events, self.sent, self.pending, self.replies = [], [], [], []
        s.sim_ms, s.task_start_ms, s.frame = self.ms - 50, start, 3646
        s.formal_logs, s.failed, s.arrived = formal, failed, arrived
        s.representative = NS(clause=clause, switch=False) if clause else None
        s.traffic_log, s.last_traffic_check = io.BytesIO(log), None
        s.state, s.task, s.epoch = NS(x=1., y=1., yaw=0., speed=0.), 'job', 5
        s.wire, s.outputs, s.processes_verified = wire, NS(sample=self.snapshot), True
        s.gate = NS(output=lambda **kw: NS(source_sequence=88, throttle=0., brake=1., steer=0.,
                                           accepted=True, reason='applied'))
        s.lease = NS(stamp=1., wall=1000., _only_wall_expired=lambda *a: False,
                     confirming_renewal=False, valid=lambda *a: True)
        s.previous_control_stamp_ms = self.ms - 50
        s.goal_handle, s.stage_received = NS(accepted=True), True
        s.children, s.history, s.replies, s.route_samples, s.vehicle_states = [], [], [], [], []
        s.perception_subscribers, s.perception_sample = [], None
        s.owner = NS(step=lambda *a, **k: dict(entities=[], ego_contacts=[]),
                     permits=NS(receive=self.receive))
        s.sensor, s.tuning = NS(apply=None), NS(step=lambda *a: None)
        s._navigation, s._signal, s._truth = lambda *a: [], None, lambda *a: None
        s._traffic = lambda *a: (1., [], [])
        s._advance = lambda cmd, dt: (self.events.append(('advance', dt)) or (0., 0., 0.))
        s._representative_inputs = lambda extra: extra.update(representative_business={})
        s._send = lambda topic, msg: self.sent.append((topic, msg))
        s._spin = lambda duration: self.events.append(('spin', duration))
        s._task_tick = lambda stamp: self.events.append(('tick', stamp))
        s.lp_restart = s.wall_start = s.control_loss = s.display_wire = s.legacy = None
        s.pilot_inputs = s.weather = s.algorithm_failure = s.observation = None
        s.last_vehicle_state = s.nav_request = s.cancel_future = s.result_future = None
        s.tracker, s.plan, s.collision = dict(reason='prior'), None, False
        wire.sequence = 100
        checks = s._traffic_checks

        def read():
            self.events.append('read')
            actual = checks()
            self.pending.extend(rows if self.events.count('read')==1 else second_rows)
            return actual

        def ready(*, timeout_sec):
            self.assertEqual(timeout_sec, 0.)
            self.events.append('poll')
            if not self.pending:
                raise TimeoutError
            topic = self.pending.pop(0)

            def handler():
                self.events.append(topic)
                wire.save(topic, NS(), 'S.monitor', b'same bytes', 'test/msg/Test')
                s.previous_control_stamp_ms = s.sim_ms
                s.plan, s.tracker = dict(plan_ms=s.sim_ms, target_speed=0.), dict(reason='new')
                s.replies.append(topic)
                s.last_vehicle_state = dict(observed_ms=s.sim_ms)
                s.vehicle_states.append(s.last_vehicle_state)
                # During first-round callbacks other publishers can append complete lines.
                pos = s.traffic_log.tell()
                s.traffic_log.seek(0, io.SEEK_END)
                s.traffic_log.write(during)
                s.traffic_log.seek(pos)

            handler.exception = lambda: error
            return handler, None, None

        s.executor = NS(wait_for_ready_callbacks=ready)
        s._traffic_checks = read
        return s

    def snapshot(self, s, cmd, steer):
        self.events.append('outputs')
        return dict(tracker=s.tracker, sequence=cmd.source_sequence)

    def receive(self, rows, stage):
        self.assertEqual(stage, 'after')
        self.events.append('permits')
        self.replies.extend(rows)

    def test_same_frame_whole_records_only(self):
        log = b'[INFO] [move_base]: wait for 1.25 seconds to go\n'
        topics = ['/nav_error_code', '/obstime_count', '/obstime_count']
        s = self.fixture(log + b'partial', topics)
        f = s.step(self.ms, [])
        self.assertEqual(self.events, [('spin', .001), 'poll', ('advance', .05), ('spin', .002),
                                      'poll', ('tick', self.ms+1000), 'read',
                                      'poll', topics[0], 'poll', topics[1], 'poll', topics[2],
                                      'poll', 'read', 'poll', 'outputs', 'permits'])
        self.assertEqual([name for name, _ in self.sent], ['/clock', '/sim/applied_control'])
        self.assertEqual(self.sent[0][1].clock, self.ms+1000)
        self.assertEqual(len(s.history), 1)
        self.assertEqual(s.frame, 3647)
        self.assertEqual(f['control']['source_ms'], self.ms-50)
        self.assertEqual(f['control']['sequence'], 88)
        self.assertEqual(f['outputs']['sequence'], 88)
        self.assertEqual(f['outputs']['tracker']['reason'], 'new')
        self.assertEqual(f['tracker_reason'], 'new')
        self.assertEqual(f['plan_ms'], self.ms)
        self.assertEqual(self.replies, topics)
        self.assertEqual(len(f['navigation']['states']), len(topics))
        self.assertEqual(f['navigation']['checks'][0]['duration_ms'], 1250)
        self.assertEqual(f['navigation']['checks'][0]['read_ms'], self.ms)
        self.assertEqual(f['planning_log_read']['offset'], len(log))
        d = f['wait_terminal_drain']
        self.assertEqual((d['offset_before'], d['offset_after']), (0, len(log)))
        self.assertEqual(d['ms'], d['dispatch_ms'] + 180000)
        self.assertEqual((d['sequence_before'], d['sequence_after']), (100, 103))
        self.assertEqual(d['second']['sequence_before'], 103)
        self.assertIs(d['result_unrecorded'],False)
        self.assertEqual(f['wire_status']['last_sequence'], d['sequence_after'])
        records = [row for topic in f['wire'].values() for row in topic]
        self.assertEqual([r['sequence'] for r in records], [101, 102, 103])
        self.assertTrue(all(d['start_ns'] < r['monotonic_ns'] < d['end_ns'] < f['monotonic_ns']
                            and r['observed_sdk_ms'] == self.ms for r in records))

    def test_frozen_clock_monitors_precede_dynamic_discovery_only_on_first_step(self):
        from representative_freeze import CID
        number=type('Int16',(),{'__module__':'std_msgs.msg._int16'})
        point=type('PointStamped',(),{'__module__':'geometry_msgs.msg._point_stamped'})
        for clause,formal in [('Q26.8',True),('Q26.8',False),('Q26.1',True),('Q27.8',True)]:
            with self.subTest(clause=clause,formal=formal):
                s=self.fixture(clause=clause,delta=0,start=0,formal=formal)
                s.representative.cid=CID
                s.sim_ms,s.frame,s.pub=None,0,{}
                recorded=[]
                ns=type(s).step.__globals__
                ns.update(PointStamped=point,QoSProfile=NS)
                names=[('/obstime_count',['geometry_msgs/msg/PointStamped']),
                       ('/nav_error_code',['std_msgs/msg/Int16'])]
                def discovery():
                    recorded.append('discovery')
                    return names if clause=='Q26.8' and formal else []
                s.wire.node=NS(get_topic_names_and_types=discovery)
                s.node=NS(get_subscriptions_info_by_topic=lambda topic:[])
                s.wire._observe=lambda cls,k,typ,profiles:recorded.append((k,typ))
                with patch.dict(sys.modules,{'std_msgs.msg':NS(Int16=number)}):
                    first=s.step(0.,[])
                    s.step(50.,[])
                if clause=='Q26.8' and formal:
                    self.assertEqual(recorded,[('/nav_error_code','std_msgs/msg/Int16'),
                                               ('/obstime_count','geometry_msgs/msg/PointStamped'),'discovery'])
                    self.assertEqual(first['wire_status']['monitor_since_ms'],
                                     {'/nav_error_code':0.,'/obstime_count':0.})
                    s.wire.discover({})
                    self.assertEqual(len(recorded),4)
                    self.assertEqual(first['wire'],{})
                else:
                    self.assertEqual(recorded,['discovery'])
                self.assertNotIn('wait_terminal_drain',first)

    def test_frozen_monitor_cannot_change_identity_or_start_late(self):
        from representative_freeze import CID
        for cid,ms in [('different',0.),(CID,50.)]:
            s=self.fixture(clause='Q26.8',delta=0,start=0)
            s.representative.cid=cid
            s.sim_ms,s.frame=None,0
            with patch.dict(sys.modules,{'std_msgs.msg':NS(Int16=object)}):
                with self.assertRaisesRegex(RuntimeError,'暂停观测'):
                    s.step(ms,[])
            self.assertFalse(s.wire.watched)

    def test_second_ready_snapshot_even_without_a_traffic_line(self):
        s = self.fixture(b'ignored\n', ['/nav_error_code'], start=0)
        f = s.step(self.ms, [])
        self.assertEqual(f['navigation']['checks'], [])
        self.assertEqual(f['planning_log_read']['offset'], 8)
        self.assertEqual(self.events.count('read'), 2)
        self.assertEqual(f['wait_terminal_drain']['sequence_after'], 101)

    def test_later_snapshot_has_its_own_read_and_does_not_poll_until_complete(self):
        log=b'ignored\n'
        added=b'[INFO] [move_base]: traffic allow run\n'
        topics=['/nav_error_code','/obstime_count']
        s=self.fixture(log,['/vehicle/state'],during=added,second_rows=topics)
        f=s.step(self.ms,[])
        d=f['wait_terminal_drain']
        second=d['second']
        self.assertEqual(self.events.count('read'),2)
        self.assertEqual(self.events.count('poll'),7)
        self.assertEqual([x for x in self.events if isinstance(x,tuple) and x[0]=='spin'],
                         [('spin',.001),('spin',.002)])
        self.assertEqual(self.replies,['/vehicle/state',*topics])
        self.assertEqual([r['kind'] for r in f['navigation']['checks']],['allow'])
        self.assertEqual(second['offset_before'],len(log))
        self.assertEqual(d['offset_after'],len(log)+len(added))
        self.assertEqual(d['offset_after'],f['planning_log_read']['offset'])
        self.assertEqual(len(s.traffic_log.getvalue()),len(log)+3*len(added))
        self.assertEqual((d['sequence_before'],second['sequence_before'],d['sequence_after']),(100,101,103))
        stamps=[f['wire'][name][0]['monotonic_ns'] for name in self.replies]
        self.assertTrue(d['start_ns']<stamps[0]<second['first_end_ns']<second['start_ns']
                        <stamps[1]<stamps[2]<d['end_ns']<f['monotonic_ns'])
        self.assertEqual(len(s.history),1)
        self.assertEqual([name for name,_ in self.sent],['/clock','/sim/applied_control'])

    def test_same_step_result_after_tick_is_visible_without_advancing_task_twice(self):
        for recorded in (False,True):
            with self.subTest(recorded=recorded):
                s=self.fixture(rows=['/vehicle/state'],second_rows=['/obstime_count'])
                s.result_future=NS(done=lambda:'/obstime_count' in self.events)
                if recorded:
                    s.recorded_result=s.result_future
                f=s.step(self.ms,[])
                self.assertIs(f['wait_terminal_drain']['result_unrecorded'],not recorded)
                self.assertEqual(self.events.count(('tick',self.ms+1000)),1)
                self.assertEqual(len(s.history),1)
                self.assertNotIn('/move_base_action/result',f['wire'])

    def test_no_inferred_wait_on_missing_pair_or_incomplete_line(self):
        s=self.fixture(b'ignored\n',['/vehicle/state'],during=b'half',second_rows=['/nav_error_code'])
        f=s.step(self.ms,[])
        self.assertEqual(self.events.count('read'),2)
        self.assertEqual(f['planning_log_read']['offset'],8)
        self.assertEqual(f['wait_terminal_drain']['sequence_after'],102)
        self.assertNotIn('/obstime_count',f['wire'])

    def test_no_ready_message_no_synthetic_receipt(self):
        s = self.fixture()
        f = s.step(self.ms, [])
        d = f['wait_terminal_drain']
        self.assertEqual(d['sequence_before'], d['sequence_after'])
        self.assertIsNone(d['second'])
        self.assertEqual(self.events.count('read'),1)
        self.assertEqual(f['wire'], {})
        self.assertEqual(self.events.count('poll'), 3)

    def test_unrelated_paths_keep_existing_order(self):
        for kw in (dict(formal=False), dict(start=None), dict(clause=None), dict(clause='Q26.2'),
                   dict(clause='Q27.10'), dict(delta=179950), dict(delta=180050),
                   dict(arrived=True), dict(failed='rejected')):
            with self.subTest(**kw):
                s = self.fixture(rows=['/obstime_count'], **kw)
                f = s.step(self.ms, [])
                self.assertNotIn('wait_terminal_drain', f)
                self.assertEqual(self.events.count('poll'), 2)
                self.assertEqual(self.events[-3:], ['outputs', 'permits', 'read'])
                self.assertEqual(self.pending, ['/obstime_count'])
                self.assertEqual(f['wire'], {})

    def test_callback_failure_propagates(self):
        s = self.fixture(rows=['/obstime_count'], error=ValueError('callback'))
        with self.assertRaisesRegex(ValueError, 'callback'):
            s.step(self.ms, [])
        self.assertNotIn('outputs', self.events)

    def test_missing_evidence_fails(self):
        for name in ('wire', 'traffic_log', 'owner'):
            with self.subTest(name=name):
                s = self.fixture()
                setattr(s, name, None)
                with self.assertRaisesRegex(RuntimeError, '正式等待末帧'):
                    s.step(self.ms, [])


if __name__ == '__main__':
    unittest.main()
