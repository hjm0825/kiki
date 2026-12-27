"""离线调度试验。隔离临时 SQLite，禁止进入 run_one。"""
from contextlib import closing
import json
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest

from campaign import Ledger
from formal import APPROVAL, BATCH, GIB, approved, digest
from formal_archive import ReadLedger
from representative import SOURCE
import representative_guard as guard
from probes import representative_run as cli
from probes import representative_server as server


def test_pause_source_is_first_writer_only(tmp_path):
    guard.request_pause(tmp_path,'SIGTERM')
    assert (tmp_path/'pause').exists()
    path=tmp_path/'pause-request.json'
    orig=path.read_bytes()
    guard.request_pause(tmp_path,'控制器收尾')
    assert path.read_bytes()==orig and json.loads(orig)['origin']=='SIGTERM'
    manual=tmp_path/'manual'
    manual.mkdir()
    (manual/'pause').touch()
    guard.request_pause(manual,'本段结束')
    assert not (manual/'pause-request.json').exists()


@pytest.fixture
def copy(tmp_path, monkeypatch):
    state = SOURCE/'S/runs/tad-sim'
    with ReadLedger(state).transaction() as db, closing(sqlite3.connect(tmp_path/'batches.sqlite')) as dest:
        db.backup(dest)
    ledger = Ledger(tmp_path)
    scope = guard.allowed(*approved(state)[:2])
    with ledger.transaction() as db:
        with pytest.raises(ValueError, match='未选'):
            guard.pending(db, scope)  # 旧库曾绑定至 126
        db.execute("""DELETE FROM formal_scenes WHERE cid NOT IN
                   (SELECT cid FROM slots WHERE json_extract(result,'$.executed')=1)""")
    ticket = dict(used_ns=0, next=104, budget='A')
    cli.write(tmp_path/'dispatch', ticket)
    cli.write(tmp_path/'watch.json', dict(ticket=digest(ticket), ns=time.monotonic_ns(), alive=guard.WATCHERS))
    monkeypatch.setattr(server, 'run_one', lambda *_: pytest.fail('离线不得发车'))
    monkeypatch.setattr(server, 'check_writer', lambda *_: dict(ok=True, sync_ms=[1]))
    monkeypatch.setattr(server, 'host_io', lambda: (0.,0))
    monkeypatch.setattr(server, 'dirty_bytes', lambda: None)
    class OfflineBudget:
        last = 'A'
        previous = dict(completed=0)
        def __init__(self,*args):
            self.receipts = 0
        def verify(self):
            pass
        def check(self, point, used, slot, **kwargs):
            if point=='派发前':
                self.receipts += 1
            return dict(stop=None, bytes=0, required_bytes=GIB, forecast={}, completed=self.receipts)
    monkeypatch.setattr(server, 'Capacity', OfflineBudget)
    monkeypatch.setattr(guard.shutil, 'disk_usage', lambda _: SimpleNamespace(free=100*GIB))
    return ledger, scope, ticket


def test_closed_preview(monkeypatch):
    monkeypatch.setattr(cli, 'latest', lambda:(SOURCE,'103',0))
    result = cli.prepare()
    assert result['next'] == 104 and result['selection'] == cli.SELECTION
    assert result['queue'][:5] == [104, 105, 244, 245, 246]
    assert len(result['queue']) == 41 and result['queue'][-1] == 627
    coverage = cli.coverage(SOURCE)
    assert coverage['original']['valid'] == coverage['original']['triggered'] == 90
    assert coverage['original']['executed'] == 100
    assert coverage['selected']['planned'] == 311 and coverage['selected']['executed'] == 0


def test_whole_stage_without_simulation(copy, tmp_path, monkeypatch):
    ledger, scope, ticket = copy
    dispatched = []
    checked = []
    def reopen(row):
        with ledger.transaction() as db:
            db.execute('INSERT INTO formal_scenes VALUES(?,?,?,?)', (BATCH, digest(row), '{}', 'test'))
    def record(service, book, job, log, gate):
        assert not gate()
        assert checked == dispatched
        dispatched.append(job['slot'])
        with book.transaction() as db:
            db.execute("UPDATE slots SET result='{}' WHERE slot=?", (job['slot'],))
        log.elapsed = 1000
    monkeypatch.setattr(server, 'dispatch_one', record)
    monkeypatch.setattr(server, 'wait_for_review', lambda out, log, ticket, n, gate: checked.append(n))
    assert server.collect(SimpleNamespace(state=tmp_path), tmp_path, server.Journal(tmp_path),
                          ticket, ledger, scope, reopen) is None
    assert checked == dispatched == cli.rehearse(SOURCE)[2]
    assert [v['completed'] for v in guard.events(tmp_path) if v['event']=='容量预测'] == [10,20,30,40]
    with ledger.transaction() as db:
        assert db.execute("SELECT count(*) FROM slots WHERE result IS NULL").fetchone()[0] == 3363+270


@pytest.mark.parametrize('event', ['pause', 'elapsed', 'disk', 'monitor', 'expired', 'wrong', 'exception', 'slow'])
def test_guards(copy, tmp_path, monkeypatch, event):
    ledger, scope, ticket = copy
    if event == 'pause':
        (tmp_path/'pause').touch()
    if event == 'elapsed':
        ticket['used_ns'] = guard.BUDGET
    if event == 'disk':
        monkeypatch.setattr(guard.shutil, 'disk_usage', lambda _: SimpleNamespace(free=51*GIB-1))
    if event == 'wrong':
        ticket['next'] = 106
    if event == 'slow':
        monkeypatch.setattr(server, 'check_writer', lambda *_: dict(ok=False, sync_ms=[51]))
    (tmp_path/'dispatch').write_text(json.dumps(ticket))
    (tmp_path/'watch.json').write_text(json.dumps(dict(ticket=digest(ticket),
        ns=0 if event == 'expired' else time.monotonic_ns(), alive=[] if event == 'monitor' else guard.WATCHERS)))
    calls = []
    def record(*args):
        calls.append(args[2]['slot'])
        raise RuntimeError('模拟拒控')
    monkeypatch.setattr(server, 'dispatch_one', record)
    def run():
        return server.collect(SimpleNamespace(state=tmp_path), tmp_path, server.Journal(tmp_path),
                              ticket, ledger, scope, None)
    if event in ('monitor', 'expired', 'exception'):
        with pytest.raises(RuntimeError):
            run()
    elif event == 'wrong':
        with pytest.raises(ValueError, match='首个代表'):
            run()
    else:
        assert run()
    assert calls == ([104] if event == 'exception' else [])


@pytest.mark.parametrize('pressure,seconds',[(0,0),(.49,0),(.5,4),(5,7),(10,25),(None,0)])
def test_settle_after_budget_never_retries_failed_writer(copy,tmp_path,monkeypatch,pressure,seconds):
    ledger, scope, ticket=copy
    clock=[0.]
    calls=[]
    monkeypatch.setattr(server,'time',SimpleNamespace(monotonic=lambda:clock[0],
        sleep=lambda sec:clock.__setitem__(0,clock[0]+sec),time=time.time,monotonic_ns=time.monotonic_ns))
    def io():
        count=clock[0] if pressure==10 else min(clock[0],3) if pressure==5 else 0
        return None if pressure is None else (pressure,int(count*50000))
    monkeypatch.setattr(server,'host_io',io)
    def writer(state,n):
        calls.append((state,n,clock[0]))
        return dict(ok=False,sync_ms=[1.]*199+[50.])
    monkeypatch.setattr(server,'check_writer',writer)
    assert server.collect(SimpleNamespace(state=tmp_path),tmp_path,server.Journal(tmp_path),
                          ticket,ledger,scope,None)=='写盘延迟超限'
    assert calls==[(tmp_path,200,seconds)]
    logs=guard.events(tmp_path)
    assert [l['event'] for l in logs]==['派发预算','发车写盘检查']
    assert logs[1]['scheduling']==dict(avg10=pressure,budget_io_us=None if pressure is None else 0,
                                       waited_ms=seconds*1000)
    assert logs[1]['max_ms']==50. and logs[1]['frames']==200 and not logs[1]['ok']


def test_pause_while_disk_busy(copy,tmp_path,monkeypatch):
    ledger,scope,ticket=copy
    monkeypatch.setattr(server,'time',SimpleNamespace(monotonic=time.monotonic,time=time.time,monotonic_ns=time.monotonic_ns,
        sleep=lambda _:guard.request_pause(tmp_path,'用户暂停')))
    monkeypatch.setattr(server,'host_io',lambda:(5.,10))
    monkeypatch.setattr(server,'check_writer',lambda *_:pytest.fail('暂停后不得开始写盘检查'))
    assert server.collect(SimpleNamespace(state=tmp_path),tmp_path,server.Journal(tmp_path),
                          ticket,ledger,scope,None)=='收到暂停'
    assert [v['event'] for v in guard.events(tmp_path)]==['派发预算']


def pressure_clock(monkeypatch, counter, *, dirty=True):
    clock=[0.]
    def advance(sec):
        assert 0<sec<=1
        clock[0]+=sec
    def io():
        value=counter(clock[0])
        return None if value is None else (1.,int(value))
    monkeypatch.setattr(server,'time',SimpleNamespace(monotonic=lambda:clock[0],
            sleep=advance,time=time.time,monotonic_ns=time.monotonic_ns))
    monkeypatch.setattr(server,'host_io',io)
    monkeypatch.setattr(server,'dirty_bytes',lambda:int(clock[0]*(64<<20)) if dirty else None)
    return clock


@pytest.mark.parametrize('pressure,seconds,end',[
    (lambda t: t*100000,300,'到时'),
    (lambda t: min(t,180)*100000,195,'阻塞回落'),
    (lambda t: min(t,180)*100000+50000*(t>180),195,'阻塞回落'),
    (lambda t: min(t,180)*100000+50001*(t>180),196,'阻塞回落'),
    (lambda t: min(t,180)*100000+max(t-180,0)*1000,195,'阻塞回落'),
    (lambda t: 200001 if t>=178 else 0,193,'阻塞回落'),
    (lambda t: 200000 if t>=178 else 0,180,None),
    (lambda t: 400000 if t>=165 else 0,180,None),
    (lambda t: 0,180,None),
    (lambda t: None if t>=182 else t*100000,182,'计数不可用'),
    (lambda t: 0 if t>=182 else t*100000,182,'计数不可用'),
    (lambda t: None if t>=170 else t*100000,170,None),
])
def test_pressure_tail_never_retries_formal_write(copy,tmp_path,monkeypatch,pressure,seconds,end):
    ledger,scope,ticket=copy
    clock=pressure_clock(monkeypatch,pressure)
    calls=[]
    def probe(state,n):
        calls.append((state,n,clock[0]))
        return dict(ok=False,sync_ms=[1.]*199+[50.])
    monkeypatch.setattr(server,'check_writer',probe)
    assert server.collect(SimpleNamespace(state=tmp_path),tmp_path,server.Journal(tmp_path),
                          ticket,ledger,scope,None)=='写盘延迟超限'
    assert calls==[(tmp_path,200,seconds)]
    before,final=guard.events(tmp_path)
    assert before['event']=='派发预算' and final['event']=='发车写盘检查' and not final['ok']
    timing=final['scheduling']
    assert timing['waited_ms']==1000*seconds
    if end is None:
        assert 'pressure_wait' not in timing
    else:
        proof=timing['pressure_wait']
        assert proof['begin_ns']==180*10**9 and proof['end_ns']==seconds*10**9
        assert proof['end']==end and proof['full_us']>200000
        assert proof['samples']==sorted(proof['samples'])


@pytest.mark.parametrize('reason',['收到暂停','累计采集已到 24 小时','空间不足','监测丢失'])
def test_pressure_tail_checks_gate_every_second(monkeypatch,reason):
    clock=pressure_clock(monkeypatch,lambda t:t*100000)
    ticks=[]
    def gate():
        ticks.append(clock[0])
        if clock[0]>=189:
            if reason=='监测丢失':
                raise RuntimeError(reason)
            return reason
    if reason=='监测丢失':
        with pytest.raises(RuntimeError,match=reason):
            server.settle_io(gate,None,True)
    else:
        assert server.settle_io(gate,None,True)==(reason,None)
    assert ticks==list(range(1,190))


@pytest.mark.parametrize('first,dirty',[(True,False),(False,True)])
def test_pressure_tail_not_for_short_wait(monkeypatch,first,dirty):
    pressure_clock(monkeypatch,lambda t:t*100000,dirty=dirty)
    stop,detail=server.settle_io(lambda:None,None,first)
    assert stop is None and detail['waited_ms']==25000 and 'pressure_wait' not in detail


def test_pressure_window_does_not_count_extra_sample_or_overrun(monkeypatch):
    clock=pressure_clock(monkeypatch,lambda t:t*100000)
    clock[0]=180.01
    history=[(165*10**9,0),(166*10**9,210000),(180010000000,400000)]
    assert server.wait_for_pressure(lambda:None,0,history)==(None,None)
    # Gate checks take time as well. The clock never receives a second 120 s allowance.
    clock[0]=180.
    def costly_check():
        clock[0]+=0.25
    stop,proof=server.wait_for_pressure(costly_check,0,[(165*10**9,0),(180*10**9,18000000)])
    assert stop is None and proof['end']=='到时' and proof['end_ns']==300*10**9


@pytest.mark.parametrize('jump,finish',[(174,179),(175,190)])
def test_pressure_tail_first_quiet_interval_at_deadline(monkeypatch,jump,finish):
    clock=pressure_clock(monkeypatch,lambda t:300001 if t>=jump else 0)
    monkeypatch.setattr(server,'dirty_bytes',lambda:int(min(jump,clock[0])*(64<<20)))
    stop,result=server.settle_io(lambda:None,None,True)
    assert stop is None and result['waited_ms']==finish*1000
    assert ('pressure_wait' in result)==(jump==175)


def test_tail_keeps_last_gate_and_real_elapsed_time(monkeypatch):
    clock=pressure_clock(monkeypatch,lambda t:t*100000)
    clock[0]=180.
    def gate():
        clock[0]+=.3
    stop,proof=server.wait_for_pressure(gate,0,[(165*10**9,0),(180*10**9,18000000)])
    assert stop is None and proof['end']=='到时'
    assert 300*10**9<proof['end_ns']<=300300000001
    assert 92*10**9<proof['sleep_ns']<93*10**9
    assert proof['samples'][-2][0]<300*10**9


@pytest.mark.parametrize('delta,seconds',[(0,0),(49999,0),(50000,4),(1580000,4)])
def test_pressure_begins_during_budget_check(monkeypatch,delta,seconds):
    clock=[0.]
    monkeypatch.setattr(server,'time',SimpleNamespace(monotonic=lambda:clock[0],
        sleep=lambda sec:clock.__setitem__(0,clock[0]+sec)))
    monkeypatch.setattr(server,'host_io',lambda:(.05,4000000+delta))
    stop, result=server.settle_io(lambda:None,(.05,4000000))
    assert stop is None and result==dict(avg10=.05,budget_io_us=delta,waited_ms=seconds*1000)


@pytest.mark.parametrize('rates,pressure,seconds,last',[
    ([],0,5,0),([270.,200.,80.,16.,15.],0,9,0),
    ([0.,0.,0.,0.,16.,15.,0.,0.,0.,0.],0,10,0),
    ([0.]*12,4,9,0),([64.]*200,0,180,64),
])
def test_first_dispatch_waits_for_both_signals_and_probes_only_once(
        copy,tmp_path,monkeypatch,rates,pressure,seconds,last):
    ledger, scope, ticket=copy
    clock=[0.]
    calls=[]
    monkeypatch.setattr(server,'time',SimpleNamespace(monotonic=lambda:clock[0],
        sleep=lambda sec:clock.__setitem__(0,clock[0]+sec),time=time.time,monotonic_ns=time.monotonic_ns))
    monkeypatch.setattr(server,'host_io',lambda:(0.,50000 if pressure and clock[0]>=pressure else 0))
    monkeypatch.setattr(server,'dirty_bytes',lambda:int(sum(rates[:int(clock[0])])*(1<<20)))
    def writer(state,n):
        calls.append((state,n,clock[0]))
        return dict(ok=False,sync_ms=[.25]*199+[50.])
    monkeypatch.setattr(server,'check_writer',writer)
    assert server.collect(SimpleNamespace(state=tmp_path),tmp_path,server.Journal(tmp_path),
                          ticket,ledger,scope,None)=='写盘延迟超限'
    assert calls==[(tmp_path,200,seconds)]
    logs=guard.events(tmp_path)
    assert [l['event'] for l in logs]==['派发预算','发车写盘检查']
    detail=logs[-1]['scheduling']
    assert detail['waited_ms']==seconds*1000 and detail['peak_dirty_mib_s']==max(rates,default=0)
    assert detail['last_dirty_mib_s']==last and detail['quiet_ms']==(0 if seconds==180 else 5000)


@pytest.mark.parametrize('bad',[None,0])
def test_first_dispatch_counter_loss_returns_to_pressure_only(monkeypatch,bad):
    clock=[0.]
    monkeypatch.setattr(server,'time',SimpleNamespace(monotonic=lambda:clock[0],
        sleep=lambda sec:clock.__setitem__(0,clock[0]+sec)))
    monkeypatch.setattr(server,'host_io',lambda:(0.,0))
    vals=iter((100,bad))
    monkeypatch.setattr(server,'dirty_bytes',lambda:next(vals))
    stop,result=server.settle_io(lambda:None,(0.,0),first_car=True)
    assert stop is None and result['dirty_unavailable'] and result['waited_ms']==5000
    assert server.settle_io(lambda:None,(0.,0))[1]['waited_ms']==0


def test_first_dispatch_rechecks_pause_space_and_watcher_every_second(monkeypatch):
    clock=[0.]
    monkeypatch.setattr(server,'time',SimpleNamespace(monotonic=lambda:clock[0],
        sleep=lambda sec:clock.__setitem__(0,clock[0]+sec)))
    monkeypatch.setattr(server,'host_io',lambda:(0.,0))
    monkeypatch.setattr(server,'dirty_bytes',lambda:int(clock[0]*(128<<20)))
    for reason in ('收到暂停','空间不足','累计采集已到 24 小时'):
        called=[]
        def check():
            called.append(clock[0])
            return reason if len(called)==3 else None
        t=clock[0]
        assert server.settle_io(check,(0.,0),True)==(reason,None)
        assert called==[t+1,t+2,t+3]
    def lost():
        raise RuntimeError('监测中断')
    with pytest.raises(RuntimeError,match='监测中断'):
        server.settle_io(lost,(0.,0),True)


@pytest.mark.parametrize('line,value',[('nr_dirtied 12',49152),('nr_written 12',None),
    ('nr_dirtied -3',None),('nr_dirtied wrong',None),('nr_dirtied ',None)])
def test_dirty_bytes_read_only_optional(monkeypatch,line,value):
    monkeypatch.setattr(server,'Path',lambda name:SimpleNamespace(read_text=lambda:line))
    monkeypatch.setattr(server,'os',SimpleNamespace(sysconf=lambda _:4096))
    assert server.dirty_bytes()==value


def test_extra_positions(copy):
    ledger, scope, _ = copy
    with ledger.transaction() as db:
        row = guard.pending(db, scope)[0]
    valid = dict(algorithm='通过', executed=True)
    diag = dict(row, kind='diagnostic', slot=4108, rep=1)
    guard.verify_slot(diag, scope, [valid, valid, dict(valid, algorithm='失败')])
    with pytest.raises(ValueError):
        guard.verify_slot(diag, scope, [valid]*3)
    retry = dict(diag, kind='retest')
    with pytest.raises(ValueError):
        guard.verify_slot(retry, scope, [])
    guard.verify_slot(retry, scope, [], dict(row, result='{"halt":"停派"}'))
    for k, v in [('rep', 1), ('slot', 106), ('cid', 'unapproved'), ('side', 1), ('batch', 'other')]:
        with pytest.raises(ValueError):
            guard.verify_slot(dict(row, **{k:v}), scope, [])
    actual = dict(row, recover=False, stage='formal', recording='locked', rules=dict(scope=APPROVAL),
                  data=scope[row['cid']]['condition'])
    guard.verify_job(actual, row)
    with pytest.raises(ValueError):
        guard.verify_job(dict(actual, slot=106), row)
    with pytest.raises(ValueError):
        server.RestrictedControl.__new__(server.RestrictedControl).start(dict(token='other'))


def test_budget_carries_over():
    log = [dict(event='开始', ns=100), dict(event='归档对账', ns=109, result=dict(completed=1, warning=''))]
    spent = guard.usage(log, guard.BUDGET-5)
    assert spent == guard.BUDGET+4 and guard.reason(spent, False, 100*GIB, True)
    for bad in [log[:1], log[1:], log[:1]*2, [log[0], dict(log[1], result=dict(completed=1, warning='失败'))]]:
        with pytest.raises(ValueError):
            guard.usage(bad, 0)


def test_job_mismatch_stops_before_runner(copy, tmp_path):
    ledger, scope, _ = copy
    with ledger.transaction() as db:
        expected = guard.pending(db, scope)[0]
    def wrong(batch, ident, runner, **kwargs):
        actual = dict(expected, recover=False, stage='formal', recording='locked', rules=dict(scope=APPROVAL),
                      data=scope[expected['cid']]['condition'], slot=105)
        runner(actual)
    service = SimpleNamespace(lock=threading.Lock(), active_token=None)
    with pytest.raises(ValueError, match='派车与核准'):
        server.dispatch_one(service, SimpleNamespace(dispatch=wrong), expected, None, lambda: None)
    assert service.dispatching is None


@pytest.mark.parametrize('path', ['/api/v2/native', '/api/prepare', '/api/v2/batches', '/api/start'])
def test_http_observer_cannot_dispatch(path):
    replies = []
    server.Observer.do_POST(SimpleNamespace(path=path, reply=lambda code, _: replies.append(code)))
    assert replies == [403]


def test_pause_between_prepare_and_start(copy, tmp_path, monkeypatch):
    ledger, _, _ = copy
    service = server.RestrictedControl.__new__(server.RestrictedControl)
    service.lock, service.active_token, service.runs = threading.Lock(), None, tmp_path/'runs'
    with ledger.transaction() as db:
        expected = dict(db.execute('SELECT * FROM slots WHERE slot=104').fetchone())
    def dispatch(batch, ident, runner, **kwargs):
        job = ledger._next(batch)
        assert job['slot'] == 104
        runner(job)
    def run_one(control, job):
        (tmp_path/'pause').touch()
        control.start(dict(token=job['id']))
    monkeypatch.setattr(ledger, 'dispatch', dispatch)
    monkeypatch.setattr(server, 'run_one', run_one)
    def stop():
        return '暂停' if (tmp_path/'pause').exists() else None
    assert server.dispatch_one(service, ledger, expected, server.Journal(tmp_path), stop) == '暂停'
    assert [e['event'] for e in guard.events(tmp_path)] == ['启动前取消']
    with ledger.transaction() as db:
        assert not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone()
        assert db.execute('SELECT result FROM slots WHERE slot=104').fetchone()[0] is None
        assert json.loads(db.execute('SELECT result FROM attempts WHERE slot=104 ORDER BY rowid DESC').fetchone()[0])['executed'] is False


def test_only_reviewed_incident_counts():
    log = [dict(event='开始', ns=100, slot=104), dict(event='归档对账', ns=170,
           result=dict(completed=1, warning='运动中拒控或任务错配')), dict(event='拒控留档', ns=190, slot=104),
           dict(event='复核后复测', slot=104, retry=4108)]
    assert guard.usage(log, 12) == 102
    assert guard.usage(log, guard.BUDGET-80) == guard.BUDGET+10
    with pytest.raises(ValueError, match='拒控位置'):
        guard.usage(log[:2]+[dict(log[2],ns=169),log[3]],0)
    for bad in (log[:-1], log[:2]+log[-1:], log[:-1]+[dict(log[-1], slot=105)]):
        with pytest.raises(ValueError):
            guard.usage(bad, 12)


def test_known_retest_first(copy):
    ledger, scope, _ = copy
    job = ledger._next(BATCH)
    assert job['slot'] == 104
    ledger._commit(job, dict(run_id=job['id'], executed=True, halt='停派', platform='证据不足', algorithm='证据不足'))
    retry = ledger.repair_formal(104, job['id'], '离线验证关联')
    with ledger.transaction() as db:
        assert [row['slot'] for row in guard.pending(db, scope)] == [retry, 105]
        assert ledger._repair_target(db, BATCH) == retry


def test_quiet_window_before_deadline_preserves_a_single_strict_probe(copy,tmp_path,monkeypatch):
    ledger,scope,ticket=copy
    clock=pressure_clock(monkeypatch,lambda t:50000 if t>=5 else 0)
    monkeypatch.setattr(server,'dirty_bytes',lambda:int(min(clock[0],13)*(40<<20)))
    calls=[]
    def writer(state,n):
        calls.append((n,clock[0]))
        return dict(ok=False,sync_ms=[0.25]*199+[50.])
    monkeypatch.setattr(server,'check_writer',writer)
    assert server.collect(SimpleNamespace(state=tmp_path),tmp_path,server.Journal(tmp_path),
                          ticket,ledger,scope,None)=='写盘延迟超限'
    assert calls==[(200,15)]
    before,final=guard.events(tmp_path)
    timing=final['scheduling']
    assert timing['waited_ms']==15000 and timing['quiet_ms']==2000
    assert timing['quiet_window']['full_us']==50000 and 'pressure_wait' not in timing


@pytest.mark.parametrize('reason',['收到暂停','累计采集已到 24 小时','监测失效'])
def test_gate_wins_on_first_quiet_window(monkeypatch,reason):
    clock=pressure_clock(monkeypatch,lambda t:0)
    monkeypatch.setattr(server,'dirty_bytes',lambda:int(min(clock[0],13)*(36<<20)))
    assert server.settle_io(lambda:reason if clock[0]==15 else None,None,True)==(reason,None)


@pytest.mark.parametrize('case',['ok','pressure','dirty','rate','penultimate','one','time','late',
                                 'backward','counter','missing_sample','fast','partial'])
def test_early_check_rejects_ambiguous_and_high_load_windows(case):
    rows=[[i*10**9,50000 if i>=2 else 0,min(i,13)*(40<<20)] for i in range(16)]
    if case=='pressure':rows[-1][1]+=1
    if case=='dirty':
        for i,row in enumerate(rows):row[2]=min(i,13)*(720<<20)//13
    if case=='rate':rows[-1][2]+=16<<20
    if case=='penultimate':
        for row in rows[-2:]:row[2]+=16<<20
    if case=='one':
        for i,row in enumerate(rows):row[2]=int(i>=13)*(64<<20)
    if case=='time':rows[-1][0]=rows[-2][0]
    if case=='late':rows=[[i*10**9,0,min(i,178)*(32<<20)] for i in range(181)]
    if case=='backward':rows[9][1]=100
    if case=='counter':rows[3][2]=0
    if case=='missing_sample':del rows[5:7]
    if case=='fast':rows[6][0]-=1
    if case=='partial':rows.pop()
    proof=server.quiet_window(rows)
    assert bool(proof)==(case=='ok')
    if proof:assert proof['bursts']==13 and proof['start']==0
