"""交付边界反例。不写原件，不调用调度。"""
from pathlib import Path

import pytest

import sampling_review as sampling
import wait_listener_review as listener


def evidence():
    c=dict(slot=3825,token='token',start_ns=0,read_ns=99,sealed_ns=200,
           native=dict(samples=4,first_ms=10e-6,tail_ms=-1e-6,max_interval_ms=40e-6))
    events=[dict(event=e,slot=3825,token='token',ns=t)
            for e,t in [('开始',0),('回读',99),('归档对账',200)]]
    rows=[[n,n,3,4,1] for n in (10,40,60,100)]
    doc=dict(stage='proof',slot=c['slot'],token=c['token'],samples=rows,
             columns=['monotonic_ns','wall_ns','size','mtime_ns','sample_ns'])
    return c,'proof',doc,events


def test_last_native_poll_is_separate():
    args=evidence()
    proof=sampling.native_window(*args)
    assert proof['observed']==args[0]['native']
    assert proof['in_window']==dict(samples=3,first_ms=10e-6,tail_ms=39e-6,max_interval_ms=30e-6)
    assert proof['last_in_ns']==60 and proof['after_read_ns']==1
    # 未经实录证明的负尾距在原入口仍拒绝。
    with pytest.raises(ValueError):
        sampling.check_samples(args[0],'native')


@pytest.mark.parametrize('what',['count','offset','token','stage','tag','early','order','twice','late',
                                 'crosses','inside','column','identity','boundary','extra','omitted'])
def test_reject_wrong_native_boundaries(what):
    c,source,doc,events=evidence()
    rows=doc['samples']
    if what=='count':c['native']['samples']=3
    if what=='offset':c['native']['tail_ms']=1e-6
    if what=='token':doc['token']='swapped'
    if what=='stage':doc['stage']='wrong'
    if what=='tag':events[2]['event']='开始'
    if what=='early':rows[0][0]=-1
    if what=='order':rows[1][0]=rows[0][0]
    if what=='twice':
        rows[-2][0],rows[-1][0]=100,101
    if what=='late':rows[-1][0]=201
    if what=='crosses':rows[-1][-1]=100
    if what=='inside':rows[-1][0]=99
    if what=='column':doc['columns'][0]='wall_ns'
    if what=='identity':events[0]['token']='other'
    if what=='boundary':events[1]['ns']=98
    if what=='extra':events.insert(0,events[0])
    if what=='omitted':rows[:2]=[]
    with pytest.raises(ValueError):
        sampling.native_window(c,source,doc,events)


def test_reject_unbound_negative_tail(monkeypatch):
    c,*_=evidence()
    monkeypatch.setattr(sampling,'small',lambda p:b'tampered')
    for name in ('unbound',sampling.NATIVE_BOUNDARY[0]):
        with pytest.raises(ValueError):
            sampling.native_boundary(Path(name),c)


def test_closed_listener_source_only(monkeypatch):
    root=Path('original')
    ticket=dict(out=root.name,implementation='pinned')
    ck=dict(source=root.name,implementation=ticket['implementation'],
            representative=dict(ticket=listener.digest(ticket)))
    closed={str(i):'v' for i in range(413)}
    reads=[]
    def files(path,t):
        reads.append(path)
        assert t==ticket
        return closed
    monkeypatch.setattr(listener,'DEPLOYED',listener.digest(closed))
    monkeypatch.setattr(listener.migration,'files',files)
    assert listener.deployed_chain_start((root,ticket,ck))==closed
    assert reads==[root/'S']
    for first in [(Path('worktree'),ticket,ck),(root,dict(ticket,other=True),ck),
                  (root,ticket,dict(ck,implementation='bad'))]:
        with pytest.raises(ValueError):
            listener.deployed_chain_start(first)
    assert len(reads)==1
    closed['7']='mixed'
    with pytest.raises(ValueError):
        listener.deployed_chain_start((root,ticket,ck))
    del closed['7']
    with pytest.raises(ValueError):
        listener.deployed_chain_start((root,ticket,ck))


@pytest.mark.parametrize('fault',[None,'first','active','token','count','source','slot','time','early','origin','read','commit','stop','proof'])
def test_manual_pause_after_budget(fault):
    car=dict(slot=3901,token='id',sealed_ns=95)
    window=dict(slot=3901,next_slot=3902,seconds=1.,margin_ms=1.)
    p=dict(cars=[car],source='run',used_ns=678,blocked_before_start=None,
           independent_reviews=dict(intervals=[window]))
    log=[dict(event='等待前车复核',token='id',slot=3901,ns=100),
         dict(event='前车复核完成',token='id',slot=3901,ns=1000000100),
         dict(event='派发预算',slot=3902,head='checked',completed=373,ns=1001000100),
         dict(event='暂停',reason='收到暂停',ns=1001000101)]
    summary=dict(source='run',next=3902,reason='收到暂停',pause_request=dict(origin='外部暂停文件，来源未记录'),
                 budget=dict(slot=3902,completed=373,used_ns=678,stop='收到暂停'))
    ck=dict(last_dispatch=[dict(car)],services={},pending_attempts=[],before_after_equal=True,
            last_event='暂停',source='run',records=[dict(car)],representative=dict(used_ns=678,budget='closed'))
    plan=dict(next=3902)
    if fault=='first':p['cars']=[]
    if fault=='active':ck['pending_attempts']=[3902]
    if fault=='token':log[0]['token']='other'
    if fault=='early':log[0]['ns']=95
    if fault=='count':summary['budget']['completed']+=1
    if fault=='source':ck['source']='bad'
    if fault=='slot':plan['next']=3903
    if fault=='time':window['margin_ms']+=1
    if fault=='origin':summary['pause_request']={}
    if fault=='read':log.insert(0,dict(event='开始',slot=3902))
    if fault=='commit':ck['records'].append(dict(slot=3902))
    if fault=='stop':p['blocked_before_start']=dict(slot=3902)
    if fault=='proof':p['interruptions']=[dict(slot=3902)]
    args=p,log,summary,ck,plan
    if fault:
        with pytest.raises(ValueError):
            sampling.validate_paused_budget(*args)
    else:
        proof=sampling.validate_paused_budget(*args)
        assert proof==dict(source='run',previous=3901,slot=3902,budget='checked',
                           closed='closed',reason='收到暂停',dispatched=False)
