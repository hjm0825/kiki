"""专项补封反例，仅用只读原件和内存台账。"""
from copy import deepcopy

import pytest

from campaign import Ledger
from formal import BATCH, digest
from formal_archive import ReadLedger
from probes.formal_audit import timeline
from probes.formal_delivery import verify_probes
from probes.representative_run import account, schedule
from probes.representative_verify import repairs
from representative import EVIDENCE, ROOT, read
from representative_budget import STATE,history,reconcile_budget
from representative_guard import events,usage
import representative_motion_recovery as fault


OUT=ROOT/'runs'/fault.SOURCE


def test_motion_retry_is_projected_once_and_must_run_first():
    with ReadLedger(OUT/STATE).transaction() as prior, fault.expected(prior,OUT) as db:
        assert fault.stopped(prior)==fault.stopped(db)
        with pytest.raises(ValueError):
            Ledger._repair_target(prior,BATCH)
        assert Ledger._repair_target(db,BATCH)==4110
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert repairs(db,4110,[653,654,4110],[973],EVIDENCE)==652
        with pytest.raises(ValueError):
            repairs(db,653,[653,654,4110],[973],EVIDENCE)
        with pytest.raises(ValueError):
            fault.project(db)
        for table in ('slots','retests','formal_repairs','attempts'):
            sql=f'SELECT * FROM {table} ORDER BY rowid'
            old=prior.execute(sql).fetchall()
            extra=db.execute(sql).fetchall()
            assert set(old)<=set(extra) and len(extra)-len(old)==int(table!='attempts')
    data=schedule(OUT)
    assert data['next']==data['full_plan_next']==4110 and data['queue'][:3]==[4110,653,654]
    assert 652 not in data['queue'] and data['queue'].count(4110)==1


def test_motion_admission_rejects_altered_original_or_review():
    proof=read(EVIDENCE/'position-652.json')
    basis=fault.verified()
    verify_probes(basis,proof)
    with ReadLedger(OUT/STATE).transaction() as prior:
        result=fault.stopped(prior)
    assert set(fault.POINTS.values())<=set(timeline(result,proof).values())
    for key in ('slot','source','result_sha256','original','safety','fixed','archive_sha256','trace','seal','kind'):
        other=dict(proof,**{key:'altered'})
        with pytest.raises(ValueError):
            verify_probes(dict(basis,original_digest=digest(other)),other)
    for other in (dict(basis,probes=basis['probes'][:1]),dict(basis,trace='bad'),
                  dict(basis,original='changed'),dict(basis,retry_slot=4111)):
        with pytest.raises(ValueError):
            verify_probes(other,proof)
    with pytest.raises(ValueError):
        timeline(result,dict(proof,motion_frames=dict(fault.POINTS,first=110750)))


def test_charge_single_start_and_supplement_only_in_verified_incident():
    log=events(OUT)
    ticket=fault.inputs(OUT)
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    chain=chain[:1+next(i for i,item in enumerate(chain) if item['hash']==fault.HEAD)]
    used,recovery=account(OUT,ticket,chain,log,closing=True)
    assert used-ticket['used_ns']==251285144538+11656608914
    assert recovery['supplement_ns']==11656608914
    with pytest.raises(ValueError):
        usage(log,ticket['used_ns'])
    with pytest.raises(ValueError):
        account(OUT,ticket,chain,log[:-1],closing=True)
    with pytest.raises(ValueError):
        account(OUT,ticket,chain[:-1],log,closing=True)
    receipt=deepcopy(read(OUT/'verified/seal-652.json'))
    receipt['end_ns']-=1
    with pytest.raises(ValueError):
        reconcile_budget(chain,ticket,log,closing=True,supplement=receipt)
