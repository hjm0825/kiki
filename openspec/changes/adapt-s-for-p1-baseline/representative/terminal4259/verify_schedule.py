"""独立检查末帧的 Wire.drain()，只对本帧实收负责。

调用方从本帧之外提供前序号、前帧界、原截止和预期的 E/W 子序列。
不能凭这张表推定线程已退出、原截止未移动、消息级 GID 或完整控制周期。
"""
import base64
import re
import struct
import zlib


E = '/nav_error_code'
W = '/obstime_count'
TYPES = {E: 'std_msgs/msg/Int16', W: 'geometry_msgs/msg/PointStamped'}
COMPLETION = ('wire_end_ns', 'graph_end_ns', 'callback_end_ns')


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _int(value, minimum=1):
    return type(value) is int and value >= minimum


def _step(value):
    return type(value) in (int, float) and value >= 0 and value % 50 == 0


def _global_rows(packet, before, previous, stamp, frame_ms):
    """先核各通道内部次序，再按原序号索引，不用时钟、话题或预期排序。"""
    status, wire = packet['wire_status'], packet['wire']
    last = status['last_sequence']
    _check(isinstance(wire, dict) and _int(last, before), 'Wire 末序号错误')
    by_seq = {}
    for topic, rows in wire.items():
        _check(isinstance(topic, str) and topic and isinstance(rows, list), 'Wire 通道格式错误')
        floor = before
        for rec in rows:
            seq = rec['sequence']
            _check(_int(seq) and floor < seq <= last and seq not in by_seq,
                   f'{topic} 原通道逆序、序号重复或越界 {seq}')
            by_seq[seq] = topic, rec
            floor = seq
    _check(len(by_seq) == last-before, 'Wire 全局序号有缺口或末序号不符')
    observed = frame_ms-50
    for seq in range(before+1, last+1):
        topic, rec = by_seq[seq]
        ns, at = rec['monotonic_ns'], rec['observed_sdk_ms']
        _check(_int(ns) and previous < ns < stamp, f'序号 {seq} 全局单调时钟倒退或越出原帧')
        _check(_step(at) and observed <= at <= frame_ms, f'序号 {seq} SDK 时刻倒退或越界')
        _check(topic in TYPES or 'q26_observer' not in rec, f'序号 {seq} 非目标通道混入监听元数据')
        observed, previous = at, ns
        yield topic, rec


def _payload(topic, rec):
    """只核本机 CDR 形态和等待的仿真时钟，计次与复位仍须对照整车控制日志。"""
    size = 8 if topic == E else 44
    inflater = zlib.decompressobj()
    raw = inflater.decompress(base64.b64decode(rec['cdr_zlib'], validate=True), size+1)
    tag = f"{topic} 序号 {rec['sequence']}"
    _check(inflater.eof and not inflater.unused_data and len(raw) == size
           and raw[:4] == b'\x00\x01\x00\x00', tag+' 原始 CDR 不符')
    if topic == E:
        return dict(code=struct.unpack_from('<h', raw, 4)[0])
    sec, ns, length = struct.unpack_from('<iII', raw, 4)
    at = sec*1000 + ns//1_000_000 - 1000
    _check(length == 1 and raw[16] == 0 and ns < 10**9 and ns % 50_000_000 == 0
           and 0 <= at <= rec['observed_sdk_ms'], tag+' 等待源戳或坐标系错误')
    limit, elapsed, left = struct.unpack_from('<ddd', raw, 20)
    _check(limit == 5000 and elapsed.is_integer() and 0 <= elapsed <= limit and left == limit-elapsed,
           tag+' 等待参数或余量错误')
    return dict(stamp_ms=at, elapsed=elapsed)


def _endpoint(topic, meta, writer, gids, tag):
    graph = meta['publishers_at_callback']
    _check(type(graph) is list and len(graph) == 1 and type(graph[0]) is list
           and len(graph[0]) == 4 and graph[0][:3] == ['/', writer, TYPES[topic]],
           tag+' 发布端点数量或身份异常')
    gid = graph[0][3]
    _check(type(gid) is str and re.fullmatch('[0-9a-f]{48}', gid) and int(gid, 16) != 0,
           tag+' 端点 GID 无效')
    _check(gids.setdefault(topic, gid) == gid and len(set(gids.values())) == len(gids),
           tag+' 端点变化或两话题共用 GID')


def _timing(q, rec, previous, stamp, frame_ms, tag):
    phase, rnd, timeout = q['phase'], q['round'], q['timeout_ns']
    start, wall, end = q['round_started_ns'], q['round_wall_ns'], q['round_clock_end_ns']
    take, taken, wire = q['take_mono_ns'], q['take_wall_ns'], rec['monotonic_ns']
    _check(phase in ('pre', 'post') and _int(rnd) and _int(timeout, 0)
           and timeout <= (5_000_000 if phase == 'pre' else 2_000_000)
           and _step(q['sim_ms']) and q['sim_ms'] == frame_ms
           and rec['observed_sdk_ms'] == frame_ms-(50 if phase == 'pre' else 0),
           tag+' 监听阶段、轮号、SDK 步或等待参数异常')
    _check(all(_int(i) for i in (start, wall, end, take, taken))
           and previous < start <= end <= take <= wire < stamp and wall <= taken,
           tag+' 选择、取出与记录未落在原帧内')
    done = None
    if phase == 'post':
        wire_end, graph_end, done = (q.get(k) for k in COMPLETION)
        _check(all(_int(v) for v in (wire_end, graph_end, done))
               and wire < wire_end < graph_end < done < stamp,
               tag+' 录制、端点查询或回调完成时刻缺失、逆序或越过原截止')
    else:
        _check(not any(k in q for k in COMPLETION), tag+' 步前回调混入末帧交接时钟')
    source, received, pub = (q[k] for k in (
        'source_timestamp_ns', 'received_timestamp_ns', 'publication_sequence_number'))
    _check(_int(source) and source <= taken and (received is None or
           (_int(received, 0) and (received == 0 or source <= received <= taken)))
           and (pub is None or _int(pub, 0)), tag+' 源时间、接收时间或发布序号矛盾')
    # 同一轮的墙钟与单调时钟需要一个共同偏移。不同轮允许各自的偏移。
    anchor = (start, wall, end, phase, timeout)
    interval = (max(wall-end, taken-wire), min(wall-start, taken-take))
    return dict(round=rnd, anchor=anchor, interval=interval, phase=phase, take=take,
                taken=taken, wire=wire, done=done, source=source, received=received, pub=pub)


def _review(packet, stamp, before, previous, frame_ms, expected, writer):
    _check(_int(before, 0) and _int(previous, 0) and _int(stamp) and previous < stamp
           and _step(frame_ms), '前序号、前帧界、原截止或 SDK 步错误')
    _check(type(writer) is str and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', writer)
           and writer != '_NODE_NAME_UNKNOWN_', '发布节点名无效')
    _check(type(expected) in (tuple, list), '请提供独立的预期列表')
    names = {'E': E, 'W': W, E: E, W: W}
    wanted = [names[k] for k in expected]
    status = packet['wire_status']
    for topic in TYPES:
        since = status['monitor_since_ms'][topic]
        _check(status['watched'].count(topic) == 1 and topic not in status['unsupported']
               and _step(since) and since <= frame_ms and (writer != 'move_base' or since == 0),
               topic+' 原监听未登记或存在冲突')
    events, gids, reverse, publication = [], {}, [], {}
    wire_times = []
    applied = []
    prior = None
    last_wait = -1
    for topic, rec in _global_rows(packet, before, previous, stamp, frame_ms):
        wire_times.append(rec['monotonic_ns'])
        if topic == '/sim/applied_control':
            applied.append(rec['sequence'])
        if topic not in TYPES:
            continue
        seq = rec['sequence']
        tag = f'{topic} 序号 {seq}'
        _check(len(events) < len(wanted) and wanted[len(events)] == topic, tag+' 偏离预期实收顺序')
        _check(rec['source'] == 'S.monitor' and rec['type'] == TYPES[topic] and rec['clock'] == 'raw_only'
               and rec['clock_origin_ms'] == 1000 and rec['sdk_ms'] is rec['ros_ns'] is None
               and rec['observed_sdk_ms'] >= status['monitor_since_ms'][topic], tag+' 原监视来源错误')
        q = rec['q26_observer']
        _endpoint(topic, q, writer, gids, tag)
        data = _payload(topic, rec)
        if topic == W:
            _check(data['stamp_ms'] >= last_wait, tag+' 仿真源戳倒退')
            last_wait = data['stamp_ms']
        item = _timing(q, rec, previous, stamp, frame_ms, tag)
        lo, hi = item.pop('interval')
        if prior is not None:
            _check(item['take'] > (prior['done'] or prior['wire']) and item['taken'] >= prior['taken']
                   and item['source'] > prior['source'], tag+' 两路取数重叠或源时间重复、逆序')
            if prior['received'] and item['received'] and item['received'] < prior['received']:
                reverse.append([prior['sequence'], seq])
        if prior and item['round'] == prior['round']:
            _check(topic not in seen and item['anchor'] == prior['anchor'], tag+' 同轮重复或快照不一致')
            lo, hi = max(lo, low), min(hi, high)
        else:
            _check(not prior or (item['round'] > prior['round'] and
                   item['anchor'][0] > (prior['done'] or prior['wire'])), tag+' 监听轮序逆转或重叠')
            seen = set()
        _check(lo <= hi, tag+' 该轮与取数时钟无共同偏移')
        seen.add(topic)
        low, high = lo, hi
        pub = item['pub']
        if pub:
            _check(pub == publication.setdefault(topic, pub), tag+' 已知发布序号与通道实收数量不符')
        if topic in publication:
            publication[topic] += 1
        item.update(topic=topic, sequence=seq, **data)
        events.append(item)
        prior = item
    _check(len(events) == len(wanted), '原窗口缺少预期回调')
    last = status['last_sequence']
    return dict(ok=True, previous_stamp=previous, stamp=stamp, frame_ms=frame_ms,
                before_sequence=before, wire_times=wire_times, applied_sequences=applied,
                sequence_range=[before+1, last] if last > before else [], rows=last-before,
                events=events, received_reverse=reverse, publisher_gids=gids,
                message_gid_verified=False, writer_name=writer)


def verify(packet, stamp, *, before_sequence, previous_stamp, frame_ms, expected_topics, writer_name):
    """供隔离探针调用。expected_topics 仅列两路预期，允许空帧、跨帧和无等待周期。"""
    try:
        return _review(packet, stamp, before_sequence, previous_stamp, frame_ms, expected_topics, writer_name)
    except (KeyError, TypeError, IndexError, AttributeError, zlib.error) as exc:
        raise ValueError(f'监听原始凭证缺项或格式不符 {exc}') from exc


def verify_listener(verdict, listener):
    """将 verify 的结果与另存的 wait_terminal_listener 核对。原截止始终来自 verify 调用方。"""
    try:
        t0, t1 = listener['start_ns'], listener['first_wait_ns']
        returned = listener['first_wait_return_ns']
        cut, end = listener['cut_ns'], listener['returned_ns']
        nr, count = listener['round_before'], listener['rounds']
        before, after = listener['sequence_before'], listener['sequence_after']
        seqs = listener['sequences']
    except (KeyError, TypeError) as exc:
        raise ValueError(f'末帧交接凭证缺项 {exc}') from exc
    _check(verdict['ok'] is True and all(_int(v) for v in (t0, t1, returned, cut, end, count))
           and verdict['previous_stamp'] < t0 < t1 < returned < cut == verdict['stamp'] < end
           and _step(listener.get('ms')) and listener['ms'] == verdict['frame_ms'],
           '交接或归还时钟、原截止与帧不符')
    floor, times = verdict['before_sequence'], verdict['wire_times']
    _check(_int(nr, 0) and _int(before, floor) and _int(after, before) and after == floor+len(times)
           and all((n <= before and ns < t0) or (n > before and ns > t0)
                   for n, ns in enumerate(times, floor+1)), '原始全局序号与交接时刻不符')
    if verdict['applied_sequences']:
        _check(verdict['applied_sequences'] == [before], '施加控制与监听交接之间混入其他记录')
    events = verdict['events']
    _check(type(seqs) is list and all(_int(s) for s in seqs)
           and seqs == [e['sequence'] for e in events if e['phase'] == 'post'],
           '交接记录缺失、重复或混入步前监听')
    for e in events:
        if e['phase'] == 'pre':
            _check(e['round'] <= nr and e['sequence'] <= before and (e['done'] or e['wire']) < t0,
                   '步前回调与交接冲突')
            continue
        start, _, clock_end, _, timeout = e['anchor']
        _check(nr < e['round'] <= nr+count and before < e['sequence'] <= after
               and t0 < start and returned < e['take']
               and (timeout == 0 and clock_end <= t1 if e['round'] == nr+1
                    else timeout <= 2_000_000 and returned < start),
               f"交接轮号、首次等待与实收时序冲突，原序号 {e['sequence']}")
    rounds = sorted({e['round'] for e in events if e['phase'] == 'post'})
    # 无回调的轮次可能因截止或 guard 结束，不能据此判定没有发布。
    return dict(ok=True, start_ns=t0, first_wait_ns=t1, first_wait_return_ns=returned,
                cut_ns=cut, returned_ns=end, rounds=count, observed_rounds=len(rounds),
                rounds_with_callbacks=rounds, first_round_observed=nr+1 in rounds,
                post_sequences=seqs[:])
