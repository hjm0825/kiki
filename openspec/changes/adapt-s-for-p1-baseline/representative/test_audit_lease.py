"""门控与实测运动按同一仿真步关联，保留保护停车与原始回执。"""
from copy import deepcopy

import pytest

import audit_lease
import review_index


def frame(n, speed, accepted=True, *, stale=False):
    return dict(sim_ms=n*50, sdk_ms=n*50, speed=speed, x=n*.001, y=0., acceleration=0.,
                tracker_reason='stale_state' if stale else 'tracking',
                control=dict(accepted=accepted, lease_age=dict(wall_only_expired=not accepted)))


def test_protective_stop_is_moving_before_applying_control():
    frames=[frame(0,.119), frame(1,0.,False,stale=True), frame(2,0.,False,stale=True),
            frame(3,0.,stale=True), frame(4,0.)]
    spans,stale=audit_lease.windows(frames,5)
    assert len(spans)==1 and not spans[0]['moving']
    assert spans[0]['braked']==[dict(ms=50,travel_m=.001)]
    assert spans[0]['before']['speed']==.119 and spans[0]['after']['ms']==150
    assert stale==[dict(first=50,last=150,moving=True)]


def test_rejections_at_rest_and_while_moving_do_not_merge():
    v=[frame(0,0.),frame(1,0.,False),frame(2,.1),frame(3,.06,False),frame(4,0.,False)]
    spans,stale=audit_lease.windows(v,len(v))
    assert not stale and not spans[0]['moving'] and not spans[0]['braked']
    assert spans[1]['moving']==[150] and spans[1]['braked'][0]['ms']==200
    assert spans[1]['after'] is None


def test_stale_state_can_precede_executor_refusal():
    spans,stale=audit_lease.windows([frame(0,.1),frame(1,.0,stale=True)],2)
    assert not spans and stale[0]['moving']


@pytest.mark.parametrize('fault',['clock','sample','finite'])
def test_cannot_interpolate_missing_samples(fault):
    samples=[frame(0,.2),frame(1,0.,False)]
    if fault=='clock':
        samples[1]['sdk_ms']=100
    if fault=='finite':
        samples[1]['speed']=float('nan')
    with pytest.raises(ValueError):
        audit_lease.windows(samples,3 if fault=='sample' else 2)


def test_654_cc_and_control_receipt():
    body=review_index.read(review_index.HERE/'control-654-68900-69500.json')
    f={v['ms']:v for v in body['frames']}
    first=body['requests']['1403']
    assert first['tracker']['reason']=='stale_state' and first['command']['brake']==1.
    assert first['command']['ns']<f[69100]['receipt']['ns']
    assert [k for k,v in f.items() if not v['control']['accepted']]==[69100,69150,69200]
    assert f[69050]['speed']>.05 and f[69100]['speed']==0. and f[69450]['tracker']=='tracking'
    assert f[69100]['control']['lease_age']['wall_only_expired']
    assert all(v['plan_valid'] for v in f.values())


def test_control_findings_attach_only_to_the_same_locked_record(tmp_path,monkeypatch):
    row=dict(slot=654,kind='original',source='foo',token='token',result_digest='rs',archive_digest='ar')
    ck=dict(records=[row],source='foo')
    report=dict(source='foo',records=review_index.digest([row]),investigate=[654],
                runs=[dict(token='token',slot=654,kind='original',source='foo',frames=11,result='rs',archive='ar',
                           platform='通过',algorithm='失败',stale=[dict(first=50,last=50,moving=True)],motion=[],halt=None)])
    monkeypatch.setattr(review_index,'HERE',tmp_path)
    (tmp_path/'lease-foo.json').write_text(review_index.compact(report))
    raw={654:dict(slot=654,token='token',origin='foo',kind='原始',count=11,status='失败',platform='通过',
                  links={},cid='A',triggered=True)}
    out=deepcopy(raw)
    review_index.attach_lease_review(ck,out)
    assert out[654]['lease_review']['comparison']==[] and out[654]['status']=='失败'
    raw[654]['token']='wrong'
    with pytest.raises(ValueError):
        review_index.attach_lease_review(ck,raw)
