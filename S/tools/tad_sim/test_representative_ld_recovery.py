"""4238 仅验证原停派这一笔。禁止替换原件、放宽时钟或重复创建诊断。"""
from copy import deepcopy

import pytest

from campaign import Ledger
from formal import BATCH,digest
from formal_archive import ReadLedger
from probes.formal_audit import timeline
from probes.formal_delivery import verify_probes
from probes.formal_ld_check import reconcile
from probes.representative_run import account,schedule
from probes.representative_verify import repairs
from representative import ROOT,EVIDENCE,read
from representative_budget import STATE,history,reconcile_budget
from representative_guard import events,usage
import representative_ld_recovery as ld
from representative_motion_recovery import expected


OUT=ROOT/'runs'/ld.SOURCE


def test_clock_conflict_is_still_rejected_and_not_a_lease_or_a_success():
    proof=read(EVIDENCE/'position-4238.json')
    report=read(EVIDENCE/'ld-clock-4238.json')
    bad,=report['rejected']
    with pytest.raises(ValueError,match='LD 输入时钟或顺序'):
        reconcile(bad['sample'],[],bad['log'],[],bad['frame_ms'])
    assert bad['sample']['sample_ms']-bad['sample']['received_ms']==50
    assert report['strict_matches']==382 and report['with_ids']==66
    review=ld.verified()
    verify_probes(review,proof)
    with ReadLedger(OUT/STATE).transaction() as db:
        result=ld.stopped(db)
    assert proof['platform']==proof['algorithm']=='证据不足' and 'lease_review' not in review
    assert set(ld.POINTS.values())<=set(timeline(result,proof).values())
    for k in ('kind','original','slot','archive_sha256','trace','raw','seal','safety','source'):
        changed=dict(proof,**{k:'bad'})
        with pytest.raises(ValueError):
            verify_probes(dict(review,original_digest=digest(changed)),changed)
    for changed in (dict(review,probes=review['probes'][:1]),dict(review,trace='bad'),
                    dict(review,retry_slot=4244),dict(review,lease_review={})):
        with pytest.raises(ValueError):
            verify_probes(changed,proof)
    with pytest.raises(ValueError):
        timeline(result,dict(proof,clock_frames=dict(ld.POINTS,inferred=72200)))


def test_only_one_new_retest_after_third_diagnostic():
    with ReadLedger(OUT/STATE).transaction() as old,expected(old,OUT) as db:
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert Ledger._repair_target(db,BATCH)==4244
        assert repairs(db,4244,[4239,4240,4241,4242,4244],[3682],EVIDENCE)==4238
        with pytest.raises(ValueError):
            repairs(db,4239,[4239,4240,4241,4242,4244],[3682],EVIDENCE)
        for table in ('slots','retests','formal_repairs','attempts'):
            sql='SELECT * FROM '+table
            a,b=set(old.execute(sql)),set(db.execute(sql))
            assert a<=b and len(b)-len(a)==int(table!='attempts')
        with pytest.raises(ValueError):
            ld.project(db)
        db.execute('UPDATE slots SET rep=5 WHERE slot=4244')
        with pytest.raises(ValueError):
            ld.slots(db,projected=True)
    after=schedule(OUT)
    ticket=read(OUT/'prepare')
    starts={e['slot']:e['token'] for e in events(OUT) if e['event']=='开始'}
    ld.check_queue(ticket,after,starts,507)
    for wrong in (dict(after,next=4239),dict(after,queue=after['queue'][:-1]),
                  dict(after,queue=[*after['queue'],4244]),dict(after,new_rechecks=[4244])):
        with pytest.raises(ValueError):
            ld.check_queue(ticket,wrong,starts,507)


def test_add_only_active_period_and_exact_supplement_after_prior_rejection():
    log=events(OUT)
    ticket=ld.inputs(OUT)
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    chain=chain[:1+next(i for i,r in enumerate(chain) if r['hash']==ld.HEAD)]
    with pytest.raises(ValueError):
        usage(log,ticket['used_ns'])
    used,proof=account(OUT,ticket,chain,log,closing=True)
    assert used==75470788880863==usage(log[:-4],ticket['used_ns'])+125989388515+4897834150
    assert proof['supplement_ns']==4897834150
    active=sum(e['ns'] for e in log if e['event']=='归档对账')-sum(e['ns'] for e in log if e['event']=='开始')
    assert active+ticket['used_ns']+10318661770+proof['supplement_ns']==used
    receipt=read(OUT/'verified/seal-4238.json')
    pause=read(OUT/'pause-request.json')
    with pytest.raises(ValueError):
        ld.elapsed(log,receipt,dict(pause,ns=log[-1]['ns']),ticket['boot'])
    with pytest.raises(ValueError):
        ld.elapsed(log,receipt,pause,dict(id='wrong'))
    for wrong in (None,dict(receipt,end_ns=receipt['end_ns']-1),dict(receipt,head=ticket['budget'])):
        with pytest.raises(ValueError):
            reconcile_budget(chain,ticket,log,closing=True,supplement=wrong)
    changed=deepcopy(log)
    changed.pop(next(i for i,r in enumerate(changed) if r['event']=='容量预测'))
    with pytest.raises(ValueError):
        reconcile_budget(chain,ticket,changed,closing=True,supplement=receipt)
