"""验证低空间、慢写及错误凭证不会放开停派。"""
import json
from types import SimpleNamespace

import pytest
import formal
from campaign import Ledger


@pytest.fixture
def stage(monkeypatch):
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).parent/'probes'))
    import formal_stage
    return formal_stage


def test_resume_budgets_all_pending_files_before_copy(stage,tmp_path,monkeypatch):
    pending=tmp_path/'pending'
    pending.mkdir()
    (pending/'history.db').write_bytes(b'abcd')
    meta=tmp_path/'batches.sqlite'
    meta.write_bytes(b'123')
    (pending/'shared').symlink_to(meta)
    disk=SimpleNamespace(free=51*formal.GIB+6)
    monkeypatch.setattr(stage.shutil,'disk_usage',lambda _:disk)
    with pytest.raises(ValueError,match='续跑空间不足'):
        stage.check_copy_space(tmp_path,meta,pending)
    disk.free+=1
    stage.check_copy_space(tmp_path,meta,pending)


def test_remaining_disk_budget(stage):
    from formal_progress import estimate
    rows=[dict(category='S01',bytes_after=v*formal.GIB) for v in [1,2,3]]
    rows+=[dict(category='S02',bytes_after=formal.GIB)]*3
    groups=[dict(category='S01',kind='original',planned=3,recorded=2),
            dict(category='S01',kind='retest',planned=1,recorded=1),
            dict(category='S02',kind='diagnostic',planned=7,recorded=0)]
    budget=estimate(groups,58*formal.GIB,rows)
    assert budget['pilot_remaining_GiB']==dict(original=2,retest=0,diagnostic=7)
    assert budget['headroom_GiB']==-1
    with pytest.raises(ValueError,match='试跑'):
        estimate(groups,58*formal.GIB,rows[:-1])


@pytest.mark.parametrize('gib,delay,ok', [(50,0,None),(51,.049,True),(100,.050,False)])
def test_writer_budget(stage,tmp_path,monkeypatch,gib,delay,ok):
    import shutil
    import time
    with monkeypatch.context() as m:
        m.setattr(shutil,'disk_usage',lambda path:SimpleNamespace(free=gib*formal.GIB))
        m.setattr(time,'sleep',lambda _:None)
        m.setattr(time,'monotonic',iter([0,delay]*40).__next__)
        m.setattr(stage.os,'fsync',lambda _:None)
        if ok is None:
            with pytest.raises(ValueError,match='空间不足'):
                stage.check_writer(tmp_path)
            return
        result=stage.check_writer(tmp_path)
    assert result['ok'] is ok and result['sync_ms']==[delay*1000]*40
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('case,reason', [
    ('source','来源或拒控证据'),('result_sha256','停派原始结果'),
    ('archive_sha256','原始归档'),('slow','延迟持续过高'),('async','异步录制事故'),('retry',None)])
def test_interruption_requires_matching_evidence(stage,tmp_path,monkeypatch,case,reason):
    import formal_incident
    import time
    run='a'*32
    result=dict(audit='verified', locked=True, run_id=run, halt=True)
    ledger=Ledger(tmp_path)
    with ledger.transaction() as db:
        db.execute("INSERT INTO batches(id,stage) VALUES(?,'formal')",(formal.BATCH,))
        db.execute("INSERT INTO slots(batch,cid,side,rep,kind,result) VALUES(?,?,?,?,?,?)",
                   (formal.BATCH,'cid',0,1,'original',json.dumps(result)))
    data=dict(source=tmp_path.name,slot=1,original=run,control_rejections=[3400],wall_only=1,
              result_sha256=formal.digest(result),archive_sha256=formal.digest(['manifest']))
    if case=='async':
        data['write_queue']={'version':'ordered-full-v1'}
    if case in data:
        data[case]='wrong'
    evidence=tmp_path/'prior.json'
    evidence.write_text(json.dumps(data))
    monkeypatch.setattr(formal_incident,'evidence',lambda *args:dict(data,archive_sha256=formal.digest(['manifest'])))
    monkeypatch.setattr(time,'sleep',lambda _:None)
    checks=iter([False]*5 if case=='slow' else [False,True])
    monkeypatch.setattr(stage,'check_writer',lambda state,frames:dict(ok=next(checks)))
    if reason:
        with pytest.raises(ValueError,match=reason):
            stage.review_interruption(tmp_path,tmp_path,evidence)
        assert not (tmp_path/'repair.json').exists()
    else:
        stage.review_interruption(tmp_path,tmp_path,evidence)
        assert json.loads((tmp_path/'repair.json').read_text())['retry_slot']==2
    with ledger.transaction() as db:
        assert json.loads(db.execute('SELECT result FROM slots WHERE slot=1').fetchone()[0])==result
        assert db.execute('SELECT count(*) FROM formal_repairs').fetchone()[0]==int(not reason)
