"""冻结的旧档与反例。分开检查限值方向、来源帧和控制保护。"""
import pytest

from failure_review import metric_check, long_steps, render
from review_index import EVIDENCE, read


def test_frozen_failure_population_and_independent_reasons():
    body = render(EVIDENCE/'snapshot-R1-4111')
    assert '5,689 个适用指标' in body
    assert '| cpu_pct 未达标 | 123 |' in body and '| 加加速度 | ≤10 m/s³ | 127 | 127 |' in body
    assert '| 规划耗时 P95 | ≤60 ms | 127 | 126 |' in body
    assert '69100' not in body and '[69050]' in body and '0.119 → 0.000 | 运动中拒控' in body


@pytest.mark.parametrize('fault', ['none', 'inverted', 'unit', 'missing', 'clock', 'not_numeric',
                                   'roundoff', 'roundoff_size', 'value', 'same', 'claim'])
def test_units_limits_roundoff_and_exact_failure_frame(fault):
    rules = dict(x=dict(unit='m', limit=3., direction='higher', dimension='a'),
                 accel=dict(unit='m/s²', limit=3., direction='lower', dimension='b'))
    item = dict(metrics=dict(x=dict(value=2.99, unit='m', dimension='a', ms=100),
                             accel=dict(value=3.+5e-13, unit='m/s²', dimension='b', ms=50)),
                review=dict(accel_roundoff_mps2=(3.+5e-13)-3.), last_ms=200, verdicts=dict(x='失败', accel='通过'))
    if fault == 'none':
        assert metric_check(item, rules, 9) == {'x': (2.99, 9, 100)}
        return
    if fault == 'inverted':
        rules['x']['direction'] = 'lower'
    elif fault == 'unit':
        rules['x']['unit'] = 'cm'
    elif fault == 'missing':
        item['verdicts'].pop('x')
    elif fault == 'clock':
        item['metrics']['x']['ms'] = 101
    elif fault == 'not_numeric':
        item['metrics']['x']['value'] = float('nan')
    elif fault == 'roundoff':
        item['review'].clear()
    elif fault == 'roundoff_size':
        item['metrics']['accel']['value'] = 3.0001
        item['review']['accel_roundoff_mps2'] = 3.0001-3.
    elif fault == 'value':
        item['metrics']['x']['value'] = 3.
    elif fault == 'same':
        item['not_applicable'] = {'accel': '未核'}
    else:
        item['verdicts']['x'] = '通过'
    with pytest.raises(ValueError):
        metric_check(item, rules, 9)


def test_wait_classification_checks_both_frames_and_exact_run():
    records = read(EVIDENCE/'checkpoint-R1-s-q11-gdiqheyv.json')['records']
    for slot, state in [(4115, '运动中拒控'), (4118, '运动中拒控'), (4119, '低速或停稳时拒控')]:
        rec, = [q for q in records if q['slot'] == slot]
        u = dict(frame_count={4115:3646,4118:3644,4119:3647}[slot],
                 platform='通过' if slot == 4119 else '证据不足', last_ms=182300)
        entries = list(long_steps(rec, u))
        assert len(entries) == 1 and state in entries[0]
        with pytest.raises(ValueError):
            list(long_steps(dict(rec, token='错配'), u))
