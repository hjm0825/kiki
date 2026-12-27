"""只读核对 Q26.1 新收尾的两份控制日志、两路时钟和真实监视回调。保留原判。"""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import re
import sqlite3

from review_index import HERE, EVIDENCE, check, digest, read, sha, source_directory, unique

CODE = '/nav_error_code'
WAIT = '/obstime_count'
DRAIN = 'wait_terminal_drain'
# 4250–4254 的派发晚于 4255，不能按位置大小区分新旧适配器。
EARLIER = frozenset((3682, 3683, 3684, 4245, 4246, 4247, 4248, 4249, 4255))
# 旧适配器仅采过一轮就绪快照。4253、4254 的实际派发晚于 4256。
SINGLE_POLL = frozenset((4256,4250,4251,4252))
UNREAD = 4252
UNREAD_ORIGIN = 's-q11-uuxh597u'
UNREAD_TOKEN = '4f525e028d1a4e5080ec3fc27d876468'
UNREAD_MANIFEST = '840d89f098b52278edd08e5fbbe7a2b4d5ea681e12bc35728888f1c5f92710c9'
UNREAD_RESULT = 'd6b8d3e6cff679605ac79fe1143f9dbabe138334a496537777c71c893739a855'
UNREAD_LOGS = dict(native='b9945a473d92d246890fe3463bfa1b2b78a68fc297cea339f71e69c887e3cfd4',
                   glog='0da0e747283e8ca459e015cbdb5a7a213195d98163da4b660272e21493333eb2')
CID = '9fadd11956f5436aa21b7c61d1871ef320b9f22fab558c361983714771979a55'
ZONE = timezone(timedelta(hours=8))
MARK = re.compile(rb'move_base\.cpp:(3226|3227|3274|3299)\]')
ROW = re.compile(rb'I(\d{4}) (\d\d):(\d\d):(\d\d)\.(\d{6}) +\d+ move_base\.cpp:(3226|3227|3274|3299)\] (.*)')


def parse(data, native):
    check(not MARK.search(data.rsplit(b'\n',1)[-1]), '控制日志末行不完整')
    result = []
    for n, line in enumerate(data.split(b'\n'), 1):
        if not MARK.search(line):
            continue
        if native:
            prefix = re.match(rb'\[move_base-\d+\] ', line)
            check(prefix, f'第 {n} 行缺少原生进程前缀')
            line = line[prefix.end():]
        m = ROW.fullmatch(line)
        check(m, f'第 {n} 行控制日志缺字段')
        result.append((n, line, m))
    return result


def log_window(raw, glog, cut, bounds):
    """已读的整行边界和末帧真实时钟分别核对。未读的行未必晚于末帧。"""
    lo, hi = bounds
    check(0 < cut <= len(raw) and raw[cut-1] == 10 and lo <= hi, '日志偏移或末帧时钟异常')
    before, unread = parse(raw[:cut], True), parse(raw[cut:], True)
    rows = parse(glog, False)
    check(rows and [r[1] for r in before+unread] == [r[1] for r in rows], '两份原始日志分支不同')
    check(b'obs time set to' not in glog and b'obs wait over. start replan' not in glog,
          '等待参数改写或超时重规划另查')
    base = datetime.fromtimestamp(lo/1e9, ZONE)
    dates = {d.strftime('%m%d').encode(): d for d in (base, base-timedelta(days=1), base+timedelta(days=1))}
    prefix, suffix = [], []
    for n, _, m in rows:
        check(m[1] in dates, '墙钟日期不符')
        day = dates[m[1]].replace(hour=int(m[2]), minute=int(m[3]), second=int(m[4]), microsecond=0)
        ns = int(day.timestamp())*10**9 + int(m[5])*1000
        check(ns+1000 < lo or ns > hi+1000, f'第 {n} 行与末帧时钟重叠，无法分界')
        item = (n, int(m[6]), m[7], ns)
        if ns < lo:
            check(not suffix, '末帧边界前后日志交错')
            prefix.append(item)
        else:
            suffix.append(item)
    check(len(before) <= len(prefix), '已读日志晚于末帧')
    # 从控制命令分支判断重置。计数行索引 0、10、20…，消息值在第 10 次变为 1。
    cycles, group = [], 0
    for part in (prefix, suffix):
        i = 0
        while i < len(part):
            n, src, text, _ = part[i]
            check(src == 3226 and re.fullmatch(rb'compute_velocity_command:[01] setlimitok:[01]', text)
                  and i+1 < len(part) and part[i+1][1] == 3227, f'{n} 控制周期缺失或跨越末帧')
            code = re.fullmatch(rb'error_code:(-?\d+)', part[i+1][2])
            check(code, f'{n} 错误码原文不完整')
            code = int(code[1])
            ok = text == b'compute_velocity_command:1 setlimitok:1'
            if ok:
                group = 0
            i += 2
            index = None
            if code == 4:
                check(not ok and i < len(part) and part[i][1:3] == (3274, b'error_obstacle_stop'),
                      f'{n} 等待入口缺失或跨越末帧')
                index = group
                group += 1
                i += 1
                if index % 10 == 0:
                    expected = f'sleep {index//10} of 5000 seconds, and replan globalpath'.encode()
                    check(i < len(part) and part[i][1:3] == (3299, expected), f'{n} 十次计数日志错位')
                    i += 1
            if part is prefix:
                cycles.append((code, index))
    check(cycles, '缺少末帧前控制分支')
    return cycles, dict(offset=cut, bytes=len(raw), native_sha256=sha(raw), glog_sha256=sha(glog),
                        first_unread_ns=prefix[len(before)][3] if len(before)<len(prefix) else None,
                        first_unread_line=prefix[len(before)][0] if len(before)<len(prefix) else None,
                        last_unread_line=prefix[-1][0] if len(before)<len(prefix) else None,
                        branch_rows=len(rows), read_rows=len(before), unread_before_end=len(prefix)-len(before),
                        after_end_rows=len(suffix), after_end_errors=sum(i[1] == 3227 for i in suffix),
                        after_end_waits=sum(i[1] == 3274 for i in suffix), last_before_ns=prefix[-1][3],
                        first_after_ns=suffix[0][3] if suffix else None, wall_bounds_ns=[lo, hi])


def terminal(previous, last, slot=None):
    check(DRAIN in last, '正式阻塞观察期末缺少零超时收尾旁证')
    d = last[DRAIN]
    end = last['monotonic_ns']
    check(type(d['dispatch_ms']) in (int,float) and type(d['ms']) in (int,float)
          and last['task_start_ms'] == d['dispatch_ms'] and last['sim_ms'] == last['sdk_ms'] == d['ms']
          == d['dispatch_ms']+180000 == previous['sim_ms']+50 and not last['failed'] and not last['arrived'],
          '收尾时刻并非正式等待末帧')
    fields = ('offset_before','offset_after','sequence_before','sequence_after','start_ns','end_ns')
    check(all(type(d[k]) is int and d[k] >= 0 for k in fields)
          and previous['planning_log_read']['offset'] == d['offset_before'] <= d['offset_after']
          == last['planning_log_read']['offset'] <= last['planning_log_read']['transferred']
          and previous['monotonic_ns'] < d['start_ns'] <= d['end_ns'] <= end,
          '收尾读界或单调时钟错位')
    floor = previous['wire_status']['last_sequence']
    check(floor <= d['sequence_before'] <= d['sequence_after'] == last['wire_status']['last_sequence'],
          '收尾与回调序号不符')
    # 顶层是整段。第二次读日志时没有收取回调，不能把这个间隙算在任一次收取内。
    check(slot is None or (slot in SINGLE_POLL) == ('second' not in d), '末帧收取版本与实际派发位置不符')
    if 'second' in d:
        check(d.get('result_unrecorded') is False,
              '末帧收取期间有动作结果未落盘或缺少明确回执，须核查后再判定是否超时')
    else:
        check('result_unrecorded' not in d, '旧版末帧出现新版本的动作结果标记')
    second = d.get('second')
    if 'second' in d and second is None:
        check(d['sequence_before'] == d['sequence_after'], '首轮有新增却缺第二轮收取')
    if second is not None:
        keys = {'offset_before','sequence_before','first_end_ns','start_ns'}
        check(type(second) is dict and set(second) == keys
              and all(type(second[k]) is int and second[k] >= 0 for k in keys)
              and d['offset_before'] <= second['offset_before'] <= d['offset_after']
              and d['sequence_before'] < second['sequence_before'] <= d['sequence_after']
              and d['start_ns'] <= second['first_end_ns'] <= second['start_ns'] <= d['end_ns'],
              '末帧两轮收取顺序、整行读界或回调序号错误')
    check(all(a['sequence'] < b['sequence'] for rows in last.get('wire',{}).values()
              for a,b in zip(rows,rows[1:])), '末帧话题内部发生倒序')
    records = [(x['sequence'], name, x) for name, group in last.get('wire', {}).items() for x in group]
    records.sort(key=lambda item: item[0])
    check(len(records) == d['sequence_after']-floor, '末帧原始回调总数不符')
    emitted = []
    prior = previous['monotonic_ns']
    for i, (seq, topic, row) in enumerate(records, floor+1):
        t = row['monotonic_ns']
        check(type(seq) is int and seq == i and type(t) is int and prior <= t <= end, '末帧漏录、重复或时序错误')
        prior = t
        if seq <= d['sequence_before']:
            check(t <= d['start_ns'], '收尾前回调时间错位')
            continue
        check(d['start_ns'] <= t <= d['end_ns'] and row['observed_sdk_ms'] == last['sdk_ms']
              and row['source'] in ('S.monitor','S.rx'), '收尾跨帧、非接收或时间错误')
        if second is not None:
            check(t <= second['first_end_ns'] if seq <= second['sequence_before'] else t >= second['start_ns'],
                  '回调落在两轮之间或收取序号分界错误')
        emitted.append(dict(topic=topic, source=row['source'], sequence=seq, ns=t, payload=digest(row['cdr_zlib'])))
    return dict(receipt=d, elapsed_ns=d['end_ns']-d['start_ns'], frame_end_ns=end,
                received=emitted, topics=dict(Counter(r['topic'] for r in emitted)),
                resources=last['resources'], previous_resources=previous['resources'])


def align(cycles, actual):
    expected = []
    for code, index in cycles:
        expected.append((CODE, code))
        if index is not None:
            expected.append((WAIT, index))
    check(len(expected) == len(actual), f'错误与等待回调总数不符，预期 {len(expected)}，实收 {len(actual)}')
    seq = ns = 0
    for pos, ((topic, value), (heard, data, order, stamp)) in enumerate(zip(expected, actual), 1):
        check((topic, value) == (heard, data) and seq < order and ns < stamp,
              f'第 {pos} 个回调与控制分支、错误码、等待分段或单调时序不符')
        seq, ns = order, stamp


# 4253 只有单话题逐条对应成立，跨话题顺序不符合 align。保留原收序和原判。
MIXED = 4253
MIXED_ORIGIN = 's-q11-q4tdl6zz'
MIXED_TOKEN = 'd85f6c8a600f4ff280596231b5790dd9'
MIXED_WINDOW = 'ece1272971eb4e63c7259e7257efaf894d70c0d44efb26941863e4da5aaa45c1'
MIXED_ITEMS = '57660683c1d2323eb703ea95ce9871367479f47d39977012ac80d752aa37b0c4'
MIXED_ACTUAL = '6af2530a5dbf4e41c4d7ae480b0f2f118be9fdc95855ec9bb586853c9183eec2'
MIXED_TRACE = dict(cycles=1801, error_first=14, wait_first=1409, first_reverse=379, last_reverse=1801,
                   reverse_cycles_sha256='2f037aac1e7a795f5c74b60823f79ea71ed4ce52511092210b56eef55f307cb3',
                   branches_sha256='26523f7ac24a377cc1fb4ea44d6727c8a3745cc1d161b8137d47e8d825646f24',
                   actual_sha256=MIXED_ACTUAL, strict_order=False)


def receipt_order(cycles, actual):
    """只说明原收序与日志逐周期对照的结果，不能证明跨话题发布时序。"""
    first = offset = seq = ns = 0
    reverse = []
    for pos, (code, index) in enumerate(cycles, 1):
        pair = index is not None
        part = actual[offset:offset + 1 + pair]
        check(len(part) == 1 + pair, f'第 {pos} 个周期回调不全')
        for _, _, order, stamp in part:
            check(order > seq and stamp > ns, f'第 {pos} 个周期回调序号或单调时钟异常')
            seq, ns = order, stamp
        values = [row[:2] for row in part]
        if not pair:
            check(values == [(CODE, code)], f'第 {pos} 个周期单个错误码不符')
        elif values == [(CODE, code), (WAIT, index)]:
            first += 1
        else:
            check(values == [(WAIT, index), (CODE, code)], f'第 {pos} 个周期错值或跨周期错配')
            reverse.append(pos)
        offset += len(part)
    check(offset == len(actual), '控制周期之外有额外回调')
    return dict(cycles=len(cycles), error_first=first, wait_first=len(reverse),
                first_reverse=reverse[0] if reverse else None, last_reverse=reverse[-1] if reverse else None,
                reverse_cycles_sha256=digest(reverse), branches_sha256=digest(cycles),
                actual_sha256=digest(actual), strict_order=not reverse)


def check_mixed(origin, token, boundary, counts, actual, observed):
    check(origin == MIXED_ORIGIN and token == MIXED_TOKEN and digest(boundary) == MIXED_WINDOW
          and counts == MIXED_ITEMS and actual == MIXED_ACTUAL and observed == MIXED_TRACE,
          '4253 无尾行实录、逐话题明细或原始交错次序发生变化')


def unread_trace(proof, replay, result):
    """4252 仅作未读缺口复算。原判摘要由位置、回放和关闭记录绑定。"""
    entry = replay['entry']
    check(entry['slot'] == proof['slot'] == UNREAD and proof['kind'] == 'wait_unread_review'
          and proof['source'] == entry['origin'] == UNREAD_ORIGIN
          and proof['original'] == replay['token'] == UNREAD_TOKEN and entry['manifest'] == UNREAD_MANIFEST
          and entry['campaign']['kind'] == 'diagnostic' and entry['campaign']['rep'] == 5
          and proof['frame_count'] == 3646 and proof['result_sha256'] == entry['result'] == UNREAD_RESULT
          and proof['platform'] == replay['platform'] == proof['algorithm'] == replay['algorithm'] == '证据不足'
          and (result is None or (result['platform'] == result['algorithm'] == '证据不足'
                                  and result.get('triggered') is None and digest(result) == entry['result'])),
          '4252 的缺证复核不能用于其他运行或改变原判')
    trace = read(EVIDENCE/'wait-count-4252.json')
    check(proof['trace'] == digest(trace) and trace['triggered'] is None and trace['business_metrics'] == {}
          and proof['review_frames'] == trace['frames']
          and all(replay['mapping']['review.'+k] == t for k,t in trace['frames'].items()),
          '4252 的补充旁证、触发位或关键帧不符')
    return trace['details']['waiting']


def unread_gap(cycles, evidence, items, boundary, extra, samples, transfer, waiting):
    """对照双日志重建的完整周期和实收前缀。绝不补造末次缺失的两条消息。"""
    d = extra['receipt']
    bounds = boundary['wall_bounds_ns']
    log_ids = dict(native=boundary['native_sha256'], glog=boundary['glog_sha256'])
    check(log_ids == UNREAD_LOGS and len(cycles) == 1801 and cycles[-1] == (4,1419)
          and sum(i is not None for _,i in cycles) == 1422 and len(items) == 1421
          and (boundary['branch_rows'],boundary['read_rows'],boundary['unread_before_end']) == (5167,5164,3)
          and boundary['after_end_rows'] == boundary['after_end_waits'] == boundary['after_end_errors'] == 0
          and boundary['first_after_ns'] is None and boundary['last_before_ns'] == 1798261993239984000
          and boundary['first_unread_ns'] == 1798261993239964000
          and boundary['first_unread_line'] == 36089 and boundary['last_unread_line'] == 36091
          and boundary['offset'] == d['offset_after'] == transfer['offset'] == transfer['transferred'] == 5413222
          and boundary['bytes'] == 5422485 and extra['frame_end_ns'] == 7475910686121
          and d == dict(ms=182250, dispatch_ms=2250, offset_before=5412358, offset_after=5413222,
                        sequence_before=117371, sequence_after=117379, start_ns=7475908421854, end_ns=7475910657703)
          and d['start_ns'] + bounds[1] - extra['frame_end_ns'] + 1000 < boundary['first_unread_ns']
          and boundary['last_before_ns'] + 1000 < d['end_ns'] + bounds[0] - extra['frame_end_ns'],
          '4252 的双日志、计数、零超时读界或末帧时钟错位')
    align(cycles[:-1], evidence)
    errors = [[value,order,ns] for topic,value,order,ns in evidence if topic == CODE]
    check(len(errors) == 1800 and errors[-1] == [4,117316,7475830715682]
          and (items[-1]['sequence'],items[-1]['monotonic_ns'],items[-1]['stamp_ms'],
               items[-1]['observed_ms'],items[-1]['frame_ms']) == (117317,7475830734810,182150,182150,182200)
          and items[-1]['point'] == [5000.,141.,4859.]
          and items[-1]['monotonic_ns'] + bounds[1] - extra['frame_end_ns'] + 1000 < boundary['first_unread_ns'],
          '4252 的实收前缀、最后错误码或等待回调异常')
    unread = dict(read_rows=boundary['read_rows'], unread_rows=boundary['unread_before_end'], cycles=1, waiting=1,
                  first_glog_line=boundary['first_unread_line'],last_glog_line=boundary['last_unread_line'])
    missing = dict(errors=len(cycles)-len(errors),waiting=1422-len(items))
    intervals = Counter(str(y['stamp_ms']-x['stamp_ms']) for x,y in zip(items,items[1:]))
    expected = dict(calls=len(items),logged=1422,errors=len(errors),cycles=len(cycles),
                    first=items[0],last=items[-1],last_error=errors[-1],missing_callbacks=missing,
                    sequence_sha256=digest(items),errors_sha256=digest(errors),intervals_ms=dict(intervals),
                    stamp=extra['frame_end_ns'],end_ms=d['ms'],offset=boundary['offset'],transfer=transfer,
                    tail_bytes=boundary['bytes']-boundary['offset'],log_hashes=log_ids,lines=boundary['branch_rows'],
                    last_glog_line=36091,last_native_line=56859,last_wait_wall_ns=boundary['last_before_ns'],
                    wall_bounds_ns=bounds,clock_samples=samples,
                    last_wait_before_frame_ns=[t-boundary['last_before_ns'] for t in bounds],
                    unread_before_end=unread,drain=d)
    check('after_frame' not in waiting and [(g['calls'],g['logged'],g['first']['line'],g['last']['line'])
              for g in waiting['groups']] == [(2,1,200,220),(1420,142,7427,36091)]
          and all(waiting[k] == expected[k] for k in expected)
          and all(digest(waiting[k]) == digest(expected[k]) for k in
                  ('missing_callbacks','unread_before_end','drain')), '4252 补封旁证与独立复算的缺口不符')
    return dict(missing_callbacks=missing, unread_before_end=unread,
                last_error=errors[-1], errors_sha256=expected['errors_sha256'],
                logged=expected['logged'], note='仅确认末帧前有一轮控制日志尚未读取。实际录制缺最后一对回调，未判定其到达时刻。')


def inspect_frames(run, origin, slot, sdk, log, *, unread=None):
    check((slot == UNREAD) == (unread is not None), '4252 原件缺口不能移用于其他运行')
    from recording_storage import logs, open_binary
    from pilot_readback import decode
    from block_review import count_item
    from representative_wait_window import monitor_offsets
    file, = logs(run.path, 'glog/*/move_base/move_base_2*')
    with open_binary(run.path, 'native-planning.log') as stream:
        native = stream.read()
    with open_binary(run.path, str(file.relative_to(run.path))) as stream:
        glog = stream.read()
    check(sha(native) == log['log_sha256'] and sha(native[:log['final']['offset']]) == log['consumed_sha256'],
          '原生规划日志与归档读界摘要不符')
    end, dispatch = sdk['last_sdk_ms'], sdk['task_start_ms']
    with run.connect() as db:
        block, = db.execute('SELECT block FROM frames WHERE t=?', (end,)).fetchone()
        last, gaps = run._sample(db, end, block)
        check(not gaps and last['planning_log_read'] == log['final'], '末帧通道或整行回执不符')
    offsets = monitor_offsets(origin, slot, run.run_id, last['monotonic_ns'])
    limits = [last['monotonic_ns'] + fn(offsets) for fn in (min, max)]
    cycles, boundary = log_window(native, glog, log['final']['offset'], limits)
    indices = [idx for _, idx in cycles if idx is not None]
    evidence, items = [], []
    previous = None
    prior_peaks = {}
    topics = {CODE:'std_msgs/msg/Int16', WAIT:'geometry_msgs/msg/PointStamped'}
    for i, f in enumerate(run.frames({'motion','wire:'+CODE,'wire:'+WAIT})):
        t = f['sim_ms']
        check(f['sdk_ms'] == t == i*50 and f['task_start_ms'] == (dispatch if t >= dispatch else None)
              and (previous is None or previous['monotonic_ns'] < f['monotonic_ns'])
              and (DRAIN not in f or t == end), 'SDK 步长、派发或收尾次数不符')
        frame_rows = []
        for name, typename in topics.items():
            records = f.get('wire', {}).get(name, [])
            check(all(a['sequence'] < b['sequence'] for a,b in zip(records,records[1:])), '原始监视话题倒序')
            for rec in records:
                check(rec['type'] == typename and rec['source'] == 'S.monitor' and rec['clock'] == 'raw_only'
                      and rec['clock_origin_ms'] == 1000 and rec['ros_ns'] is None and rec['sdk_ms'] is None
                      and rec['observed_sdk_ms'] in (t-50, t) and rec['observed_sdk_ms'] >= 0
                      and type(rec['sequence']) is int and type(rec['monotonic_ns']) is int
                      and (0 if previous is None else previous['monotonic_ns']) < rec['monotonic_ns'] < f['monotonic_ns'],
                      f'{t} 监视原文来源或接收时刻错误')
                msg = decode(rec)
                if name == WAIT:
                    check(len(items) < len(indices), '等待消息多于末帧前分支')
                    value = indices[len(items)]
                    item = count_item(rec, msg, t, value)
                    check(not items or items[-1]['stamp_ms'] <= item['stamp_ms'], '等待源时钟倒序')
                    items.append(item)
                else:
                    value = msg.data
                frame_rows.append((name, value, rec['sequence'], rec['monotonic_ns']))
        evidence.extend(sorted(frame_rows, key=lambda x:x[2]))
        if t == end:
            check(DRAIN in f and f[DRAIN] == last[DRAIN] and f['monotonic_ns'] == last['monotonic_ns'],
                  '末帧旁证缺失或复读发生变化')
            extra = terminal(previous, last, slot)
            second = last[DRAIN].get('second')
            if second is not None:
                cut = second['offset_before']
                check(cut == 0 or (cut <= len(native) and native[cut-1] == 10), '首轮读取不是完整日志行')
        else:
            previous = f
            for key in ('cpu_pct', 'rss_mib'):
                val = f['resources'].get(key)
                if val is not None:
                    check(type(val) in (int,float) and math.isfinite(val) and val >= 0, '资源原值异常')
                    if key not in prior_peaks or val > prior_peaks[key]['value']:
                        prior_peaks[key] = dict(value=val, ms=t)
    check(i+1 == sdk['steps'] and t == end, '收尾非最后一帧')
    supplement = {}
    if slot == UNREAD:
        check(origin.name == UNREAD_ORIGIN and run.run_id == UNREAD_TOKEN, '4252 单车身份不符')
        supplement = unread_gap(cycles, evidence, items, boundary, extra, len(offsets), log['final'], unread)
    elif slot == MIXED:
        observed = receipt_order(cycles, evidence)
        check_mixed(origin.name, run.run_id, boundary, digest(items), digest(evidence), observed)
        supplement['cross_topic'] = observed
    else:
        align(cycles, evidence)
    return dict(**supplement, window=boundary, clock_samples=len(offsets), frames=i+1, dispatch_ms=dispatch, end_ms=end,
                cycles=len(cycles), errors=sum(x[0] == CODE for x in evidence), waits=len(items),
                counts_sha256=digest(items), sequence_sha256=digest(evidence), last_wait=items[-1] if items else None,
                last_callbacks=evidence[-4:], drain=extra, prior_peaks=prior_peaks)


def review(root, n, record=None, result=None):
    from history import read_run
    from recording_storage import STORE, index
    from evidence_blocks import diagnostics_active
    import retention
    origin = source_directory(record['source']) if record else root
    ready = read(origin/f'timing/{n}.ready')
    proof = read(origin/f'verified/position-{n}.json')
    replay = read(origin/f'verified/replay-{n}.json')
    entry = replay['entry']
    token = replay['token']
    ticket = read(origin/'dispatch')
    log = read(EVIDENCE/f'log-receipt-{n}.json')
    timing = read(origin/f'timing/{n}.json')
    check(origin.name == entry['origin'] == timing['origin'] == ticket['out']
          and re.fullmatch('[a-f0-9]{32}',token)
          and token == timing['token'] == log['token'] == proof.get('run_id',proof.get('original'))
          and n == entry['slot'] == timing['slot'] == log['slot']
          and ticket['stage_index'] == 2 and ticket['preview_only'] is False and CID in ticket['scope']
          and timing['platform'] == replay['platform']
          and digest(proof) == replay['proof'] and proof['result_sha256'] == entry['result']
          and proof['archive_sha256'] == entry['archive']
          and ready == dict(slot=n, token=token, ticket=digest(ticket), manifest=entry['manifest'],
                            replay=digest(replay), timing=digest(timing), log=digest(log)),
          f'{n} 来源、位置、回放或逐车关闭凭证错位')
    if record:
        check(n == record['slot'] and record['token'] == token and record['result_digest'] == entry['result']
              and record['manifest_sha256'] == entry['manifest'] and record['archive_digest'] == entry['archive']
              and digest(read(root/f'verified/replay-{n}.json')) == digest(replay) == record['replay']
              and ((n == UNREAD and result is None) or (result is not None and result['run_id'] == token
                   and digest(result) == entry['result'] and replay['platform'] == result['platform']
                   and replay['algorithm'] == result['algorithm'])),
              f'{n} 关闭凭证与实际来源不符')
    check((n == UNREAD) == (proof.get('kind') == 'wait_unread_review'), '4252 未读缺证类型或位置不符')
    if 'result' in proof and not (n == UNREAD and proof['result'] is None):
        original = proof['result']
        check(digest(original) == entry['result'] and original['run_id'] == token
              and original['platform'] == replay['platform'] and original['algorithm'] == replay['algorithm']
              and (result is None or result == original), f'{n} 实录原判与位置凭证不符')
        result = original
    run = read_run(origin/'S/runs/tad-sim/runs', token)
    m = run.manifest
    archive = index(run.path/STORE)
    wal = run.path/'history.db-wal'
    check(run.path.resolve() == run.path and run.status == 'complete' and run.locked and m['events_complete']
          and m['recording'] == 'locked' and m['mode'] == 'formal' and m['step_ms'] == 50
          and m['run_id'] == token == m['request_id'] and m['campaign'] == entry['campaign']
          and m['campaign']['slot'] == n and m['campaign']['cid'] == CID
          and m['campaign']['versions'] == dict(planning='P1.0.0', control='C1.0.0')
          and m['binding']['planning']['values']['move_base/obs_time'] == 5000.
          and m['formal']['condition_sha256'] == CID and m['formal']['observation_ms'] == 180000
          and m['snapshot']['environment_sha256'] == log['environment']
          and sha((run.path/'manifest.json').read_bytes())
          == entry['manifest'] == log['manifest'] == timing['manifest']
          and archive['run'] == token and archive['manifest'] == entry['manifest']
          and digest(archive) == entry['archive'] and not (run.path/'history.db-journal').exists()
          and (not wal.exists() or wal.stat().st_size == 0)
          and not diagnostics_active(run.path) and not retention.active(run.path),
          f'{n} 归档、锁定、部署或实录身份错误')
    sdk = read(run.path/'sdk-execution.json')
    check(sdk['first_sdk_ms'] == 0 and m['frame_count'] == sdk['steps'] == log['frames'] == timing['samples']
          and m['last_ms'] == sdk['last_sdk_ms'] == 50*(sdk['steps']-1) == timing['terminal']['at']
          == replay['mapping']['last'] and type(sdk['task_start_ms']) in (int,float)
          and 0 <= sdk['task_start_ms'] <= m['last_ms'] and sdk['task_start_ms']%50 == 0,
          f'{n} 原始 SDK 时钟、派车或步数不符')
    item = dict(slot=n, token=token, source=origin.name, kind=m['campaign']['kind'], platform=replay['platform'],
                algorithm=replay['algorithm'], manifest=entry['manifest'], result=entry['result'],
                archive=entry['archive'], ready=digest(ready), environment=log['environment'],
                implementation=ticket['implementation'])
    if n in EARLIER:
        item['scope'] = '此前版本，单列原判'
    else:
        with run.connect() as db:
            block, = db.execute('SELECT block FROM frames WHERE t=?', (m['last_ms'],)).fetchone()
            last, gaps = run._sample(db, m['last_ms'], block, {'motion'})
        check(not gaps and last['task_start_ms'] == sdk['task_start_ms']
              and last['sdk_ms'] == last['sim_ms'] == m['last_ms'] <= sdk['task_start_ms']+180000,
              f'{n} SDK 观察时限或末帧损坏')
        if last['failed'] or last['arrived']:
            check(n != UNREAD and DRAIN not in last, '已结束任务不应额外收尾，4252 应保留末帧未读缺口')
            item.update(scope='任务已结束，无超时收尾', arrived=last['arrived'], failed=last['failed'],
                        end_ms=m['last_ms'])
            return item
        check(m['last_ms'] == sdk['task_start_ms']+180000, '未完成且未失败即提前结束')
        item['scope'] = '正式等待超时收尾'
        if n == UNREAD:
            waiting = unread_trace(proof, replay, result)
            item['scope'] = '4252 末帧前未读一周期，平台和算法均保留证据不足'
            item['facts'] = inspect_frames(run, origin, n, sdk, log, unread=waiting)
        else:
            item['facts'] = inspect_frames(run, origin, n, sdk, log)
        if result and result['platform'] == '通过':
            waiting = result['review']['details']['waiting']
            facts = item['facts']
            check(waiting['calls'] == facts['waits'] and waiting['sequence_sha256'] == facts['counts_sha256']
                  and waiting['last'] == facts['last_wait']
                  and waiting.get('after_frame',{}).get('after_calls',0) == facts['window']['after_end_waits'],
                  f'{n} 原件与等待明细不符')
    return item


def closed(root):
    checkpoint = read(EVIDENCE/f'checkpoint-R1-{root.name}.json')
    key = 'S/runs/tad-sim/batches.sqlite'
    path = root/key
    check(path.resolve() == path and checkpoint['source'] == root.name and checkpoint['before_after_equal']
          and not checkpoint['pending_attempts'] and not checkpoint['services']
          and not any(path.with_name(path.name+s).exists() for s in ('-journal','-wal')), '须使用完整关闭来源')
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for buf in iter(lambda:stream.read(1<<20), b''):
            h.update(buf)
    check(h.hexdigest() == checkpoint['sha256'][key], '关闭库摘要错误')
    records = unique(checkpoint['records'], 'slot')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        rows = db.execute('SELECT slot,kind,result FROM slots WHERE batch=? AND cid=? ORDER BY slot',
                          (checkpoint['batch'],CID)).fetchall()
    check([n for n,k,v in rows if k=='original'] == [3682,3683,3684] and set(EARLIER) <= {n for n,k,v in rows}
          and all((n in records) == bool(v) for n,k,v in rows), 'Q26.1 关闭记录或位置错位')
    jobs, prior, pending = [], [], []
    for n,kind,raw in rows:
        if not raw:
            pending.append(n)
            continue
        rec, result = records[n], json.loads(raw)
        check(kind == rec['kind'] and result['run_id'] == rec['token'] and digest(result) == rec['result_digest'],
              f'{n} 关闭记录与判定不符')
        if n in EARLIER:
            prior.append(dict(slot=n,kind=kind,source=rec['source'],token=rec['token'],platform=result['platform'],
                              algorithm=result['algorithm'],result=rec['result_digest']))
        else:
            jobs.append((n,rec,result))
    return jobs, dict(ledger=h.hexdigest(), prior=prior, pending=pending)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', help='实际采集来源，批量时使用最终关闭来源')
    p.add_argument('--slot',type=int,help='仅核对单车。缺省时按关闭库逐项复核')
    args = p.parse_args()
    group, = [x for x in read(HERE/'selection.json')['groups'] if x['first']==3682]
    check(group['condition']['clause']=='Q26.1' and group['cid']==CID==digest(group['condition']), '冻结条件错位')
    root = source_directory(args.source)
    jobs, result = ([(args.slot,None,None)],{}) if args.slot is not None else closed(root)
    result.update(source=root.name, cid=CID, runs=[], unresolved=[])
    for n, rec, v in jobs:
        try:
            result['runs'].append(review(root,n,rec,v))
        except (ValueError, TypeError, KeyError, IndexError, OSError, RuntimeError, sqlite3.Error) as exc:
            result['unresolved'].append(dict(slot=n, reason=f'{type(exc).__name__} {exc}'))
    print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
    return int(bool(result['unresolved']))


if __name__ == '__main__':
    raise SystemExit(main())
