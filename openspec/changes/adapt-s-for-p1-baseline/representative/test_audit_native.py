"""原生历史与发车前停派后重新预检的独立核对。"""
from contextlib import closing
import sqlite3

import pytest

import audit_native as audit


def inputs():
    special={'b':dict(implementation='P',frozen_cid='b'),'c':dict(implementation='P',frozen_cid='c')}
    bindings={'a':{},'b':dict(implementation='P',seal=audit.digest(special['b']))}
    return bindings,{'a'},{'a':{}},special,['b','c']


def test_unstarted_binding_reopens_in_special_instead_of_history():
    assert audit.reopen_groups(*inputs())==['b']


@pytest.mark.parametrize('bad',['missing','executed','entry','version','overlap','unbound','silently_removed'])
def test_unstarted_binding_cannot_disappear_or_replace_execution(bad):
    bindings,executed,old,special,required=inputs()
    if bad=='missing':
        del special['b']
    elif bad=='executed':
        executed.add('b')
    elif bad=='entry':
        special['b']['other']=True
    elif bad=='version':
        bindings['b']['implementation']='R'
    elif bad=='overlap':
        special['a']={}
        required.insert(0,'a')
    elif bad=='unbound':
        del bindings['a']
    elif bad=='silently_removed':
        del special['b']
        required.remove('b')
    with pytest.raises(ValueError):
        audit.reopen_groups(bindings,executed,old,special,required)


def test_only_closed_executed_records_count(monkeypatch,tmp_path):
    key='S/runs/tad-sim/batches.sqlite'
    path=tmp_path/key
    path.parent.mkdir(parents=True)
    monkeypatch.setattr(audit,'source_directory',lambda _:tmp_path)
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""CREATE TABLE slots(slot INTEGER, cid TEXT, result TEXT);
        INSERT INTO slots VALUES(1,'a','{"executed":true,"run_id":"key"}'),
            (2,'b',NULL),(3,'c','{"executed":false}');""")
    p=dict(source='closed',sha256={key:audit.sha(path.read_bytes())},records=[dict(slot=1,token='key')])
    assert audit.executed_groups(p)=={'a'}
    with pytest.raises(ValueError,match='实跑编号'):
        audit.executed_groups(dict(p,records=[dict(slot=1,token='wrong')]))
    with pytest.raises(ValueError,match='摘要变化'):
        audit.executed_groups(dict(p,sha256={key:'different'}))
    path.with_name('batches.sqlite-wal').touch()
    with pytest.raises(ValueError,match='未关闭'):
        audit.executed_groups(p)


def test_third_environment_rejects_substitution(tmp_path):
    source=audit.THIRD_SOURCE
    prior=audit.read(audit.EVIDENCE/f'checkpoint-R1-{source}.json')
    proof=audit.read(audit.EVIDENCE/f'migration-R1-{source}.json')
    ticket=dict(source=source,stage_index=2,transition=audit.digest(proof),
                implementation='5bee21aff1da94b657c840c2b2d86df77ee87b704d1127b783834530177b3e1b',
                environments=proof['new_environment'])
    path=tmp_path/'S/tools/tad_sim/module.py'
    path.parent.mkdir(parents=True)
    path.write_bytes((audit.source_directory('s-q11-a1yum0ew')/path.relative_to(tmp_path)).read_bytes())
    audit.third_environment(tmp_path,ticket,prior,proof)
    for edit in (dict(stage_index=1),dict(source='other'),dict(transition='bad'),
                 dict(implementation=prior['implementation']),dict(environments=proof['old_environment'])):
        with pytest.raises(ValueError):
            audit.third_environment(tmp_path,dict(ticket,**edit),prior,proof)
    for revised in (dict(proof,changed={}),dict(proof,count=429),
                    dict(proof,scenes=dict(list(proof['scenes'].items())[1:]))):
        with pytest.raises(ValueError):
            audit.third_environment(tmp_path,dict(ticket,transition=audit.digest(revised)),prior,revised)
    with pytest.raises(ValueError):
        audit.third_environment(tmp_path,ticket,dict(prior,records=prior['records'][:-1]),proof)
    path.write_bytes(path.read_bytes()+b'\n')
    with pytest.raises(ValueError,match='实载模块'):
        audit.third_environment(tmp_path,ticket,prior,proof)
