"""历史读取必须完整，任一异常不得发布可派车的旧档复核结果。"""
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from formal import digest
from formal_incident import _history_archive
from probes import formal_audit as audit
import recording_storage
import representative_history as prior
from test_recording_storage import drive, snapshot


def _wrong(job):
    return 'other',job


def _error(job):
    if job[0]=='bad':
        raise ValueError('原档损坏')
    return job


def test_pool_closed_and_validates_every_token():
    existing=multiprocessing.active_children()
    jobs=[('a',4),('b',5),('z',1)]
    assert prior.checked_map(_error,[])==[]
    assert prior.checked_map(_error,jobs)==jobs
    with pytest.raises(ValueError,match='重复'):
        prior.checked_map(_error,jobs*2)
    with pytest.raises(ValueError,match='旧档复验身份'):
        prior.checked_map(_wrong,jobs)
    with pytest.raises(ValueError,match='原档损坏'):
        prior.checked_map(_error,jobs+[('bad',6)])
    assert set(multiprocessing.active_children())<=set(existing)


def test_archive_bytes_rechecked_in_children(tmp_path):
    jobs=[]
    for name in ['alpha','beta']:
        run=drive(tmp_path/'runs',name)
        recording_storage.seal(run,1)
        info=recording_storage.index(run.path/recording_storage.STORE)
        jobs.append((name,(tmp_path,digest(run.manifest),digest(info),False,None)))
    before=snapshot(tmp_path)
    assert prior.checked_map(_history_archive,jobs)==list(map(_history_archive,jobs))
    assert before==snapshot(tmp_path)
    archive=recording_storage._archive_file(run.path/recording_storage.STORE,'sdk.blocks')
    raw=archive.read_bytes()
    archive.write_bytes(raw[:len(raw)//2])
    with pytest.raises((ValueError,OSError)):
        prior.checked_map(_history_archive,jobs)
    with pytest.raises((ValueError,OSError)):
        list(map(_history_archive,jobs))


@pytest.mark.parametrize('field',['manifest','index','completion'])
def test_bad_ledger_fields_never_accepted(tmp_path,field):
    run=drive(tmp_path/'runs','sample')
    recording_storage.seal(run,1)
    index=recording_storage.index(run.path/recording_storage.STORE)
    job=('sample',(tmp_path,'wrong' if field=='manifest' else digest(run.manifest),
                  'wrong' if field=='index' else digest(index),field=='completion',{}))
    with pytest.raises(ValueError):
        _history_archive(job)


@pytest.mark.parametrize('change',['missing','token','proof','entry','extra'])
def test_replay_output_must_match_input(change,monkeypatch):
    catalog=SimpleNamespace(entries={'run':dict(slot=2)},results={'run':dict(status='done')})
    proof={'verified':1}
    data=dict(token='run',entry=dict(slot=2),proof=digest(proof))
    outputs=[('run',data)]
    if change=='missing':
        outputs.clear()
    elif change=='extra':
        outputs.append(('run',data))
    else:
        data[change]='other'
    monkeypatch.setattr(prior,'checked_map',lambda worker,jobs:outputs)
    with pytest.raises(ValueError,match='旧档回放复核错配'):
        audit._previous(catalog,[('run',proof)])


@pytest.mark.parametrize('flag',['dispatch','after.json','origin','source','out'])
def test_parallel_replay_only_before_dispatch(tmp_path,monkeypatch,flag):
    out=tmp_path/'current'
    out.mkdir()
    ticket=dict(source='previous',out=out.name)
    if flag in ('dispatch','after.json'):
        (out/flag).touch()
    elif flag!='origin':
        ticket[flag]='wrong'
    (out/'prepare').write_text(json.dumps(ticket))
    state=out/'S/runs/tad-sim'
    previous=tmp_path/'previous/S/runs/tad-sim'
    cat=SimpleNamespace(roots=[state,previous],entries={'id':dict(origin=out.name if flag=='origin' else 'previous')},
                        recorded_run=None)
    monkeypatch.setattr(audit,'Catalog',lambda *a:cat)
    with pytest.raises(ValueError,match='派发前'):
        audit.verify(out,out/'verified',preflight=True)
    assert not list((out/'verified').glob('replay-*'))


def test_publish_once_after_file_closed(tmp_path,monkeypatch):
    file=tmp_path/'replay-2.json'
    old=audit.save
    seen=[]
    def capture(path,value):
        seen.append(file.exists())
        old(path,value)
        seen.append(file.exists())
    monkeypatch.setattr(audit,'save',capture)
    value=dict(platform='通过',algorithm='失败',samples={})
    audit._publish(tmp_path,2,'token',value)
    assert seen==[False,False] and json.loads(file.read_bytes())==value and file.stat().st_nlink==1
    with pytest.raises(FileExistsError):
        audit._publish(tmp_path,2,'other',dict(value,algorithm='other'))
    assert json.loads(file.read_bytes())==value


def _read_sentinel(job):
    marker,wait=job[1]
    marker.write_text(str(os.getpid()))
    if wait:
        time.sleep(45)
    return job


def _canary():
    jobs=[('one',(Path(sys.argv[1]),sys.argv[2]=='interrupt'))]
    assert prior.checked_map(_read_sentinel,jobs)==jobs


@pytest.mark.parametrize('interrupt',[False,True])
def test_readers_exit_with_parent(tmp_path,interrupt):
    from probes.representative_run import audit_stopped
    # 仅操作本测试生成的子进程。工作项不读取任何归档，等待期间刻意没有正常完成。
    marker=tmp_path/'worker'
    env=dict(os.environ,PYTHONPATH=os.pathsep.join([str(Path(__file__).parent),*sys.path]))
    code='from test_representative_history import _canary; _canary()'
    child=subprocess.Popen([sys.executable,'-B','-c',code,marker,'interrupt' if interrupt else 'normal'],
                           env=env,start_new_session=True)
    try:
        until=time.monotonic()+15
        while not (marker.exists() and marker.read_text()) and time.monotonic()<until and child.poll() is None:
            time.sleep(.02)
        pid=int(marker.read_text())
        if interrupt:
            child.terminate()
        assert (child.wait(timeout=10)!=0)==interrupt
        state=Path('/proc',str(pid),'stat')
        for _ in range(150):
            try:
                if state.read_bytes().rsplit(b') ',1)[1].split()[0] in (b'Z',b'X'):
                    break
            except FileNotFoundError:
                break
            time.sleep(.02)
        else:
            pytest.fail('父进程退出后读档进程仍在执行')
        assert audit_stopped(child.pid)
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=10)
