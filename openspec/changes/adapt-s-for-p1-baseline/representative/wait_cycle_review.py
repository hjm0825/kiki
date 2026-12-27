"""Q26.8 闭库后核对错误码调用前后两处源码日志。仅作已通过原时序门槛的追加旁证。"""
import argparse
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from review_index import HERE, check, digest, read, sha, source_directory
from wait_terminal_review import ZONE, CODE, WAIT

US = 1000
MARK = re.compile(rb'move_base\.cpp:(3204|3226|3227|3274|3299)\]')
ROW = re.compile(rb'I(\d{4}) (\d\d):(\d\d):(\d\d)\.(\d{6}) +(\d+) move_base\.cpp:(3204|3226|3227|3274|3299)\] (.*)')


def pairs(native, glog, cut, bounds):
    """同一任务下，按两份原始日志各自顺序对照。不把计算超时当作有 3204 的正常返回。"""
    lo, hi = bounds
    day = datetime.fromtimestamp(lo // 10**9, ZONE)
    days = {d.strftime('%m%d').encode(): d for d in (day-timedelta(days=1), day, day+timedelta(days=1))}
    check(0 < lo <= hi and 0 < cut <= len(native) and native[cut-1] == 10, '日志读界或时钟无效')

    def extract(raw, prefixed):
        lines = raw.split(b'\n')
        check(not MARK.search(lines[-1]), '控制日志含半行')
        for i, line in enumerate(lines, 1):
            if not MARK.search(line):
                continue
            if prefixed:
                match = re.match(rb'\[move_base-\d+\] ', line)
                check(match, '原生日志缺少进程名')
                line = line[match.end():]
            yield i, line

    original = list(extract(glog, False))
    before = list(extract(native[:cut], True))
    after = list(extract(native[cut:], True))
    check(original and [v for _, v in original] == [v for _, v in before+after], '两份原始日志中控制行不一致')
    rows = []
    thread = None
    for j, (i, line) in enumerate(original):
        m = ROW.fullmatch(line)
        check(m and m[1] in days, f'第 {i} 行日期或格式不符')
        at = days[m[1]].replace(hour=int(m[2]), minute=int(m[3]), second=int(m[4]), microsecond=0)
        ns = int(at.timestamp()) * 10**9 + int(m[5]) * US
        tid = int(m[6])
        thread = tid if thread is None else thread
        check(thread == tid > 0 and (not rows or ns >= rows[-1][1]), f'第 {i} 行线程变化或时间倒序')
        check(ns+US < lo if j < len(before) else ns > hi+US, f'第 {i} 行与末帧或已读前缀冲突')
        rows.append((i, ns, int(m[7]), m[8], j < len(before)))
    result = []
    i = 0

    def take(src):
        nonlocal i
        check(i < len(rows) and rows[i][2] == src, f'第 {len(result)+1} 轮缺少或错置 {src}')
        i += 1
        return rows[i-1]

    while i < len(rows):
        begin = i
        pre = None
        if rows[i][2] == 3204:
            pre = take(3204)
            check(pre[3] == b'move_base:published DeciderOutput', '3204 不是决策输出')
        e = take(3226)
        mode = re.fullmatch(rb'compute_velocity_command:([01]) setlimitok:([01])', e[3])
        check(mode and (mode[2] == b'1') == (pre is not None), f'第 {e[0]} 行缺少同周期 3204 或返回路径矛盾')
        m = re.fullmatch(rb'error_code:(-?\d+)', take(3227)[3])
        check(m, '3227 没有错误码')
        code = int(m[1])
        check(code != -1 and (pre is not None or code in (0, 9)), '分支不在已核实的控制返回路径内')
        if code == 4:
            check(mode[1] == b'0' and take(3274)[3] == b'error_obstacle_stop', '等待分支错误')
            if i < len(rows) and rows[i][2] == 3299:
                check(re.fullmatch(rb'sleep \d+ of 5000 seconds, and replan globalpath', take(3299)[3]),
                      '等待计数行不符')
        check(rows[begin][4] == rows[i-1][4], '同一控制周期跨越末帧日志界')
        check(e[4] or pre is not None, '尾部 E 没有可证的调用前界')
        result.append(dict(cycle=len(result)+1, code=code, before=e[4], thread=thread, line=e[0],
                           begin_line=pre[0] if pre else None, begin_ns=pre[1] if pre else None, end_ns=e[1]))
    return result


def sequences(wire):
    """支持中间缺字段。相邻可用源序号的差，须与同话题内实收位置差一致。"""
    evidence = {}
    for topic in (CODE, WAIT):
        items = wire[topic]
        values = []
        for i, item in enumerate(items, 1):
            pub = item['publication_sequence_number']
            if pub is None or (type(pub) is int and pub==0):
                continue
            check(type(pub) is int and pub > 0, '源序号格式错误')
            if values:
                last, prior = values[-1]
                check(pub-prior == i-last, f'{topic} 可用源序号之间存在错位')
            values.append((i, pub))
        evidence[topic] = dict(received=len(items), available=len(values), unavailable=len(items)-len(values),
                               observed_sha256=digest(values))
    return evidence


def check_cycle(p, wire, codes, upper):
    local = [r for r in p if r['before']]
    tail = [r for r in p if not r['before']]
    check(local and local + tail == p and [r['code'] for r in local] == codes and len(local) == len(wire[CODE]),
          '错误码实收与分支数量、位置或值冲突')
    check(sum(r['code'] == 4 for r in local) == len(wire[WAIT]), '等待回调与分支数量不符')
    stamps = []
    margins = []
    for r, data in zip(local, wire[CODE]):
        source = data['source_timestamp_ns']
        check(type(source) is int and 0 < source < r['end_ns'], '源时间不早于 3226')
        if r['begin_ns'] is not None:
            margin = source-r['begin_ns']-US
            check(margin > 0, '源时间未晚于 3204 量化上界')
            margins.append(margin)
        stamps.append(source)
    check(all(r['begin_ns'] is not None and r['begin_ns'] > upper+US for r in tail),
          '无法证明尾部 E 的调用发生在末帧之后')
    return dict(cycles=len(local), preceding=len(margins), thread=local[0]['thread'],
                min_after_3204_ns=min(margins, default=None),
                min_before_3226_ns=min(r['end_ns']-s for r, s in zip(local, stamps)),
                tail=tail, upper_ns=upper, tail_gaps_ns=[r['begin_ns']-upper for r in tail],
                sequence=sequences(wire), cycles_sha256=digest(p), source_times_sha256=digest(stamps))


def inspected(q):
    """只用于 wait_pause_review 的闭库结果。额外核对尾部及同源序位，不替代原逐帧复算。"""
    from history import RecordedRun
    from recording_storage import logs, open_binary
    from wait_order_trace import CID, read_monitors
    from block_review import counter_log
    from wait_pause_review import monitor

    s, frozen = q['source_time'], q['clock_pause']
    check(q['platform'] == '通过' and q['triggered'] is True and frozen['status'] == 'resumed'
          and frozen['simulation_advance_ms'] == 0 and not frozen['logs']['boundary_unknown']
          and not (frozen['received_errors'] or frozen['received_waits'] or frozen['same_stamp_during'])
          and frozen['same_stamp'] == frozen['same_stamp_before']+frozen['same_stamp_after'] > 0
          and s['ok'] is True and not s['conflicts'] and s['publishers']['ok'] is True,
          '暂停未触发、恢复或时序未闭合')
    check(all(not v.get('boundary_unknown') for x in s['pause'].values() for v in x.values()),
          '发布、接收、取数或登记存在暂停边界歧义')
    path = source_directory(q['source']) / 'S/runs/tad-sim/runs' / q['token']
    check(re.fullmatch('[a-f0-9]{32}', q['token']) and path.resolve() == path
          and sha((path/'manifest.json').read_bytes()) == q['manifest'], '清单不符')
    run = RecordedRun(path)
    check(run.locked and run.status == 'complete' and run.manifest['campaign']['cid'] == CID
          and run.manifest['campaign']['slot'] == q['slot'] and run.run_id == q['token'], '来源或任务不符')
    window = q['window']
    file, = logs(path, 'glog/*/move_base/move_base_2*')
    with open_binary(path, str(file.relative_to(path))) as stream:
        glog = stream.read()
    with open_binary(path, 'native-planning.log') as stream:
        raw = stream.read()
    check(sha(glog) == window['glog_sha256'] and sha(raw) == window['native_sha256'], '原始日志摘要不符')
    _, _, indices = counter_log(path)
    observed = {CODE: [], WAIT: []}

    def collect(name, rec, *args):
        observed[name].append(rec['q26_observer'])

    rows, errors, waits, last = read_monitors(run, indices, q['dispatch_ms'], observe=monitor, collect=collect)
    check(last['planning_log_read']['offset'] == window['offset'] and len(rows) == q['frames']
          and digest(waits) == q['sequence_sha256'] and len(errors) == s['errors'] == s['cycles']
          and len(waits) == s['waits'] == q['order']['error_first'], '回读与已关窗次数或摘要不符')
    bounds = [window['wall_bounds_ns'], [last['monotonic_ns'] + v for v in s['source_offsets_ns']]]
    if q['after_frame']:
        bounds.append(q['after_frame']['dispatch_wall_bounds_ns'])
    low, high = min(a for a, _ in bounds), max(b for _, b in bounds)
    records = pairs(raw, glog, window['offset'], (low, high))
    facts = check_cycle(records, observed, [e['code'] for e in errors], high)
    check(len(facts['tail']) == window['after_end_errors']
          and sum(r['code'] == 4 for r in facts['tail']) == window['after_end_waits'], '尾部周期错位')
    check(all(v['unavailable'] == s['unavailable'][k].get('publication_sequence_number', 0)
              for k, v in facts['sequence'].items()), '源序号缺失计数不符')
    return dict(slot=q['slot'], source=q['source'], token=q['token'], manifest=q['manifest'],
                evidence=digest(q), **facts)


def audit(source):
    from wait_pause_review import DIAGNOSTICS, closed, verify
    root = source_directory(source)
    report = read(HERE/f'wait-pause-{source}.json')
    jobs, _ = closed(root)
    complete = report['complete']
    expected = DIAGNOSTICS | {4266} if complete else {read(HERE/f'wait-car-{source}.json')['slot']}
    check(report['source'] == source and report['scope'] == ('full' if complete else 'subset')
          and not report['unresolved'] and report['signed_off'] is False and type(complete) is bool
          and sorted(expected) == sorted(q['slot'] for q in report['runs']) == report['selected'],
          '必须使用完整的同一份关段或本车报告')
    selected = {q['slot']: q for q in report['runs']}
    results = []
    for entry, rec in jobs:
        if entry['slot'] not in expected:
            continue
        q = verify(root, entry, rec)
        check(digest(q) == digest(selected[entry['slot']]), '原件复核与关段报告不一致')
        if not complete:
            car = read(HERE/f'wait-car-{source}.json')
            check(q['source'] == car['source'] == source and not car['concerns']
                  and digest(q) == digest(car['wait']), '本车核对未通过')
        results.append(inspected(q))
    check(sorted(r['slot'] for r in results) == sorted(expected), '闭库车辆与报告不一致')
    return dict(source=source, scope=report['scope'], report_sha256=digest(report), runs=results,
                signed_off=False, note='仅核对实收控制周期和尾部调用边界。日志不证明尾部实际交付或全程零丢包。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    doc = audit(args.source)
    if args.check:
        check(digest(doc) == digest(read(args.check)), '控制日志前后界复算不一致')
    else:
        print(json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False))
