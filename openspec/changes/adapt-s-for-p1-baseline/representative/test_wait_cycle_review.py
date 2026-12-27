"""双日志的调用前界、尾部及部分可用发布序号，用合成例子独立检查。"""
import pytest

from wait_cycle_review import CODE, WAIT, check_cycle, pairs, sequences

# 本机 UTC+8 的 2026-12-26 16:23:50，精度为微秒。
T = 1798273430 * 10**9
BOUNDS = (T+500000, T+503000)
PREFIX = b'[move_base-2] '


def raw(us, src, text, thread=25):
    return f'I1226 16:23:50.{us:06} {thread} move_base.cpp:{src}] {text}\n'.encode()


def cycle(us, code=4, ok=True):
    data = raw(us, 3204, 'move_base:published DeciderOutput') if ok else b''
    data += raw(us+10, 3226, f'compute_velocity_command:0 setlimitok:{int(ok)}')
    data += raw(us+20, 3227, f'error_code:{code}')
    if code == 4:
        data += raw(us+30, 3274, 'error_obstacle_stop')
        data += raw(us+40, 3299, 'sleep 0 of 5000 seconds, and replan globalpath')
    return data


def prefixed(data):
    return b''.join(PREFIX+l for l in data.splitlines(keepends=True))


def sample(start=100, tail=cycle(600), before=None):
    here = cycle(start) if before is None else before
    return pairs(prefixed(here+tail), here+tail, len(prefixed(here)), BOUNDS)


def event(source, pub=None):
    return dict(source_timestamp_ns=T+source, publication_sequence_number=pub)


def readings(source=105000):
    return {CODE: [event(source)], WAIT: [event(150000)]}


def test_unique_source_and_tail():
    p = sample()
    v = check_cycle(p, readings(), [4], BOUNDS[1])
    assert v['tail_gaps_ns'] == [97000] and v['min_after_3204_ns'] == 4000
    assert v['min_before_3226_ns'] == 5000 and v['sequence'][CODE]['available'] == 0


@pytest.mark.parametrize('source', [99999, 101000, 110000, 110001])
def test_error_outside_bounds(source):
    with pytest.raises(ValueError):
        check_cycle(sample(), readings(source), [4], BOUNDS[1])


@pytest.mark.parametrize('earlier', [497, 500, 504])
def test_error_log_after_end_but_invocation_not_proved(earlier):
    # 3226 已在界外，也不能单凭这一行认定此前的发布调用在界外。
    with pytest.raises(ValueError):
        sample(tail=cycle(earlier))


def test_independent_anchors_are_conservative():
    with pytest.raises(ValueError):
        check_cycle(sample(), readings(), [4], T+599000)


@pytest.mark.parametrize('code', [0, 9])
def test_no_3204_on_early_return(code):
    v = sample(before=cycle(100, code, False), tail=b'')
    assert v[0]['begin_ns'] is None and v[0]['code'] == code
    with pytest.raises(ValueError):
        sample(tail=cycle(600, code, False))


@pytest.mark.parametrize('log', [
    cycle(600).replace(b'25 move_base.cpp:3204', b'26 move_base.cpp:3204'),
    cycle(600).replace(b'move_base:published', b'other:published'),
    cycle(600).replace(b'setlimitok:1', b'setlimitok:0'),
    cycle(600).split(b'\n', 1)[1],
    cycle(600)[:-1],
    cycle(600).splitlines(keepends=True)[0]+cycle(600),
    cycle(600).replace(b'error_code:4', b'error_code:-1'),
    cycle(600).replace(b'error_code:4', b'error_code:9'),
    cycle(600).replace(b'error_obstacle_stop', b'other'),
    cycle(600).replace(b'compute_velocity_command:0', b'compute_velocity_command:1'),
])
def test_bad_branch(log):
    with pytest.raises(ValueError):
        sample(tail=log)


def test_both_logs_and_position():
    here = cycle(100)
    data = here+cycle(600)
    native = prefixed(data)
    with pytest.raises(ValueError):
        pairs(native, data.replace(b' 25 ', b' 26 '), len(prefixed(here)), BOUNDS)
    with pytest.raises(ValueError):
        pairs(native, data, len(prefixed(here))+len(prefixed(cycle(600)).splitlines(keepends=True)[0]), BOUNDS)
    with pytest.raises(ValueError):
        check_cycle(sample(), readings(), [0], BOUNDS[1])


@pytest.mark.parametrize('n', [9, 10, 11, 13, 14])
def test_sequence_interrupted(n):
    with pytest.raises(ValueError):
        sequences({CODE: [event(1, 10), event(2), event(3, n)], WAIT: []})


def test_partial_receipts_preserve_order_and_unknown():
    data = {CODE: [event(1, 10), event(2), event(3, 12)], WAIT: [event(4),event(5, 10)]}
    obs = sequences(data)
    assert obs[CODE]['available'] == 2 and obs[CODE]['unavailable'] == 1
    assert obs[WAIT]['available'] == 1 and obs[WAIT]['unavailable'] == 1
