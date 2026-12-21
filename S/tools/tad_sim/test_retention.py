from datetime import datetime,timedelta,timezone
import json
import uuid

import pytest

from history import RunArchive,delete_run,read_run
from test_history import frame,manifest
import retention


def recording(root,age=0,policy='auto',size=0,parent=None):
    writer = RunArchive(root,manifest(recording=policy,baseline=parent))
    writer.manifest['created_utc'] = (datetime.now(timezone.utc)-timedelta(days=age)).isoformat()
    writer.append(frame(0))
    if size:
        with (writer.path/'sparse').open('wb') as stream:
            stream.truncate(size)
    writer.finish(dict(arrived=True))
    return read_run(root,writer.run_id)


def lock(run,value):
    return retention.change(run.path.parent,dict(run_id=run.run_id,locked=value,
        revision=run.listing()['lock_revision'],request_id=uuid.uuid4().hex))


def configure(root,**values):
    return retention.change(root,dict(retention.settings(root),request_id=uuid.uuid4().hex,**values))


@pytest.mark.parametrize('age,gb,expired',[(1,1,False),(8,1,True),(1,21,True),(8,21,True)])
def test_limits(tmp_path,age,gb,expired):
    root = tmp_path/'runs'
    previous = recording(root,age,size=gb*10**9)
    current = recording(root,0,size=10**9)
    protected = recording(root,10,'locked',21*10**9)
    active = RunArchive(root,manifest(recording='auto'))
    active.append(frame(0))
    shared = tmp_path/'snapshot'
    shared.write_text('immutable')
    (previous.path/'reference').symlink_to(shared)
    assert retention.clean(root)==([previous.run_id] if expired else [])
    assert previous.path.exists()!=expired and current.path.exists()
    assert protected.path.exists() and active.path.exists() and shared.read_text()=='immutable'
    active.interrupt('manual')
    assert not read_run(root,active.run_id).locked


def test_manual_live_lock_and_revision(tmp_path):
    writer = RunArchive(tmp_path,manifest(recording='auto'))
    writer.append(frame(0))
    run = read_run(tmp_path,writer.run_id)
    args = dict(run_id=run.run_id,locked=True,revision=0,request_id='a')
    assert retention.change(tmp_path,args)==retention.change(tmp_path,args)
    assert run.locked
    with pytest.raises(ValueError,match='冲突'):
        retention.change(tmp_path,dict(args,locked=False))
    with pytest.raises(ValueError,match='写入'):
        lock(run,False)
    writer.interrupt('manual')
    run = read_run(tmp_path,writer.run_id)
    assert run.locked and run.at(0)['frame']==frame(0)
    with pytest.raises(ValueError,match='锁定'):
        delete_run(tmp_path,writer.run_id)
    before = {p.name:p.read_bytes() for p in run.path.iterdir()}
    lock(run,False)
    assert not run.locked
    assert before=={p.name:p.read_bytes() for p in run.path.iterdir()}
    with pytest.raises(ValueError,match='修订'):
        retention.change(tmp_path,dict(args,request_id='b'))


@pytest.mark.parametrize('condition',[
    dict(collision=True),dict(world=dict(script_contacts=[dict(id=1)])),dict(failed='failed'),
    dict(control=dict(reason='timeout')),dict(safety_events=[dict(reason='severe')]),
    dict(safety_events=[dict(reason='emergency_stop')]),dict(algorithm_exit=True)])
def test_abnormal_stop(tmp_path,condition):
    writer = RunArchive(tmp_path,manifest(recording='auto'))
    writer.append(frame(0))
    writer.append(dict(frame(100),**condition))
    assert read_run(tmp_path,writer.run_id).locked
    writer.append(frame(200))
    writer.interrupt('manual')
    run = read_run(tmp_path,writer.run_id)
    assert run.locked and run.listing()['lock_ms']==100 and len(list(run.frames()))==3
    assert retention.clean(tmp_path,datetime.now(timezone.utc)+timedelta(days=10))==[]


def test_unlock_immediate_and_disable(tmp_path):
    r = recording(tmp_path,10,'locked')
    other = recording(tmp_path,9)
    configure(tmp_path,enabled=False)
    lock(r,False)
    assert r.path.exists() and not r.locked and other.path.exists()
    configure(tmp_path,enabled=True,days=15,gb=30)
    assert retention.settings(tmp_path)==dict(days=15,gb=30,enabled=True,revision=2)
    lock(r,True)
    configure(tmp_path,days=7)
    assert r.path.exists() and not other.path.exists()
    lock(r,False)
    assert not r.path.exists()


def test_old_records_shared_reference_and_recheck(tmp_path):
    old = recording(tmp_path,12,policy=None)
    path = old.path/'manifest.json'
    path.write_text(json.dumps(dict(old.manifest,schema=1,recording='auto')))
    a = recording(tmp_path,4,size=10**9)
    b = recording(tmp_path,3,size=10**9,parent=a.run_id)
    c = recording(tmp_path,2,size=10**9)
    with pytest.raises(ValueError,match='引用'):
        delete_run(tmp_path,a.run_id)
    configure(tmp_path,gb=1.1)
    assert not a.path.exists() and not b.path.exists() and c.path.exists() and old.path.exists()


def test_guarded_during_control_teardown(tmp_path):
    writer = RunArchive(tmp_path,manifest(recording='auto'))
    marker = retention.begin(tmp_path,writer.run_id)
    writer.append(frame(0))
    writer.interrupt('manual')
    assert not retention.clean(tmp_path,datetime.now(timezone.utc)+timedelta(days=30))
    with pytest.raises(ValueError,match='写入'):
        delete_run(tmp_path,writer.run_id)
    retention.end(marker,writer.path,'algorithm_exit')
    assert read_run(tmp_path,writer.run_id).locked


def test_control_exit_and_failure_after_manual_request(tmp_path):
    run = recording(tmp_path)
    (run.path/'control-exit.json').write_text('{"exit_code":1}')
    assert run.listing()['lock_reason']=='control_exit' and run.locked
    writer = RunArchive(tmp_path,manifest(recording='auto'))
    writer.append(frame(0))
    lock(read_run(tmp_path,writer.run_id),True)
    writer.append(dict(frame(100),collision=True))
    writer.interrupt('manual')
    run = read_run(tmp_path,writer.run_id)
    assert run.locked and run.listing()['lock_reason']=='collision'


def test_cleanup_during_writer_commit(tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from evidence_blocks import Writer
    entered,release = Event(),Event()
    original = Writer.commit
    def pause(self,*args,**kw):
        entered.set()
        assert release.wait(10)
        return original(self,*args,**kw)
    monkeypatch.setattr(Writer,'commit',pause)
    def write():
        a = RunArchive(tmp_path,manifest(recording='auto'),'ongoing')
        a.append(frame(0))
        a.finish({})
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(write)
        try:
            assert entered.wait(10)
            assert retention.clean(tmp_path,datetime.now(timezone.utc)+timedelta(days=30))==[]
            with pytest.raises(ValueError,match='写入'):
                delete_run(tmp_path,'ongoing')
        finally:
            release.set()
        pending.result()
    assert read_run(tmp_path,'ongoing').at(0)['sample_ms']==0


def test_broken_identity_and_retry(tmp_path):
    old = recording(tmp_path,10)
    recent = recording(tmp_path,2)
    path = old.path/'manifest.json'
    path.write_text(json.dumps(dict(old.manifest,run_id=recent.run_id)))
    req = dict(retention.DEFAULT,request_id='save')
    with pytest.raises(ValueError,match='标识'):
        retention.change(tmp_path,req)
    assert recent.path.exists()
    path.write_text(json.dumps(old.manifest))
    assert retention.change(tmp_path,req)==dict(revision=1)
    assert recent.path.exists() and not old.path.exists()


def test_idle_service_rechecks_retention(tmp_path):
    from control import DesktopServer
    from types import SimpleNamespace
    server = SimpleNamespace(next_check=0,control=SimpleNamespace(active_token='active',runs=tmp_path))
    expired = recording(tmp_path,8)
    DesktopServer.service_actions(server)
    assert expired.path.exists()
    server.control.active_token = None
    DesktopServer.service_actions(server)
    assert not expired.path.exists() and server.next_check>0
