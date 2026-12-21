"""正式录制有界写入的慢盘、断写、并发收尾和中断反例。"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import gc
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time

import pytest

import evidence_blocks as blocks
from formal_writer import FormalArchive, FormalDiagnostics, verify_queue
from history import read_run
from test_evidence_blocks import fixture
from test_history import frame,manifest


def spec(**kw):
    return manifest(mode='formal',formal=dict(enabled=True),recording='locked',**kw)


def blocked(monkeypatch,error=False):
    started,release=threading.Event(),threading.Event()
    original=blocks.Writer.commit
    def slow(self,db,*args,**kw):
        if self.stream=='sdk':
            started.set()
            assert release.wait(10)
            if error:
                raise error
        return original(self,db,*args,**kw)
    monkeypatch.setattr(blocks.Writer,'commit',slow)
    return started,release


def test_snapshot_and_order(tmp_path,monkeypatch):
    started,release=blocked(monkeypatch)
    q=FormalArchive(tmp_path,spec(),'x')
    old=fixture(0)
    f=deepcopy(old)
    data=dict(a=[1,2])
    q.event(0,1,'entry',data)
    assert started.wait(2)
    q.append(f)
    q.event(0,2,'last',data)
    data['a'].clear()
    f['wire']['/LP'][0]['cdr_zlib']='changed'
    f['objects'].clear()
    assert read_run(tmp_path,'x').status=='recording'
    with ThreadPoolExecutor(1) as pool:
        finished=pool.submit(q.finish,dict(status='arrived'))
        assert q.writer.stop.wait(1)
        assert not finished.done()
        release.set()
        finished.result(timeout=5)
    r=read_run(tmp_path,'x')
    assert r.status=='complete' and r.locked
    assert list(r.frames())==[old]
    assert [v['params'] for v in r.events]==[dict(a=[1,2])]*2
    assert r.audit()['status']=='verified'
    with r.connect() as db:
        assert [r[0] for r in db.execute('SELECT catalog FROM blocks ORDER BY id') if 'event' in r[0]]
        assert [v[0] for v in db.execute('SELECT block FROM events ORDER BY seq')]==[1,3]
    stats=verify_queue(r.manifest)
    assert stats['received']==stats['peak_items']==3
    assert not q.writer.thread.is_alive()
    for k,v in [('max_items',10),('committed',2),('received',4),('peak_bytes',0),('drain_us',-1)]:
        with pytest.raises(ValueError):
            verify_queue(dict(r.manifest,write_queue=dict(stats,**{k:v})))
    with pytest.raises(OSError):
        q.append(f)


@pytest.mark.parametrize('truncate',['bytes','items'])
def test_backpressure(tmp_path,monkeypatch,truncate):
    started,release=blocked(monkeypatch)
    limits=(10,max(len(blocks.encode((frame(t),))) for t in (0,100))) if truncate=='bytes' else (1,10000)
    q=FormalArchive(tmp_path,spec(),'x',limits=limits)
    q.append(frame(0))
    assert started.wait(2)
    with ThreadPoolExecutor(1) as pool:
        pending=pool.submit(q.append,frame(100))
        time.sleep(.05)
        assert not pending.done()
        release.set()
        pending.result(timeout=5)
    q.finish({})
    r=read_run(tmp_path,'x')
    assert r.manifest['write_queue']['blocked']==1
    assert r.manifest['write_queue']['peak_items']==1
    assert list(r.frames())==[frame(0),frame(100)]


@pytest.mark.parametrize('exc',[OSError(28,'无空间'),sqlite3.OperationalError('database is locked')])
def test_failing_tail_wakes_waiters(tmp_path,monkeypatch,exc):
    started,release=blocked(monkeypatch,exc)
    q=FormalArchive(tmp_path,spec(),'x',limits=(1,10000))
    q.append(frame(0))
    assert started.wait(2)
    with ThreadPoolExecutor(1) as pool:
        waiter=pool.submit(q.append,frame(100))
        release.set()
        with pytest.raises(OSError,match='正式录制'):
            waiter.result(timeout=4)
    with pytest.raises(OSError,match='正式录制'):
        q.finish({})
    r=read_run(tmp_path,'x')
    assert r.status=='interrupted' and r.audit()['status']=='missing'
    assert r.manifest['events_complete'] is False and not q.writer.thread.is_alive()


def test_no_subsequent_append(tmp_path,monkeypatch):
    started,release=blocked(monkeypatch,OSError('队尾故障'))
    q=FormalArchive(tmp_path,spec(),'x')
    q.append(frame(0))
    release.set()
    with pytest.raises(OSError,match='队尾故障'):
        q.finish({})
    assert read_run(tmp_path,'x').status=='interrupted'


def test_missing_sdk_unblocks_saturated_receiver(tmp_path,monkeypatch):
    monkeypatch.setattr('formal_writer.MANIFEST_TIMEOUT',.15)
    d=FormalDiagnostics(tmp_path/'never',limits=(1,1000))
    d.append(dict(initStatus=[]))
    with ThreadPoolExecutor(1) as pool:
        later=pool.submit(d.append,dict(initStatus=[]))
        try:
            with pytest.raises(OSError,match='录制清单超时'):
                later.result(timeout=3)
        finally:
            with pytest.raises(OSError,match='清单'):
                d.close('')
    assert not blocks.diagnostics_active(tmp_path/'never')


def test_missing_sdk_and_oversize(tmp_path):
    d=FormalDiagnostics(tmp_path/'never')
    d.append(dict(initStatus=[]))
    with pytest.raises(OSError,match='清单'):
        d.close('')
    assert not blocks.diagnostics_active(tmp_path/'never')
    with pytest.raises(OSError,match='仿真步长'):
        FormalArchive(tmp_path,dict(spec(),step_ms=0),'bad')
    q=FormalArchive(tmp_path,spec(),'x',limits=(10,5))
    with pytest.raises(ValueError,match='字节容量'):
        q.append(frame(0))
    assert read_run(tmp_path,'x').status=='interrupted'
    with pytest.raises(OSError):
        q.finish({})


def test_abandoned_writer(tmp_path):
    q=FormalArchive(tmp_path,spec(),'x')
    thread=q.writer.thread
    q.append(frame(0))
    del q
    gc.collect()
    thread.join(3)
    assert not thread.is_alive()
    assert read_run(tmp_path,'x').status=='interrupted'


def test_diagnostics_preserves_input_time_and_gap(tmp_path):
    d=FormalDiagnostics(tmp_path/'x')
    init={'initStatus':[]}
    begin=time.monotonic_ns()
    d.append(init)
    stamp=time.monotonic_ns()
    init['initStatus'].append('mutated')
    q=FormalArchive(tmp_path,spec(record=True),'x')
    for t in (0,100):
        q.append(fixture(t))
    d.append({'stepMessage':dict(timestamp=150,msgInfo=['x'])},150)
    q.finish({})
    assert blocks.diagnostics_active(tmp_path/'x')
    d.close('')
    r=read_run(tmp_path,'x')
    assert not blocks.diagnostics_active(tmp_path/'x')
    first=r.channel('diagnostics',-1,0)['samples'][0]['value']
    assert begin<=first['monotonic_ns']<=stamp and first['packet']=={'initStatus':[]}
    assert any(g['channel']=='diagnostics' and g['sim_ms']==100 for g in r.audit()['gaps'])


def test_process_exit_keeps_only_committed_prefix(tmp_path):
    code="""
import os,sys,threading
from pathlib import Path
from test_history import manifest,frame
import evidence_blocks as b
from formal_writer import FormalArchive
entered=threading.Event()
original=b.Writer.commit
def commit(self,db,t,*a,**kw):
    if t==100:
        entered.set()
        threading.Event().wait(30)
    return original(self,db,t,*a,**kw)
b.Writer.commit=commit
q=FormalArchive(Path(sys.argv[1]),manifest(mode='formal',formal={'active':True},recording='locked'),'x')
q.append(frame(0))
q.append(frame(100))
assert entered.wait(5)
q.append(frame(200))
os._exit(73)
"""
    env=dict(os.environ,PYTHONPATH=os.pathsep.join(sys.path))
    p=subprocess.run([sys.executable,'-B','-c',code,str(tmp_path)],env=env,timeout=12)
    assert p.returncode==73
    r=read_run(tmp_path,'x')
    assert r.status=='interrupted' and r.locked
    assert list(r.frames())==[frame(0)]
    assert r.audit()['status']=='missing' and r.manifest['events_complete'] is False
