"""只用内存。抽取 Wire 原实现，避免导入 ROS、启动节点或读正式录制。"""
import ast
import base64
from copy import deepcopy
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest
import zlib

if __package__:
    from .verify_schedule import E, W, verify, verify_listener
else:
    from verify_schedule import E, W, verify, verify_listener


def _load_wire():
    path = Path(__file__).resolve().parents[5]/'S/adapter/recording.py'
    node, = [n for n in ast.parse(path.read_text()).body if isinstance(n, ast.ClassDef) and n.name == 'Wire']
    scope = dict(base64=base64, zlib=zlib, time=SimpleNamespace(monotonic_ns=lambda: clock.now))
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), scope)
    return scope['Wire']


Wire = _load_wire()
clock = SimpleNamespace()
OTHER = '/test/other'
WRITER = 'monitor_probe_source'
FRAME = 182250
WALL = 1_798_200_000_000_000_000
ARGS = dict(stamp=2000, previous_stamp=1000, before_sequence=30, frame_ms=FRAME,
            writer_name=WRITER, expected_topics=[E, W])


def _raw(topic, ms=40950):
    head = b'\x00\x01\x00\x00'
    if topic == W:
        sec, rem = divmod(ms+1000, 1000)
        return head+struct.pack('<iII4xddd', sec, rem*10**6, 1, 5000., 0., 5000.)
    return head+struct.pack('<hxx', 4)


def mixed(names=(E, W), *, pre=0, same=True):
    wire = Wire(None, 1000)
    wire.watched.update((E, W))
    wire.since.update({E: 0., W: 0.})
    wire.sequence = 30
    wire.sdk_ms = FRAME-50
    clock.now = 1020
    wire.save(OTHER, None, 'S.rx', _raw(OTHER), 'std_msgs/msg/Int16')
    for i, topic in enumerate(names):
        phase = 'pre' if i < pre else 'post'
        wire.sdk_ms = FRAME-50 if i < pre else FRAME
        start = 1100 if same else 1100+150*i
        take = 1120+150*i
        cls = 'std_msgs/msg/Int16' if topic == E else 'geometry_msgs/msg/PointStamped'
        gid = ('ab' if topic == E else 'cd')*16+'00'*8
        if phase == 'post':
            # 主线程可在观察线程取出消息后、Wire 入口之前登记自己的记录。
            clock.now = take+1
            wire.save(OTHER, None, 'S.tx', _raw(OTHER), 'std_msgs/msg/Int16')
        clock.now = take+8
        wire.save(topic, None, 'S.monitor', _raw(topic), cls)
        row = wire.rows[topic][-1]
        meta = row['q26_observer'] = dict(
            source_timestamp_ns=WALL+10*i, received_timestamp_ns=WALL+100+10*i,
            publication_sequence_number=None, take_mono_ns=take, take_wall_ns=WALL+take+2,
            round=1 if same else i+1, phase=phase, timeout_ns=0, round_started_ns=start,
            round_wall_ns=WALL+start+2, round_clock_end_ns=start+4, sim_ms=FRAME,
            publishers_at_callback=[['/', WRITER, cls, gid]])
        if phase == 'post':
            meta.update(wire_end_ns=take+9, graph_end_ns=take+10, callback_end_ns=take+12)
    wire.sdk_ms = FRAME
    clock.now = 1900
    wire.save(OTHER, None, 'S.rx', _raw(OTHER), 'std_msgs/msg/Int16')
    return wire.drain()


def check(packet, **kwargs):
    return verify(packet, **{**ARGS, **kwargs})


def meta(packet, topic, idx=0):
    return packet['wire'][topic][idx]['q26_observer']


class VerifySchedule(unittest.TestCase):
    def test_separate_listener_handoff_and_original_cut(self):
        verdict = check(mixed(pre=1, same=False))
        listener = dict(ms=FRAME, start_ns=1200, first_wait_ns=1256, first_wait_return_ns=1260,
                        cut_ns=2000, returned_ns=2010,
                        round_before=1, rounds=2, sequence_before=32, sequence_after=35, sequences=[34])
        summary = verify_listener(verdict, listener)
        self.assertEqual(summary['post_sequences'], [34])
        self.assertEqual(summary['observed_rounds'], 1)
        for key, bad in (('ms', FRAME-50), ('start_ns', 1128), ('start_ns', 1251),
                         ('first_wait_ns', 1253), ('first_wait_ns', 1271), ('cut_ns', 2001),
                         ('first_wait_return_ns', 1256), ('first_wait_return_ns', 1270),
                         ('first_wait_return_ns', 2000),
                         ('returned_ns', 2000), ('round_before', 2), ('rounds', 0),
                         ('sequence_before', 31), ('sequence_before', 33), ('sequence_after', 34),
                         ('sequences', []), ('sequences', [32, 34]), ('sequences', [34, 34])):
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                verify_listener(verdict, {**listener, key: bad})
        # 同一等待轮可取到两路，空转轮不代表 P1 周期。
        verdict = check(mixed())
        together = dict(ms=FRAME, start_ns=1050, first_wait_ns=1106, first_wait_return_ns=1110,
                        cut_ns=2000, returned_ns=2010,
                        round_before=0, rounds=1, sequence_before=31, sequence_after=36, sequences=[33, 35])
        self.assertEqual(verify_listener(verdict, together)['observed_rounds'], 1)
        self.assertTrue(verify_listener(verdict, together)['first_round_observed'])
        late = mixed()
        for topic in (E, W):
            meta(late, topic)['timeout_ns'] = 1
        with self.assertRaises(ValueError):
            verify_listener(check(late), together)

    def test_first_wait_returns_empty_and_later_callbacks_or_all_empty(self):
        listener = dict(ms=FRAME, start_ns=1050, first_wait_ns=1060, first_wait_return_ns=1065,
                        cut_ns=2000, returned_ns=2010, round_before=0, rounds=4,
                        sequence_before=31, sequence_after=36, sequences=[33, 35])
        for timeout in (0, 700_000, 2_000_000):
            packet = mixed()
            for topic in (E, W):
                meta(packet, topic).update(round=3, timeout_ns=timeout)
            verdict = check(packet)
            summary = verify_listener(verdict, listener)
            self.assertFalse(summary['first_round_observed'])
            self.assertEqual(summary['rounds_with_callbacks'], [3])
            self.assertEqual(summary['first_wait_return_ns'], 1065)
            with self.assertRaises(ValueError):
                verify_listener(verdict, {**listener, 'first_wait_return_ns': 1100})
        packet = mixed([], same=False)
        verdict = check(packet, expected_topics=[])
        empty = {**listener, 'sequence_after': 32, 'sequences': []}
        self.assertEqual(verify_listener(verdict, empty)['observed_rounds'], 0)
        for bad in (1060, 2000, 2001):
            with self.assertRaises(ValueError):
                verify_listener(verdict, {**empty, 'first_wait_return_ns': bad})
        del empty['first_wait_return_ns']
        with self.assertRaises(ValueError):
            verify_listener(verdict, empty)

    def test_mixed_actual_wire_and_separate_clocks(self):
        packet = mixed()
        # 两路传输顺序可颠倒，实际 take 和回调次序仍须 E→W。
        meta(packet, E)['received_timestamp_ns'] = WALL+900
        original = deepcopy(packet)
        verdict = check(packet)
        self.assertTrue(verdict['ok'])
        self.assertEqual(verdict['sequence_range'], [31, 36])
        self.assertEqual([r['sequence'] for r in verdict['events']], [33, 35])
        self.assertEqual(verdict['received_reverse'], [[33, 35]])
        self.assertFalse(verdict['message_gid_verified'])
        self.assertEqual(packet, original)

    def test_sparse_empty_and_pre_post(self):
        for names, pre in (([], 0), ([E], 0), ([W], 0), ([W, E], 1), ([E, W], 2)):
            with self.subTest(names=names, pre=pre):
                packet = mixed(names, pre=pre, same=False)
                self.assertTrue(check(packet, expected_topics=names)['ok'])
        packet = mixed()
        meta(packet, E)['received_timestamp_ns'] = 0
        meta(packet, W)['received_timestamp_ns'] = None
        verdict = check(packet, expected_topics=['E', 'W'])
        self.assertEqual([r['received'] for r in verdict['events']], [0, None])
        self.assertTrue(all(r['pub'] is None for r in verdict['events']))

    def test_original_global_order_even_for_unrelated_callbacks(self):
        for index, key, bad in ((0, 'monotonic_ns', 1000), (1, 'monotonic_ns', 1128),
                                (-1, 'monotonic_ns', 2000), (0, 'sequence', 30),
                                (1, 'sequence', 33), (-1, 'sequence', 37),
                                (-1, 'observed_sdk_ms', FRAME-50), (0, 'q26_observer', {})):
            with self.subTest(index=index, key=key, bad=bad), self.assertRaises(ValueError):
                packet = mixed()
                packet['wire'][OTHER][index][key] = bad
                check(packet)
        for mode in ('reverse', 'delete', 'status', 'registration'):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                packet = mixed()
                if mode == 'reverse':
                    packet['wire'][OTHER].reverse()
                if mode == 'delete':
                    del packet['wire'][OTHER][1]
                if mode == 'status':
                    packet['wire_status']['last_sequence'] += 1
                if mode == 'registration':
                    packet['wire_status']['watched'].remove(W)
                check(packet)

    def test_late_missing_reordered_and_same_count_replacement(self):
        for names, expected in (([E], [E, W]), ([W, E], [E, W]), ([E, W], []),
                                ([E, E, W, W], [E, W, E, W])):
            with self.subTest(names=names), self.assertRaises(ValueError):
                check(mixed(names, same=False), expected_topics=expected)
        expected = [E, W]*2
        packet = mixed(expected, same=False)
        self.assertTrue(check(packet, expected_topics=expected)['ok'])
        meta(packet, E, 1)['source_timestamp_ns'] = meta(packet, E)['source_timestamp_ns']
        with self.assertRaises(ValueError):
            check(packet, expected_topics=expected)
        packet = mixed(expected, same=False)
        meta(packet, W)['publication_sequence_number'] = 8
        meta(packet, W, 1)['publication_sequence_number'] = 10
        with self.assertRaises(ValueError):
            check(packet, expected_topics=expected)

    def test_clock_boundaries_and_shared_round(self):
        for key, bad in (('callback_end_ns', 1278), ('callback_end_ns', 2000),
                         ('callback_end_ns', None), ('take_mono_ns', 1279), ('phase', 'pre'),
                         ('sim_ms', FRAME-50), ('round', 0), ('round', 2), ('round', True),
                         ('timeout_ns', 2_000_001), ('round_started_ns', 1000),
                         ('round_wall_ns', WALL+1103), ('round_clock_end_ns', 1105),
                         ('take_wall_ns', WALL+1300), ('source_timestamp_ns', 0),
                         ('source_timestamp_ns', None), ('source_timestamp_ns', WALL-1),
                         ('received_timestamp_ns', WALL), ('received_timestamp_ns', WALL+1300)):
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                packet = mixed()
                meta(packet, W)[key] = bad
                check(packet)
        packet = mixed()
        del meta(packet, E)['callback_end_ns']
        with self.assertRaises(ValueError):
            check(packet)
        packet = mixed()
        meta(packet, E)['callback_end_ns'] = 1270
        with self.assertRaises(ValueError):
            check(packet)
        packet = mixed()
        # 两次 take 与轮始区间 [-2,2] 各自相交，二者没有共同偏移。
        meta(packet, E)['take_wall_ns'] = WALL+1120-1
        meta(packet, W)['take_wall_ns'] = WALL+1270+9
        with self.assertRaises(ValueError):
            check(packet)

    def test_only_terminal_post_has_all_three_strict_completion_times(self):
        fields = ('wire_end_ns', 'graph_end_ns', 'callback_end_ns')
        packet = mixed(pre=1, same=False)
        verdict = check(packet)
        self.assertIsNone(verdict['events'][0]['done'])
        self.assertEqual(verdict['events'][1]['done'], 1282)
        # 中间时刻用于验真，保留原有的 events 投影和外层复算接口。
        self.assertFalse(set(fields) & verdict['events'][1].keys())
        changed = deepcopy(packet)
        meta(changed, W)['graph_end_ns'] += 1
        self.assertEqual(check(changed), verdict)
        for key in fields:
            with self.subTest(pre=key), self.assertRaises(ValueError):
                changed = deepcopy(packet)
                meta(changed, E)[key] = None
                check(changed)
            with self.subTest(missing=key), self.assertRaises(ValueError):
                changed = deepcopy(packet)
                del meta(changed, W)[key]
                check(changed)
        # W 的 Wire 入口为 1278，真实写完、图查询结束、回调返回依次为 1279、1280、1282。
        for key, bad in (('wire_end_ns', 1278), ('wire_end_ns', 1280), ('wire_end_ns', 1281),
                         ('wire_end_ns', 1279.), ('graph_end_ns', 1279), ('graph_end_ns', 1278),
                         ('graph_end_ns', 1282), ('graph_end_ns', 1283), ('graph_end_ns', 1280.),
                         ('callback_end_ns', 1280), ('callback_end_ns', 1279),
                         ('callback_end_ns', 2000), ('callback_end_ns', 2001)):
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                changed = deepcopy(packet)
                meta(changed, W)[key] = bad
                check(changed)

    def test_raw_origin_and_endpoints(self):
        for key, value in (('source', 'S.rx'), ('clock', 'simulation'), ('ros_ns', 1),
                           ('cdr_zlib', '!!!!'), ('type', 'std_msgs/msg/Int16'),
                           ('cdr_zlib', base64.b64encode(zlib.compress(_raw(W, FRAME+50))).decode())):
            with self.subTest(key=key), self.assertRaises(ValueError):
                packet = mixed()
                packet['wire'][W][0][key] = value
                check(packet)
        for i, bad in ((0, '/other'), (1, '_NODE_NAME_UNKNOWN_'), (1, 'move_base'),
                       (2, 'std_msgs/msg/Int16'), (3, 'ab'*16+'00'*8), (3, '00'*24), (3, 'f'*46)):
            with self.subTest(index=i, bad=bad), self.assertRaises(ValueError):
                packet = mixed()
                meta(packet, W)['publishers_at_callback'][0][i] = bad
                check(packet)
        names = [E, W]*2
        for count in (0, 1, 2):
            packet = mixed(names, same=False)
            graph = meta(packet, W, 1)['publishers_at_callback']
            graph[0][3] = 'ff'*24
            graph *= count
            with self.subTest(count=count), self.assertRaises(ValueError):
                check(packet, expected_topics=names)


if __name__ == '__main__':
    unittest.main()
