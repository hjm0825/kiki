"""异步录制多段租约中断须逐段复核，未完整恢复不得补测。"""
from copy import deepcopy
import json

import pytest

from campaign import Ledger
from formal import BATCH,digest
import formal_lease as review


def frame(i,seq,*,stopped=False):
    accepted=bool(seq)
    lease=dict(sim_ms=50,wall_ms=25 if accepted else 538,
               confirming_renewal=False,wall_only_expired=not accepted)
    return dict(sim_ms=i*50,speed=0. if stopped else .5,collision=False,
                outputs=dict(applied_task='t/1'),control=dict(accepted=accepted,sequence=seq,
                reason='accepted' if accepted else 'control_not_allowed',lease_age=lease,
                brake=int(not accepted),throttle=0.,steer=0.))


def sequence():
    frames=[frame(0,0,stopped=True),frame(1,20),frame(2,0),frame(3,0,stopped=True),
            frame(4,23),frame(5,0),frame(6,24)]
    frames[3]['control']['lease_age'].update(wall_ms=10,wall_only_expired=False,confirming_renewal=True)
    bad=[dict(ms=n*50,speed=.5,applied_task='t/1',command=deepcopy(frames[n]['control'])) for n in (2,5)]
    return frames,bad


def test_motion_rejection_can_continue_while_stopped():
    frames,bad=sequence()
    report=review.intervals(frames,'t',bad)
    assert report['frames']==7 and report['rejected_in_motion']==2
    assert [(r['first'],r['last'],r['before']['sequence'],r['after']['sequence'])
            for r in report['intervals']]==[(100,150,20,23),(250,250,23,24)]


@pytest.mark.parametrize('fault',['gap','wrong_task','collision','brake','sim','wall','false_renewal','reverse',
                                  'missing','hidden','halt','speed','stopped_reason','wrong_source'])
def test_every_rejection_requires_exact_evidence(fault):
    frames,bad=sequence()
    if fault=='gap': frames[3]['sim_ms']+=50
    if fault=='wrong_task': frames[4]['outputs']['applied_task']='t/2'
    if fault=='collision': frames[3]['collision']=True
    if fault=='brake': frames[3]['control']['brake']=.99
    if fault=='sim': frames[3]['control']['lease_age']['sim_ms']=501
    if fault=='wall': frames[2]['control']['lease_age']['wall_ms']=500
    if fault=='false_renewal': frames[3]['control']['lease_age']['confirming_renewal']=False
    if fault=='reverse': frames[4]['control']['sequence']=20
    if fault=='missing': frames.pop()
    if fault=='hidden': bad.pop()
    if fault=='halt': frames[3]['control']['reason']='no_authorization'
    if fault=='speed': frames[3]['speed']=float('nan')
    if fault=='stopped_reason': frames[3]['control']['sequence']=1
    if fault=='wrong_source': bad[1]['applied_task']='foreign/1'
    with pytest.raises(ValueError):
        review.intervals(frames,'t',bad)


@pytest.mark.parametrize('case',['proof','batch','slow','valid'])
def test_link_only_adds_reviewed_retest(tmp_path,monkeypatch,case):
    ledger=Ledger(tmp_path)
    result=dict(halt='拒控',run_id='a',algorithm='证据不足',platform='证据不足')
    with ledger.transaction() as db:
        db.execute("INSERT INTO batches(id,stage) VALUES(?,'formal')",(BATCH,))
        db.execute("INSERT INTO slots(batch,cid,side,rep,kind,result) VALUES(?,?,?,?,?,?)",
                   (BATCH,'cid',0,1,'original',json.dumps(result)))
    proof=dict(kind='lease_review',slot=1,original='a',original_digest='digest',
               result_sha256=digest({} if case=='batch' else result))
    monkeypatch.setattr(review,'inspect',lambda source,slot:dict(proof))
    monkeypatch.setattr(review.time,'sleep',lambda _:None)
    checks=iter([True,False,True,False,True] if case=='slow' else [True,False,True,True])
    def check(state,n):
        assert n==200 and state==tmp_path
        return dict(ok=next(checks))
    if case=='valid':
        review.link(ledger,tmp_path,proof,check)
        doc=json.loads((tmp_path/'repair.json').read_bytes())
        assert doc['lease_review']==proof and len(doc['probes'])==4 and doc['retry_slot']==2
        with pytest.raises(ValueError):
            review.link(ledger,tmp_path,proof,check)
    else:
        with pytest.raises(ValueError):
            review.link(ledger,tmp_path,dict(proof,original='other') if case=='proof' else proof,check)
        assert not (tmp_path/'repair.json').exists()
    with ledger.transaction() as db:
        assert json.loads(db.execute('SELECT result FROM slots WHERE slot=1').fetchone()[0])==result
        assert db.execute('SELECT count(*) FROM formal_repairs').fetchone()[0]==int(case=='valid')
