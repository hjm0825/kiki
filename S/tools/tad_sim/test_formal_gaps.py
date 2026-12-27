"""冻结清单缺口边界、已有实测优先级和整批回滚。全部使用临时台账。"""
import gzip
import json
from pathlib import Path

import pytest

from campaign import Ledger
import formal
import formal_gate
import formal_gaps as gaps

ROOT=Path(__file__).resolve().parents[3]
EVIDENCE=ROOT/formal_gate.DOCS


@pytest.fixture
def proof():
    return json.loads((EVIDENCE/'formal/confirmed-gaps.json').read_bytes())


@pytest.fixture
def ledger(tmp_path,monkeypatch):
    rows,_,config,rules=formal.stage_files(tmp_path,ROOT)
    out=Ledger(tmp_path)
    key=out.save(formal.options(),rows)
    monkeypatch.setattr(formal_gate,'review',lambda state:dict(rules,platform=formal.CHECKS,
        pilot=config['pilot'],plan_sha256=formal.PLAN,evidence='fixture'))
    monkeypatch.setattr(formal_gate,'check_stamp',lambda state,evidence:None)
    out.create(key,formal.BATCH,'formal')
    return out


def test_selected_is_strict_and_preserves_counterexamples(proof):
    plan=json.loads(gzip.decompress((EVIDENCE/'conditions/plan.json.gz').read_bytes()))
    assert formal.digest(proof)==gaps.PROOF
    selected=gaps.select(plan)
    assert selected==proof['groups'] and len(selected)==82
    assert not ({1219,1272,1336} & {group['ordinal'] for group in selected})
    assert {group['ordinal'] for group in selected if group['category']=='S09'}=={1286,1292,1337}
    plan['slots'][4008]['rep']=2
    with pytest.raises(ValueError,match='计划|位置'):
        gaps.select(plan)


def test_book_without_execution(ledger,proof):
    assert gaps.book(ledger,proof)==246
    assert gaps.book(ledger,proof)==0
    rows=ledger.positions(formal.BATCH)
    assert len(rows)==4026
    marked=[r for r in rows if r['result']]
    assert len(marked)==246 and all(not r['result']['executed'] and r['result']['algorithm']=='不支持'
                                   and r['result']['platform']=='待判定' and r['result']['owner']=='算法'
                                   and 'run_id' not in r['result'] for r in marked)
    with ledger.transaction() as db:
        assert db.execute('SELECT count(*) FROM attempts').fetchone()[0]==0
    with pytest.raises(ValueError,match='隔离目录'):
        gaps.record(ROOT,ledger.path.parent)


@pytest.mark.parametrize('fault',['proof','other','attempt','retest','bind','alias'])
def test_conflict_is_atomic(ledger,proof,fault):
    last=proof['groups'][-1]
    cid=last['cid']
    with ledger.transaction() as db:
        if fault=='proof':
            last['basis']='area'
        if fault=='other':
            db.execute("""UPDATE slots SET result=? WHERE slot=?""",
                       (json.dumps(dict(platform='通过',algorithm='失败',reason='collision')),last['slots'][-1]))
        if fault=='attempt':
            db.execute("INSERT INTO attempts(id,slot,result) VALUES('old',?,'{}')",(last['slots'][-1],))
        if fault=='retest':
            db.execute("""INSERT INTO slots(batch,cid,side,rep,kind,result)
                       VALUES(?,?,0,1,'retest','{}')""",(formal.BATCH,cid))
        if fault=='bind':
            db.execute("INSERT INTO formal_scenes VALUES(?,?,'{}','x')",(formal.BATCH,cid))
        if fault=='alias':
            db.execute("UPDATE batches SET stage='pilot'")
    before=ledger.positions(formal.BATCH)
    with pytest.raises(ValueError):
        gaps.book(ledger,proof)
    assert before==ledger.positions(formal.BATCH)


def test_direction_is_disjoint_and_cannot_override(ledger,proof):
    import formal_direction as right
    new=right.build(ROOT)
    assert formal.digest(new)==right.PROOF
    assert [r['slots'] for r in new['groups']]==[[4,5,6],[247,248,249]]
    assert gaps.book(ledger,proof)==246
    before=ledger.positions(formal.BATCH)
    assert gaps.book(ledger,new)==6 and gaps.book(ledger,new)==0
    rows=ledger.positions(formal.BATCH)
    assert [row['slot'] for row,old in zip(rows,before) if row!=old]==[4,5,6,247,248,249]
    assert all(not row['result'] for row in rows if 244<=row['slot']<=246)
    assert gaps.book(ledger,proof)==0
    new['groups'][1]['slots']=[244,245,246]
    with pytest.raises(ValueError,match='依据'):
        gaps.book(ledger,new)


def test_direction_conflict_rolls_back_both_groups(ledger):
    import formal_direction as right
    new=right.build(ROOT)
    with ledger.transaction() as db:
        db.execute("INSERT INTO attempts(id,slot,result) VALUES('existing',249,'{}')")
    before=ledger.positions(formal.BATCH)
    with pytest.raises(ValueError,match='覆盖'):
        gaps.book(ledger,new)
    assert ledger.positions(formal.BATCH)==before
