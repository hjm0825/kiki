"""多次停派后仍须同条件完整复测，禁止覆写原位置和放行错条件。"""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from campaign import Ledger
from formal import BATCH,stage_files
from formal_precheck import inspect,classify
from formal_review import _road


def commit(db,slot,**changes):
    token=f'{slot:032x}'
    data=dict(run_id=token,audit='verified',platform='通过',algorithm='失败',
              executed=True,locked=True,storage={'format':'zstd-v1'})
    data.update(changes)
    value=json.dumps(data)
    db.execute('INSERT INTO attempts(id,slot,result) VALUES(?,?,?)',(token,slot,value))
    db.execute('UPDATE slots SET result=? WHERE slot=?',(value,slot))
    return token


@pytest.fixture
def chain(tmp_path):
    ledger=Ledger(tmp_path)
    with ledger.transaction() as db:
        db.execute("INSERT INTO batches(id,stage) VALUES(?,'formal')",(BATCH,))
        db.execute("INSERT INTO slots(batch,cid,side,rep,kind) VALUES(?,'test',0,1,'diagnostic')",(BATCH,))
        original=commit(db,1,halt='拒控',platform='证据不足')
    assert ledger.repair_formal(1,original,'原判已核对')==2
    with ledger.transaction() as db:
        second=commit(db,2,halt='再次拒控',platform='证据不足')
    with pytest.raises(ValueError,match='复核'),ledger.transaction() as db:
        ledger._repair_target(db,BATCH)
    assert ledger.repair_formal(2,second,'二次复核')==3
    return ledger


def test_release_only_terminal_success(chain):
    with chain.transaction() as db:
        assert chain._repair_target(db,BATCH)==3
        commit(db,3)
        assert chain._repair_target(db,BATCH) is None
        assert [r[0] for r in db.execute("SELECT json_extract(result,'$.halt') FROM slots ORDER BY slot")]==[
            '拒控','再次拒控',None]
    with pytest.raises(ValueError,match='已关联'):
        chain.repair_formal(1,f'{1:032x}','重复释放')


@pytest.mark.parametrize('sql',[
    "UPDATE slots SET cid='错条件' WHERE slot=3",
    "UPDATE slots SET side=1 WHERE slot=2",
    "UPDATE slots SET kind='original' WHERE slot=3",
    "UPDATE formal_repairs SET review='' WHERE original=1",
    "DELETE FROM retests WHERE slot=2",
    "DELETE FROM formal_repairs WHERE original=2",
    "UPDATE retests SET original=1 WHERE slot=3",
    "UPDATE attempts SET result='{}' WHERE slot=2"])
def test_fail_closed_chain(chain,sql):
    with chain.transaction() as db:
        db.execute(sql)
        with pytest.raises(ValueError,match='复核'):
            chain._repair_target(db,BATCH)


@pytest.mark.parametrize('patch',[dict(locked=False),dict(storage=None),dict(executed=False),
                                  dict(audit='unknown'),dict(platform='证据不足')])
def test_terminal_requires_audited_archive(chain,patch):
    with chain.transaction() as db:
        commit(db,3,**patch)
        with pytest.raises(ValueError,match='复核'):
            chain._repair_target(db,BATCH)


def test_full_scope_and_permissions(tmp_path):
    rows,*_=stage_files(tmp_path,Path(__file__).resolve().parents[3])
    result=inspect(tmp_path)
    assert len(result['records'])==1342
    assert result['counts']==dict(静态=187,变宽=10,严格=1134,投放=8,移除=3)
    assert len({r['bundle'] for r in result['records'] if 'bundle' in r})==11
    for i in [1,81,82,211,603,1341]:
        with pytest.raises(ValueError):
            classify(rows[i],rows[i]['category']+' 候选',True)
    modified=deepcopy(rows[207])
    modified['params']['add']['front_gap_m']=0
    with pytest.raises(ValueError):
        classify(modified,'S02 候选',True)


def test_actual_width_cannot_use_default():
    lane=2.9
    actual=dict(gp=[('static',1.5,lane,1,0,1,3)],lp=[('static',1.5,lane,1,0,1,3)],
                widths=[(lane,0.,lane)],rules=[(lane,True,True)])
    _road(actual,lane)
    with pytest.raises(ValueError):
        _road(actual)
    for k in actual:
        with pytest.raises(ValueError):
            _road(dict(actual,**{k:[]}),lane)


def test_two_separate_outages_are_not_automatic():
    from formal_incident import single_outage
    source=Path(__file__).resolve().parents[3]/'openspec/changes/adapt-s-for-p1-baseline/evidence/formal'
    def frames(slot):
        return json.loads((source/f'position-{slot}.json').read_bytes())['control_rejections']
    assert single_outage(frames(4032))
    assert not single_outage(frames(3))
    assert not single_outage(frames(7))
    for key,value in [('brake',.95),('throttle',.1),('steer',1)]:
        unsafe=frames(4032)
        unsafe[1]['command'][key]=value
        assert not single_outage(unsafe)
    altered=frames(4032)
    altered[1]['ms']+=50
    assert not single_outage(altered)
    altered=frames(4032)
    altered[0]['writes_ms']['24200']=500
    assert not single_outage(altered)


def test_detect_swapped_slot_and_missing_attempt(chain):
    from formal_precheck import ledger_positions
    with chain.transaction() as db:
        db.execute("UPDATE slots SET kind='original' WHERE slot=1")
        ledger_positions(db,[dict(slot=1,cid='test',rep=1)],BATCH)
        with pytest.raises(ValueError,match='错配'):
            ledger_positions(db,[dict(slot=1,cid='test',rep=2)],BATCH)
        db.execute("DELETE FROM attempts WHERE slot=1")
        with pytest.raises(ValueError,match='复核'):
            chain._repair_target(db,BATCH)


def test_repeated_writer_stalls_are_bounded(tmp_path,monkeypatch):
    import sys
    import time
    import formal_incident as incident
    monkeypatch.syspath_prepend(str(Path(__file__).parent/'probes'))
    import formal_stage
    monkeypatch.setattr(time,'sleep',lambda _:None)
    probes=[]
    def check(state):
        probes.append(True)
        return dict(ok=True)
    monkeypatch.setattr(formal_stage,'check_writer',check)
    source=Path(__file__).resolve().parents[3]/'openspec/changes/adapt-s-for-p1-baseline/evidence/formal'
    proof=json.loads((source/'position-4032.json').read_bytes())
    monkeypatch.setattr(incident,'evidence',lambda state,n,archive:dict(proof,slot=n))
    ledger=Ledger(tmp_path)
    with ledger.transaction() as db:
        db.execute("INSERT INTO batches(id,stage) VALUES(?,'formal')",(BATCH,))
        db.execute("INSERT INTO slots(batch,cid,side,rep,kind) VALUES(?,'test',0,1,'original')",(BATCH,))
    for n in [1,2,3]:
        with ledger.transaction() as db:
            token=commit(db,n,halt='异常',platform='证据不足',reason='运动中拒控或任务错配')
        retry=incident.recover_if_known(tmp_path,ledger,dict(slot=n,id=token),lambda *a,**kw:None)
        assert retry==(n+1 if n<3 else None)
    assert len(probes)==4
    with ledger.transaction() as db,pytest.raises(ValueError,match='复核'):
        ledger._repair_target(db,BATCH)


@pytest.mark.parametrize('manual',[True,False])
def test_standby_handoff(tmp_path,monkeypatch,manual):
    from probes import formal_progress as progress
    out=tmp_path/'s-q11-previous'
    out.mkdir()
    (out/'after.json').write_text('{}')
    monkeypatch.setattr(progress,'report',lambda p:dict(last_event='停派',disk='预警',free_GiB=69))
    if manual:
        (out/'stop-disk-monitor').touch()
    else:
        other=tmp_path/'s-q11-new'
        other.mkdir()
        monkeypatch.setattr(progress.time,'time',lambda:1)
        (other/'progress.jsonl').write_text(json.dumps(dict(event='磁盘',wall=2)))
    monkeypatch.setattr(progress.time,'sleep',lambda _:pytest.fail('应已停止'))
    progress.standby(out)
    data=json.loads((out/'disk-monitor.json').read_text())
    assert data['state']=='预警' and data['monitoring'] is False and data['dispatch']=='停派'
    assert data['reason']==('手动停止' if manual else '新批次监控接管')
