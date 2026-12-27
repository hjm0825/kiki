from copy import deepcopy
import pytest

from formal_passage_frames import timeline


TRACE = dict(passage=dict(final=dict(ms=1250),marks=dict(ld_entry=dict(ms=150)),stops=[
    dict(first=dict(ms=200),last=dict(ms=1200),confirmed=dict(ms=1200),resumed=dict(ms=1250))]),
    marks=dict(dispatch=0),signals=dict(ld_entry=dict(ms=150,source_ms=100,observed_ms=150)),
    objects={'1':dict(visible=50,forwarded=100)},sweep=dict(minimum={},violations={},unresolved=[]))
METRICS = dict(values=dict(jerk=dict(ms=200)),failures=dict(jerk=200),verdicts=dict(jerk='失败'))


def test_source_departure_and_metric_frames():
    frames = timeline(TRACE,METRICS)
    assert frames['ld_entry.source']==100 and frames['ld_entry']==150
    assert frames['stop.0.resumed']==1250 and frames['jerk.previous']==150
    assert frames['metric.jerk']==200


@pytest.mark.parametrize('change',[dict(source_ms=151),dict(source_ms=99),dict(ms=200)])
def test_no_rounding_or_retiming(change):
    trace = deepcopy(TRACE)
    trace['signals']['ld_entry'].update(change)
    with pytest.raises(ValueError):
        timeline(trace,METRICS)


def test_no_substitute_when_missing():
    with pytest.raises(ValueError):
        timeline(dict(TRACE,objects={'1':dict(forwarded=50)}),METRICS)
    with pytest.raises(ValueError):
        timeline(TRACE,dict(METRICS,failures=dict(jerk=250)))
