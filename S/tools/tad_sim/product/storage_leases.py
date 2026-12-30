"""Review a single SDK enqueue wait between two recorded C1 receipts.

All source clocks, SDK timerfd receipts, identities and counters must have
passed storage_audit first. This is neither a watchdog nor an adjustment.
"""
import math

from p2_product.deadline_audit import _check, _digest, _int, _match

_STEP = 50
_WALL_NS = 500_000_000
_SCOPE = 'c1_adjacent_receipts'


def _bounds(value):
    # lease_receive_s is a float. Enclose it with neighbouring representable
    # values, then round OUTWARDS before comparing to integer monotonic_ns.
    _check(type(value) is float and 0 < value < 2**63/1e9, '缺少有效 C1 接收时钟')
    low, d = math.nextafter(value, -math.inf).as_integer_ratio()
    high, e = math.nextafter(value, math.inf).as_integer_ratio()
    return low*10**9//d, -(-high*10**9//e)


def _point(ms, read, data, planner):
    sample, frame = read(ms)
    p = frame['p2']
    c = p['control']
    a, z = p['decision']['permission'], c['diagnostics']
    timer = data['planning']['steps'][ms//_STEP]['timer']
    source = frame['resources']['wall_ns']
    lo, hi = _bounds(sample['lease_receive_s'])
    _check(_match(sample, ms=ms, planner_pid=planner, lease_received=True, lease_reason='accepted',
                  authority_phase=a['phase']) and _digest(a['context']) == _digest(p['context'])
           and _int(a['grant'], 1) and _match(c['receipt'], grant=a['grant'])
           and _match(z, authority_reason=a['reason'], request_seq=ms//_STEP+1)
           and a['move'] is (a['phase']=='running')
           and (not sample['lease_enabled'] or a['move'])
           and (not sample['tracker_executed'] or sample['lease_enabled'])
           and (not a['move'] or not sample['accepted'] or sample['lease_enabled'])
           and timer['arm_done_ns'] <= lo <= hi <= source <= timer['read_before_ns'],
           f'{ms} ms 授权、实收或墙钟来源不符')
    # Keep absolute monotonic timestamps as strings across the JSON/JS boundary.
    return dict(sample, move=a['move'], grant=a['grant'], seq=z['request_seq'],
                arm_ns=str(timer['arm_ns']), arm_done_ns=str(timer['arm_done_ns']),
                wall_ns=str(source), read_before_ns=str(timer['read_before_ns']))


def _window(span, write, prev, nxt):
    ms = span['ms']
    a, b = write['before_ns'], write['after_ns']
    us = write['blocked_us_after'] - write['blocked_us_before']
    _check(_match(write, sdk_ms=ms) and _match(prev, ms=ms) and _match(span, count=1, wait_us=us)
           and write['blocked_after'] == write['blocked_before']+1 and _int(us)
           and int(prev['wall_ns']) <= a < b <= int(prev['read_before_ns'])
           and us*1000 <= b-a == span['append_ns']
           and int(prev['arm_ns'])+50_000_000-a == span['deadline_offset_ns'],
           '等待未绑定到这一帧的单次追加')
    ref = dict(ms=ms, before_ns=str(a), after_ns=str(b), wait_us=us)
    if nxt is None:
        return dict(ref, boundary='last', remainder_upper_ns=None)
    gap = nxt['lease_gap_s']
    _check(_match(nxt, ms=ms+_STEP, seq=prev['seq']+1, planner_pid=prev['planner_pid'])
           and int(prev['read_before_ns']) < int(nxt['arm_ns'])
           and type(gap) is float and gap > 0 and gap == nxt['lease_receive_s'] - prev['lease_receive_s']
           and (gap <= .5 or not nxt['lease_enabled'])
           and (not prev['lease_closed'] or nxt['lease_closed'])
           and nxt['grant'] >= prev['grant']
           and (prev['move']==nxt['move'] or nxt['grant']>prev['grant'])
           and (not (prev['move'] and nxt['move']) or nxt['grant']==prev['grant']),
           '相邻控制接收时钟、进程或状态不符')
    lo, hi = _bounds(prev['lease_receive_s'])
    nlo, nhi = _bounds(nxt['lease_receive_s'])
    _check(hi <= a < b < nlo and nhi-lo < 2**53, '追加不在同一对控制接收之间')
    left, right = lo + _WALL_NS, hi + _WALL_NS
    # A floored duration is a lower bound. Equality cannot prove coverage.
    if a < left and right < b and us*1000 > max(right-a, b-left):
        _check(gap > .5, '等待跨过 500 ms 与实收冲突')
        boundary = 'crossed'
    else:
        boundary = 'outside' if b < left or a > right else 'uncertain'
    return dict(ref, boundary=boundary, remainder_upper_ns=nhi-lo-us*1000)


def review(run_id, service, members, data, waits, controls, read):
    """Use verified motion reads. Lack of new evidence must not hide other valid panels."""
    try:
        clock = data['dispatch']['clock']
        _check(controls['full_readback'] is True and _match(
               clock, kind='CLOCK_MONOTONIC', resolution_ns=1, offset_ns=0)
               and data['dispatch']['coordinator_time_ns'] == clock['namespace']
               and data['writes']['clock']=='monotonic_ns'
               and all(r['token']==run_id for r in data.values())
               and all(_digest(data[k]['clock'])==_digest(clock) and
                       _match(members[k], token=run_id, pid=data[k]['pid']) for k in ('control','planning')),
               '无法配对同一运行的 C1 与归档时钟')
        planner = controls['samples'][0]['planner_pid']
        selected = [s for s in waits['spans'] if s['count']==1]
        writes = data['writes']['steps']
        last = (len(writes)-1)*_STEP
        points = {s['ms']+d for s in selected for d in (0, _STEP) if s['ms']+d<=last}
        samples = {t:_point(t, read, data, planner) for t in sorted(points)}
        first = controls['first_rejected']
        merged = {v['ms']:v for v in controls['samples']}
        merged.update(samples)
        _check(sum(not v['accepted'] for v in merged.values()) <= controls['rejected_frames']
               and all(v['accepted'] or first is not None and v['ms'] >= first['ms']
                       for v in merged.values()), '等待附近的回执与全量拒绝计数冲突')
        rows = [_window(s, writes[s['ms']//_STEP], samples[s['ms']], samples.get(s['ms']+_STEP))
                for s in selected]
        _check(len(rows)==waits['append_count'] and all(a['ms']<b['ms'] for a,b in zip(rows,rows[1:])),
               '帧内等待与续期对照数量不符')
        return dict(scope=_SCOPE, run_id=run_id, service=service, controller_pid=members['control']['pid'],
                    clock=clock, boundary_ns=_WALL_NS, receipts=list(samples.values()), rows=rows)
    except (KeyError, IndexError, TypeError, ArithmeticError, ValueError, AttributeError):
        return dict(scope=_SCOPE, unavailable='无法核对同源相邻回执、授权或入队时钟')
