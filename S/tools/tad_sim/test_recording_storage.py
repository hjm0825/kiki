"""Every writable archive in these tests lives under pytest's private directory."""
from pathlib import Path
import errno
import os

import pytest

from campaign import Ledger
from evidence_blocks import Diagnostics
from history import RunArchive, delete_run, list_runs, read_run
import recording_storage as store
from test_campaign import inputs, recorded
from test_history import frame, manifest


def drive(root, token='trial', stage='pilot', ref=None, missing=False):
    a=RunArchive(root,manifest(recording='locked',mode=stage,record=True,
                             campaign=ref or {},request_id=token),token)
    diag=Diagnostics(a.path)
    for t in range(0,1000,100):
        a.append(dict(frame(t),sdk_ms=t,wire={'/topic':[dict(source='S.tx',sdk_ms=t,value=t)]}))
        if not (missing and t==900):
            diag.append(dict(stamp=t),t)
    a.event(500,1,'move',{'x':3})
    a.finish({})
    diag.close('')
    log=a.path/'glog/date/mod'
    log.mkdir(parents=True)
    (log/'mod_20').write_text('一行\n二行\n')
    (log/'INFO').symlink_to('mod_20')
    (a.path/'native-planning.log').write_bytes(b'\x00test\xff')
    (a.path/'native-control.log').touch()
    return read_run(root,token)


def snapshot(root):
    return {p.relative_to(root):p.readlink() if p.is_symlink() else p.read_bytes()
            for p in root.rglob('*') if p.is_symlink() or p.is_file()}


def test_supplemental_archive_keeps_every_source_and_verifies_retries(tmp_path):
    run=drive(tmp_path)
    before=snapshot(run.path)
    stored=store.seal(run,1,keep_sources=True)
    assert stored==store.seal(run,1,keep_sources=True)
    after=snapshot(run.path)
    assert {p:v for p,v in after.items() if p.parts[0]!=store.STORE}==before
    stream=run.path/'native-planning.log'
    stream.write_bytes(stream.read_bytes()[:-1])
    with pytest.raises(OSError):
        store.seal(run,1,keep_sources=True)
    assert stream.is_file()


def test_roundtrip_random_seek_and_compatibility(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'CHUNK',271)
    run=drive(tmp_path)
    path=run.path
    previous=snapshot(path)
    listed=list_runs(tmp_path)
    audit=run.audit()
    assert audit['status']=='verified'
    stamps=[850,0,400,900,350,100]
    frames=[run.at(t,observed=True) for t in stamps]
    events=run.events
    stream=run.channel('wire:/topic',0,900)
    result=store.seal(run,1)
    assert result==store.seal(run,1)
    assert list_runs(tmp_path)==listed
    assert not (path/'sdk.blocks').exists()
    assert (path/'history.db').read_bytes()==previous[Path('history.db')]
    assert run.audit()==audit and run.events==events
    assert [run.at(t,observed=True) for t in stamps]==frames
    assert run.channel('wire:/topic',0,900)==stream
    with store.open_binary(path,'sdk.blocks') as f:
        data=previous[Path('sdk.blocks')]
        for offset in (270,271,len(data)-5,len(data),0):
            f.seek(offset)
            assert f.read(600)==data[offset:offset+600]
    log,=store.logs(path,'glog/*/mod/mod_2*')
    with store.open_log(path,log) as file:
        assert file.read()=='一行\n二行\n'
    with pytest.raises(ValueError,match='锁定'):
        delete_run(tmp_path,run.run_id)
    with store.open_binary(path,'glog/date/mod/INFO') as f:
        assert f.read()=='一行\n二行\n'.encode()
    dest=tmp_path/'restored'/path.name
    dest.parent.mkdir()
    store.restore(path,dest)
    assert snapshot(dest)==previous
    assert read_run(dest.parent,dest.name).audit()==audit
    with pytest.raises(ValueError):
        store.restore(path,dest)


@pytest.mark.parametrize('failure',['free','sync','verify','active','link','wal','unlocked'])
def test_failure_keeps_source(tmp_path,monkeypatch,failure):
    run=drive(tmp_path)
    path=run.path
    def fail(*args):
        raise OSError(errno.ENOSPC,'test')
    reserve=1
    if failure=='free':
        reserve=10**19
    elif failure=='sync':
        monkeypatch.setattr(os,'fsync',fail)
    elif failure=='verify':
        original=store._transform
        monkeypatch.setattr(store,'_transform',lambda data,compress:
                            original(data,True) if compress else b'bad')
    elif failure=='link':
        (path/'glog/external').symlink_to(tmp_path)
    elif failure=='active':
        marker=store.retention.begin(tmp_path,run.run_id)
    elif failure=='wal':
        (path/'history.db-wal').write_bytes(b'x')
    elif failure=='unlocked':
        run.manifest['recording']='auto'
    before=snapshot(path)
    with pytest.raises((ValueError,OSError)):
        store.seal(run,reserve)
    assert before==snapshot(path)
    if failure=='active':
        store.retention.end(marker,path,'')


@pytest.mark.parametrize('target',['sdk.blocks.zst','index.json','diagnostics.blocks.zst'])
def test_corruption_after_cached_read(tmp_path,target):
    run=drive(tmp_path)
    store.seal(run,1)
    assert run.audit()['status']=='verified'
    file=run.path/store.STORE/target
    data=file.read_bytes()
    file.write_bytes(bytes([data[0]^1])+data[1:])
    assert run.audit()['status']=='missing'
    (tmp_path/'invalid').mkdir()
    with pytest.raises(OSError):
        store.restore(run.path,tmp_path/'invalid'/run.run_id)


def test_restart_after_publish(tmp_path,monkeypatch):
    run=drive(tmp_path)
    before=snapshot(run.path)
    unlink=Path.unlink
    def interrupt(file,*args,**kwargs):
        if file.name=='sdk.blocks':
            raise OSError('interrupted')
        unlink(file,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path,'unlink',interrupt)
        with pytest.raises(OSError,match='interrupted'):
            store.seal(run,1)
    assert run.audit()['status']=='verified'
    store.seal(run,1)
    (tmp_path/'recovered').mkdir()
    store.restore(run.path,tmp_path/'recovered'/run.run_id)
    assert snapshot(tmp_path/'recovered'/run.run_id)==before


@pytest.mark.parametrize('stage',['batch','pilot','formal'])
def test_dispatch_seals_only_verified_campaign_runs(tmp_path,monkeypatch,stage):
    ledger=Ledger(tmp_path)
    monkeypatch.setattr('campaign.admission',lambda *args:{})
    opt,catalog=inputs(2)
    opt['repeats']=1
    ledger.create(ledger.save(opt,catalog),'test',stage)
    calls=[]
    def runner(job):
        calls.append((job['id'],job['recover']))
        if not job['recover']:
            ref={k:job[k] for k in ('batch','slot','kind','cid','rep','side')}
            drive(tmp_path/'runs',job['id'],stage,ref,missing=job['slot']==2)
        run=read_run(tmp_path/'runs',job['id'])
        return dict(recorded(job),audit=run.audit()['status'])
    def dispatch(ident):
        return ledger.dispatch('test',ident,runner,limit=2,reserve=1,estimate=1)
    if stage!='batch':
        with monkeypatch.context() as patch:
            patch.setattr(store,'_write',lambda *a: (_ for _ in ()).throw(OSError('disk full')))
            assert dispatch('a')['completed']==0
            assert ledger.progress('test')['remaining']==2
    assert dispatch('b')==dict(completed=2,warning='')
    if stage!='batch':
        assert calls[1]==(calls[0][0],True)
    first,second=ledger.positions('test')
    assert ('storage' in first['result'])==(stage!='batch')
    assert 'storage' not in second['result']
    assert (tmp_path/'runs'/calls[-1][0]/'sdk.blocks').exists()


@pytest.mark.parametrize('stage,gap',[('batch',False),('platform_check',False),('pilot',True)])
def test_refuse_stage_or_missing_diagnostic(tmp_path,stage,gap):
    run=drive(tmp_path,stage=stage,missing=gap)
    before=snapshot(run.path)
    with pytest.raises(ValueError):
        store.seal(run,1)
    assert before==snapshot(run.path)


def test_low_space_only_finishes_pending_token(tmp_path,monkeypatch):
    ledger=Ledger(tmp_path)
    monkeypatch.setattr('campaign.admission',lambda *args:{})
    ledger.create(ledger.save(*inputs(1)),'test','formal')
    job=ledger._next('test')
    fields={k:job[k] for k in ('batch','slot','kind','cid','rep','side')}
    run=drive(tmp_path/'runs',job['id'],'formal',fields)
    store._publish(run.path,run.path/store.STORE,1)
    def recover(job):
        assert job['recover'] and job['id']==run.run_id
        return dict(recorded(job),audit='verified')
    reply=ledger.dispatch('test','resume',recover,limit=3,reserve=1,estimate=10**19)
    assert reply['completed']==1 and '空间' in reply['warning']
    assert not (run.path/'sdk.blocks').exists()
    assert ledger.progress('test')['current'] is None


def test_killed_compressor_reopens_same_recording(tmp_path):
    import subprocess
    import sys
    run=drive(tmp_path)
    code="""
import os,sys
from pathlib import Path
from history import read_run
import recording_storage as store
run=read_run(Path(sys.argv[1]), 'trial')
write=store._write
def stop_after_write(*args):
    write(*args)
    os._exit(39)
store._write=stop_after_write
store.seal(run,1)
"""
    result=subprocess.run([sys.executable,'-B','-c',code,str(tmp_path)],cwd=Path(__file__).parent)
    assert result.returncode==39
    stage=run.path/(store.STORE+'.pending')
    assert stage.is_dir() and run.audit()['status']=='verified'
    store.seal(run,1)
    assert not stage.exists() and run.audit()['status']=='verified'
