"""只在内存里安排 4026 个原始位置。验证不能改选样、提早跨段、跳过诊断或冒认重开。"""
from contextlib import closing
import json
import sqlite3

import pytest

from formal import BATCH, approved
from representative import SOURCE, CHANGE, read
import representative_stages as stages
from representative_guard import allowed


def test_editor_requires_one_ego_at_the_registered_pose():
    from representative_cases import check_editor
    pose=[160.,370.,0.]
    ego=dict(kind='ego',id='ego',xy=(160.+1e-9,370.))
    data=dict(bundle='yard',base={},actors=[ego])
    check_editor(data,'yard',pose)
    for fields in (dict(bundle='other'),dict(base={'x':1}),dict(actors=[]),
                   dict(actors=[ego,ego]),dict(actors=[dict(ego,id='other')]),
                   dict(actors=[dict(ego,kind='vehicle')]),dict(actors=[dict(ego,xy=None)]),
                   dict(actors=[dict(ego,xy=(161.,370.))])):
        with pytest.raises(ValueError):
            check_editor(dict(data,**fields),'yard',pose)


@pytest.fixture(scope='module')
def frozen():
    return approved(SOURCE/'S/runs/tad-sim')[:2]


@pytest.fixture
def db(frozen):
    with closing(sqlite3.connect(':memory:')) as db:
        db.row_factory=sqlite3.Row
        db.executescript("""
          CREATE TABLE slots(slot INTEGER PRIMARY KEY,batch,kind,cid,side,rep,result);
          CREATE TABLE formal_scenes(batch,cid);
          CREATE TABLE attempts(result,id,slot);
          CREATE TABLE retests(slot INTEGER PRIMARY KEY,original);
          CREATE TABLE formal_repairs(original,retry,review);
        """)
        known=read(CHANGE/'representative/selection.json')['positions']
        past=set(known['实跑']+known['缺口'])
        for i,row in enumerate(frozen[0]):
            cid=stages.digest(row)
            for repeat in (1,2,3):
                n=i*3+repeat
                db.execute('INSERT INTO slots VALUES(?,?,?,?,?,?,?)',
                           (n,BATCH,'original',cid,0,repeat, '{}' if n in past else None))
        yield db


def finish(db,ticket):
    db.executemany("UPDATE slots SET result='{}' WHERE slot=?",[(n,) for n in ticket['queue']])


def test_plan_all_segments_without_issuing(db,frozen):
    plan=read(CHANGE/'representative/selection.json')
    expected=plan['positions']
    complete=[]
    for i in (0,1,2):
        ticket=stages.schedule(db,*frozen)
        stages.compare(ticket,dict(ticket,revision='sample'))
        assert ticket['stage_index']==i and sorted(allowed(*frozen,i))==ticket['scope']==ticket['reopen']
        assert ticket['queue']==ticket['pending_originals'] and ticket['selected_executed']==len(complete)
        if i==0:
            assert ticket['queue']==expected['首段待准入']
        else:
            assert ticket['full_plan_next']==106 and ticket['next']==ticket['queue'][0]
        for k,v in [('stage_index',True),('scope',[]),('next',106),('queue',[106]),('reopen',[])]:
            with pytest.raises(ValueError):
                stages.compare(ticket,dict(ticket,**{k:v}))
        assert not set(ticket['queue']).intersection(expected['延期']+complete)
        complete.extend(ticket['queue'])
        finish(db,ticket)
    end=stages.schedule(db,*frozen)
    assert end['stage_index'] is None and end['next'] is None and not end['queue']
    waiting=[n for b in end['blocked'] for n in b['slots']]
    assert len(waiting)==end['waiting_for_integration'] and all(b['reasons'] for b in end['blocked'])
    assert sorted(complete+waiting)==sorted(expected['首段待准入']+expected['待接入'])
    assert db.execute('SELECT count(*) FROM slots WHERE result IS NULL').fetchone()[0]==3363+len(waiting)
    with pytest.raises(ValueError):
        stages.compare(end,end)


def test_earlier_diagnostic_precedes_switch(db,frozen):
    first=stages.schedule(db,*frozen)
    finish(db,first)
    cid,=db.execute('SELECT cid FROM slots WHERE slot=103').fetchone()
    db.execute('INSERT INTO formal_scenes VALUES(?,?)',(BATCH,cid))
    for i,v in enumerate(('失败','证据不足','失败')):
        db.execute('UPDATE slots SET result=? WHERE slot=?',(json.dumps(dict(executed=True,algorithm=v)),103+i))
    for i in range(1,8):
        db.execute('INSERT INTO slots VALUES(?,?,?,?,?,?,NULL)',(4107+i,BATCH,'diagnostic',cid,0,i))
    result=stages.schedule(db,*frozen)
    assert result['stage_index']==0 and result['queue']==list(range(4108,4115))
    assert result['next']==result['full_plan_next']==4108 and not result['pending_originals']
    finish(db,result)
    assert stages.schedule(db,*frozen)['stage_index']==1


def test_unrelated_attempt_or_binding_is_a_hard_stop(db,frozen):
    db.execute('INSERT INTO attempts(result) VALUES(NULL)')
    with pytest.raises(ValueError,match='未决'):
        stages.schedule(db,*frozen)
    db.execute('DELETE FROM attempts')
    db.execute('INSERT INTO formal_scenes SELECT batch,cid FROM slots WHERE slot=106')
    with pytest.raises(ValueError,match='额外'):
        stages.schedule(db,*frozen)
    for i in (True,-1,3,'0',None):
        with pytest.raises(ValueError,match='阶段选择'):
            allowed(*frozen,i)


def test_cannot_borrow_a_static_exception(frozen):
    scopes,_=stages.inventory(*frozen)
    with pytest.raises(ValueError,match='静障方向例外'):
        stages.inventory(frozen[0],frozen[1]|{next(iter(scopes[1]))})


def test_registration_ignores_only_legacy_ancestors_and_rejects_empty_new_ticket(tmp_path,monkeypatch):
    from probes import formal_representative_check as check
    base=tmp_path/'source'
    out=tmp_path/'runs/next'
    base.mkdir()
    (base/'prepare').touch()
    out.mkdir(parents=True)
    (out/'prepare').write_text('{}')
    ancestors=[out,base]
    monkeypatch.setattr(check,'SOURCE',base)
    monkeypatch.setattr(check,'lineage',lambda *_:[d/'S/runs/tad-sim' for d in ancestors])
    assert list(check.registered(out))==[]
    (out/'prepare').write_text('')
    with pytest.raises(ValueError,match='缺少准入凭证'):
        list(check.registered(out))
    (out/'prepare').write_text('{}')
    ancestors.pop()
    with pytest.raises(ValueError,match='103'):
        list(check.registered(out))


def untriggered(db,frozen,first=256,status='未触发'):
    if first==256:
        finish(db,stages.schedule(db,*frozen))
    cid,=db.execute('SELECT cid FROM slots WHERE slot=?',(first,)).fetchone()
    db.execute('INSERT INTO formal_scenes VALUES(?,?)',(BATCH,cid))
    for n in range(first,first+3):
        token=f'{n:032x}'
        value=json.dumps(dict(run_id=token,executed=True,algorithm=status,platform='通过',
                       locked=True,audit='verified',condition=cid,triggered=status=='证据不足',reason=status,
                       outcome=dict(collision=False),storage=dict(format='test')))
        db.execute('UPDATE slots SET result=? WHERE slot=?',(value,n))
        db.execute('INSERT INTO attempts VALUES(?,?,?)',(value,token,n))
    return cid


def test_paused_after_first_ordinary_retry_stops_with_next_one_pending(db,frozen):
    from campaign import Ledger
    import representative_recheck as review
    cid=untriggered(db,frozen)
    untriggered(db,frozen,625)
    scope=allowed(*frozen,0)
    info=stages.schedule(db,*frozen)
    review.issue(db,scope,info['new_rechecks'])
    n,other=info['queue']
    fault=json.dumps(dict(run_id='sample',executed=True,halt='停派',algorithm='证据不足',platform='证据不足'))
    db.execute('UPDATE slots SET result=? WHERE slot=?',(fault,n))
    db.execute('INSERT INTO attempts VALUES(?,?,?)',(fault,'sample',n))
    with pytest.raises(ValueError):
        stages.schedule(db,*frozen)
    repair=other+1
    db.execute("INSERT INTO slots VALUES(?,?,'retest',?,0,2,NULL)",(repair,BATCH,cid))
    db.execute('INSERT INTO retests VALUES(?,?)',(repair,n))
    db.execute('INSERT INTO formal_repairs VALUES(?,?,?)',(n,repair,'已复核'))
    ticket=stages.schedule(db,*frozen)
    assert ticket['next']==ticket['full_plan_next']==Ledger._repair_target(db,BATCH)==repair
    assert ticket['queue']==[repair,other] and not ticket['new_rechecks']
    value=json.dumps(dict(run_id='repaired',executed=True,locked=True,audit='verified',
                          platform='通过',storage=dict(format='test')))
    db.execute('UPDATE slots SET result=? WHERE slot=?',(value,repair))
    db.execute('INSERT INTO attempts VALUES(?,?,?)',(value,'repaired',repair))
    assert stages.schedule(db,*frozen)['queue']==[other]


def test_single_followup_before_switch_preserving_all_originals(db,frozen):
    import representative_recheck as review
    from representative_guard import pending
    cid=untriggered(db,frozen)
    source=db.execute("SELECT result FROM slots WHERE cid=? ORDER BY rep",(cid,)).fetchall()
    ticket=stages.schedule(db,*frozen)
    assert ticket['stage_index']==0 and ticket['queue']==[4027] and ticket['full_plan_next']==106
    planned=ticket['new_rechecks']
    assert len(planned)==1 and planned[0]['original']==256
    scope=allowed(*frozen,0)
    with pytest.raises(ValueError):
        review.issue(db,scope,[dict(planned[0],original=259)])
    with pytest.raises(ValueError):
        review.issue(db,allowed(*frozen,1),planned)
    review.issue(db,scope,planned)
    assert pending(db,scope)[0]['slot']==4027 and review.check_link(db,4027,scope)==planned[0]
    assert stages.schedule(db,*frozen)['new_rechecks']==[]
    with pytest.raises(ValueError):
        review.issue(db,scope,planned)
    db.execute('UPDATE retests SET original=257 WHERE slot=4027')
    with pytest.raises(ValueError):
        pending(db,scope)
    db.execute('UPDATE retests SET original=256 WHERE slot=4027')
    finish(db,ticket)
    assert db.execute("SELECT result FROM slots WHERE cid=? AND kind='original' ORDER BY rep",
                      (cid,)).fetchall()==source
    assert stages.schedule(db,*frozen)['stage_index']==1


@pytest.mark.parametrize('key,value',[('collision',True),('audit','pending'),('locked',False),
    ('drift',True),('triggered',True),('halt','x'),('condition','another'),('platform','证据不足'),
    ('rejected',True),('actual_failures',{'boundary':500})])
def test_original_integrity_and_safety_prior_to_followup(db,frozen,key,value):
    untriggered(db,frozen)
    stored=json.loads(db.execute('SELECT result FROM slots WHERE slot=257').fetchone()[0])
    if key=='collision':
        stored['outcome'][key]=value
    else:
        stored[key]=value
    for table in ('attempts','slots'):
        db.execute(f'UPDATE {table} SET result=? WHERE slot=257',(json.dumps(stored),))
    with pytest.raises(ValueError):
        stages.schedule(db,*frozen)


@pytest.mark.parametrize('status',['未触发','证据不足'])
def test_delivery_rebuilds_untriggered_requests_from_closed_originals(db,frozen,status):
    from probes.formal_representative_check import check_rechecks
    cid=untriggered(db,frozen,status=status)
    fixed=read(CHANGE/'representative/selection.json')
    condition=next(g['condition'] for g in fixed['groups'] if g['first']==256)
    originals=[dict(r,result=json.loads(r['result']),data=condition)
               for r in db.execute('SELECT * FROM slots WHERE cid=? ORDER BY slot',(cid,))]
    retry=dict(originals[0],slot=4108,kind='retest',retest_of=256,result=None)
    rows=originals+[retry]
    info=stages.schedule(db,*frozen)
    items=[dict(info['new_rechecks'][0],slot=4108)]
    ticket=dict(info,new_rechecks=items,queue=[4108],next=4108,selection=stages.digest(fixed))
    assert items[0]['purpose']==f'三次均{status}，按原条件独立补测一次'
    registered=dict(event='同条件补测登记',records=items)
    started=dict(event='开始',slot=4108)
    history=[(ticket,[registered,started])]
    assert check_rechecks(rows,fixed,history)==[4108]
    for bad in ([],history*2,[(ticket,[started,registered])],[(ticket,[started])],
                [(dict(ticket,scope=[]),[registered])],[(dict(ticket,queue=[4109]),[registered])]):
        with pytest.raises(ValueError):
            check_rechecks(rows,fixed,bad)
    for changed in (dict(retry,retest_of=257),dict(retry,side=1),dict(retry,rep=2)):
        with pytest.raises(ValueError):
            check_rechecks(originals+[changed],fixed,history)
    originals[2]['result']['reason']='different'
    with pytest.raises(ValueError):
        check_rechecks(rows,fixed,history)
