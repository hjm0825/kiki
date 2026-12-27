"""只使用原库只读事务、内存副本和临时测试目录。拒绝跳边、重复计量和中断冒用。"""
from pathlib import Path
from copy import deepcopy
import json
import pytest
from campaign import Ledger
from formal import digest,BATCH
from formal_archive import ReadLedger
from probes import representative_run as ctl
from probes.representative_verify import repairs
from probes.formal_delivery import verify_probes,verify_repairs,verify_retests
from representative import ROOT,read,EVIDENCE
import representative_interruption as inc
from representative_interruption import THIRD as stop, FIRST,SECOND
from representative_guard import events
from representative_budget import history,interruption_total,reconcile_budget
from representative_motion_recovery import expected
from release_store import digest_file
from audit_capture import check_order

HERE=Path(__file__).resolve().parent
OUT=ROOT/'runs'/stop.SOURCE
STATE=OUT/stop.STATE
PATH=STATE/'batches.sqlite'
BUDGET=ROOT/'runs/Q28-R1-budget.jsonl'
CASES=(FIRST,SECOND,stop)


def test_locked_prefix_only():
    review=stop.verified(check_fix=True)
    assert review['predecessor']==3945 and review['original']==stop.TOKEN
    assert review['runtime_sha256']==digest_file(ROOT/'adapter/tad_ros_runtime.py')
    with ReadLedger(STATE).transaction() as db:
        stop.stopped(db)
        with pytest.raises(ValueError):stop.project(db)
        for query,want in [('SELECT count(*) FROM attempts',565),('SELECT count(*) FROM formal_repairs',66),
                           ('SELECT max(slot) FROM slots',4276),('SELECT count(*) FROM attempts WHERE result IS NULL',0)]:
            assert db.execute(query).fetchone()[0]==want
    raw=stop.raw(STATE/'runs'/stop.TOKEN,ROOT)
    assert raw['campaign']['kind']=='retest' and raw['campaign']['rep']==2
    assert raw['frame_count']==763 and raw['last_ms']==38100 and not raw['events_complete']
    assert not (EVIDENCE/'lp-recovery-4276.json').exists()


def test_production_projection_only_in_memory():
    before=[digest_file(k) for k in (PATH,BUDGET)]
    with ReadLedger(STATE).transaction() as src:
        with expected(src,OUT) as db:
            assert Ledger._repair_target(db,BATCH)==4277
            assert tuple(db.execute('SELECT kind,rep,cid,result FROM slots WHERE slot=4277').fetchone())==(
                    'retest',3,stop.CID,None)
            assert [tuple(x) for x in db.execute('SELECT original,retry FROM formal_repairs WHERE original IN (3943,3945,4276) ORDER BY retry')]==[
                    (3943,4268),(3945,4276),(4276,4277)]
            assert db.execute('SELECT count(*) FROM attempts').fetchone()[0]==565
            assert repairs(db,4277,[4277,*range(4269,4276)],[],EVIDENCE)==4276
            verify_repairs(OUT,{r['original']:dict(retry=r['retry'],review=json.loads(r['review']))
                               for r in db.execute('SELECT * FROM formal_repairs WHERE original IN (3943,3945,4276)')})
            rows=ReadLedger._positions(db,BATCH)
            for n in (3944,4268):
                result,=[r['result'] for r in rows if r['slot']==n]
                assert (result['platform'],result['algorithm'])==('通过','失败')
                assert result==read(EVIDENCE/f'position-{n}.json')['result']
            with pytest.raises(ValueError):stop.project(db)
            with pytest.raises(ValueError):Ledger._repair_formal(db,4276,stop.TOKEN,'duplicate')
        assert src.execute('SELECT max(slot) FROM slots').fetchone()[0]==4276
    assert [digest_file(k) for k in (PATH,BUDGET)]==before


def test_mutations_on_actual_chain():
    with ReadLedger(STATE).transaction() as src,expected(src,OUT) as db:
        for query in ("UPDATE retests SET original=3945 WHERE slot=4277",
                      "UPDATE retests SET original=4277 WHERE slot=4277",
                      "UPDATE retests SET original=3943 WHERE slot=4276",
                      "DELETE FROM formal_repairs WHERE original=3945",
                      "DELETE FROM formal_repairs WHERE original=3943",
                      "DELETE FROM formal_repairs WHERE original=4276",
                      "UPDATE formal_repairs SET review='{}' WHERE original=3945",
                      "UPDATE formal_repairs SET review='{}' WHERE original=4276",
                      "UPDATE slots SET kind='original',rep=90 WHERE slot=4276",
                      "UPDATE slots SET rep=92 WHERE slot=4276",
                      "UPDATE slots SET rep=93 WHERE slot=4277",
                      "UPDATE slots SET side=1 WHERE slot=4277",
                      "UPDATE slots SET cid='other' WHERE slot=4277",
                      "UPDATE attempts SET slot=NULL WHERE slot=4276",
                      "UPDATE attempts SET slot=NULL WHERE slot=3945"):
            db.execute('SAVEPOINT counterexample')
            try:
                db.execute(query)
                with pytest.raises((AssertionError,ValueError,KeyError,TypeError)):
                    repairs(db,4277,[4277],[],EVIDENCE)
            finally:
                db.execute('ROLLBACK TO counterexample')
                db.execute('RELEASE counterexample')
            assert Ledger._repair_target(db,BATCH)==4277


@pytest.mark.parametrize('key,change',[('kind','complete'),('slot',3945),('original',SECOND.TOKEN),('raw',FIRST.RAW),
                                        ('active_ns',0),('frame_count',764),('events_complete',True),('rep',1),
                                        ('slot_kind','original'),('retest_of',3943),('dispatch',SECOND.TICKET)])
def test_rehash_cannot_swap_sources(key,change):
    proof=read(EVIDENCE/'interruption-4276.json')
    review=read(EVIDENCE/'repair-4276.json')
    review.pop('retry_slot')
    proof[key]=change
    review['original_digest']=digest(proof)
    with pytest.raises(ValueError):verify_probes(review,proof)


def test_no_duplicate_retest_charge_or_phantom_archive():
    marks=[v.marker() for v in CASES]
    ck=dict(source=OUT.name,records=[],interruptions=marks,repair_links=[dict(original=3945,retry=4276)])
    assert inc.check_list(ck,expected=True)==list(CASES)
    assert [v['kind'] for v in marks]==['original','original','retest']
    assert interruption_total(CASES)['bytes']==160043008
    assert sum(c.ACTIVE_NS for c in CASES)==150274346380
    for order in (CASES[::-1],CASES*2,[FIRST,stop],[SECOND,stop],[stop],[FIRST,SECOND,SECOND]):
        with pytest.raises(ValueError):interruption_total(order)
    for bad in (marks[:2],marks[::-1],marks*2,[*marks[:2],dict(marks[2],kind='original')]):
        with pytest.raises(ValueError):inc.check_list(dict(ck,interruptions=bad),expected=True)
    with pytest.raises(ValueError):inc.check_list(dict(ck,records=marks[-1:]),expected=True)
    with pytest.raises(ValueError):inc.require_vehicle_release(ck)
    with pytest.raises(ValueError):SECOND.require_vehicle_release(ck)


def test_queue_preserves_waiting_slots():
    t=read(OUT/'dispatch')
    q=ctl.schedule(OUT)
    starts={4276:stop.TOKEN}
    stop.check_queue(t,q,starts,561)
    assert q['queue']==[4277,3973,3974,3975,4003,4004,4005,4021,4022,4023,*range(4269,4276)]
    for seq in (q['queue'][1:],q['queue'][:-1],q['queue'][::-1],[4276,*q['queue'][1:]]):
        with pytest.raises(ValueError):stop.check_queue(t,dict(q,queue=seq),starts,561)
    for count in (560,562,564):
        with pytest.raises(ValueError):stop.check_queue(t,q,starts,count)
    with pytest.raises(ValueError):stop.check_queue(t,q,{},561)


@pytest.mark.parametrize('case',['time','prior','missing','duplicate','order','wrong','role','unexecuted','extra','empty'])
def test_timing_must_end_once(case):
    log=events(OUT)
    t=read(OUT/'dispatch')
    chain=history(BUDGET,True)
    chain=chain[:next(i for i,r in enumerate(chain) if r['hash']==stop.HEAD)+1]
    reconcile_budget(chain,t,log,closing=True)
    if case=='time':log[-4]['ns']-=1
    if case=='prior':chain[-1]['hash']=SECOND.HEAD
    if case=='missing':log.pop(-4)
    if case=='duplicate':log.append(log[-2])
    if case=='order':log[-4],log[-3]=log[-3],log[-4]
    if case=='wrong':log[-4]['slot']=3945
    if case=='role':log[-4]['rep']=1
    if case=='unexecuted':log[-3]['audit']='verified'
    if case=='extra':log.append(dict(log[-4],slot=4277))
    if case=='empty':del log[-4:]
    with pytest.raises((ValueError,KeyError,IndexError)):reconcile_budget(chain,t,log,closing=True)


def test_bucket_delta_rejects_even_with_recomputed_hash(tmp_path):
    # 以历史已关闭的 3945 为对照，当前中断落盘后同一测试自动覆盖 4276。
    chain=history(BUDGET,True)
    for case in CASES:
        pos,=[i for i,r in enumerate(chain) if r['hash']==case.HEAD]
        if pos+1==len(chain):continue
        head=chain[pos+1]['data']
        assert head['allocated'][case.KIND]-chain[pos]['data']['allocated'][case.KIND]==case.SIZE
        for wrong in ('miss','duplicate','charge_other','wrong_count','repeated'):
            data=deepcopy(head)
            if wrong=='wrong_count':data['completed']+=1
            if wrong=='repeated':data['interruption']['count']+=1
            if wrong in ('charge_other','miss'):data['allocated'][case.KIND]-=case.SIZE
            if wrong=='charge_other':data['allocated']['diagnostic']+=case.SIZE
            if wrong=='duplicate':data['allocated'][case.KIND]+=case.SIZE
            data['bytes']=sum(data['allocated'].values())
            dst=tmp_path/'chain'
            dst.write_bytes(b''.join(BUDGET.read_bytes().splitlines(keepends=True)[:pos+1])+
                    (json.dumps(dict(data=data,hash=digest(data)),ensure_ascii=False)+'\n').encode())
            with pytest.raises(ValueError):history(dst,True)


def test_interruption_only_is_not_empty():
    a=dict(source='a',cars=[dict(sealed_ns=20,sealed_wall=100)],boot=None)
    b=dict(previous='a',source='b',cars=[],boot=None,empty_window=None,
           interruptions=[dict(start_ns=25,account_ns=35,start_wall=110,account_wall=120)])
    c=dict(previous='b',cars=[dict(start_ns=40,start_wall=130)],boot=None)
    check_order(a,b)
    check_order(b,c)
    for k,v in (('start_ns',20),('start_ns',35),('account_ns',40),('account_ns',25)):
        wrong=deepcopy(b)
        wrong['interruptions'][0][k]=v
        with pytest.raises((AssertionError,ValueError)):
            check_order(a,wrong)
            check_order(wrong,c)
    with pytest.raises((AssertionError,ValueError)):
        check_order(a,dict(b,empty_window=dict(start_ns=21)))
