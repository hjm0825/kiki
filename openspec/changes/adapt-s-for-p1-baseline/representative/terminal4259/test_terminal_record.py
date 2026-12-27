"""单车接口的内存替身。按需产生帧，测试不会打开录制、ROS 或数据库。"""
import base64
from contextlib import nullcontext
from copy import deepcopy
import struct
import unittest
from unittest.mock import MagicMock, Mock, patch
import zlib

if __package__:
    from . import terminal_record as tr
else:
    import terminal_record as tr


E, W = tr.E, tr.W
START = 50
LAST = START+180000
FLOOR = LAST//50
PREV = FLOOR*1000
WALL = 1_798_200_000_000_000_000
EXPECTED = [E, W, E, W]


def _monitor(topic, seq, ns, start, rnd, pre=False):
    kind = 'geometry_msgs/msg/PointStamped' if topic == W else 'std_msgs/msg/Int16'
    body = struct.pack('<iII4xddd', 41, 950000000, 1, 5000., 0., 5000.) if topic == W else struct.pack('<hxx', 4)
    gid = ('ab' if topic == E else 'cd')*16+'00'*8
    q = dict(source_timestamp_ns=WALL+seq, received_timestamp_ns=WALL+seq+20,
             publication_sequence_number=None, take_mono_ns=ns-8, take_wall_ns=WALL+ns-6,
             round=rnd, phase='pre' if pre else 'post', timeout_ns=0, round_started_ns=start,
             round_wall_ns=WALL+start+2, round_clock_end_ns=start+4, sim_ms=LAST,
             publishers_at_callback=[['/', 'move_base', kind, gid]])
    if not pre:
        q.update(wire_end_ns=ns+1, graph_end_ns=ns+2, callback_end_ns=ns+3)
    return dict(source='S.monitor', sequence=seq, monotonic_ns=ns, observed_sdk_ms=LAST-50 if pre else LAST,
                type=kind, clock_origin_ms=1000, clock='raw_only', sdk_ms=None, ros_ns=None, q26_observer=q,
                cdr_zlib=base64.b64encode(zlib.compress(b'\x00\x01\x00\x00'+body)).decode())


def _frame(ms):
    n = ms//50+1
    status = dict(last_sequence=n, watched=[E, W], unsupported={}, monitor_since_ms={E: 0., W: 0.})
    f = dict(sim_ms=ms, sdk_ms=ms, task_start_ms=START if ms >= START else None, monotonic_ns=n*1000,
             representative_business=dict(cid=tr.CID, ms=ms), arrived=False, failed=None, wire_status=status)
    if ms == LAST-50:
        # 上一步的 E 在末帧的 pre 才收到相应的 W。前缀的控制内容由外层逐车另核。
        f['wire'] = {E: [dict(sequence=n, monotonic_ns=n*1000-20)]}
    return f


def _last(silent=False):
    f = _frame(LAST)
    f.update(world=dict(token='abc'), planning_log_read=dict(offset=999, transferred=999))
    before = FLOOR+(1 if silent else 2)
    after = before if silent else FLOOR+5
    f['wire_status']['last_sequence'] = after
    wire = f['wire'] = {tr.APPLIED: [dict(sequence=before, monotonic_ns=PREV+200,
                                         observed_sdk_ms=LAST, source='S.tx')]}
    if not silent:
        wire[W] = [_monitor(W, FLOOR+1, PREV+140, PREV+100, 3, True),
                   _monitor(W, FLOOR+5, PREV+320, PREV+250, 4)]
        wire[E] = [_monitor(E, FLOOR+4, PREV+298, PREV+250, 4)]
        wire['/mixed'] = [dict(sequence=FLOOR+3, monotonic_ns=PREV+293, observed_sdk_ms=LAST)]
    f[tr.HANDOFF] = dict(ms=LAST, start_ns=PREV+240, first_wait_ns=PREV+256, first_wait_return_ns=PREV+260,
                         cut_ns=PREV+1000, returned_ns=PREV+1100, rounds=2, round_before=3,
                         sequence_before=before, sequence_after=after,
                         sequences=[] if silent else [FLOOR+4, FLOOR+5])
    return f


class Run:
    schema, run_id, status, locked, sdk_error = 2, 'abc', 'complete', True, None

    def __init__(self, *, last=LAST, silent=False):
        self.manifest = dict(schema=2, run_id='abc', status='complete', mode='formal', recording='locked',
                             events_complete=True, step_ms=50, frame_count=last//50+1, last_ms=last,
                             campaign=dict(cid=tr.CID), formal=dict(condition_sha256=tr.CID, observation_ms=180000))
        self.final = _last(silent) if last == LAST else dict(_frame(last), arrived=True)
        self.selected = 0
        self.reread = []
        self.corrupt = None

    def execute(self, sql):
        end = self.manifest['last_ms']
        if sql == 'SELECT t,block FROM frames ORDER BY t':
            return ((t, t//50+1) for t in range(0, end+1, 50))
        if sql != 'SELECT t,block FROM frames ORDER BY t DESC LIMIT 2':
            raise AssertionError(sql)
        return Mock(fetchall=lambda: [(end, end//50+1), (end-50, end//50)])

    def _sample(self, db, t, ref, only):
        if db is not self or ref != t//50+1:
            raise AssertionError('读错车或块')
        f = deepcopy(self.final) if t == self.manifest['last_ms'] else _frame(t)
        if only == tr.KEYS:
            self.selected += 1
            f['wire'] = tr._monitors(f)
            f.pop('world', None)
        else:
            self.reread.append((t, only))
            if t == self.corrupt:
                return None, {'motion': 'damage'}
            if only == {'motion'}:
                f.pop('wire', None)
        return f, {}


class DatabaseGuard(unittest.TestCase):
    def test_no_open_with_side_files_and_only_immutable_read_otherwise(self):
        run = MagicMock()
        db = run.path.__truediv__.return_value
        db.is_file.return_value = True
        db.resolve.return_value = db
        db.name = 'history.db'
        db.as_uri.return_value = 'file:///synthetic/history.db'
        with patch.object(tr.sqlite3, 'connect') as connect:
            for suffix in ('-journal', '-wal', '-shm'):
                db.with_name.side_effect = lambda name: Mock(exists=lambda: name == db.name+suffix)
                with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                    tr._database(run)
            connect.assert_not_called()
            db.with_name.side_effect = lambda name: Mock(exists=lambda: False)
            with tr._database(run):
                pass
            connect.assert_called_once_with('file:///synthetic/history.db?mode=ro&immutable=1', uri=True)
            connect.return_value.close.assert_called_once_with()


class TerminalChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prefix = tr.TerminalRecord(START, new_monitor=True)
        for t in range(0, LAST, 50):
            cls.prefix.observe(_frame(t))

    def setUp(self):
        db = patch.object(tr, '_database', side_effect=lambda run: nullcontext(run))
        self.db = db.start()
        self.addCleanup(db.stop)

    def scan(self, run):
        checker = deepcopy(self.prefix)
        checker.observe(run.final)
        return checker

    def test_integrated_and_standalone_reread_only_last_frame_in_full(self):
        run = Run()
        expected = tr.expected_from_cycles([(4, 0), (4, 1)])
        self.assertEqual(expected, EXPECTED)
        facts = tr.review_terminal(run, START, expected, new_monitor=True)
        self.assertEqual(run.selected, FLOOR+1)
        self.assertEqual(run.reread, [(LAST-50, {'motion'}), (LAST, None)])
        self.assertEqual(facts['monitor_prefix'], 1)
        self.assertEqual(facts['expected_tail'], [W, E, W])
        self.assertEqual(facts['listener']['post_sequences'], [FLOOR+4, FLOOR+5])
        self.assertFalse(facts['message_gid_verified'])
        run = Run()
        self.assertEqual(self.scan(run).review(run, EXPECTED), facts)
        self.assertEqual(run.selected, 0)
        self.assertEqual(run.reread, [(LAST-50, {'motion'}), (LAST, None)])

    def test_empty_last_step_still_needs_window_and_logged_total(self):
        run = Run(silent=True)
        check = self.scan(run)
        facts = check.review(run, [E])
        self.assertEqual(facts['listener']['observed_rounds'], 0)
        self.assertEqual(facts['expected_tail'], [])
        with self.assertRaises(ValueError):
            check.review(run, [E, W])
        del run.final[tr.HANDOFF]
        with self.assertRaises(ValueError):
            self.scan(run)

    def test_no_version_inference_or_early_receipt(self):
        for version in (1, None, 'new'):
            with self.assertRaises(ValueError):
                tr.TerminalRecord(START, new_monitor=version)
        for version in (False, True):
            run = Run(last=100)
            self.assertFalse(tr.review_terminal(run, START, [], new_monitor=version)['applicable'])
            run.final['arrived'] = False
            with self.assertRaises(ValueError):
                tr.review_terminal(run, START, [], new_monitor=version)
            run.final.update(failed='ended', wait_terminal_listener={})
            with self.assertRaises(ValueError):
                tr.review_terminal(run, START, [], new_monitor=version)
        old = Run(silent=True)
        del old.final[tr.HANDOFF]
        self.assertFalse(tr.review_terminal(old, START, [], new_monitor=False)['applicable'])
        self.assertFalse(old.reread)
        old.final[tr.HANDOFF] = {}
        with self.assertRaises(ValueError):
            tr.review_terminal(old, START, [], new_monitor=False)

    def test_reject_incomplete_iteration_wrong_period_and_spurious_completion(self):
        run = Run()
        with self.assertRaises(ValueError):
            self.prefix.review(run, EXPECTED)
        for bad in (dict(sim_ms=50), dict(task_start_ms=0), dict(wait_terminal_drain={}),
                    {tr.HANDOFF: {}}, dict(wire={E: [dict(sequence=1, monotonic_ns=1,
                    q26_observer=dict(phase='post', callback_end_ns=2))]})):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tr.TerminalRecord(START, new_monitor=True).observe({**_frame(0), **bad})
        for expected in ([W, E, E, W], [E, E, W, W], [E, W], [], None):
            with self.subTest(expected=expected), self.assertRaises(ValueError):
                self.scan(run).review(run, expected)
        self.db.assert_not_called()
        self.assertEqual(tr.expected_from_cycles([(0, None), (4, 0)]), [E, E, W])
        for bad in ((4, None), (0, 0), (4, False)):
            with self.assertRaises(ValueError):
                tr.expected_from_cycles([bad])

    def test_only_new_terminal_post_can_carry_completion_times(self):
        for key in ('wire_end_ns', 'graph_end_ns', 'callback_end_ns'):
            # 常规帧、历史实装、末步 pre 均不得留下交接字段，即便字段值为空。
            for version in (False, True):
                with self.subTest(version=version, ordinary=key), self.assertRaises(ValueError):
                    f = _frame(0)
                    f['wire'] = {E: [dict(sequence=1, monotonic_ns=1, q26_observer={'phase':'post', key:None})]}
                    tr.TerminalRecord(START, new_monitor=version).observe(f)
            with self.subTest(pre=key), self.assertRaises(ValueError):
                run = Run()
                run.final['wire'][W][0]['q26_observer'][key] = PREV+150
                self.scan(run)
            with self.subTest(missing=key), self.assertRaises(ValueError):
                run = Run()
                del run.final['wire'][W][1]['q26_observer'][key]
                self.scan(run)
        for key in ('wire_end_ns', 'graph_end_ns'):
            with self.subTest(wrong_time=key), self.assertRaises(ValueError):
                run = Run()
                run.final['wire'][E][0]['q26_observer'][key] = PREV+298
                self.scan(run).review(run, EXPECTED)
        # 登记时三时刻都在，二读时只改中间时刻也须被原件绑定发现。
        run = Run()
        q = run.final['wire'][E][0]['q26_observer']
        q['callback_end_ns'] += 2
        check = self.scan(run)
        q['graph_end_ns'] += 1
        with self.assertRaisesRegex(ValueError, '二读'):
            check.review(run, EXPECTED)

    def test_changed_readback_or_gap(self):
        for what in ('receipt', 'token', 'log', 'monitor', 'sequence', 'motion', 'full'):
            with self.subTest(what=what), self.assertRaises(ValueError):
                run = Run()
                check = self.scan(run)
                f = run.final
                if what == 'receipt':
                    f[tr.HANDOFF]['returned_ns'] += 1
                if what == 'token':
                    f['world']['token'] = 'other'
                if what == 'log':
                    f['planning_log_read']['offset'] += 1
                if what == 'monitor':
                    f['wire'][W][0]['q26_observer']['take_wall_ns'] += 1
                if what == 'sequence':
                    f['wire']['/mixed'][0]['sequence'] -= 1
                if what in ('motion', 'full'):
                    run.corrupt = LAST-50 if what == 'motion' else LAST
                check.review(run, EXPECTED)

    def test_readback_cannot_replace_original_stamp_or_forge_identity(self):
        for what in ('missing', 'cut', 'overlap', 'applied', 'not_closed', 'version', 'id', 'count'):
            with self.subTest(what=what), self.assertRaises(ValueError):
                run = Run()
                f = run.final
                if what == 'missing':
                    del f[tr.HANDOFF]
                if what == 'cut':
                    f[tr.HANDOFF]['cut_ns'] += 1
                if what == 'overlap':
                    f['wire'][W][-1]['q26_observer']['callback_end_ns'] = f['monotonic_ns']
                if what == 'applied':
                    del f['wire'][tr.APPLIED]
                if what == 'not_closed':
                    run.status = 'recording'
                if what == 'version':
                    run.manifest['formal']['condition_sha256'] = 'other'
                if what == 'id':
                    run.manifest['run_id'] = 'other'
                if what == 'count':
                    run.manifest['frame_count'] -= 1
                self.scan(run).review(run, EXPECTED)


if __name__ == '__main__':
    unittest.main()
