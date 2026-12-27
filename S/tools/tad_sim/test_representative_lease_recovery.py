"""973 独立补测的只读原件与内存反例。"""
from copy import deepcopy

import pytest

from campaign import Ledger
from formal import BATCH, digest, implementation
from formal_archive import ReadLedger
from probes.formal_delivery import verify_probes
from probes.representative_run import account,schedule,verify_review_order
from probes.representative_verify import repairs
from representative import EVIDENCE,ROOT,read
from representative_budget import STATE,history,reconcile_budget
from representative_guard import events,usage
import representative_lease_recovery as fault
from representative_motion_recovery import expected
from release_store import digest_file


OUT=ROOT/'runs'/fault.SOURCE


def test_new_adapter_cannot_be_used_as_the_973_intervention():
    assert digest_file(ROOT/'adapter/tad_ros_runtime.py')!=fault.RUNTIME
    with ReadLedger(OUT/STATE).transaction() as prior,pytest.raises(ValueError,match='973 回调修复变化'):
        expected(prior,OUT)


def test_lease_priority_unique_and_no_history_rewrite(monkeypatch):
    # 重演 973 到 4121 的历史迁移时，固定在首次实际部署的文件上。
    # 台账和原件仍来自 973，任何一方的内容变化都会被拒绝。
    actual=ROOT/'runs'/'s-q11-wo8_figo'
    ticket=read(actual/'dispatch')
    assert ticket==read(actual/'prepare') and digest(ticket)=='1db201c1dacc24496c90f50537412feda5490e785790953fff64adbfc538464b'
    assert ticket['source']==OUT.name and ticket['lease_retry']==ticket['next']==4121
    assert implementation(actual/'S')==ticket['implementation']
    assert next(e['slot'] for e in events(actual) if e['event']=='开始')==4121
    files={ROOT/'adapter'/n:actual/'S/adapter'/n for n in ('recording.py','tad_ros_runtime.py')}
    for p,original in files.items():
        assert original.resolve(strict=True)==original
        assert digest_file(original)==(fault.READER if p.name=='recording.py' else fault.RUNTIME)
    monkeypatch.setattr(fault,'digest_file',lambda path:digest_file(files.get(path,path)))
    with ReadLedger(OUT/STATE).transaction() as prior,expected(prior,OUT) as db:
        assert fault.stopped(db)==fault.stopped(prior)
        with pytest.raises(ValueError):
            fault.project(prior)
        assert Ledger._repair_target(db,BATCH)==4121
        assert repairs(db,4121,[4121,974,975],[],EVIDENCE,OUT)==973
        with pytest.raises(ValueError):
            repairs(db,974,[974,975,4121],[],EVIDENCE,OUT)
        with pytest.raises(ValueError):
            fault.project(db)
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        for table in ('attempts','slots','formal_repairs','retests'):
            q=f'SELECT * FROM {table} ORDER BY rowid'
            before=prior.execute(q).fetchall()
            after=db.execute(q).fetchall()
            assert set(before)<=set(after) and len(after)==len(before)+int(table!='attempts')
    data=schedule(OUT)
    assert data['queue'][:3]==[4121,974,975] and data['queue'].count(4121)==1
    assert 973 not in data['queue'] and data['next']==data['full_plan_next']==4121


def test_lease_terminal_unresolved_and_all_evidence_required():
    review=fault.verified()
    proof=read(OUT/'verified/position-973.json')
    assert not proof['renewal_only']
    verify_probes(review,proof)
    for key,value in [('terminal_recovered',True),('intervals',[]),('grants',1800)]:
        changed=deepcopy(review)
        changed['lease_review']['review'][key]=value
        with pytest.raises(ValueError):
            verify_probes(changed,proof)
    for bad in (dict(review,probes=review['probes'][:1]),dict(review,original='other'),
                dict(review,retry_slot=4121),dict(review,lease_review=None)):
        with pytest.raises(ValueError):
            verify_probes(bad,proof)
    for key in ('original','source','control_rejections','result_sha256','renewal_only'):
        with pytest.raises(ValueError):
            verify_probes(review,dict(proof,**{key:'wrong'}))


def test_closed_budget_no_synthetic_resume():
    log=events(OUT)
    ticket=fault.inputs(OUT)
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    chain=chain[:1+next(i for i,item in enumerate(chain) if item['hash']==fault.HEAD)]
    used,recovery=account(OUT,ticket,chain,log,closing=True)
    assert used==13846489308189 and used-ticket['used_ns']==288070675811+recovery['active_ns']
    assert recovery['incident_ns']==106137465161 and recovery['terminal_recovered'] is False
    with pytest.raises(ValueError):
        usage(log,ticket['used_ns'])
    with pytest.raises(ValueError):
        verify_review_order(OUT,ticket,log,EVIDENCE)
    for bad in (log[:-1],log+[dict(log[-1],event='本段结束')],log[:-4]+log[-3:]):
        with pytest.raises(ValueError):
            account(OUT,ticket,chain,bad,closing=True)
        with pytest.raises(ValueError):
            reconcile_budget(chain,ticket,bad,closing=True)
