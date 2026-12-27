"""4265 后最多三车的合成票据与反例。仅使用内存对象和临时目录。"""
from copy import deepcopy
import json
from unittest.mock import patch

import pytest

import migration_review
import stage_review
import wait_retry_4265 as w
from review_index import digest, sha


def records():
    prev=w.previous
    kinds=['original']*297+['diagnostic']*158+['retest']*69
    rows=[dict(slot=i,kind=k,token=f'old{i}') for i,k in enumerate(kinds,1)]
    rows.append(dict(slot=4252,token=prev.previous.TOKEN,result_digest=prev.previous.RESULT,kind='diagnostic'))
    for n,k,token,result in zip(prev.ORDER,prev.KINDS,prev.TOKENS,[*prev.RESULTS,prev.RESULT]):
        rows.append(dict(slot=n,source=prev.SOURCE,kind=k,token=token,result_digest=result))
    return rows+[dict(slot=4265,source=w.SOURCE,kind='retest',token=w.TOKEN,result_digest=w.RESULT)]


def schedule(done):
    todo=[*w.PENDING,*range(4258,4265)]
    if not done:
        todo.insert(0,4266)
    else:
        todo=[n for n in todo if n<4027 or n>=4257+done]
    first=[4266,4258,4259,4260][done]
    return dict(next=first,full_plan_next=first,queue=todo,new_rechecks=[],stage_index=2,
                selected_executed=206,waiting_for_integration=81,pending_originals=list(w.PENDING),
                available_originals=list(w.PENDING),scope=[w.CID],blocked=[],reopen=list(range(8)))


@pytest.fixture
def sample(monkeypatch,tmp_path):
    # 不加载任何现场目录、真实票据、费用链或 SQLite。
    store={}
    monkeypatch.setattr(w,'source_directory',lambda name:tmp_path/name)
    monkeypatch.setattr(w,'read',lambda p:store[p])
    monkeypatch.setattr(w,'EVIDENCE',tmp_path)
    monkeypatch.setattr(stage_review,'check_time',lambda *args:28)
    monkeypatch.setattr(stage_review,'EVIDENCE',tmp_path)
    monkeypatch.setattr(stage_review.retry_wait,'check_forecast',lambda r:None)
    start=tmp_path/'checkpoint-103.json'
    start.write_bytes(b'initial')
    chain=[]
    def add(source,point,slot,completed,used,stop=None):
        data=dict(source=source,point=point,slot=slot,completed=completed,used_ns=used,stop=stop,
                  previous=chain[-1]['hash'] if chain else sha(start.read_bytes()),wall_ns=(1000+len(chain))*10**9,
                  time_limit_ns=28*3_600_000_000_000,time_approval=digest({'hours':28}),limit=200*2**30,
                  allocated={},bytes=0,remaining_bytes=200*2**30,forecast=dict(done=completed))
        chain.append(dict(hash=digest(data),data=data))
        return chain[-1]['hash']
    prior=dict(environments='previous')
    origin=tmp_path/w.SOURCE
    store[origin/'prepare']=prior
    store[origin/'next-stage.json']=schedule(0)
    monkeypatch.setattr(w,'TICKET',digest(prior))
    for n in range(10,358,10):
        add(w.SOURCE,'每十次',n,n,n)
    head=add(w.SOURCE,'收尾',4266,357,w.CLOSED_NS)
    old=dict(source=w.SOURCE,batch='B',records=records(),implementation='old',repair_links=deepcopy(w.LINKS),
             representative=dict(ticket=w.TICKET,used_ns=w.CLOSED_NS,budget=head),
             next_stage_digest=digest(schedule(0)),bindings={str(i):dict(seal=f'old{i}') for i in range(102)})
    scenes={cid:dict(seal=v['seal'],before=['A'],after=['B'],records={}) for cid,v in old['bindings'].items()}
    for i,r in enumerate(old['records']):
        scenes[str(i%102)]['records'][r['token']]='lock'
    runtime=[sha(b'before'),sha(b'after')]
    proof=dict(source=w.SOURCE,count=538,checkpoint=digest(old),previous='old',scenes=scenes,
               old_environment='previous',new_environment='updated',changed={'tad_ros_runtime.py':runtime})
    store[tmp_path/f'migration-R1-{w.SOURCE}.json']=proof
    monkeypatch.setattr(w,'MIGRATION',digest(proof))
    monkeypatch.setattr(w,'RUNTIME',list(runtime))

    def segment(n,limit=1,offset=0,prior=old,reserved=False):
        d=tmp_path/f's-q11-validate{offset}'
        for folder,body in ((origin,b'before'),(d,b'after')):
            path=folder/'S/adapter/tad_ros_runtime.py'
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(body)
        ticket=dict(schedule(offset),out=d.name,source=prior['source'],selection='selection',approval='approval',
                    writer_review='writer',support={},revision='revision',pause_after=limit,implementation='new',
                    environments='updated',time_extension={'hours':28},preview_only=False,
                    used_ns=prior['representative']['used_ns'],transition=None if offset else w.MIGRATION)
        if not offset:
            ticket['wait_retry']=4266
        store[d/'prepare']=ticket
        q=store[d/'next-stage.json']=schedule(offset+n)
        used=ticket['used_ns']
        ticket['budget']=add(ticket['source'],'副本前',ticket['next'],357+offset,used)
        current=dict(previous=ticket['source'],source=d.name,implementation='new',batch='B',last_event='暂停',
                     records=deepcopy(prior['records']),repair_links=[*w.LINKS,dict(original=4265,retry=4266)],
                     bindings={str(i):dict(seal=f'new{i}') for i in range(102)})
        logs,cars=[],[]
        jobs=[(4266,'retest',2),(4258,'diagnostic',1),(4259,'diagnostic',2)]
        for i,(slot,kind,rep) in enumerate(jobs[offset:offset+n+int(reserved)],offset):
            h=add(d.name,'派发前',slot,357+i,used)
            logs.append(dict(event='派发预算',head=h,slot=slot,completed=357+i))
            if i==offset+n:
                break
            token=f'token-{slot}'
            logs.append(dict(event='开始',slot=slot,token=token,cid=w.CID,rep=rep,recover=False))
            elapsed=10+i
            used+=elapsed
            seal=100*i+20
            car=dict(slot=slot,kind=kind,token=token,elapsed_ns=elapsed,sealed_ns=seal,sealed_wall=seal/1e9,
                     platform='通过',algorithm='失败')
            cars.append(car)
            job=dict(slot=slot,kind=kind,rep=rep,cid=w.CID,batch='B',side=0)
            entry=dict(slot=slot,origin=d.name,campaign=job,result=f'result-{slot}',manifest='m',archive='a')
            replay=dict(token=token,entry=entry,platform=car['platform'],algorithm=car['algorithm'])
            store[d/f'verified/replay-{slot}.json']=replay
            current['records'].append(dict(slot=slot,token=token,kind=kind,source=d.name,replay=digest(replay),
                                           manifest_sha256='m',archive_digest='a',result_digest=entry['result']))
            if i==2:
                h=add(d.name,'每十次',slot,360,used)
                logs.append(dict(event='容量预测',ns=seal+1,completed=360,head=h,forecast={'done':360}))
            logs.append(dict(event='等待前车复核',slot=slot,ns=seal+5))
            if i<offset+n-1 or reserved:
                logs.append(dict(event='前车复核完成',slot=slot,ns=seal+6))
        reason='收到暂停' if n==limit else '写盘延迟超限'
        cause=dict(origin='指定归档次数' if n==limit else reason,ns=logs[-1]['ns']-1 if n==limit else 500)
        (d/'pause').touch()
        (d/'pause-request.json').touch()
        store[d/'pause-request.json']=cause
        logs.append(dict(event='暂停',reason=reason,ns=600,budget=chain[-1]['hash']))
        h=add(d.name,'收尾',q['next'],357+offset+n,used,reason)
        current['representative']=dict(ticket=digest(ticket),used_ns=used,budget=h)
        budget={k:v for k,v in chain[-1]['data'].items() if k not in ('previous','wall_ns','limit')}
        summary=dict(reason=reason,sealed=n,source=d.name,next=q['next'],pause_request=cause,budget=budget)
        return d,ticket,logs,current,summary,cars
    return segment,old,proof,store,chain


def review(args,prior,chain):
    d,ticket,logs,current,summary,cars=args
    offset=len(prior['records'])-538
    checked=w.validation_log(ticket,logs,offset)
    state=w.validation_stop(*args,checked)
    w.check_successor(prior,current,ticket,cars)
    capture=dict(source=d.name,cars=cars,validation=state,head=current['representative']['budget'],
                 used_ns=summary['budget']['used_ns'])
    if not offset:
        assert migration_review.time_receipt(ticket,prior,current,capture,summary['budget'],chain)['validation']==state
    return ticket,current,capture,summary['budget']


def review_chain(old,segments,chain):
    initial=dict(source=w.SOURCE,cars=[dict(slot=i) for i in range(1,358)],head=old['representative']['budget'],
                 used_ns=w.CLOSED_NS)
    parts=[initial,*[s[2] for s in segments]]
    return stage_review.budget(map(json.dumps,chain),parts,parts[-1]['head'],segments)


@pytest.mark.parametrize('offset',[0,1,2])
def test_unstarted_does_not_consume_or_forecast(offset,sample):
    segment,old,proof,store,chain=sample
    prior=old
    items=[]
    for i in range(offset):
        args=segment(1,offset=i,prior=prior)
        items.append(review(args,prior,chain))
        prior=args[3]
    args=segment(0,offset=offset,prior=prior,reserved=True)
    if not offset:
        w.check_environment(args[0],args[1],old,proof)
    items.append(review(args,prior,chain))
    result=review_chain(old,items,chain)
    state=items[-1][2]['validation']
    assert state['archived']==[] and state['outcomes']==[]
    assert state['next']==state['unstarted']==[4266,4258,4259][offset]
    assert result['forecasts']==35 and result['used_ns']==prior['representative']['used_ns']


def test_three_single_dispatches_keep_one_repair_and_one_migration(sample):
    segment,old,proof,store,chain=sample
    prior=old
    items=[]
    for offset,slot in enumerate((4266,4258,4259)):
        args=segment(1,offset=offset,prior=prior)
        d,ticket,logs,current,summary,cars=args
        item=review(args,prior,chain)
        items.append(item)
        assert item[2]['validation']['archived']==[slot]
        assert item[2]['validation']['outcomes'][0]['algorithm']=='失败'
        assert store[d/'next-stage.json']['queue'][0]==3823
        assert store[d/'next-stage.json']['next']==[4258,4259,4260][offset]
        with pytest.raises(ValueError,match=f"在 {slot} 异常停派"):
            w.validation_log(ticket,[*logs[:2],dict(event='异常')],offset)
        assert review_chain(old,items,chain)['forecasts']==35+int(slot==4259)
        if offset:
            for field in [dict(pause_after=2),dict(wait_retry=4266),dict(transition=w.MIGRATION),
                          dict(queue=[slot,*w.PENDING]),dict(used_ns=w.CLOSED_NS)]:
                with pytest.raises(ValueError):
                    w.validation_log(dict(ticket,**field),logs,offset)
            for change in [dict(implementation='other'),dict(repair_links=current['repair_links'][:-1]),
                           dict(bindings={})]:
                with pytest.raises(ValueError):
                    w.check_successor(prior,dict(current,**change),ticket,cars)
        prior=current
    assert len(prior['records'])==541
    assert prior['repair_links']==[*w.LINKS,dict(original=4265,retry=4266)]
    with pytest.raises(ValueError):
        w.validation_log(ticket,logs,3)


def test_cap_actual_order_and_unresolved_error_never_fill_in(sample):
    segment,old,proof,store,chain=sample
    args=segment(1)
    d,ticket,logs,current,summary,cars=args
    for cap in (None,True,0,2,3,4):
        with pytest.raises(ValueError):
            w.validation_log(dict(ticket,pause_after=cap),logs)
    with pytest.raises(ValueError):
        w.validation_log(ticket,[*logs[:-1],dict(event='派发预算',slot=4258,completed=358),logs[-1]])
    start,=[e for e in logs if e['event']=='开始']
    for change in [dict(rep=1),dict(cid='other'),dict(slot=3823),dict(recover=True)]:
        with patch.dict(start,change),pytest.raises(ValueError):
            w.validation_log(ticket,logs)
    with pytest.raises(ValueError):
        w.validation_log(ticket,[dict(event='异常'),*logs])
    with pytest.raises(ValueError,match='4258 已另登记复测 4267'):
        w.validation_log(ticket,[*logs[:-1],dict(event='复核后复测',slot=4258,retry=4267),logs[-1]])


def test_third_forecast_and_stop_must_match_real_prefix(sample):
    segment,old,proof,store,chain=sample
    prior=old
    for i in range(3):
        args=segment(1,offset=i,prior=prior)
        prior=args[3]
    d,ticket,logs,current,summary,cars=args
    checked=w.validation_log(ticket,logs,2)
    with pytest.raises(ValueError):
        w.validation_stop(d,ticket,[*logs[:-1],dict(event='前车复核完成',slot=4259),logs[-1]],current,summary,cars,checked)
    q=store[d/'next-stage.json']
    forecast,=[r for r in logs if r['event']=='容量预测']
    for point,change in [(q,dict(next=3823)),(q,dict(queue=q['queue'][1:])),(q,dict(full_plan_next=4259)),
                         (forecast,dict(completed=359)),(forecast,dict(ns=summary['pause_request']['ns']+1)),
                         (current,dict(next_stage_digest='forged')),(summary['pause_request'],dict(ns=1))]:
        with patch.dict(point,change),pytest.raises(ValueError):
            w.validation_stop(*args,checked)
    for changed in [logs[:-3]+logs[-2:],logs[:-1]+[forecast,logs[-1]]]:
        with pytest.raises(ValueError):
            w.validation_stop(d,ticket,changed,current,summary,cars,w.validation_log(ticket,changed,2))


def test_replay_cannot_relabel_old_or_new_job(sample):
    segment,old,proof,store,chain=sample
    d,ticket,logs,current,summary,cars=segment(1)
    replay=store[d/'verified/replay-4266.json']
    current_row=current['records'][-1]
    for change in [dict(rep=1),dict(side=1),dict(cid='wrong'),dict(kind='diagnostic'),dict(slot=4265)]:
        with patch.dict(replay['entry']['campaign'],change),patch.dict(current_row,replay=digest(replay)):
            with pytest.raises(ValueError):
                w.check_successor(old,current,ticket,cars)
    for point,change in [(current['records'][-2],dict(result_digest='tampered')),
                         (current['records'][0],dict(token='different')),
                         (current_row,dict(token=w.TOKEN)),(cars[0],dict(algorithm='通过')),
                         (current,dict(repair_links=old['repair_links']))]:
        with patch.dict(point,change),pytest.raises(ValueError):
            w.check_successor(old,current,ticket,cars)


def test_all_538_old_entries_and_runtime_are_bound(sample):
    segment,old,proof,store,chain=sample
    d,ticket,*_=segment(1,limit=1)
    names=migration_review.VALIDATION_FILES
    before={k:'old' for k in names}
    after={k:'new' for k in names}
    assert len(names)==6 and migration_review.changes(before,after,source=w.SOURCE).keys()==names
    for data in [dict(after,extra='bad'),dict(after,**{'adapter/tad_ros_runtime.py':'old'})]:
        with pytest.raises(ValueError):
            migration_review.changes(before,data,source=w.SOURCE)
    with patch.object(w,'MIGRATION',None),pytest.raises(ValueError):
        w.check_environment(d,ticket,old,proof)
    for item,change in [(proof,dict(count=537)),(proof['scenes']['0'],dict(records={})),
                        (proof['scenes']['1'],dict(before=['B'])),(proof,dict(new_environment='previous'))]:
        with patch.dict(item,change),patch.object(w,'MIGRATION',digest(proof)),pytest.raises(ValueError):
            w.check_environment(d,dict(ticket,transition=w.MIGRATION),old,proof)
    (d/'S/adapter/tad_ros_runtime.py').write_bytes(b'other')
    with pytest.raises(ValueError):
        w.check_environment(d,ticket,old,proof)


def test_dispatch_forecast_and_cost_bound_to_closure(sample):
    segment,old,proof,store,chain=sample
    prior=old
    items=[]
    for i in range(3):
        args=segment(1,offset=i,prior=prior)
        items.append(review(args,prior,chain))
        prior=args[3]
    ticket,ck,capture,summary=items[-1]
    state=capture['validation']
    for row,change in [(chain[-2]['data'],dict(completed=359)),(chain[-4]['data'],dict(used_ns=w.CLOSED_NS)),
                       (state,dict(forecast_digest='other')),(state,dict(budgets=state['budgets'][:-1])),
                       (state,dict(next=3823)),(state,dict(unstarted=4260)),(capture,dict(used_ns=w.CLOSED_NS)),
                       (chain[-1]['data'],dict(limit=201*2**30)),(chain[-3]['data'],dict(time_limit_ns=29*3600*10**9))]:
        with patch.dict(row,change),pytest.raises(ValueError):
            review_chain(old,items,chain)
    with pytest.raises(ValueError):
        review_chain(old,items,chain[:-1])
    with pytest.raises(ValueError,match='预算重复'):
        review_chain(old,[*items,items[-1]],chain)
