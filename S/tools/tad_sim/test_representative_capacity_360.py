"""第 360 次延后预测。仅使用临时预算链、合成事件与内存中的归档样本。"""
from copy import copy, deepcopy
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from formal import APPROVAL, BATCH, GIB, digest
import representative_budget as budget
import representative_capacity_recovery as recovery
import representative_guard as guard
import representative_wait_recovery as waits


def forecast(allocated,count):
    size=400*budget.MIB
    pilot=[dict(category=cat,bytes_before=size,bytes_after=size,source_bytes=size)
           for stage in budget.STAGES for cat in stage for _ in range(3)]
    selected={n:'S08' if n<206 else 'S09' for n in range(311)}
    kinds=['original']*206+['retest']*47+['diagnostic']*107
    samples=[dict(slot=n,kind=k,category='S08',size=size,source=size) for n,k in enumerate(kinds[:count])]
    return budget.predict(pilot,[size]*36,samples,selected,{'diagnostic':365-count},allocated,GIB,False,stage=2)


@pytest.fixture
def case(tmp_path,monkeypatch):
    fault=copy(waits.TERMINAL)
    root=tmp_path.resolve()/'S'
    out=root/'runs'/fault.SOURCE
    (out/'verified').mkdir(parents=True)
    evidence=tmp_path.resolve()/'evidence'
    evidence.mkdir()
    path=root/'runs/Q28-R1-budget.jsonl'
    proof=evidence/recovery.FILE_360
    monkeypatch.setattr(recovery,'ROOT',root)
    monkeypatch.setattr(recovery,'EVIDENCE',evidence)
    monkeypatch.setitem(waits.CASES,fault.SOURCE,fault)
    allocated=dict(zip(budget.CLASSES,[n*GIB for n in (95,35,12,10,1,1)]))
    prior=dict(source=fault.PREVIOUS,point='收尾',used_ns=fault.BEFORE_NS,completed=359,
               bytes=sum(allocated.values()),allocated=allocated)
    old=budget.append(path,prior,budget.CHECKPOINT)
    grant=dict(batch=BATCH,stage_index=2,total_hours=28,selection='选样',scope_digest=digest(['本段']),
               blocked_digest=digest(['未接入']),anchor=dict(source=fault.PREVIOUS,budget=old,used_ns=fault.BEFORE_NS))
    for module in (recovery,budget,guard):
        monkeypatch.setattr(module,'TIME_APPROVAL',digest(grant))
    anchor=dict(prior,point='副本前',time_limit_ns=28*guard.HOUR_NS,time_approval=digest(grant))
    before=budget.append(path,anchor,old)
    ticket=dict(out=fault.SOURCE,source=fault.PREVIOUS,budget=before,checkpoint='前断点',budget_format=2,
                stage_index=2,selection='选样',scope=['本段'],blocked=['未接入'],time_extension=grant,
                approval=APPROVAL,preview_only=False,boot={'id':'boot'},used_ns=fault.BEFORE_NS,
                pause_after=1,next=4259,full_plan_next=4259,queue=[3823,4259,4260])
    dispatch=dict(anchor,point='派发前',source=fault.SOURCE,slot=4259,stop=None,forecast=forecast(allocated,359))
    fault.HEAD=budget.append(path,dispatch,before)
    end=1000+fault.ACTIVE_NS
    log=[dict(event='派发预算',slot=4259,completed=359,head=fault.HEAD),dict(event='发车写盘检查'),
         dict(event='开始',slot=4259,ns=1000,token=fault.TOKEN),
         dict(event='回读',slot=4259,ns=end-1,token=fault.TOKEN,platform='证据不足',algorithm='证据不足',audit='verified'),
         dict(event='归档对账',ns=end,result=dict(completed=1,warning=fault.WARNING)),
         dict(event='异常',ns=end+2,wall=100.,error=fault.WARNING)]
    (out/'progress.jsonl').write_text(''.join(json.dumps(m)+'\n' for m in log))
    fault.TICKET=digest(ticket)
    fault.LOG=digest(log)
    for key in ('TICKET','LOG','HEAD'):
        monkeypatch.setattr(recovery,key+'_360',getattr(fault,key))
    fault.EXTRA_NS=10**9
    fault.CAPACITY_HEAD=fault.CAPACITY_PROOF=None
    fault.verified=Mock()
    begin=dict(ns=end+10**12,wall=1100.,raw=fault.RAW,token=fault.TOKEN,boot='boot')
    seal=dict(head=fault.HEAD,begin=begin,inputs=fault.INPUTS,end_ns=begin['ns']+fault.EXTRA_NS,wall=1101.)
    fault.SEAL=digest(seal)
    (out/'verified/seal-4259.json').write_text(json.dumps(seal))
    (out/'verified/seal-start-4259.json').write_text(json.dumps(begin))
    (out/'pause-request.json').write_text(json.dumps(dict(ns=end+1)))
    total=fault.BEFORE_NS+fault.ACTIVE_NS+fault.EXTRA_NS
    allocated=dict(allocated,diagnostic=36*GIB)
    pred=forecast(allocated,360)
    data=dict(dispatch,point='每十次',completed=360,used_ns=total,bytes=sum(allocated.values()),allocated=allocated,
              remaining_bytes=budget.LIMIT-sum(allocated.values()),required_bytes=pred['peak_increment'],
              free_bytes=100*GIB,shortage_bytes=0,disk_shortage_bytes=0,forecast=pred)
    capacity=SimpleNamespace(root=root,out=out,source=out,evidence=evidence,path=path,ticket=ticket,last=fault.HEAD,
                             previous=budget.history(path,True)[-1]['data'],check=Mock(return_value=data))
    return SimpleNamespace(fault=fault,out=out,path=path,proof=proof,ticket=ticket,log=log,seal=seal,
                           total=total,data=data,cap=capacity,original=path.read_bytes())


def recover(c):
    return recovery.recover_360(c.cap,c.ticket,c.fault)


def pin(c):
    c.fault.CAPACITY_HEAD,c.fault.CAPACITY_PROOF=recover(c)


def reconcile(c,closing=True):
    budget.reconcile_budget(budget.history(c.path,True),c.ticket,c.log,closing=closing,supplement=c.seal)


def test_single_append_reentry_and_following_segment(case):
    c=case
    assert c.ticket['queue'][0]!=c.ticket['next']
    original=recovery.verified_dispatch_360(c.cap,c.ticket,c.fault)
    assert original['completed']==359 and c.data['forecast']['warning'] is True
    pin(c)
    assert c.path.read_bytes().startswith(c.original)
    assert recovery.verified_dispatch_360(c.cap,c.ticket,c.fault)==original
    proof=json.loads(c.proof.read_text())
    assert proof['used_ns']==83064553991522+10**9==c.total
    assert proof['terminal_ns']==c.log[-2]['ns'] and proof['original_head']==c.fault.HEAD
    assert proof['record']==budget.history(c.path,True)[-1]
    assert recover(c)==(c.fault.CAPACITY_HEAD,digest(proof))
    c.cap.check.assert_called_once_with('每十次',c.total,4259,save=False)
    assert len(budget.history(c.path,True))==4
    reconcile(c)
    end=budget.append(c.path,dict(c.data,point='收尾',slot=4267,stop='停派'),c.cap.last)
    budget.append(c.path,dict(c.data,point='副本前'),end)
    reconcile(c,closing=False)
    with pytest.raises(ValueError):
        recover(c)


def test_append_without_external_pin_cannot_repeat_or_close(case):
    c=case
    with pytest.raises(ValueError,match='事后预测'):
        reconcile(c)
    recover(c)
    committed=c.path.read_bytes()
    with pytest.raises(ValueError,match='独立凭证'):
        recover(c)
    with pytest.raises(ValueError,match='独立凭证'):
        reconcile(c)
    assert c.path.read_bytes()==committed


def test_failed_proof_write_never_recreates_or_appends_again(case,monkeypatch):
    c=case
    with monkeypatch.context() as patch:
        patch.setattr(recovery.json,'dump',Mock(side_effect=OSError('无空间')))
        with pytest.raises(OSError,match='无空间'):
            recover(c)
    committed=c.path.read_bytes()
    chain=budget.history(c.path,True)
    assert len(chain)==4 and c.proof.read_bytes()==b''
    c.cap.last,c.cap.previous=chain[-1]['hash'],chain[-1]['data']
    with pytest.raises(ValueError,match='独立凭证'):
        recover(c)
    assert c.path.read_bytes()==committed and c.proof.read_bytes()==b''


def test_actual_seal_time_reaching_limit_blocks_append(case):
    c=case
    limit=28*guard.HOUR_NS
    c.fault.EXTRA_NS=limit-c.fault.BEFORE_NS-c.fault.ACTIVE_NS
    begin=c.seal['begin']
    c.seal.update(end_ns=begin['ns']+c.fault.EXTRA_NS,wall=begin['wall']+c.fault.EXTRA_NS/10**9)
    c.fault.SEAL=digest(c.seal)
    (c.out/'verified/seal-4259.json').write_text(json.dumps(c.seal))
    c.data['used_ns']=limit
    with pytest.raises(ValueError,match='时间、空间门槛'):
        recover(c)
    c.cap.check.assert_called_once_with('每十次',limit,4259,save=False)
    assert c.path.read_bytes()==c.original and not c.proof.exists()


@pytest.mark.parametrize('problem',['missing','modified','hardlink','wrong_pin','lost_both','lost_row'])
def test_broken_proof_or_truncation_stops_reentry(case,problem):
    c=case
    pin(c)
    if problem in ('missing','lost_both'):
        c.proof.unlink()
    if problem in ('lost_both','lost_row'):
        c.path.write_bytes(c.original)
        c.cap.last=c.fault.HEAD
        c.cap.previous=budget.history(c.path,True)[-1]['data']
    if problem=='modified':
        c.proof.write_text('{}')
    if problem=='hardlink':
        (c.proof.parent/'alias').hardlink_to(c.proof)
    if problem=='wrong_pin':
        c.fault.CAPACITY_HEAD=c.fault.HEAD
    before=c.path.read_bytes()
    with pytest.raises(ValueError):
        recover(c)
    with pytest.raises(ValueError):
        reconcile(c)
    assert before==c.path.read_bytes()


@pytest.mark.parametrize('problem',['slot','proof','pending','clock','pause','raw','time','scope','summary','start'])
def test_wrong_identity_or_receipts_never_append(case,problem):
    c=case
    if problem=='slot':
        c.ticket['full_plan_next']=3823
    elif problem=='proof':
        c.proof.symlink_to('missing')
    elif problem=='pending':
        c.fault.verified.side_effect=ValueError('独立核验未完成')
    elif problem=='clock':
        c.fault.EXTRA_NS+=1
    elif problem=='pause':
        (c.out/'pause-request.json').write_text('{"ns":0}')
    elif problem=='raw':
        c.fault.RAW='other'
    elif problem=='time':
        c.ticket['time_extension']['total_hours']=29
    elif problem=='scope':
        c.ticket['blocked']=[]
    elif problem=='summary':
        (c.out/'summary.json').write_text('{}')
    elif problem=='start':
        (c.out/'verified/seal-start-4259.json').write_text('{}')
    with pytest.raises(ValueError):
        recover(c)
    assert c.path.read_bytes()==c.original and not c.proof.exists()
    c.cap.check.assert_not_called()


@pytest.mark.parametrize('problem',['count','classification','category','duration','time_limit','warning',
                                    'high_water','free','peak','cap','stop'])
def test_bad_forecast_never_commits(case,problem):
    c=case
    d=c.data
    f=d['forecast']
    if problem=='count':
        d['completed']=359
    elif problem=='classification':
        f['reference'].update(diagnostic=162,retest=73)
    elif problem=='category':
        f['by_category']['S08']['archived']-=1
        f['by_category']['S09']['archived']+=1
    elif problem=='duration':
        d['used_ns']+=10**12
    elif problem=='time_limit':
        d['time_limit_ns']=29*guard.HOUR_NS
    elif problem=='warning':
        f['warning']=False
    elif problem=='high_water':
        d['allocated'].update(original=94*GIB,copies=11*GIB)
    elif problem=='free':
        d['free_bytes']=50*GIB+d['required_bytes']-1
    elif problem=='peak':
        d['required_bytes']-=1
    elif problem=='cap':
        extra=budget.LIMIT-d['bytes']-d['required_bytes']+1
        d['bytes']+=extra
        d['allocated']['copies']+=extra
        d['remaining_bytes']-=extra
    elif problem=='stop':
        d['stop']='停派'
    with pytest.raises(ValueError):
        recover(c)
    assert c.path.read_bytes()==c.original and not c.proof.exists()


def test_next_row_arrives_during_inventory(case):
    c=case
    def drift(*args,**kwargs):
        budget.append(c.path,deepcopy(c.data),c.fault.HEAD)
        return c.data
    c.cap.check.side_effect=drift
    with pytest.raises(ValueError,match='预算末行已变化'):
        recover(c)
    assert len(budget.history(c.path,True))==4 and not c.proof.exists()


@pytest.mark.parametrize('change',[dict(slot=4259),dict(completed=361),dict(used_ns=83065553991523)])
def test_wrong_close_not_accepted(case,change):
    c=case
    pin(c)
    row=dict(c.data,point='收尾',slot=4267,stop='原判保留')
    row.update(change)
    budget.append(c.path,row,c.cap.last)
    with pytest.raises(ValueError,match='收尾'):
        reconcile(c,closing=False)
