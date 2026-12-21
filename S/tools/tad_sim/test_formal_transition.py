"""正式恢复的临时副本、反例和历史凭证测试。不连接原运行库。"""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from formal_transition import admission_matches, OLD, NEW, INCIDENT, PROOF
from formal_gate import DOCS
from formal import digest
from formal_incident import renewal_only
from history import RecordedRun

FOLDER=Path(__file__).resolve().parents[3]/DOCS/'formal'


def test_admission_chain_is_one_way():
    data=json.loads((FOLDER/'admission-4039.json').read_bytes())
    assert digest(data)==PROOF and data['previous']==OLD and data['new']==NEW
    assert digest(json.loads((FOLDER/'position-4039.json').read_bytes()))==data['incident']==INCIDENT
    migration=json.loads((FOLDER/'event-migration.json').read_bytes())
    assert digest(migration)==data['scene_migration']
    assert sorted(r['token'] for r in migration['records'])==data['tokens']
    db=sqlite3.connect(':memory:')
    db.execute('create table formal_repairs(original,retry,review)')
    assert not admission_matches(db,'new',NEW,NEW)
    db.execute('insert into formal_repairs values(4039,4046,?)',(json.dumps(dict(transition=data)),))
    for token in data['tokens']:
        assert admission_matches(db,token,NEW,OLD)
        assert not admission_matches(db,token,NEW,NEW)
        assert admission_matches(db,token,OLD,OLD)
        assert not admission_matches(db,token,OLD,NEW)
    assert admission_matches(db,'new',NEW,NEW)
    assert not admission_matches(db,'new',NEW,OLD)
    assert not admission_matches(db,'new','forged','forged')
    data['tokens'].append('new')
    db.execute('update formal_repairs set review=?',(json.dumps(dict(transition=data)),))
    assert not admission_matches(db,'new',NEW,OLD)


def test_snapshot_reader_leaves_shared_memory_untouched(tmp_path):
    db=sqlite3.connect(tmp_path/'history.db')
    db.execute('pragma journal_mode=wal')
    db.execute('create table t(x)')
    db.execute('insert into t values(1)')
    db.commit()
    db.close()
    (tmp_path/'manifest.json').write_text(json.dumps(dict(status='complete',run_id='a')))
    wal=tmp_path/'history.db-wal'
    shm=tmp_path/'history.db-shm'
    wal.touch()
    shm.write_bytes(b'x'*32768)
    def fingerprint():
        return [(p.read_bytes(),p.stat().st_mtime_ns,p.stat().st_ctime_ns) for p in (shm,wal)]
    stamp=fingerprint()
    with RecordedRun(tmp_path).connect() as read:
        assert read.execute('select * from t').fetchall()==[(1,)]
    assert fingerprint()==stamp
    db=sqlite3.connect(tmp_path/'history.db')
    db.execute('insert into t values(2)')
    db.commit()
    assert wal.stat().st_size>0
    with RecordedRun(tmp_path).connect() as read:
        assert read.execute('select * from t').fetchall()==[(1,),(2,)]
    db.close()


def test_shared_memory_checks_bytes_and_wal(tmp_path,monkeypatch):
    import formal_gate as gate
    from release_store import digest_file
    shm=tmp_path/'history.db-shm'
    shm.write_bytes(b'0'*32768)
    wal=tmp_path/'history.db-wal'
    wal.touch()
    monkeypatch.setattr(gate,'_CACHE_BYTES',digest_file(shm))
    gate._checked_cache(shm)
    shm.touch()
    gate._checked_cache(shm)
    wal.write_bytes(b'1')
    with pytest.raises(ValueError):
        gate._checked_cache(shm)
    wal.write_bytes(b'')
    shm.write_bytes(b'1'*32768)
    with pytest.raises(ValueError):
        gate._checked_cache(shm)


@pytest.mark.parametrize('tamper',['task','brake','lease','missing','seq','halt','collision','many'])
def test_renewal_requires_recovered_commands(tamper):
    data=json.loads((FOLDER/'position-4039.json').read_bytes())
    bad=deepcopy(data['control_rejections'])
    token=data['original']
    def at(t,observed):
        c=dict(sequence=t if tamper!='seq' else 9,accepted=True,reason='accepted')
        return dict(status='ok',gaps=tamper=='missing',sample_ms=t,
                    frame=dict(outputs=dict(applied_task=token+'/1'),control=c))
    run=SimpleNamespace(run_id=token,manifest=dict(last_ms=182300),at=at)
    reason='正式实录复核未通过 · 运动中拒控或任务错配\n'
    r=dict(halt=reason,reason=reason,outcome=dict(collision=False))
    if tamper not in ('missing','seq'):
        assert renewal_only(run,bad,r)
    if tamper=='task':
        bad[0]['applied_task']+='1'
    if tamper=='brake':
        bad[1]['command']['brake']=0
    if tamper=='lease':
        bad[0]['command']['lease_age']['sim_ms']=502
    if tamper=='halt':
        r['halt']=r['reason']=data['halt']
    if tamper=='collision':
        r['outcome']['collision']=True
    if tamper=='many':
        bad*=7
    assert not renewal_only(run,bad,r)
