"""正式收尾需要两路写入器及平台都已确认。"""
from types import SimpleNamespace
import json
import os
import sqlite3
import stat
import threading

import pytest

import evidence_blocks as blocks
from formal_writer import FormalArchive, FormalDiagnostics, completion
from history import read_run
from test_evidence_blocks import fixture
from test_formal_writer import spec


@pytest.mark.parametrize('wire,failed',[('{',True),('[]',True),('{"stepMessage":1}',True),
                                        ('{"initStatus":[]}',False),(None,False)])
def test_packet_received_during_drain(tmp_path,wire,failed):
    from runtime_diagnostics import RuntimeDiagnostics
    telemetry=RuntimeDiagnostics(tmp_path,'http://127.0.0.1:8302',dict(
        request_id='fixture',mode='formal',version={'id':'P1_Planning'},control={'id':'C1_Control'}))
    def recv():
        telemetry.done.set()
        if wire is None:
            raise OSError('intentional socket abort')
        return wire
    telemetry._receive('status',SimpleNamespace(recv=recv))
    assert bool(telemetry.error)==failed


def streams(tmp_path):
    d=FormalDiagnostics(tmp_path/'x')
    d.append({'initStatus':[]})
    sdk=FormalArchive(tmp_path,spec(record=True),'x',latest=tmp_path/'latest.json')
    sdk.append(fixture(0),display=dict(status='recording',count=1,packet=dict(sample_ms=0)))
    d.append({'sequence':1},150)
    d.append({'sequence':2},150)
    session=SimpleNamespace(token='x',phase='complete',cancelled=False,error='',diagnostics_error='',
                            diagnostics=SimpleNamespace(archive=d),completed=threading.Event())
    session.completed.set()
    return sdk,d,session


@pytest.mark.parametrize('cause',['sdk','diagnostics','cancelled','error'])
def test_late_error_does_not_issue_completion(tmp_path,monkeypatch,cause):
    sdk,d,session=streams(tmp_path)
    marker=tmp_path/'x/manifest.json'
    if cause=='sdk':
        prev=os.fsync
        def sync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode) and json.loads(marker.read_bytes())['status']=='complete':
                raise OSError('manifest sync')
            return prev(fd)
        d.close('')
        monkeypatch.setattr(os,'fsync',sync)
        with pytest.raises(OSError,match='manifest sync'):
            sdk.finish({})
        session.phase='interrupted'
    elif cause=='diagnostics':
        sdk.finish({})
        close=blocks.Diagnostics.close
        def fail(self,error):
            close(self,error)
            raise OSError('diagnostics close')
        monkeypatch.setattr(blocks.Diagnostics,'close',fail)
        with pytest.raises(OSError,match='diagnostics close'):
            d.close('')
        session.diagnostics_error='diagnostics close'
    else:
        sdk.finish({})
        d.close('')
        setattr(session,cause,True)
    run=read_run(tmp_path,'x')
    assert run.status=='complete' and run.audit()['status']=='verified'
    with pytest.raises(ValueError,match='未正常结束'):
        completion(run,session)
    with pytest.raises(ValueError,match='缺少正式双流'):
        completion(run)


@pytest.mark.parametrize('damage',['duplicate_time','manifest','receipt','order'])
def test_completed_requires_ordered_packets(tmp_path,damage):
    sdk,d,session=streams(tmp_path)
    sdk.finish({})
    d.close('')
    run=read_run(tmp_path,'x')
    record=completion(run,session)
    assert record['diagnostics']['received']==3 and record==completion(run)
    if damage=='duplicate_time':
        with sqlite3.connect(run.path/'history.db') as db:
            db.execute("DELETE FROM blocks WHERE id=(SELECT min(id) FROM blocks WHERE stream='diagnostics' AND t=150)")
        assert run.audit()['status']=='verified'
    elif damage=='manifest':
        p=run.path/'manifest.json'
        p.write_text(p.read_text()+' ')
    else:
        if damage=='receipt':
            record['token']='y'
        else:
            record['diagnostics']['packets_sha256']='0'*64
        (run.path/'formal-finished.json').write_text(json.dumps(record))
    with pytest.raises(ValueError,match='诊断包|双流收尾'):
        completion(run)


def test_tail_write_failure(tmp_path,monkeypatch):
    sdk,d,session=streams(tmp_path)
    original=blocks.Writer.commit
    def fail(self,db,t,parts,**kwargs):
        if self.stream=='diagnostics' and parts[0][-1]['packet'].get('end'):
            raise OSError('end failed')
        return original(self,db,t,parts,**kwargs)
    monkeypatch.setattr(blocks.Writer,'commit',fail)
    sdk.finish({})
    with pytest.raises(OSError,match='end failed'):
        d.close('')
    run=read_run(tmp_path,'x')
    assert run.audit()['status']=='missing' and not blocks.diagnostics_active(run.path)
    with pytest.raises(ValueError,match='未正常关闭'):
        completion(run,session)


def test_old_writer_cannot_issue_new_completion(tmp_path):
    d=FormalDiagnostics(tmp_path/'x')
    sdk=FormalArchive(tmp_path,spec(record=True),'x')
    sdk.append(fixture(0))
    d.append({'sequence':1},150)
    sdk.finish({})
    d.close('')
    run=read_run(tmp_path,'x')
    session=SimpleNamespace(token='x',phase='complete',cancelled=False,error='',diagnostics_error='',
                            diagnostics=SimpleNamespace(archive=d),completed=threading.Event())
    session.completed.set()
    with pytest.raises(ValueError,match='实况发布回执'):
        completion(run,session)
    assert not (run.path/'formal-finished.json').exists()
