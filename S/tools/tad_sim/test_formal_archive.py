"""只读归档链、桌面入口与关键帧的边界。"""
import json
from pathlib import Path
import sqlite3

import pytest

from formal import BATCH
from formal_archive import Catalog, ReadLedger, lineage, locate
from probes.formal_audit import timeline
from probes.formal_replay import Viewer


def stage(root,name,prior=()):
    out=root/'runs'/('s-q11-'+name)
    folder=out/'S/runs/tad-sim'
    (folder/'runs').mkdir(parents=True)
    for file in ('before.json','after.json'):
        (out/file).write_text('{"services":{}}')
    if prior:
        (folder/'prior-archives.json').write_text(json.dumps([str(p) for p in prior]))
    return folder


def test_ledger_is_readonly(tmp_path):
    state=stage(tmp_path,'00000001')
    with sqlite3.connect(state/'batches.sqlite') as db:
        db.execute('CREATE TABLE test (key)')
    with ReadLedger(state).transaction() as db:
        assert not db.execute('SELECT * FROM test').fetchall()
        with pytest.raises(sqlite3.OperationalError):
            db.execute('INSERT INTO test VALUES(1)')
    (state/'batches.sqlite-wal').touch()
    with pytest.raises(ValueError,match='日志'),ReadLedger(state).transaction():
        pass


@pytest.mark.parametrize('fault',['extra','missing','loop','foreign','changed','link'])
def test_reject_bad_chain(tmp_path,fault):
    a=stage(tmp_path,'00000001')
    b=stage(tmp_path,'00000002',[a])
    c=stage(tmp_path,'00000003',[b,a])
    assert lineage(c,tmp_path)==[c,b,a]
    if fault=='extra':
        (c/'prior-archives.json').write_text(json.dumps([str(b),str(a),str(a)]))
    if fault=='missing':
        (c/'prior-archives.json').write_text(json.dumps([str(b)]))
    if fault=='loop':
        (c/'prior-archives.json').write_text(json.dumps([str(c)]))
    if fault=='foreign':
        other=stage(tmp_path/'other','00000005')
        (c/'prior-archives.json').write_text(json.dumps([str(other)]))
    if fault=='changed':
        (b.parents[2]/'after.json').write_text('{}')
    if fault=='link':
        (a/'runs').rename(a/'other')
        (a/'runs').symlink_to(a/'other',target_is_directory=True)
    with pytest.raises(ValueError):
        lineage(c,tmp_path)


def test_no_path_fallback(tmp_path):
    a=stage(tmp_path,'00000001')
    b=stage(tmp_path,'00000002',[a])
    roots=[b,a]
    token='e'*32
    for invalid in (token,'../'+token,'1','a'*33):
        with pytest.raises(ValueError):
            locate(roots,invalid)
    path=a/'runs'/token
    path.mkdir()
    for name in ('manifest.json','history.db','sdk-members.json','sdk-execution.json'):
        (path/name).touch()
    assert locate(roots,token)==path
    (path/'history.db-wal').write_bytes(b'uncommitted')
    with pytest.raises(ValueError,match='日志'):
        locate(roots,token)
    (b/'runs'/token).symlink_to(path,target_is_directory=True)
    with pytest.raises(ValueError,match='重复'):
        locate(roots,token)


def test_only_approved_queries():
    service=Viewer.__new__(Viewer)
    for endpoint,body in (
            ('/api/v2/batches',dict(action='start',batch=BATCH)),
            ('/api/v2/batches',dict(action='resume',batch=BATCH)),
            ('/api/v2/batches',dict(action='report',batch='unknown')),
            ('/api/v2/maps',dict(action='publish')),('/api/v2/scenes',dict(action='save')),
            ('/api/scenes/geometry',dict(id=3,action='finish')),
            ('/api/runs/delete',{}),('/api/v2/retention',{}),('/api/prepare',{})):
        with pytest.raises(ValueError,match='只读'):
            service.browse(endpoint,body)


def test_timeline_does_not_round_to_nearby_frame():
    data=dict(ms=0,algorithm='失败',reason='collision',last_ms=250,metrics={'k':dict(ms=50)},
              review=dict(frames=dict(stopped=150)))
    assert timeline(data,dict(control_rejections=[dict(ms=200)]))=={
        'start':0,'result':0,'last':250,'metric.k':50,'review.stopped':150,'rejection.0':200}
    for value in (None,False,-50,300,201.5):
        with pytest.raises(ValueError):
            timeline(dict(data,ms=value),{})


def test_recorded_sources_retain_original_binding():
    # 只打开已退出且有封存记录的 4046 断点，绝不读取正在写入的运行。
    root=Path(__file__).resolve().parents[2]
    state=root/'runs/s-q11-7de1vjsg/S/runs/tad-sim'
    if not state.is_dir():
        pytest.skip('本机未保留 4046 断点原件')
    cat=Catalog(state,root)
    assert len(cat.entries)==20
    assert len({e['origin'] for e in cat.entries.values()})>1
    with pytest.raises(ValueError,match='未经'):
        cat.recorded_run('0'*32)
    for slot in (1,3,4046):
        token,=[k for k,e in cat.entries.items() if e['slot']==slot]
        run=cat.recorded_run(token)
        assert run.locked and run.manifest['campaign']['slot']==slot
        cat.entries[token]['manifest']='untrusted'
        with pytest.raises(ValueError,match='归档变化'):
            cat.recorded_run(token)


def test_observer_waits_for_incident_archive_without_ignoring_a_missing_one():
    from probes.formal_audit import pending_seal
    rows=[dict(event='归档对账',result=dict(warning='正式实录复核未通过 · 运动中拒控或任务错配')),
          dict(event='磁盘')]
    assert pending_seal(rows)
    rows.append(dict(event='拒控留档'))
    assert not pending_seal(rows)
    rows.append(dict(event='归档对账',result=dict(warning='其它问题')))
    assert not pending_seal(rows)
