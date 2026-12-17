from concurrent.futures import ThreadPoolExecutor
import threading
import uuid

import pytest

import control
from history import list_runs,delete_run
from live_session import LiveSession,recording_policy,persistent_recording
from test_live_session import isolated_control,prepare_fixture


@pytest.fixture
def api(tmp_path,monkeypatch):
    service = isolated_control(tmp_path)
    def bind(service,scene_id,revision):
        if scene_id!=1 or revision!=3:
            raise ValueError('修订冲突')
        return {role:dict(identity=dict(registration=name,frozen=True),overrides={})
                for role,name in [('planning','P1_Planning'),('control','C1_Control')]}
    monkeypatch.setattr(control,'bind',bind)
    def prepare(job,body):
        prepare_fixture(job,body)
        if job.binding:
            job.manifest.update(binding=job.binding,mode=body['mode'],recording=body['recording'])
            job.manifest['snapshot']['scene_digest']='fixture'
    service._prepare = prepare
    return service


def request(**fields):
    return {**dict(request_id=uuid.uuid4().hex,scene_id=1,revision=3,mode='manual'),**fields}


@pytest.mark.parametrize('fields,expected',[
    ({},'auto'),({'recording':'locked'},'locked'),({'recording':'off'},'off'),
    ({'mode':'platform_check'},'locked')])
def test_recording(api,fields,expected):
    body = request(**fields)
    reply = api.prepare_v2(body)
    assert reply==api.prepare_v2(body) and reply['recording']==expected
    token = reply['token']
    with pytest.raises(ValueError,match='冲突'):
        api.prepare_v2(dict(body,revision=4))
    manifest = api.sessions[token].manifest
    with pytest.raises(ValueError):
        LiveSession(api.state,dict(manifest,record=not manifest['record']))
    live = LiveSession(api.state,manifest)
    assert (live.archive is not None)==(expected!='off')
    live.finish(dict(reason='手动停止'))
    runs = list_runs(api.runs)
    if expected=='off':
        assert runs==[] and not (live.path/'history.db').exists()
    else:
        assert runs[0]['locked']==(expected=='locked')
        if runs[0]['locked']:
            with pytest.raises(ValueError,match='锁定'):
                delete_run(api.runs,token)
    api.release(dict(token=token))
    api.cancelled.clear()
    with pytest.raises(ValueError):
        api.prepare_v2(body)
    with pytest.raises(ValueError):
        api.start(dict(token=token))


def test_repeated_inflight(api):
    wait = threading.Event()
    entered = threading.Event()
    original = api._prepare
    def prepare(job,body):
        entered.set()
        assert wait.wait(5)
        original(job,body)
    api._prepare = prepare
    body = request()
    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(api.prepare_v2,body)
        assert entered.wait(5)
        b = pool.submit(api.prepare_v2,body)
        wait.set()
        assert a.result()==b.result()
    assert len(api.sessions)==1


def test_contract(api):
    late = request()
    api.stop(dict(token=late['request_id']))
    api.cancelled.clear()
    with pytest.raises(ValueError,match='取消'):
        api.prepare_v2(late)
    for broken in ({},{'binding':{}},{'binding':{'planning':'P1'}}):
        with pytest.raises(ValueError,match='模块绑定'):
            persistent_recording(dict(broken,mode='platform_check',recording='locked',record=False))
    for mode in ('batch','baseline','formal','pilot','platform_check'):
        assert recording_policy(request(mode=mode))=='locked'
        for policy in ('auto','off'):
            with pytest.raises(ValueError,match='锁定'):
                api.prepare_v2(request(mode=mode,recording=policy))
        if mode!='platform_check':
            with pytest.raises(ValueError,match='准入'):
                api.prepare_v2(request(mode=mode))
    for patch in (dict(record=True),dict(recording=True),dict(revision=2),dict(recording=''),dict(mode=None)):
        with pytest.raises(ValueError):
            api.prepare_v2(request(**patch))
    for fields in ({},{'record':True},{'record':False}):
        body = dict(fields,request_id=uuid.uuid4().hex)
        job = api.sessions[api.prepare(body)['token']]
        assert job.manifest['record']==fields.get('record',False)
        with pytest.raises(ValueError):
            api.prepare(body)
    for fields in (dict(record=1),dict(recording='auto'),dict(mode='batch')):
        with pytest.raises(ValueError):
            api.prepare(fields)
