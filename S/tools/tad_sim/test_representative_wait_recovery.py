"""3682 与 4246 的等待复算只作旁证。核对补测、回放、原件和实际用时。"""
from copy import deepcopy

import pytest

from campaign import Ledger
from formal import BATCH,digest
from formal_archive import ReadLedger
from probes.formal_audit import timeline
from probes.formal_delivery import verify_probes
from probes.representative_run import account,schedule
from probes.representative_verify import repairs
from representative import ROOT,EVIDENCE,read
from representative_budget import STATE,history,reconcile_budget
from representative_guard import events,usage
from representative_wait_recovery import RESET as wait, TAIL as tail
from representative_motion_recovery import expected


OUT=ROOT/'runs'/wait.SOURCE


def test_count_reconstruction_is_not_a_success_or_lease_retry():
    proof=read(EVIDENCE/'position-3682.json')
    report=read(EVIDENCE/'wait-count-3682.json')
    groups=report['details']['waiting']['groups']
    assert [g['calls'] for g in groups]==[2,422,256,349,261]
    assert [g['first_ms'] for g in groups]==[2600,40300,85750,116950,156250]
    assert [g['logged'] for g in groups]==[1,43,26,35,27]
    assert report['frames']['stopped']==41150 and report['frames']['resume']==156150
    review=wait.verified()
    verify_probes(review,proof)
    with ReadLedger(OUT/STATE).transaction() as db:
        result=wait.stopped(db)
    assert proof['platform']==proof['algorithm']=='证据不足' and 'lease_review' not in review
    assert set(wait.POINTS.values())<=set(timeline(result,proof).values())
    for k in ('kind','original','slot','archive_sha256','trace','raw','seal','safety','source'):
        changed=dict(proof,**{k:'bad'})
        with pytest.raises(ValueError):
            verify_probes(dict(review,original_digest=digest(changed)),changed)
    for changed in (dict(review,probes=review['probes'][:1]),dict(review,trace='bad'),
                    dict(review,retry_slot=4245),dict(review,lease_review={})):
        with pytest.raises(ValueError):
            verify_probes(changed,proof)
    with pytest.raises(ValueError):
        timeline(result,dict(proof,wait_frames=dict(wait.POINTS,mismatch=41050)))


def test_only_one_new_retest_after_first_blockage():
    with ReadLedger(OUT/STATE).transaction() as old,expected(old,OUT) as db:
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert Ledger._repair_target(db,BATCH)==4245
        assert repairs(db,4245,[4245],[3683],EVIDENCE)==3682
        with pytest.raises(ValueError):
            repairs(db,3683,[4245],[3683],EVIDENCE)
        for table in ('slots','retests','formal_repairs','attempts'):
            sql='SELECT * FROM '+table
            a,b=set(old.execute(sql)),set(db.execute(sql))
            assert a<=b and len(b)-len(a)==int(table!='attempts')
        with pytest.raises(ValueError):
            wait.project(db)
        db.execute('UPDATE slots SET rep=5 WHERE slot=4245')
        with pytest.raises(ValueError):
            wait.slots(db,projected=True)
    after=schedule(OUT)
    ticket=read(OUT/'prepare')
    starts={e['slot']:e['token'] for e in events(OUT) if e['event']=='开始'}
    wait.check_queue(ticket,after,starts,513)
    for wrong in (dict(after,next=3683),dict(after,queue=after['queue'][:-1]),
                  dict(after,queue=[*after['queue'],4245]),dict(after,new_rechecks=[4245])):
        with pytest.raises(ValueError):
            wait.check_queue(ticket,wrong,starts,513)


def test_add_only_active_period_and_exact_supplement_after_original_stop():
    log=events(OUT)
    ticket=wait.inputs(OUT)
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    chain=chain[:1+next(i for i,r in enumerate(chain) if r['hash']==wait.HEAD)]
    with pytest.raises(ValueError):
        usage(log,ticket['used_ns'])
    used,proof=account(OUT,ticket,chain,log,closing=True)
    assert used==76315708968009==usage(log[:-4],ticket['used_ns'])+208452258898+9624381952
    assert proof['supplement_ns']==9624381952
    active=sum(e['ns'] for e in log if e['event']=='归档对账')-sum(e['ns'] for e in log if e['event']=='开始')
    assert active+ticket['used_ns']+proof['supplement_ns']==used
    receipt=read(OUT/'verified/seal-3682.json')
    pause=read(OUT/'pause-request.json')
    with pytest.raises(ValueError):
        wait.elapsed(log,receipt,dict(pause,ns=log[-1]['ns']),ticket['boot'])
    with pytest.raises(ValueError):
        wait.elapsed(log,receipt,pause,dict(id='wrong'))
    for wrong in (None,dict(receipt,end_ns=receipt['end_ns']-1),dict(receipt,head=ticket['budget'])):
        with pytest.raises(ValueError):
            reconcile_budget(chain,ticket,log,closing=True,supplement=wrong)
    changed=deepcopy(log)
    changed.pop(next(i for i,r in enumerate(changed) if r['event']=='派发预算'))
    with pytest.raises(ValueError):
        reconcile_budget(chain,ticket,changed,closing=True,supplement=receipt)


def test_only_a_separate_review_can_add_the_third_retest():
    out=ROOT/'runs'/tail.SOURCE
    report=read(EVIDENCE/'wait-count-4246.json')
    q=report['details']['waiting']
    tail.verify_counts(report,q,q['groups'])
    assert q['after_frame']['after_calls']==18 and q['calls']==1401 and q['stopped'][0]['calls']==1392
    proof=read(EVIDENCE/'position-4246.json')
    assessment=tail.verified()
    with ReadLedger(out/STATE).transaction() as old,expected(old,out) as db:
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        result=tail.stopped(old)
        assert Ledger._repair_target(db,BATCH)==4247
        assert repairs(db,4247,[4247],[3683],EVIDENCE)==4246
        assert list(map(tuple,db.execute('SELECT original,retry FROM formal_repairs WHERE retry>=4245 ORDER BY retry')))==[
            (3682,4245),(4245,4246),(4246,4247)]
        for table in ('slots','retests','formal_repairs','attempts'):
            sql='SELECT * FROM '+table
            a,b=set(old.execute(sql)),set(db.execute(sql))
            assert a<=b and len(b)-len(a)==int(table!='attempts')
        with pytest.raises(ValueError):
            tail.project(db)
        with pytest.raises(ValueError):
            wait.project(db)
        db.execute('DELETE FROM formal_repairs WHERE original=4245')
        with pytest.raises(ValueError):
            tail.slots(db,projected=True)
    assert proof['platform']==proof['algorithm']=='证据不足'
    assert set(tail.POINTS.values())<=set(timeline(result,proof).values())
    for changed in (dict(proof,kind=wait.KIND),dict(proof,slot=3682),dict(proof,trace=wait.TRACE),
                    dict(proof,raw='x'),dict(proof,wait_frames=wait.POINTS)):
        with pytest.raises(ValueError):
            verify_probes(dict(assessment,original_digest=digest(changed)),changed)
    with pytest.raises(ValueError):
        timeline(result,dict(proof,kind=wait.KIND))
    ticket=tail.inputs(out)
    log=events(out)
    starts={e['slot']:e['token'] for e in log if e['event']=='开始'}
    after=schedule(out)
    tail.check_queue(ticket,after,starts,515)
    for wrong in (dict(after,next=3683),dict(after,queue=after['queue'][:-1]),
                  dict(after,queue=[*after['queue'],4247]),dict(after,new_rechecks=[4247])):
        with pytest.raises(ValueError):
            tail.check_queue(ticket,wrong,starts,515)


def test_prior_braking_and_terminal_supplement_counted_just_once():
    out=ROOT/'runs'/tail.SOURCE
    ticket=tail.inputs(out)
    log=events(out)
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    chain=chain[:1+next(i for i,r in enumerate(chain) if r['hash']==tail.HEAD)]
    with pytest.raises(ValueError):
        usage(log,ticket['used_ns'])
    used,proof=account(out,ticket,chain,log,closing=True)
    assert used==76795010026274==usage(log[:-4],ticket['used_ns'])+247318593467+9671151973
    first,second=[v['ns'] for v in log if v['event']=='开始']
    stopped,=[v['ns'] for v in log if v['event']=='拒控留档']
    assert ticket['used_ns']+(stopped-first)+(log[-2]['ns']-second)+proof['supplement_ns']==used
    receipt=read(out/'verified/seal-4246.json')
    for wrong in (None,dict(receipt,end_ns=receipt['end_ns']-1),dict(receipt,head=ticket['budget'])):
        with pytest.raises(ValueError):
            reconcile_budget(chain,ticket,log,closing=True,supplement=wrong)
    with pytest.raises(ValueError):
        tail.elapsed(log,dict(receipt,end_ns=receipt['end_ns']+1),read(out/'pause-request.json'),ticket['boot'])
