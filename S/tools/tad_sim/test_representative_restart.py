"""关闭后续采反例。临时台账，禁止启动仿真实例或写入原库。"""
from contextlib import closing
import json
import sqlite3
import subprocess
from types import SimpleNamespace

import pytest

from campaign import Ledger
from formal import BATCH, GIB, digest
from formal_archive import ReadLedger
from probes import representative_native as native
from probes import representative_run as cli
from probes import representative_server as server
from probes import representative_verify as verifier
from representative import SOURCE
import representative_budget as budget
import representative_guard as guard


def test_pending_retest_is_not_created_again(tmp_path):
    with ReadLedger(SOURCE/'S/runs/tad-sim').transaction() as db, closing(sqlite3.connect(tmp_path/'batches.sqlite')) as dest:
        db.backup(dest)
    ledger = Ledger(tmp_path)
    job = ledger._next(BATCH)
    assert job['slot']==104
    token = job['id']
    result = dict(run_id=token, executed=True, halt='停派', platform='证据不足', algorithm='证据不足')
    ledger._commit(job,result)
    proof = dict(original=token, slot=104, frame_count=1000, archive_sha256='A', result_sha256=digest(result),
                 write_queue={}, renewal_only=True)
    safety = dict(token=token, frames=1000, entry=dict(slot=104,archive='A',result=digest(result)),
                  unresolved=[], violations={})
    cli.write(tmp_path/'position-104.json',proof)
    safe = tmp_path/'safety-104.json'
    cli.write(safe,safety)
    probe = dict(sync_ms=[1.25]*200,ok=True,free=100*GIB)
    review = dict(original=token,original_digest=digest(proof),probes=[probe,probe])
    target = ledger.repair_formal(104,token,json.dumps(review,ensure_ascii=False))
    assert target==4108
    with ledger.transaction() as db:
        def verify(priority=target):
            return verifier.repairs(db, priority, [105,target], [106], tmp_path)
        assert verify()==104
        (tmp_path/'verified').mkdir()
        path=tmp_path/'position-104.json'
        local=tmp_path/'verified/position-104.json'
        path.rename(local)
        assert verifier.repairs(db,target,[105,target],[106],tmp_path,tmp_path)==104
        cli.write(path,dict(proof,original='bad'))
        with pytest.raises(ValueError,match='安全凭证'):
            verifier.repairs(db,target,[105,target],[106],tmp_path,tmp_path)
        local.replace(path)
        with pytest.raises(ValueError,match='优先'):
            verify(105)
        for key,value in [('violations',{'boundary':1}),('unresolved',[1]),('token','wrong'),('frames',999)]:
            safe.write_text(json.dumps(dict(safety,**{key:value})))
            with pytest.raises(ValueError,match='安全凭证'):
                verify()
        safe.write_text(json.dumps(safety))
        review['probes'][1]=dict(probe,ok=False,sync_ms=[100]*200)
        db.execute('UPDATE formal_repairs SET review=? WHERE original=104',(json.dumps(review),))
        with pytest.raises(ValueError,match='补测链接|未连续通过'):
            verify()
        assert db.execute('SELECT max(slot) FROM slots').fetchone()[0]==4108


def test_budget_chain_cannot_hide_truncated_tail():
    ticket = dict(budget_format=2,budget='anchor',source='source',out='copy',used_ns=7)
    head = dict(source='source',point='副本前',used_ns=7,completed=9)
    check = dict(source='copy',point='派发前',completed=9,slot=104)
    forecast = dict(source='copy',point='每十次',completed=10,slot=104,forecast={'remaining':310})
    chain = [dict(hash=h,data=d) for h,d in [('anchor',head),('start',check),('ten',forecast)]]
    log = [dict(event='派发预算',slot=104,head='start',completed=9),dict(event='开始',slot=104),
           dict(event='容量预测',head='ten',completed=10,forecast=forecast['forecast']),
           dict(event='暂停',budget='ten')]
    budget.reconcile_budget(chain,ticket,log,closing=True)
    closed = chain+[dict(hash='closed',data=dict(source='copy',point='收尾'))]
    budget.reconcile_budget(closed,ticket,log,closing=False)
    for broken,record in [(chain[:1],log),(chain[:2],log),(chain,log[:-1]+[dict(log[-1],budget='start')]),
                          (chain[:2],log[:2]+[dict(log[-1],budget='start')]),(chain,log[1:])]:
        with pytest.raises(ValueError):
            budget.reconcile_budget(broken,ticket,record,closing=True)


def test_pause_while_waiting_for_final_gate(tmp_path,monkeypatch):
    def cancel(out,*_):
        (out/'pause').touch()
        raise subprocess.CalledProcessError(1,['check'])
    monkeypatch.setattr(cli,'approve',cancel)
    assert not cli.release(tmp_path,{}, {}, {})
    assert not (tmp_path/'dispatch').exists()
    (tmp_path/'pause').unlink()
    def error(*_):
        raise ValueError('摘要变化')
    monkeypatch.setattr(cli,'approve',error)
    with pytest.raises(ValueError,match='摘要变化'):
        cli.release(tmp_path,{}, {}, {})


def test_finish_low_disk_and_terminal_heartbeat(tmp_path,monkeypatch):
    monkeypatch.setattr(native.shutil,'disk_usage',lambda _:SimpleNamespace(free=51*GIB-1))
    native.pause_if_low(tmp_path)
    ticket = {'x':1}
    cli.write(tmp_path/'dispatch',ticket)
    assert guard.permit(tmp_path,ticket,0)=='收到暂停'
    log = server.Journal(tmp_path)
    log('开始',slot=104)
    with pytest.raises(ValueError,match='监测'):
        cli.heartbeat(tmp_path,{},ticket)
    log('暂停',reason='低盘')
    cli.heartbeat(tmp_path,{},ticket)
    assert not (tmp_path/'watch.json').exists()


def test_elapsed_through_incident_seal_excludes_cooldown(tmp_path,monkeypatch):
    steps = iter([100,150,180,510])
    monkeypatch.setattr(server.time,'monotonic_ns',lambda:next(steps))
    log = server.Journal(tmp_path)
    log('开始',slot=104)
    log('归档对账',result=dict(completed=1,warning='运动中拒控或任务错配'))
    log('拒控留档',slot=104)
    log('复核后复测',slot=104,retry=4108)
    assert log.elapsed==guard.usage(guard.events(tmp_path),0)==80


def test_additional_support_is_pinned(monkeypatch):
    scripts = cli.support()
    assert set(scripts)=={'post','native','verify'}
    actual=cli.digest_file
    monkeypatch.setattr(cli,'digest_file',lambda path: 'changed' if path==scripts['post'] else actual(path))
    with pytest.raises(ValueError,match='旁路'):
        cli.support()
