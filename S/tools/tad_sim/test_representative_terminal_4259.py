"""只用内存台账核 4259 诊断的关联、真实优先级及旧组不可替换。"""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from campaign import Ledger
from formal import BATCH, digest
from representative_wait_recovery import TERMINAL as CASE, BY_SLOT, CASES, INTERLEAVED, ORDERED
from test_representative_wait_3801 import ledger


def make_db(db, monkeypatch):
    ledger(db,monkeypatch)
    ORDERED.project(db)
    def settle(n, token, halt=False):
        r=dict(condition=CASE.CID,run_id=token,audit='verified',executed=True,locked=True,storage=True,
               frame_count=CASE.FRAMES,last_ms=(CASE.FRAMES-1)*50,platform='通过',algorithm='失败')
        if halt:
            r.update(halt=CASE.WARNING if n==4259 else INTERLEAVED.WARNING,
                     platform='证据不足',algorithm='证据不足')
        data=json.dumps(r)
        db.execute('UPDATE slots SET result=? WHERE slot=?',(data,n))
        db.execute('INSERT INTO attempts(id,slot,result) VALUES (?,?,?)',(token,n,data))
        return digest(r)
    monkeypatch.setattr(INTERLEAVED,'RESULT',settle(4265,INTERLEAVED.TOKEN,True))
    monkeypatch.setattr(INTERLEAVED,'verified',lambda:dict(dummy='内存测试'))
    INTERLEAVED.project(db)
    older={4266:settle(4266,'prior-retest'),4258:settle(4258,'prior-diagnostic')}
    monkeypatch.setattr(CASE,'PRIOR_TICKETS',older)
    monkeypatch.setattr(CASE,'RESULT',settle(4259,CASE.TOKEN,True))
    monkeypatch.setattr(CASE,'verified',lambda:dict(dummy='内存测试'))


def test_4259_preserves_locked_diagnostic_and_old_repairs(monkeypatch):
    assert CASE is CASES['s-q11-qiys2knz'] is BY_SLOT[4259]
    assert CASE.LINKS==((3801,4265),(4265,4266),(4259,4267))
    assert CASE.RECORDS-181==360 and CASE.FILES==22+len(CASE.EXTRA_INPUTS)==28
    with closing(sqlite3.connect(':memory:')) as db:
        make_db(db,monkeypatch)
        result=CASE.stopped(db)
        assert result['platform']==result['algorithm']=='证据不足'
        with pytest.raises(ValueError):
            Ledger._repair_target(db,BATCH)
        CASE.project(db)
        assert Ledger._repair_target(db,BATCH)==4267
        assert tuple(db.execute("SELECT kind,rep,result IS NULL FROM slots WHERE slot=4267").fetchone())==('retest',3,1)
        assert json.loads(db.execute('SELECT result FROM slots WHERE slot=4259').fetchone()[0])==result
        with pytest.raises(ValueError):
            CASE.project(db)
        for sql in ("UPDATE retests SET original=4258 WHERE slot=4267",
                    "UPDATE formal_repairs SET original=3799 WHERE retry=4267",
                    "UPDATE slots SET result=NULL WHERE slot=4259",
                    "UPDATE slots SET rep=4 WHERE slot=4267",
                    "UPDATE slots SET result='{}' WHERE slot=4260",
                    "UPDATE attempts SET result='{}' WHERE slot=4266",
                    "UPDATE attempts SET id='wrong' WHERE slot=4258",
                    "DELETE FROM retests WHERE slot=4265"):
            db.execute('SAVEPOINT clean')
            with pytest.raises(ValueError):
                db.execute(sql)
                CASE.slots(db,projected=True)
            db.execute('ROLLBACK TO clean')
            db.execute('RELEASE clean')


def test_4259_is_bound_diagnostic_not_first_unbound_original_or_prior_retest():
    originals=[n+i for n in (3823,3850,3901,3919,3943,3973,4003,4021) for i in range(3)]
    base=dict(stage_index=2,new_rechecks=[],pending_originals=originals,available_originals=originals,
              selected_executed=206,waiting_for_integration=81,reopen=list(range(8)),scope=[CASE.CID],blocked=[])
    start=dict(deepcopy(base),pause_after=1,next=4259,full_plan_next=4259,queue=originals+list(range(4259,4265)))
    after=dict(deepcopy(base),next=4267,full_plan_next=4267,queue=[4267,*originals,*range(4260,4265)])
    seen={4259:CASE.TOKEN}
    CASE.check_queue(start,after,seen,541)
    for change in (dict(wait_retry=4259),dict(pause_after=2),dict(next=3823),dict(full_plan_next=4258),
                   dict(queue=[4259,*originals,*range(4260,4265)])):
        with pytest.raises(ValueError):
            CASE.check_queue(dict(start,**change),after,seen,541)
    for change in (dict(next=4260),dict(full_plan_next=3823),dict(waiting_for_integration=80),
                   dict(queue=after['queue'][1:]),dict(queue=after['queue']+[4259])):
        with pytest.raises(ValueError):
            CASE.check_queue(start,dict(after,**change),seen,541)
    with pytest.raises(ValueError):
        CASE.check_queue(start,after,seen,540)
    with pytest.raises(ValueError):
        CASE.check_queue(start,after,{4267:CASE.TOKEN},541)
