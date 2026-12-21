"""无原生服务的计时边界、锁定与归因验证。"""
from unittest.mock import patch

import pytest

from adapter.q18_timing import TaskClock, settings
from campaign_results import assess
from history import RunArchive, read_run
from test_history import frame, manifest


def preset(batch=False, **limits):
    mode = 'batch' if batch else 'platform_check'
    return dict(manifest(recording='locked', mode=mode, record=True), step_ms=50,
                q18=dict(case='A', timing=settings(**limits)))


def sample(ms, speed=0., **extra):
    return dict(frame(ms, speed=speed), sdk_ms=ms, task_start_ms=3300 if ms >= 3300 else None,
                failed='', **extra)


@pytest.mark.parametrize('phase,end,kind,expected',[
    ('running',3450,'manual',False),('running',3500,'manual',True),
    ('paused',3550,'manual',True),('stepping',3550,'manual',True),
    ('running',3550,'release',False),('running',3550,'automatic',False),
    ('paused',3550,'step_error',False),('running',3550,'other',False),
    ('running',3550,'bad_json',False),('running',3550,'write_failure',False)])
def test_explicit_stop_after_total_deadline(tmp_path,phase,end,kind,expected):
    import json
    import uuid
    from control import Session
    from test_live_session import isolated_control
    token=uuid.uuid4().hex
    api=isolated_control(tmp_path)
    root=tmp_path/token
    root.mkdir()
    cfg=dict(preset(start_ms=100,total_ms=200),request_id=token)
    clock=TaskClock(cfg)
    for t in range(3300,end+1,50):
        f=sample(t)
        if t==3500:
            f['navigation']=dict(last_check=dict(kind='wait'))
        assert clock.step(f) is None
    job=api.sessions[token]=Session(token,root,manifest=cfg,phase=phase)
    api.active_token=token if kind!='other' else None
    if kind=='step_error':
        job.step_error='步进未确认'
    (root/'latest.json').write_text('{' if kind=='bad_json' else json.dumps(
        dict(status='recording',packet=dict(frame=f))))
    def stop(job,loading=False):
        file=root/'q18-stop.json'
        assert file.is_file()==expected
        if expected:
            receipt=json.loads(file.read_bytes())
            assert not clock.stopped(receipt,'other',f)
            for invalid in ({},[],{'total_ms':3500},dict(receipt,requested_ms=None)):
                assert not clock.stopped(invalid,token,f)
            assert not clock.stopped(dict(receipt,requested_ms=3450),token,f)
            assert not clock.stopped(dict(receipt,total_ms=3400),token,f)
            assert not clock.stopped(dict(receipt,requested_ms=end+50),token,f)
            result=clock.stopped(receipt,token,f)
            assert result['status']=='timeout' and not result['algorithm_failure']
            assert result['timeout']['sdk_ms']==3500 and receipt['requested_ms']==end
            assert result['timeout']['business_wait']==['等待区域许可']
        job.completed.set()
    api._stop_native=stop
    from contextlib import nullcontext
    with (patch('history._save',side_effect=OSError('disk')) if kind=='write_failure' else nullcontext()):
        (api.release if kind=='release' else api.stop)(dict(token=token,manual=kind!='automatic'))
    assert bool(job.diagnostics_error)==(kind in ('bad_json','write_failure'))
    assert job.completed.is_set()


@pytest.mark.parametrize('kind',['normal','damaged','incomplete','wrong_tick','aborted'])
def test_sdk_stop_requires_committed_last_tick(tmp_path,monkeypatch,kind):
    import json
    from pathlib import Path
    from unittest.mock import Mock
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]/'vendor/tad-python-sdk-1.0.0'))
    from module import T100Module
    from adapter.q18_timing import stop_receipt
    cfg=dict(preset(total_ms=200,start_ms=100),request_id='test')
    mod=T100Module(tmp_path,tmp_path)
    mod.task_clock=TaskClock(cfg)
    for t in range(3300,3501,50):
        f=sample(t)
        mod.task_clock.step(f)
    receipt=stop_receipt(cfg,f)
    (tmp_path/'q18-stop.json').write_text('{' if kind=='damaged' else json.dumps(receipt))
    mod.first_tick,mod.last_tick=3300,3550 if kind=='wrong_tick' else 3500
    mod.ticks=6 if kind=='incomplete' else 5
    mod.world=False
    mod.start=mod.goal=mod.native_reset=None
    mod.archive=archive=Mock(session=tmp_path,run_id='test',count=5,packet=dict(frame=f),path=tmp_path)
    if kind=='aborted':
        mod.close()
    else:
        mod.on_stop(Mock())
    if kind=='normal':
        archive.event.assert_called_once_with(200,0,'manual_stop',receipt)
        assert archive.finish.call_args.args[0]['status']=='timeout'
    else:
        archive.finish.assert_not_called()
        archive.interrupt.assert_called_once()
    assert mod.archive is None


@pytest.mark.parametrize('started,end,kind',[(False,13300,'start_ms'),(True,183300,'total_ms')])
def test_batch_deadlines_and_history(tmp_path, started, end, kind):
    config = preset(batch=True)
    clock = TaskClock(config)
    archive = RunArchive(tmp_path, config)
    for ms in range(0,end+1,50):
        f = sample(ms, .06 if started and ms == 8300 else 0.)
        with patch('time.monotonic', return_value=ms/1000 + (86400 if ms > 9000 else 0)):
            timeout = clock.step(f)
        if ms < end:
            assert not timeout and not f.get('timeout')
        for notice in f['q18']['notices']:
            archive.event(ms,0,'task_timeout',notice)
        archive.append(f)
    assert timeout['status']=='timeout' and not f['failed'] and not f['q18']['algorithm_failure']
    assert f['q18']['started_ms']==(8300 if started else None)
    assert f['q18']['timeouts']=={kind:end}
    archive.finish(timeout)
    run = read_run(tmp_path, archive.run_id)
    assert run.locked and run.outcome==timeout and run.status=='complete'
    assert run.at(end)['frame']['q18']==f['q18']
    assert [(e['sim_ms'],e['params']['kind']) for e in run.events]==[(end,kind)]
    result = dict(outcome=timeout, platform='通过', executed=True, triggered=True, last_ms=end,
                  reason=timeout['reason'])
    assert assess(result,{}, {})['algorithm']=='待判定'
    assert assess(result,{'collision':dict(value=1)}, {})['algorithm']=='失败'


def test_manual_wait_timeout_continues_then_explicit_failure():
    clock = TaskClock(preset())
    notices = []
    for ms in range(0,184001,50):
        f = sample(ms, .2 if ms == 14000 else 0.,
                   navigation=dict(last_check=dict(kind='wait' if ms < 14000 else 'allow')))
        if ms==184000:
            f['failed']=f['algorithm_failure']='原生规划拒绝任务'
        assert clock.step(f) is None
        notices.extend(f['q18']['notices'])
    assert [n['sdk_ms'] for n in notices]==[13300,183300]
    assert not any(n['batch'] for n in notices)
    assert notices[0]['business_wait']==['等待区域许可'] and notices[1]['business_wait']==[]
    assert f['q18']['started_ms']==14000 and f['q18']['algorithm_failure']=='原生规划拒绝任务'


def test_reject_gaps_restarted_clock_and_unlocked_batch():
    with pytest.raises(ValueError,match='锁定'):
        TaskClock(dict(preset(True),recording='auto'))
    with pytest.raises(ValueError,match='时限'):
        settings(start_ms=111)
    for f in [sample(3400), dict(sample(3350),task_start_ms=3350)]:
        clock=TaskClock(preset())
        clock.step(sample(3300))
        with pytest.raises(ValueError):
            clock.step(f)


def test_deadline_inclusive_and_clearance_counts_towards_total():
    for arrived in (True,False):
        clock=TaskClock(preset(True,start_ms=50,total_ms=100))
        assert clock.step(sample(3300)) is None
        assert clock.step(sample(3350,.051)) is None
        frame=dict(sample(3400),arrived=arrived,
                   world=dict(clearances=dict(q18_clear=dict(confirmed_ms=3400, trigger_ms=None))))
        timeout=clock.step(frame)
        assert bool(timeout)!=arrived
        assert frame['q18']['business_wait']==['停稳后等待清障']


def test_arrival_requires_continuous_stop_evidence():
    clock=TaskClock(preset())
    for ms in range(3300,5101,50):
        f=sample(ms, .06 if ms==4050 else .05, arrived=ms>=3750)
        clock.step(f)
        assert f['q18']['goal_stable_ms']==(5100 if ms==5100 else None)
