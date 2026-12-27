"""通过实际 TadRosRuntime、Wire 和离线 Audit 复现同帧竞态。"""
import base64
from hashlib import sha256
from unittest.mock import patch
import zlib

import pytest
from stopped4276 import timing_probe as t
from restart4276.test_shared import baseline,union,U,V


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def check(t,path,mode,point,topics,*,wire_only=False):
    raw=union(mode)
    calls=[]
    events=[]
    rt=t.fixture(path,raw,events)
    r=rt.lp_restart
    r.sent.update(baseline=baseline())
    def checked(ctx):
        assert ctx.check_endpoints()==t.D['after']
        events.append('confirmed_endpoints')
    r.readback=checked
    expected_pending=mode in ('trajectory','input','result','both')
    unbound=mode=='no_outputs' or mode=='undiscovered' and t.U in topics
    guarded=expected_pending or unbound
    previous=None
    if point in ('post_spin','at_drain') and expected_pending:
        r.sent['ms']=0
        r.offline['ms']=50
        r.last=rt.sim_ms=r.spawned['ms']=r.stamps['starting']=t.PREVIOUS-50
        rt._spin=rt._drain_ready=lambda *args:None
        with patch.object(t.lp,'born',return_value=10):
            previous=rt.step(t.PREVIOUS,[])['lp_restart']['graph']
        assert previous['pending'] and r.held is None and not r.future
    wire=rt.wire
    received={}
    for k,cls,cb in [(t.U,t.runtime.TrajectoryInfos,rt._on_plan),(t.V,t.runtime.PlanningResult,rt._on_compute)]:
        msg=cls()
        if k==t.U:
            msg.header.stamp=t.runtime._stamp(t.T+t.runtime._CLOCK_ORIGIN_MS)
        else:
            msg.compute_stamp=t.runtime._stamp(t.T+t.runtime._CLOCK_ORIGIN_MS)
            msg.result_stage=cls.CONTROL_STAGE
            msg.compute_result_valid=True
        received[k]=(wire.subscribe(cls,k,cb,10),t.serialize_message(msg),msg)
    phases=iter(['pre_spin','pre_drain','post_spin','post_drain'])
    def deliver(stage):
        events.append(stage)
        if stage!=point:
            return
        for key in topics:
            calls.append(key)
            cb,payload,msg=received[key]
            if wire_only:
                wire.save(key,msg,'S.rx',payload)
            else:
                cb(payload)
            if guarded and not (mode=='undiscovered' and key==V):
                assert rt.plan is None and not rt.pending_plans and not rt.compute_results
    rt._spin=rt._drain_ready=lambda *a,**kw:deliver(next(phases))
    drain=wire.drain
    def finish():
        deliver('at_drain')
        return drain()
    wire.drain=finish
    result=None
    error=None
    with patch.object(t.lp,'born',return_value=10):
        try:
            result=rt.step(t.T,[])
        except ValueError as exc:
            error=str(exc)
            assert 'LP 身份未核实期间收到规划输出' in error
    assert calls==list(topics) and not r.future
    fail=bool(topics) and guarded
    file=rt.run_dir/'lp-rejection.json'
    assert fail==r.refused==file.is_file()==(error is not None)==(result is None)
    stage=None
    if fail:
        prior=sha(file)
        report=t.lp.read(file)
        stage=report['stage']
        assert report['prior']==previous and not report['accepted'] and not report['requested']
        assert report['reason']==error and report['ms']==t.T and report['observations']['raw']==raw
        assert report['version']==t.identity.SHARED_VERSION and report['process']['sent']['baseline']==baseline()
        assert bool(report['observations']['pending'])==expected_pending
        assert rt.plan is None and not rt.pending_plans and not rt.compute_results
        assert stage==('raw' if point.startswith('pre') else
               'pending-output-at-frame-end' if point=='at_drain' else 'pending-output-after-spin')
        rows=report['rejected_outputs']
        comparison=dict(lp_restart=dict(phase='starting',receipt=None,graph=report['observations']),wire=rows)
        assert not t.replay_offline(comparison)
        try:
            r.step(rt)
        except ValueError as exc:
            assert '已拒绝' in str(exc)
        else:
            raise AssertionError('拒绝后再次执行')
        assert sha(file)==prior and list(rt.run_dir.iterdir())==[file]
    else:
        assert t.replay_offline(result) and not file.exists() and r.held is None
        assert bool(result['lp_restart']['graph']['pending'])==expected_pending
        assert ('confirmed_endpoints' in events)==(mode=='named')
        assert result['lp_restart']['graph']['joint']==(mode=='named')
        rows=result['wire']
        if topics:
            assert bool(rt.pending_plans or rt.compute_results or rt.plan)
    assert set(rows)==set(topics)
    for i,k in enumerate(topics,1):
        row,=rows[k]
        assert row['sequence']==i and row['source']=='S.rx' and row['type']==t.identity.TYPES[k]
        assert row['observed_sdk_ms']==(t.PREVIOUS if point.startswith('pre') else t.T)
        assert zlib.decompress(base64.b64decode(row['cdr_zlib'],validate=True))==received[k][1]
        if k==t.U and not wire_only:
            assert row['publishers_at_callback']
    return dict(graph=mode,point=point,topics=topics,wire_only=wire_only,refused=fail,
                checked_prior=previous is not None,stage=stage,verified_payloads=len(rows),agrees_with_audit=True)



@pytest.mark.parametrize('mode',['trajectory','input','result','both','unknown','missing','named','no_outputs'])
@pytest.mark.parametrize('point',['pre_spin','pre_drain','post_spin','post_drain','at_drain'])
@pytest.mark.parametrize('topics',[(U,),(V,),(U,V),(V,U)])
def test_all_points(tmp_path,mode,point,topics):
    check(t,tmp_path,mode,point,topics)


@pytest.mark.parametrize('mode',['trajectory','input','result','both','unknown','missing','named','no_outputs','undiscovered'])
def test_empty_wire(tmp_path,mode):
    check(t,tmp_path,mode,'none',())


@pytest.mark.parametrize('mode',['trajectory','input','result','both','no_outputs'])
def test_wire_only(tmp_path,mode):
    check(t,tmp_path,mode,'at_drain',(U,V),wire_only=True)


@pytest.mark.parametrize('topic',[U,V])
@pytest.mark.parametrize('point',['pre_spin','pre_drain','post_spin','post_drain','at_drain'])
def test_require_dual_observation_of_output(tmp_path,topic,point):
    check(t,tmp_path,'undiscovered',point,(topic,))
