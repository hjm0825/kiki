"""纯离线反例。中断只能来自原位置，独立验证不派车，不访问在线 SDK。"""
from pathlib import Path
from types import SimpleNamespace as Box

import pytest
from formal import BATCH,digest
from formal_archive import ReadLedger
from formal_writer import completion
from probes.formal_delivery import verify_probes
from probes import representative_run as ctl
from representative_interruption import FIRST, SECOND as incident, THIRD, matching, check_list, require_vehicle_release, ALL as HISTORY

# 本组逐项验证 3945 收尾时已执行的两份中断，后续新增中断另用真实队列测试。
ALL=HISTORY[:incident.NUMBER]
assert ALL==(FIRST,incident)
from representative_budget import interruption_total
import representative_motion_recovery as motion
from representative_guard import events,usage
from representative_budget import history,reconcile_budget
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
    assert not (EVIDENCE/'position-3945.json').exists()


def test_single_retry_memory_and_original_read_only():
    path=STATE/'batches.sqlite'
    before=digest_file(path)
    with ReadLedger(STATE).transaction() as db:
        with pytest.raises(ValueError):
            incident.project(db)
        with motion.expected(db,OUT) as copied:
            row,=copied.execute('SELECT * FROM slots WHERE slot=4276')
            assert row['result'] is None and row['kind']=='retest' and row['cid']==incident.CID
            assert tuple(copied.execute('SELECT original,retry FROM formal_repairs WHERE retry=4276').fetchone())==(3945,4276)
            with pytest.raises(ValueError):
                incident.project(copied)
            copied.execute("UPDATE slots SET cid='other' WHERE slot=4276")
            from campaign import Ledger
            with pytest.raises(ValueError):
                Ledger._repair_target(copied,BATCH)
        assert db.execute('SELECT MAX(slot) FROM slots').fetchone()[0]==4275
    assert digest_file(path)==before


@pytest.mark.parametrize('key,value',[('run_id','0'*32),('last_ms',36200),('audit','verified'),
    ('platform','通过'),('algorithm','证据不足'),('executed',False),('locked',False),('gaps',[])])
def test_reject_altered_interrupted_result(key,value):
    original=read(HERE.parent/'stopped3945/audit.json')['ledger']['interrupted']
    with pytest.raises(ValueError):
        incident.check_result(dict(original,**{key:value}))


@pytest.mark.parametrize('key,value',[('slot',3943),('source','wrong'),('raw','0'),('events_complete',True),
    ('progress','0'),('frame_count',725),('active_ns',0),('original','other'),('manifest_sha256','')])
def test_wrong_recovery_even_when_locally_rehashed(key,value):
    proof=read(EVIDENCE/'interruption-3945.json')
    review=read(EVIDENCE/'repair-3945.json')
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


def test_keep_both_separately():
    marks=[v.marker() for v in ALL]
    ck=dict(source=OUT.name,records=[],interruptions=marks)
    assert check_list(ck,expected=True)==list(ALL)
    for altered in ([],marks[:1],marks[1:],marks[::-1],marks*2,[marks[0],dict(marks[1],frames=725)]):
        with pytest.raises(ValueError):
            check_list(dict(ck,interruptions=altered),expected=True)
    for row in marks:
        with pytest.raises(ValueError):
            check_list(dict(ck,records=[row]),expected=True)
    with pytest.raises(ValueError):
        require_vehicle_release(ck)


def test_no_swap_or_doubled_charge():
    assert interruption_total([FIRST])==dict(slot=3943,proof=FIRST.PROOF,count=1,bytes=57376768)
    total=interruption_total(ALL)
    assert total['count']==2 and total['bytes']==107106304
    assert [v['slot'] for v in total['items']]==[3943,3945]
    assert sum(v['active_ns'] for v in total['items'])==104076574214
    for bad in (ALL[::-1],ALL*2,[incident],[FIRST,FIRST],[]):
        with pytest.raises(ValueError):
            interruption_total(bad)
    for slot,token in [(3943,incident.TOKEN),(3945,FIRST.TOKEN),(3944,incident.TOKEN),(3945,'other')]:
        with pytest.raises(ValueError):
            matching(slot,token)


def test_official_priority_preserves_diagnostics():
    schedule=ctl.schedule(OUT)
    starts={e['slot']:e['token'] for e in events(OUT) if e['event']=='开始'}
    t=read(OUT/'dispatch')
    incident.check_queue(t,schedule,starts,561)
    queue=schedule['queue']
    assert queue==[4276,3973,3974,3975,4003,4004,4005,4021,4022,4023,*range(4269,4276)]
    for bad in (queue[1:],queue[:-1],[4268,*queue[1:]],queue[::-1],queue+[4276]):
        with pytest.raises(ValueError):
            incident.check_queue(t,dict(schedule,queue=bad),starts,561)
    assert t['lp_release']==FIRST.require_vehicle_release(read(ctl.checkpoint(t['tag'])))


def test_launch_ticket_matches_unmodified_closed_queue(monkeypatch):
    # 走正式制票入口，不建副本也不派车。后续关闭点不能改变这次历史来源。
    tag='R1-'+OUT.name
    closed=read(ctl.checkpoint(tag))
    queue=read(OUT/'next-stage.json')
    assert 'lp_release' not in queue and 'lp_retry' not in queue
    monkeypatch.setattr(ctl,'latest',lambda:(OUT,tag,incident.USED_NS))
    # 当前适配器已有同帧保护。仅本历史对照从真实 4276 派发副本读取当时的环境文件。
    frozen=ROOT/'runs'/THIRD.SOURCE
    actual=read(frozen/'dispatch')
    original=ctl.transition.environments
    assert digest(actual)==THIRD.TICKET and original(frozen/'S')[0]==actual['environments']
    monkeypatch.setattr(ctl.transition,'environments',lambda root:original(frozen/'S' if root==ROOT else root))
    ticket=ctl.prepare(launch=True)
    assert ticket['transition']==actual['transition'] and ticket['queue']==actual['queue']
    assert {k:ticket[k] for k in queue}==queue==read(OUT/'next-stage.json')
    assert ticket['next']==ticket['lp_retry']==4276
    assert ticket['lp_release']==FIRST.require_vehicle_release(closed)
    assert not ticket['preview_only'] and ticket['source']==OUT.name
    assert ticket['transition']==digest(read(EVIDENCE/f'migration-R1-{OUT.name}.json'))
    assert 'out' not in ticket and 'budget' not in ticket
    monkeypatch.setattr(ctl,'schedule',lambda out:dict(queue,queue=queue['queue'][:-1]))
    with pytest.raises(ValueError,match='指定补测队列变动'):
        ctl.prepare(launch=True)
    def refuse_copy(*args,**kwargs):
        pytest.fail('反例进入副本准备阶段')
    monkeypatch.setattr(ctl.transition,'describe',refuse_copy)
    monkeypatch.setattr(ctl,'protected',refuse_copy)
    wrong=dict(ticket,pause_after=2)
    with pytest.raises(ValueError,match='独立单车'):
        ctl.isolate(wrong)
    with pytest.raises(ValueError,match='前次单车'):
        ctl.isolate(dict(ticket,pause_after=1,lp_release='wrong'))
