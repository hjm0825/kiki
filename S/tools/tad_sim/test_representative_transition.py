"""仅用临时证明和内存表验证一次性切段约束，不签发真实凭证。"""
from contextlib import closing
import json
import sqlite3

import pytest

from ego_config import encode
import formal
from formal import BATCH,digest
from formal_scene import BUNDLE
from probes.representative_post import deployment_environment
import representative_transition as transition


def entries(bundle=BUNDLE):
    basis=dict(id=49,scene_id=49,bundle=bundle,frozen_cid='cid',seed=55)
    binding=dict(parameters='retained')
    raw=dict(bundle_id=bundle,scene_digest='native',settings='unchanged')
    def checked(deploy):
        return [digest([binding,dict(raw,environment_sha256=deploy)])]
    old=dict(basis,checked=checked('v0'),implementation='original')
    prior=dict(basis,checked=checked('v1'),implementation='previous')
    current=dict(basis,checked=checked('v2'),implementation='current')
    item=dict(slot=104,kind='original',token='token')
    manifest=dict(campaign=dict(batch=BATCH,cid='cid',slot=104,kind='original'),binding=binding,
        run_id='token',request_id='token',formal=dict(scene_binding=digest(old)),mode='formal',
        status='complete',events_complete=True,recording='locked',
        snapshot=dict(raw,scene_digest='archive',native_scene_digest='native',environment_sha256='v0'))
    return old,prior,current,item,manifest


@pytest.mark.parametrize('bundle',[BUNDLE,'business'])
def test_refreeze_changes_only_environment(bundle):
    old,prior,current,item,m=entries(bundle)
    label='standard' if bundle==BUNDLE else 'other'
    def check(data,original=old):
        return transition.check_record(item,data,prior,original,{label:'v1'},{label:'v2'})
    assert [check(m)]==current['checked']
    for change in [dict(status='recording'),dict(mode='pilot'),dict(request_id='wrong'),dict(events_complete=False),
                   dict(snapshot=dict(m['snapshot'],settings='different')),
                   dict(snapshot=dict(m['snapshot'],environment_sha256='v1')),
                   dict(campaign=dict(m['campaign'],slot=105))]:
        with pytest.raises(ValueError):
            check(dict(m,**change))
    other=dict(old,seed=54)
    with pytest.raises(ValueError):
        check(dict(m,formal=dict(scene_binding=digest(other))),other)


@pytest.fixture
def ledger(tmp_path,monkeypatch):
    old,prior,current,*_=entries()
    for name,value in [('implementation',lambda base=None:'current')]:
        monkeypatch.setattr(formal,name,value)
    source='s-q11-00000000'
    proof=dict(version='Q28-R1',source=source,count=2,previous='previous',scenes={'cid':dict(
        seal=digest(prior),before=prior['checked'],after=current['checked'],
        records={'a':digest(old),'b':digest(prior)})})
    monkeypatch.setattr(transition,'PIN',digest(proof))
    (tmp_path/transition.NAME).write_text(json.dumps(proof))
    (tmp_path/'prior-archives.json').write_text(json.dumps([str(tmp_path/source/'S/runs/tad-sim')]))
    with closing(sqlite3.connect(':memory:')) as db, closing(sqlite3.connect(':memory:')) as source_db:
        db.row_factory=source_db.row_factory=sqlite3.Row
        db.executescript("""
        CREATE TABLE formal_prior_bindings(token PRIMARY KEY,data,seal);
        CREATE TABLE formal_scenes(batch,cid,data,seal);
        CREATE TABLE slots(slot PRIMARY KEY,batch,cid);
        CREATE TABLE attempts(id PRIMARY KEY,slot,result);
        """)
        with db:
            db.execute('INSERT INTO formal_scenes VALUES(?,?,?,?)',(BATCH,'cid',encode(prior),digest(prior)))
            db.execute('INSERT INTO formal_prior_bindings VALUES(?,?,?)',('a',encode(old),digest(old)))
            for i,token in enumerate(['a','b','cancelled']):
                db.execute('INSERT INTO slots VALUES(?,?,?)',(i,BATCH,'cid'))
                db.execute('INSERT INTO attempts VALUES(?,?,?)',(token,i,encode(dict(executed=i<2))))
        db.backup(source_db)
        yield tmp_path,db,source_db,proof,prior,current


def test_first_migration_keeps_earliest_record(ledger):
    path,db,source,proof,prior,current=ledger
    with db:
        transition.migrate(db,path,(BATCH,'cid'),prior,current)
    transition.verify_history(source,db,proof)
    assert db.execute('SELECT seal FROM formal_scenes').fetchone()[0]==digest(current)
    assert {r[0] for r in db.execute('SELECT token FROM formal_prior_bindings')}=={'a','b'}
    for change in ["DELETE FROM formal_prior_bindings WHERE token='a'",
                   "UPDATE formal_prior_bindings SET data='{}' WHERE token='b'",
                   "INSERT INTO formal_prior_bindings VALUES('c','{}','x')",
                   "UPDATE attempts SET id='unseen' WHERE id='b'"]:
        with pytest.raises(ValueError), db:
            db.execute(change)
            transition.verify_history(source,db,proof)


@pytest.mark.parametrize('change',['source','proof','unfinished','foreign','old','current','cid','scope'])
def test_forged_migration_cannot_write(ledger,change):
    path,db,source,proof,prior,current=ledger
    if change=='source':
        (path/'prior-archives.json').write_text('["/a/other/S/runs/tad-sim"]')
    if change=='proof':
        (path/transition.NAME).write_text(json.dumps(dict(proof,count=1)))
    if change=='unfinished':
        db.execute("UPDATE attempts SET result=NULL WHERE id='b'")
    if change=='foreign':
        db.execute("UPDATE attempts SET id='altered' WHERE id='b'")
    if change=='old':
        prior=dict(prior,seed=56)
    if change=='current':
        current=dict(current,checked=prior['checked'])
    if change=='cid':
        current=dict(current,frozen_cid='different')
    with pytest.raises(ValueError), db:
        transition.migrate(db,path,('wrong' if change=='scope' else BATCH,'cid'),prior,current)
    assert [tuple(r) for r in db.execute('SELECT * FROM formal_prior_bindings')]==[
            tuple(r) for r in source.execute('SELECT * FROM formal_prior_bindings')]


def test_per_run_deployment_cannot_reuse_other_binding(monkeypatch):
    monkeypatch.setattr(formal,'implementation',lambda base:'current')
    new=dict(standard='v2',other='different')
    monkeypatch.setattr(transition,'environments',lambda root:(new,{}))
    m=dict(campaign=dict(cid='cid',batch=BATCH),snapshot=dict(bundle_id=BUNDLE,environment_sha256='v2'),
           formal=dict(condition_id='S01-example',condition_sha256='cid'))
    ticket=dict(stage_index=0,preview_only=False,scope=['cid'],environments=new,implementation='current')
    assert deployment_environment(None,ticket,m)=='v2'
    for update in [dict(stage_index=1),dict(preview_only=True),dict(scope=[]),dict(environments={}),
                   dict(implementation='not-current')]:
        with pytest.raises(ValueError):
            deployment_environment(None,dict(ticket,**update),m)
    for update in [dict(bundle_id='alternate'),dict(environment_sha256='different')]:
        with pytest.raises(ValueError):
            deployment_environment(None,ticket,dict(m,snapshot=dict(m['snapshot'],**update)))
