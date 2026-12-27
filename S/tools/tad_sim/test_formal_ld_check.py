"""LD 快照和转发的取证边界。"""
import pytest

from probes.formal_ld_check import reconcile, snapshots


SAMPLE = dict(sample_ms=13250., received_ms=13250., snapshot_ms=13300., objects=2)
LOG = dict(count=2, predictions=202, received=1, age_s=.05)
IDS = ['1073741825', '1073741826']


def test_labels_can_be_sorted_by_relevance():
    assert reconcile(SAMPLE, IDS[::-1], LOG, IDS, 13300) == '已核对'


def test_no_inference_from_count_without_id_or_log():
    assert reconcile(SAMPLE, IDS[:1], LOG, IDS, 13300) == '目标标签不完整'
    assert reconcile(SAMPLE, IDS, None, IDS, 13300) == '缺输入日志'


@pytest.mark.parametrize('key,value', [('sample_ms', 13251), ('sample_ms', 13300),
    ('received_ms', 13200), ('received_ms', 13350), ('snapshot_ms', 13350),
    ('objects', 3), ('sample_ms', float('nan'))])
def test_wrong_frame_or_stamp(key, value):
    with pytest.raises(ValueError):
        reconcile(dict(SAMPLE, **{key:value}), IDS, LOG, IDS, 13300)


@pytest.mark.parametrize('labels', [IDS * 2, IDS[:1] * 2, IDS[:1] + ['1073741827']])
def test_wrong_or_duplicate_labels(labels):
    with pytest.raises(ValueError):
        reconcile(SAMPLE, labels, LOG, IDS, 13300)


@pytest.mark.parametrize('key,value', [('count', 1), ('predictions', 201), ('received', 0),
                                       ('age_s', .051), ('age_s', float('nan'))])
def test_missing_or_mismatched_log_data(key, value):
    with pytest.raises(ValueError):
        reconcile(SAMPLE, IDS, dict(LOG, **{key:value}), IDS, 13300)


def test_rounded_logging_is_not_a_frame_of_tolerance():
    assert reconcile(SAMPLE, IDS, dict(LOG, age_s=.05049), IDS, 13300) == '已核对'


def test_log_rollover_rejects_repeat(tmp_path):
    glog = tmp_path / 'glog'
    glog.mkdir()
    line = ('[动态绕障] [输入快照] seq=109 received_perception=1 age_perception=0 '
            'objects=2 prediction_points=202 geometry_fallback=0\n')
    (glog / 'local_decision_20261221-a').write_text('other\n' + line)
    assert snapshots(tmp_path)[109]['line'] == 2
    (glog / 'local_decision_20261221-b').write_text(line)
    with pytest.raises(ValueError, match='重复'):
        snapshots(tmp_path)
