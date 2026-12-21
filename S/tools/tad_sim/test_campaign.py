from copy import deepcopy
import pytest
from campaign import Ledger, preview


def inputs(n=20, dual=False):
    rows = [dict(id=i, name=f'静态{i}', zone='静态区', category='S01', seed=42,
                 tasks=['去', '返']) for i in range(1, n+1)]
    options = dict(name='复测', by='zone', selected=['静态区'], repeats=3,
                   versions=[dict(planning=v, control='C1.0.0')
                             for v in ['P2.0.0', 'P2.1.0'][:1+dual]])
    return options, rows


@pytest.mark.parametrize('by', ['zone','category','id'])
@pytest.mark.parametrize('dual', [False,True])
def test_selection(tmp_path, by, dual):
    db = Ledger(tmp_path)
    opt, rows = inputs(20,dual)
    opt.update(by=by, selected=list(dict.fromkeys(r[by] for r in rows)))
    rows.append(dict(id=21,zone='其他',category='S02'))
    before = deepcopy(rows)
    key = db.save(opt,rows)
    plan = db.read(key)
    assert plan == preview(opt,rows)
    assert (plan['planned'], plan['pairs']) == ((120,60) if dual else (60,0))
    db.create(key,'第一次')
    db.create(key,'第一次')
    opt['versions'][-1]['planning']='P2.2.0'
    new = db.save(opt,rows)
    assert new != key and db.read(key)==plan
    assert db.read(new)['options']['versions'][-1]['control']=='C1.0.0'
    with pytest.raises(ValueError,match='冲突'):
        db.create(new,'第一次')
    slots=db.positions('第一次')
    assert len({(s['cid'],s['rep'],s['side']) for s in slots}) == plan['planned']
    assert rows == before


def run_part(db, ident, runner, limit=3, reserve=10):
    return db.dispatch('b',ident,runner,limit=limit,reserve=reserve,estimate=1)


def recorded(job, status='通过'):
    return dict(run_id=job['id'],locked=True,platform='通过',algorithm=status)


@pytest.mark.parametrize('written',[True,False])
def test_resume(tmp_path, written):
    db = Ledger(tmp_path)
    db.create(db.save(*inputs(1)), 'b')
    calls = []
    def drive(job):
        assert job['recording']=='locked' and job['data']['seed']==42
        assert job['data']['tasks'].pop(0)=='去' and job['data']['tasks']==['返']
        if job['recover']:
            assert job['id']==calls[0]
            return recorded(job,'失败') if written else None
        assert job['id'] not in calls
        calls.append(job['id'])
        if len(calls)==1:
            raise OSError('模拟停电')
        return recorded(job, '失败' if job['rep']==1 else '通过')
    assert '空间' in run_part(db,'a',drive,reserve=10**18)['warning'] and not calls
    with pytest.raises(OSError):
        run_part(db,'b',drive)
    db = Ledger(tmp_path)
    assert run_part(db,'b',drive)['warning'] and len(calls)==1
    assert run_part(db,'c',drive,2)==run_part(db,'c',drive,2)==dict(completed=2,warning='')
    assert db.progress('b')['remaining']==1
    run_part(db,'d',drive,1)
    assert len(calls)==(3 if written else 4)
    assert db.progress('b')['failed']==1 and db.progress('b')['passed']==2
    with db.transaction() as conn:
        rows = conn.execute('SELECT * FROM attempts ORDER BY rowid').fetchall()
        if not written:
            assert rows[1]['parent']==calls[0] and '中断' in rows[0]['result']
        assert all(r['result'] for r in rows)


def test_missing_lock(tmp_path):
    db=Ledger(tmp_path)
    db.create(db.save(*inputs(1)), 'b')
    with pytest.raises(ValueError,match='锁定'):
        run_part(db,'a',lambda job: dict(recorded(job),locked=False))
    assert db.progress('b')['remaining']==3


def test_real_archive_recovery(tmp_path):
    from types import SimpleNamespace
    from batch_runtime import run_one,reference
    from history import RunArchive,read_run
    from retention import change
    db=Ledger(tmp_path)
    options,rows=inputs(1)
    rows[0].update(revision=1,defaults_revision=0)
    db.create(db.save(options,rows),'b')
    job=db._next('b')
    service=SimpleNamespace(runs=tmp_path/'runs')
    manifest=dict(mode='batch',recording='locked',version='P1',snapshot={},step_ms=50,
                  campaign=dict(reference(job),scene_id=1,revision=1,defaults_revision=0))
    archive=RunArchive(service.runs,manifest,job['id'])
    job['recover']=True
    with pytest.raises(ValueError,match='写入'):
        run_one(service,job)
    archive.interrupt('调度断开')
    assert read_run(service.runs,job['id']).locked
    with pytest.raises(ValueError,match='锁定'):
        change(service.runs,dict(run_id=job['id'],locked=False,request_id='unlock',revision=0))
    result=run_one(service,job)
    assert result['platform']=='执行中断' and result['halt']
    job['cid']='无关'
    with pytest.raises(ValueError,match='身份'):
        run_one(service,job)


def test_loading_and_halt(tmp_path):
    from retention import begin,end
    from types import SimpleNamespace
    from batch_runtime import run_one
    db=Ledger(tmp_path)
    options,rows=inputs(1)
    rows[0].update(revision=1,defaults_revision=0)
    db.create(db.save(options,rows),'b')
    job=db._next('b')
    runs=tmp_path/'runs'
    runs.mkdir()
    marker=begin(runs,job['id'])
    with pytest.raises(ValueError,match='加载'):
        run_one(SimpleNamespace(runs=runs),dict(job,recover=True))
    end(marker,runs/job['id'],'')
    run_part(db,'a',lambda j:dict(recorded(j),halt='成员错误'))
    with pytest.raises(ValueError,match='复核'):
        run_part(db,'b',recorded)
