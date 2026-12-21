"""SDK-to-desktop live transport and coordinator lifecycle regression coverage."""
import multiprocessing
import sqlite3
import threading
import time
import uuid

import pytest

from control import Control, purge_session_scratch
from coordinator_commands import NativeCommandRejected
from history import list_runs, read_run
from live_session import LiveSession


class NativeMap:
    def frame(self, packet):
        return dict(ego=[packet['frame']['x'], 0, 0], objects=packet['frame']['objects'])


class IsolatedDiagnostics:
    def start(self):
        pass

    def snapshot(self):
        return dict(modules=[], messages=[])

    def close(self):
        pass


def isolated_control(tmp_path):
    control = Control.__new__(Control)
    control.state = tmp_path
    control.runs = tmp_path/'runs'
    control.sessions = {}
    control.cancelled = {}
    control.lock = threading.RLock()
    control.active_token = control.play_error = None
    control.replay_map = lambda _: NativeMap()
    control.diagnostics_for = lambda job: IsolatedDiagnostics()
    profile = tmp_path/'native-profile/data'
    profile.mkdir(parents=True)
    with sqlite3.connect(profile/'service.sqlite') as db:
        db.execute('create table multiego_scheme(name text primary key, scheme_id integer, type integer)')
    return control


@pytest.mark.parametrize('payload',['{','null'])
def test_cancel_with_broken_last_packet_restores_owner(tmp_path,payload):
    from unittest.mock import Mock
    from control import Session
    api=isolated_control(tmp_path)
    api.modules=Mock()
    api.active_token=token=uuid.uuid4().hex
    job=Session(token,tmp_path,cancelled=True,binding={'planning':{}})
    (tmp_path/'latest.json').write_text(payload)
    api._drive(job)
    api.modules.check_owner.assert_called_once_with(token,restore=True)
    assert api.active_token is None and job.completed.is_set()
    assert job.phase=='interrupted' and '末帧' in job.diagnostics_error


def test_diagnostics_failure_isolated_from_native_commands(tmp_path):
    control = isolated_control(tmp_path)
    control._prepare = prepare_fixture
    end = threading.Event()
    def command(name, body, timeout=None):
        if name == 'resume':
            end.wait(3)
        elif name == 'stop':
            end.set()
    control.command = command
    def broken(job):
        raise ImportError('missing dependency')
    control.diagnostics_for = broken
    first = control.prepare({})
    control.start(first)
    wait_for(lambda:control.live(first['token'])['phase'] == 'running')
    report = control.get('/api/live/'+first['token']+'/diagnostics',{})
    assert 'missing dependency' in report['messages'][0]['error']
    assert not control.live(first['token'])['error']
    control.stop(first)
    control.release(first)
    control.diagnostics_for = lambda job: IsolatedDiagnostics()
    end.clear()
    second = control.prepare({})
    control.start(second)
    wait_for(lambda:control.live(second['token'])['phase'] == 'running')
    assert not control.get('/api/live/'+second['token']+'/diagnostics',{})['messages']
    control.stop(second)
    control.release(second)


def prepare_fixture(job, body):
    job.manifest = dict(step_ms=50, snapshot=dict(bundle_id='fixture'), version=dict(id='P1'),
                        control=dict(id='C1'), request_id=job.token, scheme_id=3,
                        record=body.get('record', False), baseline_id=body.get('baseline_id'))
    job.path = str(job.directory/'scenario.sim')


def wait_for(predicate):
    deadline = time.monotonic()+3
    while not predicate():
        if time.monotonic()>deadline:
            pytest.fail('timed out waiting for transition')
        time.sleep(.005)


def sample(t):
    return dict(sim_ms=t, x=t*.01,y=0,yaw=0,speed=1., objects=[
        dict(id=1,x=t*.1,y=0),dict(id=2,x=0,y=t*.02)])


def test_failed_native_reset_stops_other_modules_and_closes_empty_recording(tmp_path):
    api = isolated_control(tmp_path)
    api._prepare = prepare_fixture
    req = api.prepare(dict(record=True))
    job = api.sessions[req['token']]
    calls = []
    writer = None
    def command(name, body, timeout=None):
        nonlocal writer
        calls.append(name)
        if name == 'run':
            writer = LiveSession(tmp_path, job.manifest)
            raise ValueError('Traffic RESET MODULE_TIMEOUT')
        if name == 'stop':
            writer.interrupt('调度器停止')
    api.command = command
    api.start(req)
    assert job.completed.wait(3)
    assert calls == ['run','stop']
    state = api.live(req['token'])
    assert state['phase'] == 'failed' and 'MODULE_TIMEOUT' in state['error']
    assert state['record']['status'] == 'interrupted'
    assert state['packet'] is None and api.recorded_run(req['token']).status == 'interrupted'
    api.release(req)


def test_occupied_native_workspace_keeps_playing(tmp_path):
    api = isolated_control(tmp_path)
    api._prepare = prepare_fixture
    req = api.prepare({})
    calls = []
    def occupied(name, body, timeout=None):
        calls.append(name)
        raise NativeCommandRejected('原生工作区已在播放')
    api.command = occupied
    api.start(req)
    assert api.sessions[req['token']].completed.wait(3)
    assert calls == ['run']
    assert api.live(req['token'])['phase'] == 'failed'


@pytest.mark.parametrize('record,rerun', [(False,False),(False,True),(True,False),(True,True)])
def test_live_and_archive_paths(tmp_path, record, rerun):
    api = isolated_control(tmp_path)
    api._prepare = prepare_fixture
    req = dict(request_id=uuid.uuid4().hex, record=record, baseline_id='base' if rerun else None)
    token = api.prepare(req)['token']
    assert token == req['request_id']
    job = api.sessions[token]
    source = LiveSession(tmp_path,job.manifest)
    for stamp in [0,50,100]:
        source.append(sample(stamp))
        data = api.live(token)
        assert data['packet']['native']['ego'][0] == stamp*.01
        assert [o['id'] for o in data['packet']['native']['objects']]==[1,2]
    source.finish(dict(arrived=True))
    if rerun or record:
        run = api.recorded_run(token)
        assert run.at(50)['frame']['x'] == .5
        assert run.listing()['last_ms'] == 100
    if not rerun and not record:
        assert not list(job.directory.rglob('*.db'))
    assert len(list_runs(api.runs)) == int(record)
    api.release(dict(token=token))
    assert not job.directory.exists()
    if record:
        assert read_run(api.runs,token).summary()['outcome']['arrived']


def test_cancel_preparation_and_reject_late_start(tmp_path):
    api = isolated_control(tmp_path)
    entered = threading.Event()
    finish = threading.Event()
    def prepare(job, body):
        entered.set()
        finish.wait(2)
        prepare_fixture(job,body)
    api._prepare = prepare
    token = uuid.uuid4().hex
    results = []
    def launch():
        try:
            results.append(api.prepare(dict(request_id=token)))
        except ValueError as exc:
            results.append(str(exc))
    t = threading.Thread(target=launch)
    t.start()
    assert entered.wait(2)
    stop = threading.Thread(target=api.stop,args=(dict(token=token),))
    stop.start()
    wait_for(lambda:api.sessions[token].cancelled)
    finish.set()
    t.join(3)
    stop.join(3)
    assert results == ['导航加载已取消']
    with pytest.raises(ValueError):
        api.start(dict(token=token))
    assert not (tmp_path/'sessions'/token).exists()
    # stop reached the service before the associated prepare request.
    other = uuid.uuid4().hex
    api.stop(dict(token=other))
    with pytest.raises(ValueError):
        api.prepare(dict(request_id=other))


def test_pause_continue_stop_reuse_and_cancel_during_reset(tmp_path):
    api = isolated_control(tmp_path)
    api._prepare = prepare_fixture
    waiting = threading.Event()
    reset_started = threading.Event()
    leave_reset = threading.Event()
    calls = []
    def command(name,payload,timeout=None):
        calls.append(name)
        if name == 'run':
            reset_started.set()
            assert leave_reset.wait(3)
        elif name == 'resume':
            assert waiting.wait(3)
            waiting.clear()
        elif name in ('pause','stop'):
            waiting.set()
        elif name == 'terminate_setup':
            leave_reset.set()
    api.command = command
    first = api.prepare({})
    api.start(first)
    assert reset_started.wait(2)
    api.stop(first)
    assert 'resume' not in calls
    api.release(first)
    waiting.clear()
    for stop_paused in [True,False]:
        waiting.clear()
        req = api.prepare({})
        api.start(req)
        wait_for(lambda: calls[-1]=='resume')
        previous_calls = list(calls)
        api.stop(first)
        assert calls == previous_calls
        for _ in range(4):
            api.pause(req)
            assert api.live(req['token'])['phase'] == 'paused'
            api.resume(req)
            wait_for(lambda: calls[-1]=='resume')
        if stop_paused:
            api.pause(req)
        previous_stops = calls.count('stop')
        api.stop(req)
        api.stop(req)
        assert calls.count('stop') == previous_stops + 1
        assert api.active_token is None
        api.release(req)
        assert not (tmp_path/'sessions'/req['token']).exists()

def test_temporary_candidate_can_seek_beyond_latest_trail(tmp_path):
    api = isolated_control(tmp_path)
    api._prepare = prepare_fixture
    token = api.prepare(dict(baseline_id='base'))['token']
    source = LiveSession(tmp_path, api.sessions[token].manifest)
    for index in range(1040):
        source.append(sample(index*50))
    source.finish({'arrived':True})
    assert len(source.packet['actual_path']) == 1024
    assert not list_runs(api.runs)
    candidate = api.recorded_run(token)
    assert candidate.at(0)['sample_ms'] == 0
    assert candidate.at(51950)['sample_ms'] == 51950
    api.release(dict(token=token))
    with pytest.raises(ValueError, match='找不到'):
        api.recorded_run(token)


def crashed_writer(state, manifest, ready):
    writer = LiveSession(state, manifest)
    writer.append(sample(0))
    ready.set()
    threading.Event().wait(20)


@pytest.mark.parametrize('record', [False, True])
def test_killed_sdk_recovers_on_restart(tmp_path, record):
    api = isolated_control(tmp_path)
    api._prepare = prepare_fixture
    token = api.prepare(dict(record=record, baseline_id='base'))['token']
    job = api.sessions[token]
    context = multiprocessing.get_context('spawn')
    ready = context.Event()
    worker = context.Process(target=crashed_writer, args=(tmp_path, job.manifest, ready))
    worker.start()
    try:
        assert ready.wait(10)
        if record:
            assert read_run(api.runs, token).status == 'recording'
    finally:
        worker.kill()
        worker.join(5)
    assert worker.exitcode < 0
    foreign = tmp_path/'sessions'/'unmanaged'
    foreign.mkdir()
    purge_session_scratch(tmp_path)
    assert foreign.is_dir()
    assert not job.directory.exists()
    runs = list_runs(api.runs)
    assert len(runs) == int(record)
    if record:
        assert runs[0]['status'] == 'interrupted'
        assert runs[0]['frame_count'] == 1
