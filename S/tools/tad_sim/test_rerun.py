"""Verify that closed-loop runs start solely from the archived initial state."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from history import RunArchive, read_run
from live_session import LiveSession
from module_binding import check_prepared
from rerun import dispatch
from runtime_diagnostics import RuntimeDiagnostics
from test_navigation_check import nav


@pytest.fixture
def original(nav,monkeypatch):
    api=nav
    api.catalog['C1.0.0'].values.update({'c1_control/lookahead_base':0.5,'c1_control/lookahead_max':2.5})
    api.catalog['C1.0.0'].rules={'gain':dict(effect='next_start',limits={'gt':0})}
    api.scene_config(dict(api.query,action='migrate',request_id='m',legacy='old',revision=0,defaults_revision=0))
    api.modules=SimpleNamespace(resolve=lambda *args:dict(id=1,name='test'))
    monkeypatch.setattr('control.verify',lambda root,name:dict(id=name,interface='tad',protocol_sha256='same'))
    token='e'*32
    api.prepare_v2(dict(request_id=token,mode='manual',scene_id=1,revision=1,goal_wgs84=api.goal))
    m=api.sessions[token].manifest
    telemetry=RuntimeDiagnostics(api.state,'http://localhost',m)
    archive=RunArchive(api.runs,m,token)
    tune=dict(role='control',key='gain',version='C1.0.0',value=2)
    r=dict(event='t1',scene_epoch=34,at_ms=50,tune=tune)
    for t in (0,50,100):
        if t==100:
            archive.event(t,0,'manual_request',r)
            archive.event(t,0,'tuning',dict(event='t1',status='next_start'))
        archive.append(dict(sim_ms=t,sdk_ms=50+t,x=0,y=0,yaw=0,speed=0,manual_requests=[r] if t==100 else []))
        telemetry._apply(dict(stepMessage=dict(timestamp=50+t,msgInfo=[dict(topic='LOCATION')]),moduleStatus=[]))
    (archive.path/'sdk-execution.json').write_text(json.dumps(dict(steps=3,first_sdk_ms=50,last_sdk_ms=150)))
    (archive.path/'module-readback.json').write_text(json.dumps(dict(token=token,parameters=api.catalog['C1.0.0'].values,differences={})))
    archive.finish(dict(arrived=True))
    telemetry.close()
    api.original=read_run(api.runs,token)
    api.base=dict(baseline_id=token)
    api.preview=lambda **edits:api.rerun_check(dict(api.base,changes=edits))
    assert api.original.audit()['gaps']==[]
    return api


def launch(api,policy='auto',**edits):
    preview=api.preview(**edits)
    assert preview['runnable'],preview['blockers']
    body=dict(api.base,mode='manual',request_id='b'*32,changes=edits,checked_digest=preview['checked_digest'])
    if policy!='auto':
        body['recording']=policy
    reply=api.prepare_v2(body)
    assert api.prepare_v2(body)==reply and reply['recording']==policy
    job=api.sessions[reply['token']]
    check_prepared(api,job)
    return job


@pytest.mark.parametrize('policy',['off','auto','locked'])
def test_replay_time_identity_and_storage(original,policy):
    api=original
    before=deepcopy(api.original.manifest)
    files={p:p.read_bytes() for p in api.original.path.iterdir() if p.is_file()}
    api.scenes.capture=lambda *_:pytest.fail('must not consult the editor')
    job=launch(api,policy)
    assert job.manifest['snapshot']==before['snapshot']
    inputs=dispatch(job.manifest,85)
    assert list(inputs)==[50] and inputs[50][0]['scene_epoch']==85
    assert 'status' not in inputs[50][0] and inputs[50][0]['tune']['value']==2
    live=LiveSession(api.state,job.manifest)
    live.finish({})
    if policy=='off':
        assert not (api.runs/job.token).exists()
        assert not list(job.directory.rglob('*.blocks')) and not list(job.directory.rglob('history.db'))
    else:
        assert read_run(api.runs,job.token).locked==(policy=='locked')
    assert all(p.read_bytes()==data for p,data in files.items())
    assert api.original.manifest==before


def test_custom_change_and_cancel(original):
    api=original
    edit=dict(events=dict(t1=None),control=dict(values=dict(gain=4)))
    report=api.preview(**edit)
    assert {d['path'] for d in report['differences']}=={'control.gain','events.t1'}
    job=launch(api,**edit)
    assert job.binding['control']['values']['gain']==4
    assert not dispatch(job.manifest,56)
    assert job.manifest['snapshot']['scene_digest']!=api.original.manifest['snapshot']['scene_digest']
    assert api.original.manifest['binding']['control']['values']['gain']==1
    assert api.original.events[0]['params']['tune']['value']==2
    assert not api.preview(events={'other':None})['runnable']


def test_tuning_edit_and_drift(original):
    api=original
    request=api.original.events[0]['params']
    job=launch(api,events=dict(t1=dict(at_ms=100,tune=dict(request['tune'],value=3))))
    assert dispatch(job.manifest,12)[100][0]['tune']['value']==3
    api.resources=lambda site:dict(environment_sha256='other')
    with pytest.raises(ValueError,match='environment'):
        check_prepared(api,job)
    del api.catalog['P1.0.0']
    result=api.preview()
    assert not result['runnable'] and len(result['blockers'])==2
    assert 'planning' in str(result['blockers'])
    assert not api.preview(events=dict(t1=dict(at_ms=12)))['runnable']


def test_missing_conditions(original):
    api=original
    run=api.original
    assert api.preview()['runnable']
    (run.path/'module-readback.json').write_text('{}')
    assert '有效参数' in str(api.preview()['blockers'])
    api.recorded_run=lambda _:SimpleNamespace(schema=1,manifest={},status='complete')
    result=api.preview()
    assert not result['runnable'] and '旧录制' in str(result['blockers'])
    with pytest.raises(ValueError,match='旧录制'):
        api.prepare_v2(dict(api.base,mode='manual',request_id='c'*32))
    assert 'c'*32 not in api.sessions


def test_withdrawn_preview_and_early_request():
    from test_tuning import engine, REQUEST
    from rerun import _schedule
    inputs=[(100,REQUEST),(100,dict(event='undo',undo='r',at_ms=50))]
    assert [v['sim_ms'] for v in _schedule(inputs,{}, {}, [])]==[100,100]
    assert not _schedule(inputs,{'r':None},{},[])
    runtime=engine()
    result=runtime.step(50,False,[REQUEST],0.)['events'][0]
    assert result['status']=='rejected' and result['requested_ms']==result['processed_ms']==50
    assert not runtime.step(100,True,[],0.)['events']
    assert not runtime.transport.sent
