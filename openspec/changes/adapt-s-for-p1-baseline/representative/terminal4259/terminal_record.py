"""正式 Q26.8 关段后的末帧复查。只读录制，不签发、不补写。

由外层核对原票、冻结实现和派发身份，明确传入 new_monitor。逐帧读取原 motion
和两条 wire 时传给 TerminalRecord.observe。整车日志已独立切窗并核实后调用
review(run, expected_from_cycles(cycles))。本模块不能代替整车的发布区间核验。
"""
from contextlib import closing
import hashlib
from heapq import merge
from itertools import zip_longest
import json
import sqlite3

if __package__:
    from .verify_schedule import COMPLETION, E, W, verify, verify_listener
else:
    from verify_schedule import COMPLETION, E, W, verify, verify_listener


CID = 'b8364b1720ec4b54d745724cc128b6f1939fb068bf24a5260e66ad78eba2a881'
HANDOFF = 'wait_terminal_listener'
APPLIED = '/sim/applied_control'
KEYS = {'motion', 'wire:'+E, 'wire:'+W}


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def expected_from_cycles(cycles):
    """只取 log_window 已读、完整、同线程周期的 E/W。等待下标 0 也有 W。"""
    topics = []
    for code, index in cycles:
        _check(type(code) is int and (index is None or type(index) is int and index >= 0)
               and (code == 4) == (index is not None), '控制日志错误码与等待分支矛盾')
        topics.append(E)
        if index is not None:
            topics.append(W)
    return topics


def _database(run):
    db = run.path/'history.db'
    _check(db.is_file() and db.resolve() == db and not any(
        db.with_name(db.name+s).exists() for s in ('-journal', '-wal', '-shm')), '录制索引未关闭或路径异常')
    return closing(sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1', uri=True))


def _frozen(run):
    m = run.manifest
    _check(run.status == m['status'] == 'complete' and run.schema == m['schema'] == 2
           and run.run_id == m['run_id'] and run.locked and not run.sdk_error
           and m['recording'] == 'locked' and m['mode'] == 'formal' and m['events_complete'] is True
           and type(m['frame_count']) is int and m['frame_count'] > 0
           and m['step_ms'] == 50 and m['formal']['observation_ms'] == 180000
           and m['campaign']['cid'] == m['formal']['condition_sha256'] == CID,
           '仅复查已关闭、锁定、完整的 Q26.8 正式录制')


def _sample(run, db, t, block, keys):
    frame, gaps = run._sample(db, t, block, keys)
    _check(not gaps and frame and frame['sim_ms'] == frame['sdk_ms'] == t,
           f'录制 {t} ms 存在通道损坏、缺帧或步号错误')
    return frame


def _motion(frame):
    biz = frame['representative_business']
    return (frame['sim_ms'], frame['sdk_ms'], frame['task_start_ms'], frame['monotonic_ns'],
            frame['wire_status']['last_sequence'], biz['cid'], biz['ms'], frame['arrived'], frame['failed'])


def _monitors(frame):
    wire = frame.get('wire', {})
    return {name: wire.get(name, []) for name in (E, W)}


def _binding(frame):
    return _digest([_motion(frame), frame['wire_status'], frame['planning_log_read'],
                    frame[HANDOFF], _monitors(frame)])


class TerminalRecord:
    """同次 read_monitors 的旁路检查。保留两帧索引和两路名称，不缓存其他通道。"""
    def __init__(self, dispatch_ms, *, new_monitor):
        _check(type(new_monitor) is bool and type(dispatch_ms) in (int, float)
               and dispatch_ms >= 0 and dispatch_ms % 50 == 0, '需明确认证后的版本标记与派发时刻')
        self.new = new_monitor
        self.dispatch = int(dispatch_ms)
        self.target = self.dispatch+180000
        self.count = self.prefix = 0
        self.previous = self.last = self.binding = None
        self.topics = []

    def observe(self, frame):
        motion = _motion(frame)
        t, sdk, dispatch, stamp, ceiling, cid, ms, _, _ = motion
        floor = self.last[4] if self.last else 0
        prev = self.last[3] if self.last else 0
        _check(t == sdk == ms == self.count*50 and t <= self.target and cid == CID
               and dispatch == (None if t < self.dispatch else self.dispatch)
               and type(stamp) is int and prev < stamp and type(ceiling) is int and floor <= ceiling
               and not (self.last and (self.last[7] or self.last[8])), f'{t} ms 帧序、任务或时钟不符')
        terminal = self.new and t == self.target
        _check('wait_terminal_drain' not in frame and (HANDOFF in frame) == terminal,
               f'{t} ms 的交接回执与实装版本或应有帧位不符')
        if terminal:
            self.binding = _binding(frame)
            self.prefix = len(self.topics)

        def channel(topic, rows):
            for rec in rows:
                seq, ns = rec['sequence'], rec['monotonic_ns']
                _check(type(seq) is int and type(ns) is int, f'{t} ms 两路原始实收序号或时钟无效')
                meta = rec.get('q26_observer', {})
                _check(isinstance(meta, dict), f'{t} ms 监听时钟格式错误')
                handed = terminal and meta.get('phase') == 'post'
                _check(all((key in meta) == handed for key in COMPLETION),
                       f'{t} ms 序号 {seq} 交接完成时钟缺项或混入历史、普通或步前回调')
                yield seq, ns, topic

        # 每个通道保留原列表顺序，只用已有全局序号归并。缺行由整车日志期望核出。
        streams = _monitors(frame)
        for seq, ns, topic in merge(*(channel(k, v) for k, v in streams.items()), key=lambda row: row[0]):
            _check(floor < seq <= ceiling and prev < ns < stamp, f'{t} ms 两路原始回调倒序或越界')
            self.topics.append(topic)
            floor, prev = seq, ns
        self.previous, self.last = self.last, motion
        self.count += 1

    def review(self, run, expected_topics):
        """expected_topics 为整车已核实的窗内日志投影，不得用实际末帧收取顺序生成。"""
        _frozen(run)
        m = run.manifest
        _check(self.last and self.count == m['frame_count'] and self.last[0] == m['last_ms']
               and self.last[2] == self.dispatch and (self.last[0] == self.target
               or self.last[7] or self.last[8]), '帧迭代不完整、提前结束缺依据或未核到派发')
        facts = dict(token=run.run_id, frames=self.count, last_ms=self.last[0], dispatch_ms=self.dispatch,
                     new_monitor=self.new, applicable=self.binding is not None)
        if not self.new:
            return dict(facts, reason='历史实现无末帧交接，沿用该版原判')
        _check(isinstance(expected_topics, (list, tuple)) and all(k in (E, W, 'E', 'W') for k in expected_topics),
               '需提供同一辆车同线程的整段日志期望序列')
        wanted = [{'E': E, 'W': W}.get(k, k) for k in expected_topics]
        if self.topics != wanted:
            i, got, need = next((i, got, need) for i, (got, need) in
                                enumerate(zip_longest(self.topics, wanted), 1) if got != need)
            raise ValueError(f'整车 E/W 第 {i} 条实收 {got} 与日志期望 {need} 不符，'
                             f'共收到 {len(self.topics)} 条，日志要求 {len(wanted)} 条')
        if self.binding is None:
            return dict(facts, reason='提前结束，未到交接步')

        with _database(run) as db:
            tail = db.execute('SELECT t,block FROM frames ORDER BY t DESC LIMIT 2').fetchall()
            _check(len(tail) == 2 and [row[0] for row in tail] == [self.target, self.target-50],
                   '索引末两帧与观察窗不符')
            prev = _sample(run, db, *tail[1], {'motion'})
            last = _sample(run, db, *tail[0], None)
        _check(_motion(prev) == self.previous and HANDOFF not in prev and HANDOFF in last
               and _binding(last) == self.binding and last['world']['token'] == run.run_id,
               '前帧界、监听、日志读界或交接回执与二读不一致')
        applied = last['wire'].get(APPLIED, [])
        _check(len(applied) == 1 and applied[0]['source'] == 'S.tx', '末帧施加控制记录缺失或重复')
        verdict = verify(last, last['monotonic_ns'], before_sequence=prev['wire_status']['last_sequence'],
                         previous_stamp=prev['monotonic_ns'], frame_ms=self.target,
                         expected_topics=wanted[self.prefix:], writer_name='move_base')
        listener = verify_listener(verdict, last[HANDOFF])
        return dict(facts, listener=listener, rows=verdict['rows'], monitor_prefix=self.prefix,
                    expected_tail=wanted[self.prefix:], sequence_range=verdict['sequence_range'],
                    publisher_gids=verdict['publisher_gids'], received_reverse=verdict['received_reverse'],
                    message_gid_verified=False, binding_sha256=self.binding, schedule_sha256=_digest(verdict),
                    expected_sha256=_digest(wanted), listener_sha256=_digest(last[HANDOFF]))


def review_terminal(run, dispatch_ms, expected_topics, *, new_monitor):
    """没有复用已有逐帧读取时的独立入口。全程只取运动块和两监听，末帧另取全通道。"""
    _frozen(run)
    review = TerminalRecord(dispatch_ms, new_monitor=new_monitor)
    with _database(run) as db:
        for t, block in db.execute('SELECT t,block FROM frames ORDER BY t'):
            review.observe(_sample(run, db, t, block, KEYS))
    return review.review(run, expected_topics)
