"""以原件只读数据库为输入，使用 SQLite 内存事务检查补测链，不生成任何正式派发凭证。"""
from collections import Counter
from contextlib import closing
from pathlib import Path
import json
import sqlite3

from campaign import Ledger
from formal import BATCH,require,digest
from formal_archive import ReadLedger
from formal_reports import breakdown
from probes.formal_delivery import verify_retests
from release_store import digest_file

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
SOURCE=ROOT/'S/runs/s-q11-v66j_8rv'
STATE=SOURCE/'S/runs/tad-sim'
LEDGER=STATE/'batches.sqlite'
BUDGET=ROOT/'S/runs/Q28-R1-budget.jsonl'
EVIDENCE=HERE.parents[1]/'evidence/formal'
PRIOR=EVIDENCE/'checkpoint-R1-s-q11-ociw3bey.json'
TOKEN='1203a2c8e4204101a8d750908cf80d2e'
CID='919b62807d20ac6ef57ed254bd1a6087b61d41392b199a2e5577973aac8665f2'


def read(path):
    return json.loads(path.read_bytes())


def ledger_view(db):
    rows=ReadLedger._positions(db,BATCH)
    parents=dict(db.execute('SELECT slot,original FROM retests'))
    for r in rows:
        if r['kind']=='retest':
            r['retest_of']=parents[r['slot']]
    repairs={r['original']:dict(retry=r['retry'],review=json.loads(r['review']))
             for r in db.execute('SELECT * FROM formal_repairs')}
    return rows,parents,repairs


def no_issuance(db):
    require(not db.execute('PRAGMA database_list').fetchone()[2] and db.in_transaction,
            '反例只能在内存事务内执行')
    return db.execute('SELECT count(*),count(DISTINCT slot),count(DISTINCT id),sum(result IS NULL),'
                      "sum(json_extract(result,'$.executed')=1) FROM attempts").fetchone()


def reject(func,*args):
    try:
        func(*args)
    except (ValueError,sqlite3.IntegrityError) as exc:
        return str(exc)
    raise ValueError('反例未被拒绝')


def check_snapshot(rows,parents,repairs,ck):
    slots={r['slot']:r for r in rows}
    require(len(slots)==len(rows)==4276 and parents[4268]==3943 and parents[4276]==3945
            and 4276 not in repairs and set(repairs).issubset(set(parents.values())),
            '来源关系或原始范围异常')
    existing={r['slot']:r for r in ck['records']}
    executed={n:s for n,s in slots.items() if (s['result'] or {}).get('executed')}
    require(len(executed)==len({r['result']['run_id'] for r in executed.values()})==564
            and len(existing)==561 and set(executed)-set(existing)=={3943,3945,4276}
            and all(executed[n]['result']['run_id']==v['token'] and executed[n]['kind']==v['kind']
                    and digest(executed[n]['result'])==v['result_digest'] for n,v in existing.items()),
            '旧档映射、原判或完整实录数发生变化')
    base={n:dict(slot=n,kind=slots[n]['kind'],rep=slots[n]['rep'],token=slots[n]['result']['run_id'],
                 algorithm=slots[n]['result']['algorithm'],platform=slots[n]['result']['platform'],
                 audit=slots[n]['result']['audit'],result_digest=digest(slots[n]['result']))
          for n in (3943,4268,3944,3945,4276)}
    require(base[4276]['token']==TOKEN and base[4276]['result_digest']==read(HERE/'audit.json')['ledger']['interrupted_result']
            and all(base[n]['platform']=='通过' and base[n]['audit']=='verified'
                    and base[n]['algorithm']=='失败' for n in (3944,4268))
            and all(base[n]['platform']==base[n]['algorithm']=='执行中断'
                    and base[n]['audit']=='missing' for n in (3943,3945,4276)),
            '历史单车或中断原判有变化')
    group=[r for r in rows if r['cid']==CID]
    require([(r['slot'],r['rep']) for r in group if r['kind']=='original']==[(3943,1),(3944,2),(3945,3)]
            and [(r['slot'],r['rep']) for r in group if r['kind']=='retest']==[(4268,1),(4276,2)]
            and [(r['slot'],r['rep']) for r in group if r['kind']=='diagnostic' and not r['result']]
                ==list(zip(range(4269,4276),range(1,8))),'同组基础、补测或诊断重复号错误')
    counts=breakdown(group)
    require(all([counts[k][v] for v in ['executed','valid','triggered','passed']]==expect
            for k,expect in [('original',[3,1,1,0]),('retest',[2,1,1,0]),('diagnostic',[0,0,0,0])]),
            '原始、诊断、补测的独立计数错误')
    require(Counter(r['kind'] for r in executed.values())==dict(original=321,diagnostic=168,retest=75),
            '总派发分类异常')
    return dict(group=counts,bindings=list(base.values()),executed=564,complete=561,interrupted=3,
                executed_kinds=dict(original=321,diagnostic=168,retest=75),
                complete_kinds=dict(Counter(r['kind'] for r in existing.values())))


def exercise(db):
    before=tuple(no_issuance(db))
    require(before==(565,564,565,0,564),'尝试数或实发数变化')
    unused,=db.execute("SELECT slot,id FROM attempts WHERE json_extract(result,'$.executed') IS NOT 1")
    require(tuple(unused)==(1,'850e6ede0d1d4d3cbbafffa0d3a0da68'),'历史未执行尝试错配')
    rows,parents,repairs=ledger_view(db)
    prior=check_snapshot(rows,parents,repairs,read(PRIOR))
    actual=verify_retests(rows,repairs)
    require(actual==dict(links=66,unresolved_stops=[4276]),'当前未决停派不同')
    # 刻意使用无效复核，证明底层登记不能替代交付审核。该事务始终回滚。
    invalid=json.dumps(dict(original=TOKEN,original_digest='offline-only',probes=[dict(ok=False)],
                            diagnostic_only=True,allow_continue=False))
    guards=dict(stopped_without_successor=reject(Ledger._repair_target,db,BATCH),
                original_already_linked=reject(Ledger._repair_formal,db,3945,prior['bindings'][3]['token'],invalid),
                complete_is_not_halt=reject(Ledger._repair_formal,db,3944,prior['bindings'][2]['token'],invalid),
                wrong_interruption=reject(Ledger._repair_formal,db,4276,prior['bindings'][3]['token'],invalid),
                no_review=reject(Ledger._repair_formal,db,4276,TOKEN,' '))
    target=Ledger._repair_formal(db,4276,TOKEN,invalid)
    child=db.execute('SELECT slot,rep,cid,kind,side,result FROM slots WHERE slot=?',(target,)).fetchone()
    require(target>4276 and Ledger._repair_target(db,BATCH)==target
            and tuple(child)[1:]==(3,CID,'retest',0,None) and tuple(no_issuance(db))==before,
            '内存关联未指向同条件的待测补测或产生尝试')
    updated,links,revised=ledger_view(db)
    require(updated[:-1]==rows and links==dict(list(parents.items())+[(target,4276)])
            and all(revised[k]==v for k,v in repairs.items()) and len(revised)==len(repairs)+1
            and revised[4276]['retry']==target and revised[4276]['review']==json.loads(invalid),
            '既有位置、尝试或关联被覆盖')
    guards['unapproved_review']=reject(verify_retests,updated,revised)
    guards['duplicate_successor']=reject(Ledger._repair_formal,db,4276,TOKEN,invalid)
    for key,sql in {
        'relabel_as_original':"UPDATE slots SET kind='original' WHERE slot=?",
        'relabel_and_renumber':"UPDATE slots SET kind='original',rep=9 WHERE slot=?",
        'other_side':"UPDATE slots SET side=1 WHERE slot=?",
        'other_condition':"UPDATE slots SET cid='invalid' WHERE slot=?",
        'skip_interrupted_retest':'UPDATE retests SET original=3945 WHERE slot=?',
        'self_link':'UPDATE retests SET original=slot WHERE slot=?',
        'remove_parent':'DELETE FROM retests WHERE slot=?',
        'remove_prior_repair':'DELETE FROM formal_repairs WHERE original=3945 AND retry<?',
        'remove_source_attempt':'DELETE FROM attempts WHERE slot=4276 AND slot<?'}.items():
        db.execute('SAVEPOINT rejection')
        try:
            db.execute(sql,(target,))
            guards[key]=reject(Ledger._repair_target,db,BATCH)
        except sqlite3.IntegrityError as exc:
            require(key=='relabel_as_original' and 'UNIQUE constraint failed' in str(exc),'其他数据库异常')
            guards[key]=str(exc)
        finally:
            db.execute('ROLLBACK TO rejection')
            db.execute('RELEASE rejection')
    require(tuple(no_issuance(db))==before and Ledger._repair_target(db,BATCH)==target,
            '反例遗留状态或错误登记尝试')
    return dict(before=actual,history=prior,attempt_rows=before[0],unexecuted_attempts=1,
                no_pending_attempts=True,negative_cases=guards,negative_count=len(guards),
                in_memory_only=dict(predecessor=4276,kind='retest',rep=3,result=None,issued=False,
                                    tested_invalid_review=True,delivery_refused=True))


def inspect():
    audit=read(HERE/'audit.json')
    pins={p:digest_file(p) for p in [LEDGER,BUDGET,PRIOR,SOURCE/'progress.jsonl']}
    require(pins[LEDGER]==audit['hashes'][str(LEDGER.relative_to(ROOT))] and
            pins[BUDGET]==audit['hashes'][str(BUDGET.relative_to(ROOT))] and
            pins[SOURCE/'progress.jsonl']==audit['work']['log_sha256'],'停派现场变动')
    with ReadLedger(STATE).transaction() as original,closing(sqlite3.connect(':memory:')) as db:
        require(original.execute('PRAGMA query_only').fetchone()[0]==1,'只读库要求')
        original.backup(db)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('BEGIN')
        try:
            summary=exercise(db)
        finally:
            db.rollback()
        require(db.execute('SELECT max(slot) FROM slots').fetchone()[0]==4276
                and not db.execute('SELECT 1 FROM formal_repairs WHERE original=4276').fetchone()
                and db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','内存演练未回滚')
    require(all(digest_file(p)==v for p,v in pins.items()),'只读演练前后摘要变化')
    return dict(diagnostic_only=True,allow_continue=False,signed_off=False,rolled_back=True,
                input_sha256={str(p.relative_to(ROOT)):v for p,v in pins.items()},**summary)


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2))
