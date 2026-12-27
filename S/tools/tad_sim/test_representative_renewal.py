"""原始和诊断停派的只读原件与内存反例。"""
from copy import deepcopy

import pytest

from campaign import Ledger
from formal import BATCH
from formal_archive import ReadLedger
from probes.formal_delivery import verify_probes
from probes.representative_run import account,schedule,verify_review_order
from probes.representative_verify import repairs
from representative import EVIDENCE,ROOT,read
from representative_budget import STATE,history,reconcile_budget
from representative_guard import events,usage
from representative_renewal import (NARROW,FOLLOW,FOLLOW_DIAGNOSTIC,CUT_IN,CUT_IN_RETRY,DOCK,
                                    DOCK_PERMIT,verify_dock,dock_slots,verify_dock_permit,dock_permit_slots,
                                    verify_diagnostic_gaps,verify_cut_in,verify_cut_in_retry,cut_in_links)
from representative_motion_recovery import expected


@pytest.fixture(params=[NARROW,FOLLOW,FOLLOW_DIAGNOSTIC,CUT_IN,CUT_IN_RETRY,DOCK,DOCK_PERMIT],
                ids=['narrow','follow','follow_diagnostic','cut_in','cut_in_retry','dock','permit'])
def fault(request):
    return request.param


def test_lease_priority_unique_and_no_history_rewrite(fault):
    OUT=ROOT/'runs'/fault.SOURCE
    target,first,second={1562:(4156,1563,1564),1837:(4165,1838,1839),4171:(4173,1891,1892),
                         2740:(4182,2741,2742),4184:(4185,2742,2812),3501:(4227,3517,3518),
                         3518:(4228,3519,3661)}[fault.slot]
    with ReadLedger(OUT/STATE).transaction() as prior,expected(prior,OUT) as db:
        assert fault.stopped(db)==fault.stopped(prior)
        with pytest.raises(ValueError):
            fault.project(prior)
        assert Ledger._repair_target(db,BATCH)==target
        assert repairs(db,target,[target,first,second],[],EVIDENCE,OUT)==fault.slot
        with pytest.raises(ValueError):
            repairs(db,first,[first,second,target],[],EVIDENCE,OUT)
        with pytest.raises(ValueError):
            fault.project(db)
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        for table in ('attempts','slots','formal_repairs','retests'):
            q=f'SELECT * FROM {table} ORDER BY rowid'
            before=prior.execute(q).fetchall()
            after=db.execute(q).fetchall()
            assert set(before)<=set(after) and len(after)==len(before)+int(table!='attempts')
    data=schedule(OUT)
    assert data['queue'][:3]==[target,first,second] and data['queue'].count(target)==1
    assert fault.slot not in data['queue'] and data['next']==data['full_plan_next']==target


def test_lease_terminal_recovered_and_all_evidence_required(fault):
    OUT=ROOT/'runs'/fault.SOURCE
    review=fault.verified()
    proof=read(OUT/f'verified/position-{fault.slot}.json')
    assert not proof['renewal_only']
    verify_probes(review,proof)
    for key,value in [('terminal_recovered',False),('intervals',[]),('grants',1800)]:
        changed=deepcopy(review)
        changed['lease_review']['review'][key]=value
        with pytest.raises(ValueError):
            verify_probes(changed,proof)
    for bad in (dict(review,probes=review['probes'][:1]),dict(review,original='other'),
                dict(review,retry_slot=fault.retry),dict(review,lease_review=None)):
        with pytest.raises(ValueError):
            verify_probes(bad,proof)
    for key in ('original','source','control_rejections','result_sha256','renewal_only'):
        with pytest.raises(ValueError):
            verify_probes(review,dict(proof,**{key:'wrong'}))


def test_closed_budget_no_synthetic_resume(fault):
    OUT=ROOT/'runs'/fault.SOURCE
    log=events(OUT)
    ticket=fault.inputs(OUT)
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    chain=chain[:1+next(i for i,item in enumerate(chain) if item['hash']==fault.HEAD)]
    used,recovery=account(OUT,ticket,chain,log,closing=True)
    total,earlier,incident={1562:(34515012489894,1262449408716,46732666262),
                            1837:(44930382305496,291735364447,10724073071),
                            4171:(46045238327863,493671713999,10574460045),
                            2740:(53821278929633,7526464177850,26369445043),
                            4184:(54659084066582,607448664915,26863799380),
                            3501:(70096027059117,0,18274853675),
                            3518:(72368027444652,2058104511433,13288230901)}[fault.slot]
    assert used==total and used-ticket['used_ns']==earlier+recovery['active_ns']
    assert recovery['incident_ns']==incident and recovery['terminal_recovered'] is True
    with pytest.raises(ValueError):
        usage(log,ticket['used_ns'])
    with pytest.raises(ValueError):
        verify_review_order(OUT,ticket,log,EVIDENCE)
    held=next(i for i,v in enumerate(log) if v['event']==('写盘超限待复核' if fault==NARROW else '派发预算'))
    for bad in (log[:-1],log+[dict(log[-1],event='本段结束')],log[:-4]+log[-3:],
                log[:held]+log[held+2:],log[:-3]+[log[-2],log[-3],log[-1]]):
        with pytest.raises(ValueError):
            account(OUT,ticket,chain,bad,closing=True)
        with pytest.raises(ValueError):
            reconcile_budget(chain,ticket,bad,closing=True)


def test_dock_original_and_all_seven_diagnostics_are_retained():
    out=ROOT/'runs'/DOCK.SOURCE
    data=schedule(out)
    assert data['stage_index']==2 and data['queue']==[4227,*read(out/'prepare')['queue'][1:],*range(4220,4227)]
    assert len(data['available_originals'])==len(data['pending_originals'])==45
    with ReadLedger(out/STATE).transaction() as prior,expected(prior,out) as db:
        cid=db.execute('SELECT cid FROM slots WHERE slot=3501').fetchone()[0]
        dock_slots(prior,cid,projected=False)
        dock_slots(db,cid,projected=True)
        for mutation in ('UPDATE retests SET original=3499 WHERE slot=4227',
                         'DELETE FROM slots WHERE slot=4226',
                         'UPDATE slots SET result=NULL WHERE slot=3499'):
            db.execute('SAVEPOINT changed')
            db.execute(mutation)
            with pytest.raises(ValueError):
                dock_slots(db,cid,projected=True)
            db.execute('ROLLBACK TO changed')
            db.execute('RELEASE changed')


@pytest.mark.parametrize('change',['inactive','one','moving','stale','grant','misordered'])
def test_dock_movements_have_two_independent_receipts(change):
    record=read(EVIDENCE/'repair-3501.json')
    proof=read(ROOT/'runs'/DOCK.SOURCE/'verified/position-3501.json')
    verify_dock(record,proof)
    actual=record['lease_review']['review']
    if change=='inactive':
        actual['intervals'][0]['grants'][1]['enabled']=False
    elif change=='one':
        actual['intervals'].pop()
    elif change=='moving':
        proof['control_rejections'][0]['ms']=86700
    elif change=='stale':
        record['applied_controls']['intervals'][0]['first_drive']['status']['reason']='stale_state'
    elif change=='grant':
        record['grant_gaps']['gaps'][1]['elapsed_ns']+=1
    else:
        record['applied_controls']['intervals'].reverse()
    with pytest.raises(ValueError):
        verify_dock(record,proof)


def test_last_dock_original_pending_and_previous_chain_preserved():
    out=ROOT/'runs'/DOCK_PERMIT.SOURCE
    data=schedule(out)
    assert data['stage_index']==2 and data['queue']==[4228,*read(out/'prepare')['queue'][3:-7]]
    assert len(data['available_originals'])==len(data['pending_originals'])==43
    with ReadLedger(out/STATE).transaction() as prior,expected(prior,out) as db:
        cid=db.execute('SELECT cid FROM slots WHERE slot=3518').fetchone()[0]
        dock_permit_slots(prior,cid,projected=False)
        dock_permit_slots(db,cid,projected=True)
        for change in ('UPDATE retests SET original=3501 WHERE slot=4228',
                       'UPDATE retests SET original=3518 WHERE slot=4227',
                       'UPDATE slots SET result=NULL WHERE slot=4227',
                       'UPDATE slots SET result=NULL WHERE slot=4224',
                       'DELETE FROM slots WHERE slot=3519'):
            db.execute('SAVEPOINT changed')
            db.execute(change)
            with pytest.raises(ValueError):
                dock_permit_slots(db,cid,projected=True)
            db.execute('ROLLBACK TO changed')
            db.execute('RELEASE changed')


@pytest.mark.parametrize('change',['drive','count','origin','end','hash','brake','none','miss'])
def test_last_dock_grants_end_with_accepted_braking(change):
    record=read(EVIDENCE/'repair-3518.json')
    proof=read(ROOT/'runs'/DOCK_PERMIT.SOURCE/'verified/position-3518.json')
    verify_dock_permit(record,proof)
    one,two=record['applied_controls']['intervals']
    if change=='drive':
        two['first_drive']=one['first_drive']
    elif change=='none':
        record.pop('terminal_hold')
    elif change=='miss':
        proof['control_rejections'].pop()
    else:
        field={'count':'count','origin':'start','end':'end','hash':'digest','brake':'all_accepted_brake'}[change]
        record['terminal_hold'][field]=False
    with pytest.raises(ValueError):
        verify_dock_permit(record,proof)


@pytest.mark.parametrize('change',['unrecorded','double','wrong_head','attempt','slot','time','stop','parent','count'])
def test_210th_forecast_is_separate_and_bound(change):
    case=CUT_IN_RETRY
    out=ROOT/'runs'/case.SOURCE
    ticket=read(out/'prepare')
    log=events(out)
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    chain=chain[:1+next(i for i,v in enumerate(chain) if v['hash']==case.HEAD)]
    assert not any(e['event']=='容量预测' for e in log)
    reconcile_budget(chain,ticket,log,closing=True)
    if change=='unrecorded':
        chain.pop()
    elif change=='double':
        chain.append(chain[-1])
    elif change=='wrong_head':
        chain[-1]['hash']='other'
    elif change=='attempt':
        log.insert(-1,dict(event='容量预测',head=case.HEAD,completed=210))
    else:
        k,v={'slot':('slot',2741),'time':('used_ns',case.previous_ns),'stop':('stop','收到暂停'),
             'parent':('previous',chain[-3]['hash']),'count':('completed',209)}[change]
        chain[-1]['data'][k]=v
    with pytest.raises(ValueError):
        reconcile_budget(chain,ticket,log,closing=True)


@pytest.mark.parametrize('change',['static','start','before','drive','missing','moving','same_cid'])
def test_cut_in_retest_is_not_a_fresh_original(change):
    out=ROOT/'runs'/CUT_IN_RETRY.SOURCE
    record=read(EVIDENCE/'repair-4184.json')
    proof=read(out/'verified/position-4184.json')
    verify_cut_in_retry(record,proof)
    if change=='same_cid':
        with ReadLedger(out/STATE).transaction() as old,expected(old,out) as db:
            cid=db.execute('SELECT cid FROM slots WHERE slot=4184').fetchone()[0]
            cut_in_links(db,cid,projected=True)
            db.execute('UPDATE retests SET original=2740 WHERE slot=4185')
            with pytest.raises(ValueError):
                cut_in_links(db,cid,projected=True)
        return
    if change=='static':
        record['lease_review']['review']['intervals'][0]['frames'][2]['speed']=.15
    if change=='start':
        record['grant_gaps']['gaps'][0]['before']['enabled']=True
    if change=='before':
        record['grant_gaps']['gaps'][1]['elapsed_ns']-=1
    if change=='drive':
        record['applied_controls']['intervals'][0]['first_drive']['grant']-=1
    if change=='missing':
        record['applied_controls']['missing'].pop()
    if change=='moving':
        proof['control_rejections'].pop()
    with pytest.raises(ValueError):
        verify_cut_in_retry(record,proof)


def test_cross_case_substitution_denied(fault):
    other=FOLLOW if fault==NARROW else NARROW
    out=ROOT/'runs'/fault.SOURCE
    with pytest.raises(ValueError):
        other.inputs(out)
    proof=read(out/f'verified/position-{fault.slot}.json')
    with pytest.raises(ValueError):
        verify_probes(other.verified(),proof)
    with pytest.raises(ValueError):
        other.verify_review(fault.verified(),proof)


def test_diagnostic_retest_precedes_bound_seventh_attempt_and_preserves_older_link():
    from formal import approved
    from representative_guard import pending,allowed
    out=ROOT/'runs'/FOLLOW_DIAGNOSTIC.SOURCE
    state=out/STATE
    scope=allowed(*approved(state)[:2],stage=1)
    with ReadLedger(state).transaction() as prior,expected(prior,out) as db:
        assert [row['slot'] for row in pending(db,scope)]==[4173,4172]
        assert [row['slot'] for row in pending(db,scope,bound_only=False)]==[4173,*read(out/'prepare')['pending_originals'],4172]
        assert prior.execute("SELECT count(*) FROM slots WHERE kind='original'").fetchone()[0]==4026
        links=db.execute("""SELECT f.original,f.retry,s.kind,s.rep FROM formal_repairs f JOIN slots s
                         ON s.slot=f.retry WHERE f.original IN (1837,4171) ORDER BY f.original""")
        assert list(map(tuple,links))==[(1837,4165,'retest',1),(4171,4173,'retest',2)]
        original=db.execute("SELECT result FROM slots WHERE slot=4171").fetchone()[0]
        assert original==prior.execute("SELECT result FROM slots WHERE slot=4171").fetchone()[0]
        db.execute("UPDATE slots SET result=? WHERE slot=4172",(original,))
        with pytest.raises(ValueError,match='七次诊断'):
            FOLLOW_DIAGNOSTIC.stopped(db)


@pytest.mark.parametrize('which',['startup','missing','other','moving','recovery','grant'])
def test_diagnostic_grants_not_interchangeable(which):
    record=read(EVIDENCE/'repair-4171.json')
    span,=record['lease_review']['review']['intervals']
    verify_diagnostic_gaps(record,span)
    if which=='startup':
        record['grant_gaps']['gaps'][0]['steps'][0]['speed']=0.001
    if which=='missing':
        del record['grant_gaps']
    if which=='other':
        record['lease_review']=read(EVIDENCE/'lease-review-1837.json')
    if which=='moving':
        span['frames'][1]['speed']=.051
    if which=='recovery':
        span['frames'].pop()
    if which=='grant':
        span['grants'][2]['enabled']=False
    with pytest.raises(ValueError):
        verify_diagnostic_gaps(record,span)


@pytest.mark.parametrize('field',['missing','status','stop','second','grant','drive','gaps','earlier'])
def test_cut_in_preserves_both_intervals_and_unseen_tracker(field):
    record=read(EVIDENCE/'repair-2740.json')
    proof=read(ROOT/'runs'/CUT_IN.SOURCE/'verified/position-2740.json')
    verify_cut_in(record,proof)
    applied=record['applied_controls']
    first,last=applied['intervals']
    assert first['steps'][-2]['speed']>0 and first['steps'][-1]['speed']==0
    assert last['first_drive']['summary']=='no_task_lease' and last['first_drive']['status']['at']==68800
    if field=='missing':applied['missing'].pop()
    if field=='status':first['steps'][-1]['status']={'reason':'tracking'}
    if field=='stop':first['steps'][-2]['speed']=0
    if field=='second':applied['intervals'].pop()
    if field=='grant':last['first_drive']['grant']+=1
    if field=='drive':last['first_drive']['status']['reason']='no_task_lease'
    if field=='gaps':record['grant_gaps']['gaps'].reverse()
    if field=='earlier':record['lease_review']['review']['intervals'][0]['before']['ms']-=50
    with pytest.raises(ValueError):
        verify_cut_in(record,proof)


def test_cut_in_long_copy_identity():
    from dataclasses import replace
    assert list(CUT_IN.STARTS)[-1]==2740 and len(CUT_IN.STARTS)==44
    with pytest.raises(ValueError):
        replace(CUT_IN,starts='0'*64).inputs(ROOT/'runs'/CUT_IN.SOURCE)
