"""在私有临时数据库使用真实 Ledger 的分歧、复测及停派修复逻辑。"""
import json

import pytest

from batch_runtime import reference
from campaign import Ledger
from campaign_gate import COUNTS
from ego_config import encode
from formal import APPROVAL,BATCH,INITIAL,digest
from representative_s04 import selected
from representative_s04_replay import ledger_identity


class Case:
    def __init__(self,tmp_path):
        self.ledger = Ledger(tmp_path)
        self.last = 3*sum(COUNTS.values())
        self.row = selected()[1837]
        self.cid = digest(self.row)
        self.binding = dict(scene_id=17)
        self.snapshot = dict(scene_id=17,scene_digest='native')
        self.entry = dict(frozen_cid=self.cid,scene_id=17,id=17,revision=2,defaults_revision=1,scope=APPROVAL,
                          checked=[digest([self.binding,self.snapshot])])
        with self.ledger.transaction() as db:
            db.execute('INSERT INTO configs VALUES(?,?)',('plan','{}'))
            db.execute('INSERT INTO batches(id,config,stage,rules) VALUES(?,?,?,?)',(BATCH,'plan','formal','{}'))
            db.execute('INSERT INTO conditions VALUES(?,?,?)',('plan',self.cid,encode(self.row)))
            db.execute('INSERT INTO formal_scenes VALUES(?,?,?,?)',(BATCH,self.cid,encode(self.entry),digest(self.entry)))
            db.executemany('INSERT INTO slots(slot,batch,cid,rep,side,kind) VALUES(?,?,?,?,?,?)',
                [(1836+i,BATCH,self.cid,i,0,'original') for i in (1,2,3)]+[(self.last,BATCH,'other',3,0,'original')])

    def begin(self,n):
        token = f'{n:032x}'
        with self.ledger.transaction() as db:
            job = dict(db.execute('SELECT * FROM slots WHERE slot=?',(n,)).fetchone())
            db.execute('INSERT INTO attempts(id,slot) VALUES(?,?)',(token,n))
        ref = reference(dict(job,versions=INITIAL))
        ref.update(scene_id=17,revision=2,defaults_revision=1)
        return dict(request_id=token,campaign=ref,binding=self.binding,
                    snapshot=dict(self.snapshot,native_scene_digest='native',scene_digest='sealed'),
                    formal=dict(scope=APPROVAL,condition_sha256=self.cid,plan='plan',scene_binding=digest(self.entry)))

    def commit(self,item,verdict='通过',halt=False):
        outcome = dict(algorithm=verdict,platform='通过',run_id=item['request_id'],audit='verified',locked=True,
                       executed=True,storage={'record':True})
        if halt:
            outcome.update(halt='停派测试',platform='执行中断')
        self.ledger._commit(dict(item['campaign'],id=item['request_id']),outcome)

    def inspect(self,item):
        with self.ledger.transaction() as db:
            return ledger_identity(db,item,self.row)

    def diagnostics(self):
        for n in (1837,1838,1839):
            self.commit(self.begin(n),'失败' if n==1838 else '通过')
        return self.last+1

    def edit(self,sql,*params):
        with self.ledger.transaction() as db:
            db.execute(sql,params)


@pytest.fixture
def case(tmp_path):
    return Case(tmp_path)


def test_original_and_historical_bindings(case):
    active = case.begin(1839)
    assert case.inspect(active)==dict(slot=1839,rep=3,kind='original',source_slots=[1837,1838,1839],
                                      ancestry=[],submitted=False)
    case.commit(active)
    assert case.inspect(active)['submitted']
    case.edit('INSERT INTO formal_prior_bindings VALUES(?,?,?)',active['request_id'],encode(case.entry),
              digest(case.entry))
    case.edit("UPDATE formal_scenes SET data='{}',seal='changed'")
    assert case.inspect(active)['submitted']
    case.edit("UPDATE formal_prior_bindings SET seal='wrong'")
    with pytest.raises(ValueError,match='当次绑定'):
        case.inspect(active)


@pytest.mark.parametrize('field,value',[('rep',True),('kind','diagnostic'),('slot',1838),('side',1),
                                        ('defaults_revision',2),('scene_id',18),('cid','other')])
def test_campaign_cannot_claim_a_different_slot(case,field,value):
    active = case.begin(1837)
    active['campaign'][field] = value
    with pytest.raises(ValueError):
        case.inspect(active)


def test_diagnostic_uncommitted_and_committed(case):
    first = case.diagnostics()
    for i in range(7):
        item = case.begin(first+i)
        meta = case.inspect(item)
        assert meta['kind']=='diagnostic' and meta['rep']==i+1 and not meta['ancestry']
        case.commit(item)
        assert case.inspect(item)['submitted']
    case.edit('DELETE FROM attempts WHERE slot=?',1839)
    with pytest.raises(ValueError,match='对应已提交'):
        case.inspect(item)


@pytest.mark.parametrize('change',['wrong_count','without_disagreement','wrong_original','missing_source'])
def test_bad_diagnostic_generation(case,change):
    first = case.diagnostics()
    item = case.begin(first)
    if change=='wrong_count':
        case.edit('UPDATE slots SET rep=8 WHERE slot=?',first+6)
    if change=='without_disagreement':
        with case.ledger.transaction() as db:
            value = json.loads(db.execute('SELECT result FROM slots WHERE slot=1838').fetchone()[0])
            value['algorithm'] = '通过'
            for table in ('slots','attempts'):
                db.execute(f'UPDATE {table} SET result=? WHERE slot=1838',(encode(value),))
    if change=='wrong_original':
        case.edit('UPDATE slots SET rep=4 WHERE slot=1839')
    if change=='missing_source':
        case.edit('UPDATE slots SET result=NULL WHERE slot=1837')
    with pytest.raises(ValueError):
        case.inspect(item)


def test_regular_retest_and_repair_chain(case):
    origin = case.diagnostics()
    follow = case.begin(case.ledger.retest(1839))
    meta = case.inspect(follow)
    assert meta['kind']=='retest' and meta['rep']==1 and meta['ancestry'][0]['slot']==1839
    case.commit(follow)
    diagnostic = case.begin(origin)
    case.commit(diagnostic,'执行中断',halt=True)
    retry = case.ledger.repair_formal(origin,diagnostic['request_id'],'临时测试复核')
    attempt = case.begin(retry)
    assert case.inspect(attempt)['ancestry'][0]['kind']=='diagnostic'
    case.commit(attempt,'执行中断',halt=True)
    second = case.begin(case.ledger.repair_formal(retry,attempt['request_id'],'再次复核'))
    meta = case.inspect(second)
    assert meta['rep']==3 and [v['slot'] for v in meta['ancestry']]==[retry,origin]
    assert [v['review'] for v in meta['ancestry']]==['再次复核','临时测试复核']
    case.edit("UPDATE formal_repairs SET review='  ' WHERE original=?",origin)
    with pytest.raises(ValueError,match='停派复核'):
        case.inspect(second)


@pytest.mark.parametrize('change',['foreign','loop','broken','not_submitted','diagnostic_without_review','count'])
def test_retest_chain_corruption(case,change):
    origin = case.diagnostics()
    case.commit(case.begin(origin))
    retry = case.ledger.retest(1837)
    active = case.begin(retry)
    if change in ('foreign','loop','diagnostic_without_review'):
        parent = {'foreign':case.last,'loop':retry,'diagnostic_without_review':origin}[change]
        case.edit('UPDATE retests SET original=? WHERE slot=?',parent,retry)
    elif change=='broken':
        case.edit('DELETE FROM retests WHERE slot=?',retry)
    elif change=='count':
        case.edit('UPDATE slots SET rep=2 WHERE slot=?',retry)
        active['campaign']['rep'] = 2
    else:
        case.edit('UPDATE slots SET result=NULL WHERE slot=1837')
    with pytest.raises(ValueError):
        case.inspect(active)
