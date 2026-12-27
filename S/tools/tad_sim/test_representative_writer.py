"""用临时台账和可控 I/O 验证原地写盘复核。无仿真、无真实请求或发车。"""
import copy
import json
import threading
import time
from types import SimpleNamespace

import pytest

from formal import BATCH,digest
from probes import representative_server as server
from probes import representative_writer as wr
from representative_guard import events,usage
from test_representative_run import copy as offline_ledger


def sample(value=.5):
    return dict(sync_ms=[.25]*199+[value],ok=value<50)


@pytest.mark.parametrize('bad',[-1,True,float('nan'),float('inf'),'1',None])
def test_invalid_sample_is_not_an_eligible_latency_stop(bad):
    probe=sample()
    probe['sync_ms'][88]=bad
    with pytest.raises(ValueError):
        wr.peak(probe)


@pytest.mark.parametrize('n',[0,199,201])
def test_must_read_every_sample(n):
    with pytest.raises(ValueError):
        wr.peak(dict(sync_ms=[1.]*n,ok=True))
    with pytest.raises(ValueError):
        wr.peak(dict(sample(50.),ok=True))
    assert wr.peak(sample(49.999))==49.999 and wr.peak(sample(50.))==50.


@pytest.fixture
def replay(tmp_path,monkeypatch):
    def run(rates=(1.,2.,49.999), fault='', warning=False):
        out=tmp_path
        ticket=dict(used_ns=124,writer_review='locked',scope=['cid'],boot={'id':'b'},out=out.name)
        job=dict(batch=BATCH,cid='cid',slot=1558,side=0,rep=1,kind='original')
        for k,v in [('prepare',ticket),('dispatch',ticket),('deployment.json',dict(ticket=ticket)),
                    ('before.json',dict(files={}))]:
            (out/k).write_text(json.dumps(v))
        log=server.Journal(out)
        cap=log.capacity=SimpleNamespace(last='h',evidence=out)
        svc=SimpleNamespace(lock=threading.Lock(),state=out/'S/runs/tad-sim',
                            active_token=None,authorized=None,dispatching=None)
        log('派发预算',head='h',completed=120,slot=1558)
        if warning:
            log('磁盘预警')
        controller=SimpleNamespace(WRITER='locked',boot_clock=lambda:ticket['boot'],
                                   protected=lambda:dict(files={}))
        seen=[]
        calls=[]
        table=dict(tables='same')
        monkeypatch.setattr(wr,'ledger_view',lambda *a:dict(table))
        def record_check(*args):
            seen.append('原件')
            if fault=='operator':
                raise ValueError('刻意破坏原件')
            return dict(hold=digest(args[2]),count=301,records='locked')
        monkeypatch.setattr(wr,'review',record_check)
        monkeypatch.setattr(wr,'permit',lambda *a:None)
        def tick(_):
            held=events(out)[-1]
            assert held['event']==wr.HELD
            nonce=held['nonce']
            if fault=='timeout':
                return
            with pytest.raises(ValueError):
                wr.operator(out,'0'*32,out,controller)
            if fault=='operator':
                with pytest.raises(ValueError):
                    wr.operator(out,nonce,out,controller)
            else:
                wr.operator(out,nonce,out,controller)
                with pytest.raises(ValueError):
                    wr.operator(out,nonce,out,controller)
                if fault=='foreign':
                    wr.answer_path(out,nonce).write_text('{"hold":"old"}')
        def ns():
            return time.monotonic_ns()+(901*10**9 if fault=='timeout' else 0)
        monkeypatch.setattr(wr,'time',SimpleNamespace(sleep=tick,monotonic_ns=ns))
        clock=[0.]
        if fault.startswith('tail_'):
            monkeypatch.setattr(server,'time',SimpleNamespace(monotonic=lambda:clock[0],
                sleep=lambda n:clock.__setitem__(0,clock[0]+n),time=time.time,monotonic_ns=time.monotonic_ns))
            monkeypatch.setattr(server,'host_io',lambda:(1.,int(clock[0]*100000)))
            monkeypatch.setattr(server,'dirty_bytes',lambda:int(clock[0]*(64<<20)))
        def gate():
            if (fault=='tail_rounds' and clock[0]>=184) or (fault=='tail_final' and clock[0]>=484):
                return '收到暂停'
            if fault=='pause' or (fault=='last_pause' and len(calls)==3):
                return '收到暂停'
            if fault=='heartbeat':
                raise RuntimeError('监测中断')
        def admit(*args):
            assert seen==['原件','原件','复检','复检']
            seen.append('准入')
            if fault=='entry':
                raise ValueError('场景变化')
            return dict(completed=120,used_ns=124,slot=1558,source=out.name,
                        stop='空间不足' if fault=='budget' else None)
        monkeypatch.setattr(wr,'admission',admit)
        def probe(path,n):
            assert path==svc.state and n==200 and len(calls)<3
            calls.append(n)
            seen.append('复检' if len(calls)<=2 else '末检')
            if len(calls)==3:
                if fault=='replace':
                    next(out.glob('writer-*.json')).write_text('{}')
                elif fault=='queue':
                    table['tables']='different'
                elif fault=='ticket':
                    (out/'dispatch').write_text('{}')
            return sample(rates[len(calls)-1])
        def settle(check,before,first_car):
            check()
            if fault.startswith('tail_'):
                return server.settle_io(check,before,first_car)
            return None,{}
        reason,before=wr.recover(svc,out,log,ticket,job,{},None,gate,124,120,False,
                                 sample(50.),{},settle,probe)
        if reason:
            log('暂停',reason=reason,budget=cap.last)
        else:
            assert before['slot']==1558
            log('开始',slot=1558,cid='cid',rep=1,token='new')
            log('回读',slot=1558,token='new',audit='verified')
            log('归档对账',result=dict(completed=1,warning=''))
        seq=events(out)
        wr.audit(ticket,seq)
        assert sum(v['event']=='派发预算' for v in seq)==1
        assert usage(seq,124)==(124 if reason else 124+seq[-1]['ns']-seq[-3]['ns'])
        return ticket,seq,reason,seen
    return run


@pytest.mark.parametrize('phase,probes',[('tail_rounds',0),('tail_final',2),('tail_ok',3)])
def test_pressure_wait_respects_writer_order_and_stops(replay,phase,probes):
    _,seq,stop,seen=replay(fault=phase)
    assert len([v for v in seen if v in ('复检','末检')])==probes
    assert ('准入' in seen)==(probes>=2)
    assert sum(v['event']=='开始' for v in seq)==int(phase=='tail_ok')
    if phase=='tail_ok':
        assert stop is None
        review,=[v for v in seq if v['event']==wr.REVIEW]
        final,=[v for v in seq if v['event']==wr.PROBE]
        for wait in (review['before_rounds'],final['scheduling']):
            assert wait['pressure_wait']['sleep_ns']==120*10**9 and wait['waited_ms']==300000
    else:
        assert stop=='收到暂停' and seq[-1]['event']=='暂停'


@pytest.mark.parametrize('warning',[True,False])
def test_single_new_authorization_in_same_budget(replay,warning):
    _,seq,stop,seen=replay(warning=warning)
    assert stop is None and seen==['原件','原件','复检','复检','准入','末检']
    assert sum(v['event']=='开始' for v in seq)==1
    assert len([v for v in seq if v['event']==wr.PROBE])==1


@pytest.mark.parametrize('rates,n,why',[
    ((50.,),1,'同盘复检超限'),((1.,50.),2,'同盘复检超限'),((1.,2.,50.),3,'写盘延迟超限')])
def test_first_second_or_last_failure_is_terminal(replay,rates,n,why):
    _,seq,stop,seen=replay(rates=rates)
    assert stop==why and seen.count('复检')+seen.count('末检')==n
    assert not any(v['event']=='开始' for v in seq)


@pytest.mark.parametrize('fault,n',[
    ('operator',0),('foreign',0),('timeout',0),('entry',2),('pause',0),
    ('budget',2),('replace',3),('queue',3),('ticket',3),('last_pause',3)])
def test_failed_review_has_no_dispatch(replay,fault,n):
    _,seq,stop,seen=replay(fault=fault)
    assert stop and seen.count('复检')+seen.count('末检')==n
    assert not any(v['event']=='开始' for v in seq)


def test_monitor_exception_is_never_a_writer_recovery(replay):
    with pytest.raises(RuntimeError,match='监测中断'):
        replay(fault='heartbeat')


@pytest.mark.parametrize('change',['reorder','round','missing','old','job','next','slot','attempt',
    'clock','false','memo','head','final','ticket','budget','duplicate'])
def test_history_cannot_rewrite_or_skip_a_failed_check(replay,change):
    ticket,seq,_,_=replay()
    before,held,review,final,start=seq[:5]
    if change=='reorder': seq[1:3]=reversed(seq[1:3])
    if change=='round': review['rounds'][0]['probe']=sample(50.)
    if change=='missing': review['rounds'].pop()
    if change=='old': review['nonce']='a'*32
    if change=='job': held['job']['cid']='wrong'
    if change=='next': start['slot']+=1
    if change=='slot': review['reserve']['slot']+=1
    if change=='attempt': seq.insert(3,copy.deepcopy(start))
    if change=='clock': review['admitted_ns']=review['rounds'][0]['ns']
    if change=='false': review['stop']='收到暂停'
    if change=='memo': review['response']['hold']='wrong'
    if change=='head': before['head']='wrong'
    if change=='final': final['probe']=sample(52.)
    if change=='ticket': ticket.pop('writer_review')
    if change=='budget': review['reserve']['used_ns']-=1
    if change=='duplicate': seq.extend(copy.deepcopy(seq))
    with pytest.raises(ValueError):
        wr.audit(ticket,seq)


@pytest.mark.parametrize('mode,expected,dispatches',[
    ('old','写盘延迟超限',0),('ok','测试结束',1),('second','同盘复检超限',0),
    ('last','写盘延迟超限',0),('stale','写盘原地复核未通过',0)])
def test_collect_single_dispatch_budget(offline_ledger,tmp_path,monkeypatch,mode,expected,dispatches):
    """走实际 collect 和当前队列，唯一的 dispatch_one 替身只记录位置。"""
    ledger,scope,ticket=offline_ledger
    out=tmp_path
    if mode!='old':
        ticket.update(writer_review='active',stage_index=1)
    for name in ('prepare','dispatch'):
        (out/name).write_text(json.dumps(ticket))
    (out/'deployment.json').write_text(json.dumps(dict(ticket=ticket)))
    (out/'watch.json').write_text(json.dumps(dict(ticket=digest(ticket),ns=time.monotonic_ns(),
        alive=['pressure','native','post','audit'])))
    svc=SimpleNamespace(state=out/'S/runs/tad-sim',lock=threading.Lock(),active_token=None,
                        dispatching=None,authorized=None)
    log=server.Journal(out)
    monkeypatch.setattr(server.Capacity,'evidence',out,raising=False)
    issued=[]
    def dispatch(svc,ledger,job,*args):
        issued.append(job['slot'])
        return '测试结束'
    monkeypatch.setattr(server,'dispatch_one',dispatch)
    monkeypatch.setattr(wr,'ledger_view',lambda *args:dict(binding='key'))
    def identity(held):
        return dict(hold=digest(held),records='catalog',count=181)
    monkeypatch.setattr(wr,'review',lambda a,b,c,d:identity(c))
    monkeypatch.setattr(wr,'admission',lambda *args:dict(slot=104,stop=None,bytes=0,required_bytes=1,
                                                        source=out.name,completed=0,used_ns=0))
    def answer(_):
        held=events(out)[-1]
        assert held['event']==wr.HELD
        wr.publish(wr.answer_path(out,held['nonce']),{} if mode=='stale' else identity(held))
    monkeypatch.setattr(wr,'time',SimpleNamespace(sleep=answer,monotonic_ns=time.monotonic_ns))
    probes=[]
    def probe(path,count):
        assert path==svc.state and count==200
        probes.append(count)
        if len(probes)==1 or (mode=='second' and len(probes)==3) or (mode=='last' and len(probes)==4):
            return sample(50.)
        return sample()
    monkeypatch.setattr(server,'check_writer',probe)
    assert server.collect(svc,out,log,ticket,ledger,scope,None)==expected
    assert issued==[104]*dispatches and len(probes)==dict(old=1,ok=4,second=3,last=4,stale=1)[mode]
    assert [v['slot'] for v in events(out) if v['event']=='派发预算']==[104]
