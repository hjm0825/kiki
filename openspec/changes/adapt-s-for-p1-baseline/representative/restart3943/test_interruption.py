"""纯离线反例。中断只能来自原位置，独立验证不派车，不访问在线 SDK。"""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace as Box

import pytest
from formal import BATCH,digest
from formal_archive import ReadLedger
from formal_writer import completion
from probes.formal_delivery import verify_probes
from probes import representative_run as ctl
import representative_interruption as incident
import representative_motion_recovery as motion
from representative_guard import events,usage
from representative_budget import history,reconcile_budget
import representative_lp_dual as dual
from representative import EVIDENCE,ROOT,read
from release_store import digest_file
from recording_storage import STORE

OUT=ROOT/'runs'/incident.SOURCE
STATE=OUT/incident.STATE
RAW=STATE/'runs'/incident.TOKEN
HERE=Path(__file__).resolve().parent


def test_original_is_untouched_and_not_a_replay():
    review=incident.verified()
    assert review['original']==incident.TOKEN
    m=incident.raw(RAW,ROOT)
    run=Box(path=RAW,manifest=m,run_id=incident.TOKEN,status=m['status'],locked=True)
    with pytest.raises(ValueError):
        completion(run)
    assert not (RAW/STORE).exists()
    with pytest.raises(ValueError):
        incident.raw(RAW.parent,ROOT)
    with pytest.raises(ValueError):
        incident.raw(RAW,ROOT.parent)
    assert not (EVIDENCE/'position-3943.json').exists()


def test_single_retry_memory_and_original_read_only():
    path=STATE/'batches.sqlite'
    before=digest_file(path)
    with ReadLedger(STATE).transaction() as db:
        with pytest.raises(ValueError):
            incident.project(db)
        with motion.expected(db,OUT) as copied:
            row,=copied.execute('SELECT * FROM slots WHERE slot=4268')
            assert row['result'] is None and row['kind']=='retest' and row['cid']==incident.CID
            assert tuple(copied.execute('SELECT original,retry FROM formal_repairs WHERE retry=4268').fetchone())==(3943,4268)
            with pytest.raises(ValueError):
                incident.project(copied)
            copied.execute("UPDATE slots SET cid='other' WHERE slot=4268")
            from campaign import Ledger
            with pytest.raises(ValueError):
                Ledger._repair_target(copied,BATCH)
        assert db.execute('SELECT MAX(slot) FROM slots').fetchone()[0]==4267
    assert digest_file(path)==before


@pytest.mark.parametrize('key,value',[('run_id','0'*32),('last_ms',51600),('audit','verified'),
    ('platform','通过'),('algorithm','证据不足'),('executed',False),('locked',False),('gaps',[])])
def test_reject_altered_interrupted_result(key,value):
    original=read(HERE.parent/'stopped3943/audit.json')['ledger']['interrupted']
    with pytest.raises(ValueError):
        incident.check_result(dict(original,**{key:value}))


@pytest.mark.parametrize('key,value',[('slot',3944),('source','wrong'),('raw','0'),('events_complete',True),
    ('progress','0'),('frame_count',1033),('active_ns',0),('original','other'),('manifest_sha256','')])
def test_wrong_recovery_even_when_locally_rehashed(key,value):
    proof=read(EVIDENCE/'interruption-3943.json')
    review=read(EVIDENCE/'repair-3943.json')
    review.pop('retry_slot')
    proof[key]=value
    review['original_digest']=digest(proof)
    with pytest.raises(ValueError):
        verify_probes(review,proof)


@pytest.mark.parametrize('mutation',['early','late','wrong','missing','head','wronglog','addition'])
def test_only_charged_once(mutation):
    ticket=read(OUT/'dispatch')
    log=events(OUT)
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    chain=chain[:next(i for i,r in enumerate(chain) if r['hash']==incident.HEAD)+1]
    reconcile_budget(chain,ticket,log,closing=True)
    assert usage(log[:-4],ticket['used_ns'])==incident.BEFORE_NS
    with pytest.raises(ValueError):
        usage(log,ticket['used_ns'])
    if mutation=='early': log[-4]['ns']-=50
    elif mutation=='late': log[-2]['ns']+=50
    elif mutation=='wrong': log[-4]['slot']=3944
    elif mutation=='missing': log.pop(-4)
    elif mutation=='head': chain[-1]['hash']='0'
    elif mutation=='wronglog': log[-3]['audit']='verified'
    else: log.append(log[-2])
    with pytest.raises((ValueError,KeyError)):
        reconcile_budget(chain,ticket,log,closing=True)


def test_neither_omission_nor_duplicate_or_replay():
    ck=dict(records=[],interruptions=[incident.marker()])
    incident.check_list(ck,expected=True)
    for obj in [dict(ck,interruptions=[]),dict(ck,interruptions=ck['interruptions']*2),
                dict(ck,records=ck['interruptions']),dict(ck,interruptions=[dict(incident.marker(),frames=1033)])]:
        with pytest.raises(ValueError):
            incident.check_list(obj,expected=True)
    with pytest.raises(ValueError):
        incident.check_list(ck,expected=False)
    with pytest.raises((ValueError,FileNotFoundError)):
        incident.require_vehicle_release(ck)


def sample():
    old={k:[f'{10+i:032x}'] for i,k in enumerate(dual.TOPICS)}
    fresh={k:[f'{40+i:032x}'] for i,k in enumerate(dual.TOPICS)}
    primary={k:old[k]+fresh[k] for k in old}
    sent=dict(domain=21,old_pid=21,old_start=2,ms=50,before=old)
    off=dict(old_pid=21,old_start=2,ms=100,pidfd_exit=True)
    spawn=dict(domain=21,new_pid=31,new_start=11,ms=1100)
    frame=dict(version=dual.VERSION,ms=1200,domain=21,old_pid=21,new_pid=31,new_start=11,
               requested=True,joint=True,fresh=deepcopy(fresh),primary=deepcopy(primary),
               confirmed=dict(primary=deepcopy(primary),fresh=deepcopy(fresh)))
    life=dict(new_pid=31,after=fresh,readback=True)
    return sent,off,spawn,frame,life


def test_original_and_fresh_must_both_see_new_generation():
    sent,off,spawn,g,life=sample()
    dual.verify_sample(sent,off,spawn,g,1200,life)
    g['primary']=deepcopy(life['after'])
    dual.verify_sample(sent,off,spawn,g,1200,life)
    g['ms']=16100
    dual.verify_sample(sent,off,spawn,g,16100,life)
    g['ms']=16150
    with pytest.raises(ValueError):
        dual.verify_sample(sent,off,spawn,g,16150,life)


@pytest.mark.parametrize('issue',['old','extra','swap','reused','missing','duplicate','wrong_pid','old_pid',
    'birth','domain','request','dead','late','nonstep','early','readback','changed','confirmed','lost','zero'])
def test_no_unverified_online(issue):
    sent,off,spawn,g,life=sample()
    one,two,_=dual.TOPICS
    if issue=='old': g['fresh'][one]=sent['before'][one]
    if issue=='extra': g['primary'][one].append('e'*32)
    if issue=='swap': g['primary'][one]=sent['before'][two]
    if issue=='reused': g['fresh'][one]=g['fresh'][two]
    if issue=='missing': g['primary'][one]=sent['before'][one]
    if issue=='duplicate': g['primary'][one]*=2
    if issue=='wrong_pid': g['new_pid']=42
    if issue=='old_pid': g['new_pid']=spawn['new_pid']=sent['old_pid']
    if issue=='birth': g['new_start']=spawn['new_start']=1
    if issue=='domain': g['domain']=19
    if issue=='request': g['requested']=False
    if issue=='dead': off['pidfd_exit']=False
    if issue=='late': g['ms']=16150
    if issue=='nonstep': g['ms']=1125
    if issue=='early': g['ms']=1100
    if issue=='readback': life['readback']=False
    if issue=='changed': g['confirmed']['fresh'][one]=['f'*32]
    if issue=='confirmed': g['confirmed']['primary'][one]=[]
    if issue=='lost': g['fresh'][one]=[]
    if issue=='zero': g['fresh'][one]=['0'*32]
    with pytest.raises(ValueError):
        dual.verify_sample(sent,off,spawn,g,g['ms'],life)


def test_refuse_to_observe_without_exit_proof():
    with pytest.raises(ValueError):
        dual.Observer(21,dict(old_pid=2,pidfd_exit=False))
