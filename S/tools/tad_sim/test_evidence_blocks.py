"""Only create, corrupt or remove disposable test archives."""
import base64
import errno
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import zlib

import pytest

from history import RunArchive, delete_run, list_runs, read_run
from runtime_diagnostics import RuntimeDiagnostics
from test_history import frame, manifest


def fixture(t):
    raw = base64.b64encode(zlib.compress(bytes(range(256))*938+str(t).encode())).decode()
    return dict(frame(t),sdk_ms=t+150,objects=[{'id':1,'x':t}],world=dict(events=[t]),
                weather=dict(native=dict(quality='expired',source_ms=t+50)),
                observation=dict(state='empty',objects=[],sample_ms=t+100,expires_ms=t+600,
                                 cdr_zlib={name:raw for name in ('grid','objects','cloud')}),
                perception_rx=dict(sdk_ms=t+100),control=dict(accepted=True,source_ms=t-100),
                tuning=dict(events=[dict(processed_ms=t)]),native_messages=dict(TRAFFIC=raw),
                wire={name:[dict(source='S.rx',sequence=i,sdk_ms=t+100,ros_ns=10**18+i,cdr_zlib=raw)
                            for i in (1,2)] for name in ('/LD','/LP','/GP','/C','/diagnostics')})


def create(root):
    a = RunArchive(root,manifest())
    for t in range(0,500,100):
        a.event(t,1,'move',dict(x=t))
        a.append(fixture(t))
    a.finish({})
    return read_run(root,a.run_id)


def test_sdk_and_diagnostics(tmp_path):
    m = manifest(record=True,request_id='run',control=dict(id='C1'))
    telemetry = RuntimeDiagnostics(tmp_path,'http://localhost',m)
    telemetry._apply(dict(initStatus=[dict(name='Traffic',state=3)]))
    a = RunArchive(tmp_path/'runs',m,'run')
    frames = [fixture(t) for t in range(0,500,100)]
    packets = []
    for f in frames:
        a.append(f)
        packet = dict(stepMessage=dict(timestamp=f['sdk_ms'],msgInfo=[dict(topic='LOCATION')]),
                      moduleStatus=[dict(name='Traffic',ec=0,elapsedTime=23.123456789)])
        telemetry._apply(packet)
        packets.append(packet)
    a.finish({})
    with pytest.raises(ValueError,match='写入'):
        delete_run(a.path.parent,a.run_id)
    telemetry.close()
    run = read_run(a.path.parent,a.run_id)
    assert list(run.frames())==frames
    assert run.audit()['status']=='verified'
    assert [s['value']['packet'] for s in run.channel('diagnostics',0,900)['samples']]==packets
    for i in (4,0,3,2,1):
        t = i*100
        assert run.at(t)['frame']==frames[i]
        for key in ('observation','self_rx','wire:/C'):
            assert run.channel(key,t,t)['samples'][0]['sample_ms']==t-50
        assert run.channel('weather',t,t)['samples'][0]['quality']=='expired'
    assert run.channel('internal_map',0,900)['status']=='unavailable'


@pytest.mark.parametrize('late',[True,False])
def test_drain_status_before_close_preserves_real_gaps(tmp_path,late):
    from threading import Timer
    m=manifest(record=True,request_id='run',control=dict(id='C1'))
    telemetry=RuntimeDiagnostics(tmp_path,'http://localhost',m)
    a=RunArchive(tmp_path/'runs',m,'run')
    a.append(fixture(0))
    a.append(fixture(100))
    def apply(t):
        telemetry._apply(dict(stepMessage=dict(timestamp=t,msgInfo=[dict(topic='LOCATION')])))
    apply(150)
    a.finish({})
    (a.path/'sdk-execution.json').write_text('{"last_sdk_ms":250}')
    telemetry.readers=[object()]
    if late:
        timer=Timer(.025,apply,(250,))
        timer.start()
    telemetry._drain(.5 if late else .01)
    assert telemetry.last_recorded==(250 if late else 150)
    telemetry.readers=[]
    telemetry.close()
    audit=read_run(a.path.parent,a.run_id).audit()
    assert audit['status']==('verified' if late else 'missing')
    if not late:
        assert [(g['channel'],g['sim_ms']) for g in audit['gaps']]==[('diagnostics',100)]


def test_partial_damage_and_index_gaps(tmp_path):
    run = create(tmp_path)
    with sqlite3.connect(run.path/'history.db') as db:
        offset, = db.execute("SELECT offset FROM channels WHERE name='observation' AND t=100").fetchone()
        db.execute('DELETE FROM frames WHERE t IN (0,400)')
        db.execute('UPDATE frames SET x=12345 WHERE t=200')
        db.execute("DELETE FROM channels WHERE name='wire:/C' AND t=300")
        db.execute('DELETE FROM events WHERE seq=1')
    with (run.path/'sdk.blocks').open('r+b') as stream:
        stream.seek(offset)
        stream.write(b'bad')
    assert run.at(0)['status']==run.at(400)['status']=='missing'
    assert 'observation' in run.at(100)['gaps'] and 'observation' not in run.at(100)['frame']
    assert run.at(100)['frame']['wire']==fixture(100)['wire']
    assert 'actual_path' in run.at(200)['gaps']
    assert [12345,2] not in run.at(200)['actual_path']
    assert run.channel('wire:/C',300,300)['status']=='missing'
    assert run.channel('wire:/LD',300,300)['status']=='ok'
    assert 'missing' in run.events[0]
    assert {'frame','event','motion','wire:/C','observation'} <= {g['channel'] for g in run.audit()['gaps']}
    with pytest.raises(ValueError,match='缺失'):
        list(run.frames())


def test_power_loss_between_payload_and_index(tmp_path):
    code = """
from history import RunArchive
import os,sys
a=RunArchive(sys.argv[1],dict(version='p',step_ms=50,snapshot={}),'dead')
f=dict(sim_ms=0,x=1,y=-0.,speed=0,yaw=0)
a.append(f)
a.db.set_trace_callback(lambda sql: os._exit(17) if sql=='COMMIT' else None)
a.append(dict(f,sim_ms=50))
"""
    child = subprocess.run([sys.executable,'-B','-c',code,str(tmp_path)],cwd=Path(__file__).resolve().parent)
    assert child.returncode==17
    run = read_run(tmp_path,'dead')
    assert run.status=='interrupted' and run.listing()['frame_count']==1
    assert run.at(None)['sample_ms']==0
    assert run.audit()['status']=='missing'


def test_space_failure_and_manifest_failure(tmp_path,monkeypatch):
    a = RunArchive(tmp_path,manifest())
    a.append(frame(0))
    original = os.fsync
    def full(fd):
        if not a.writer.file.closed and fd==a.writer.file.fileno():
            raise OSError(errno.ENOSPC,'磁盘已满')
        original(fd)
    with monkeypatch.context() as patch:
        patch.setattr(os,'fsync',full)
        with pytest.raises(OSError,match='磁盘已满'):
            a.append(frame(100))
    a.finish({})
    run = read_run(tmp_path,a.run_id)
    assert '磁盘已满' in run.outcome['reason'] and run.at(100)['status']=='missing'
    assert list(run.frames())==[frame(0)] and run.audit()['status']=='missing'
    b = RunArchive(tmp_path,manifest())
    b.append(frame(0))
    def no_replace(*args):
        raise OSError(errno.ENOSPC,'磁盘已满')
    monkeypatch.setattr(os,'replace',no_replace)
    with pytest.raises(OSError):
        b.finish({})
    assert read_run(tmp_path,b.run_id).audit()['status']=='missing'


def test_legacy_and_unknown_schema(tmp_path):
    for schema in (1,100):
        path = tmp_path/str(schema)
        path.mkdir()
        (path/'manifest.json').write_text(json.dumps(manifest(schema=schema,run_id=str(schema),
            status='complete',created_utc='2000')))
        with sqlite3.connect(path/'history.db') as db:
            db.execute('CREATE TABLE frames(t,x,y,data)')
            db.execute('CREATE TABLE events(seq,t,data)')
            db.execute('INSERT INTO frames VALUES(0,0,2,?)',(json.dumps(frame(0)),))
    r = read_run(tmp_path,'1')
    assert r.at(0)['frame']==frame(0) and r.audit()['status']=='legacy'
    assert list_runs(tmp_path)[-1]['status']=='unreadable'
    with pytest.raises(ValueError,match='schema=100'):
        read_run(tmp_path,'100')
