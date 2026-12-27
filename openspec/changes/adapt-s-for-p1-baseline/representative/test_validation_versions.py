"""只在临时目录合成脚本、迁移底稿与单车票。真正执行 migration_review.files 的字节比较。"""
import json
import sys
from types import SimpleNamespace

import pytest

import validation_versions as v

r,w,m=v.r,v.stop,v.migration
LATE=m.CODE+'probes/representative_wait_missing.py'
RUNTIME='adapter/tad_ros_runtime.py'


def write(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(data,ensure_ascii=False))


def deploy(root,label):
    for key in [m.CODE+'desktop', 'maps']:
        (root/key).mkdir(parents=True)
    items={}
    for key in m.VALIDATION_FILES|{m.CODE+'representative_guard.py',m.CODE+'probes/representative_writer.py'}:
        body=(label if key in m.VALIDATION_FILES else 'common').encode()
        path=root/key
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(body)
        items[key]=r.sha(body)
    version=r.digest({k:d for k,d in items.items() if not k.startswith(m.CODE+'probes/representative_')})
    revision=r.digest({'representative_guard.py':items[m.CODE+'representative_guard.py']})
    return dict(implementation=version,revision=revision,support={},environments=label,
                writer_review=items[m.CODE+'probes/representative_writer.py'])


@pytest.fixture
def copies(tmp_path,monkeypatch):
    # 仅替换 S 的文件读取依赖，不载入 S 的服务或查找实际副本。
    monkeypatch.setitem(sys.modules,'representative_guard',SimpleNamespace(SCRIPTS=['representative_guard.py']))
    monkeypatch.setitem(sys.modules,'release_store',SimpleNamespace(digest_file=lambda p:r.sha(p.read_bytes())))
    runs=tmp_path/'S/runs'
    evidence=tmp_path/'evidence'
    monkeypatch.setattr(r,'RUNS',runs)
    for module in (r,w):
        monkeypatch.setattr(module,'EVIDENCE',evidence)
    old=runs/w.SOURCE
    before=deploy(old/'S','old')
    deploy(runs.parent,'new')
    monkeypatch.setattr(w,'TICKET',r.digest(before))
    monkeypatch.setattr(w,'RUNTIME',[r.sha(b'old'),r.sha(b'new')])
    queue=dict(next=4266,full_plan_next=4266,queue=[4266,*w.PENDING,*w.DIAGNOSTICS])
    write(old/'prepare',before)
    write(old/'next-stage.json',queue)
    records=[dict(token=str(n),source=w.SOURCE) for n in range(538)]
    bindings={str(n):dict(seal='bound') for n in range(102)}
    ck=dict(source=w.SOURCE,implementation=before['implementation'],bindings=bindings,records=records,
            next_stage_digest=r.digest(queue),representative=dict(ticket=w.TICKET,used_ns=w.CLOSED_NS))
    def path(d):
        return evidence/f'checkpoint-R1-{d.name}.json'
    write(path(old),ck)
    scenes={k:dict(seal='bound',before=['a'],after=['b'],records={}) for k in bindings}
    for n in range(538):
        scenes[str(n%102)]['records'][str(n)]='lock'
    proof=dict(source=w.SOURCE,count=538,checkpoint=r.digest(ck),previous=ck['implementation'],scenes=scenes,
               old_environment='old',new_environment='new',changed={'tad_ros_runtime.py':w.RUNTIME})
    write(evidence/f'migration-R1-{w.SOURCE}.json',proof)
    monkeypatch.setattr(w,'MIGRATION',r.digest(proof))
    dirs=[]
    prior=old
    for i,(slot,kind,rep) in enumerate([*w.VALIDATION,(4260,'diagnostic',3)]):
        d=runs/f's-q11-test000{i}'
        dirs.append(d)
        t=dict(deploy(d/'S','new'),out=d.name,source=prior.name,checkpoint=r.sha(path(prior).read_bytes()),
               pause_after=1,preview_only=False,stage_index=2,transition=None,used_ns=w.CLOSED_NS+i,
               next=slot,full_plan_next=slot,queue=w.pending_after(i)[1],reopen=list(range(8)),
               pending_originals=w.PENDING,available_originals=w.PENDING,selected_executed=206,
               waiting_for_integration=81,new_rechecks=[])
        if not i:
            t.update(wait_retry=4266,transition=w.MIGRATION)
            write(d/m.STATE/'representative-migration.json',proof)
        write(d/'prepare',t)
        write(d/'dispatch',t)
        records.append(dict(slot=slot,kind=kind,token=f'token{i}',source=d.name))
        write(path(d),dict(source=d.name,previous=prior.name,implementation=t['implementation'],last_event='暂停',
                           representative=dict(ticket=r.digest(t)),before_after_equal=True,services=[],pending_attempts=0,
                           records=records,last_dispatch=[dict(slot=slot,cid=w.CID,rep=rep,token=f'token{i}')]))
        prior=d
    return dirs


def test_all_copies_and_exact_limit(copies):
    for i,d in enumerate(copies[:3],1):
        result=v.inspect(d.name)
        assert [z['slot'] for z in result['copies']]==[4266,4258,4259][:i]
        assert {z['files'] for z in result['copies']}=={result['expected']}
    with pytest.raises(ValueError,match='最多'):
        v.inspect(copies[3].name)


def test_uncovered_script_change_detected_even_if_ticket_hashes_hold(copies):
    # 该脚本不计入 S.implementation、revision 或 support，但须逐副本保持实际同版。
    path=copies[1]/'S'/LATE
    path.write_bytes(b'changed')
    m.files(copies[1]/'S',r.read(copies[1]/'prepare'))
    with pytest.raises(ValueError,match='representative_wait_missing'):
        v.inspect(copies[2].name)


def test_added_script_duplicate_migration_and_adapter(copies):
    first,second,third,_=copies
    (third/'S'/m.CODE/'probes/representative_extra.py').write_bytes(b'added')
    with pytest.raises(ValueError,match='extra'):
        v.inspect(third.name)
    write(second/m.STATE/'representative-migration.json',{})
    with pytest.raises(ValueError,match='重复迁移'):
        v.inspect(second.name)
    (r.RUNS.parent/RUNTIME).write_bytes(b'unexpected')
    with pytest.raises(ValueError,match='版本'):
        v.inspect(first.name)
