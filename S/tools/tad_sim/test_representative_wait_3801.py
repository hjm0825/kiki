"""3801 的独立反例。只读入内存样本，模拟台账用 SQLite :memory:。"""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from campaign import Ledger, SCHEMA
from formal import BATCH,digest
import representative_wait_recovery as waits


CASE=waits.ORDERED


def observed():
    start,end=10**12,10**12+2_000_000_000
    frozen=dict(ms=40900,due=40850,stamp=start-30,speed=0.)
    request=dict(ms=40850,due=40850,stamp=start-100,speed=0.)
    claim=dict(status='resumed',token=CASE.TOKEN,cid=CASE.CID,request=request,request_ns=start-60,
               begin_ns=start,end_ns=end,resume=dict(token=CASE.TOKEN,phase='running'),frozen=frozen)
    controls=[dict(ms=40900+50*i,stamp=start-30 if not i else end+i*10_000_000,
                   accepted=not 0<i<5,speed=0.,brake=1.,reason='control_not_allowed' if 0<i<5 else 'accepted',
                   age=dict(wall_only_expired=i in (1,2),confirming_renewal=i in (3,4)),
                   sequence=851 if i==5 else None)
              for i in range(21)]
    same=[dict(stamp_ms=40900,monotonic_ns=start-35 if not i else end+i*10_000,
               sequence=80+i) for i in range(22)]
    pause=dict(receipt=claim,controls=controls,at_hold=same,received_during_hold=[],
               elapsed_ns=end-start,simulation_advance_ms=0)
    groups=[dict(calls=1445,logged=145,last=dict(line=36518))]
    tail=dict(cycles=1,waiting=1,first_glog_line=36516,last_glog_line=36518,
              first_wall_ns=1798267266703147000,last_wall_ns=1798267266703171000)
    order=dict(wait_first=1444,same_frame=1444,min_ns=66581,max_ns=21725580,
               monitor_since_ms={'/nav_error_code':800.,'/obstime_count':600.})
    w=dict(cycles=1821,errors=1821,logged=1445,calls=1444,groups=groups,lines=5234,
           last_native_line=57526,last_glog_line=36518,stamp=12749360291215,end_ms=182300,
           offset=5475973,transfer=dict(transferred=5475973),tail_bytes=9497,
           first=dict(stamp_ms=40000,frame_ms=40000),last=dict(stamp_ms=182200,frame_ms=182250),
           wall_bounds_ns=[1798267266691121213,1798267266691147418],clock_samples=4453,
           missing_callbacks=dict(errors=0,waiting=0),order=order,after_end=tail)
    return dict(triggered=None,business_metrics={},details=dict(clock_pause=pause,waiting=w)),w,groups


def test_reverse_is_neither_missing_nor_a_normal_after_frame():
    data,w,g=observed()
    CASE.verify_counts(data,w,g)
    assert w['after_end']['first_wall_ns']-w['wall_bounds_ns'][1]>11_000_000
    for wrong in (dict(data,triggered=True),dict(data,triggered=False),
                  dict(data,business_metrics={'calls':1444})):
        with pytest.raises(ValueError):
            CASE.verify_counts(wrong,w,g)
    for update in (dict(calls=1445),dict(logged=1444),dict(cycles=1822),dict(errors=1820),
                   dict(after_frame={}),dict(unread_before_end={}),dict(after_end=None),
                   dict(after_end=dict(w['after_end'],first_wall_ns=w['wall_bounds_ns'][0])),
                   dict(after_end=dict(w['after_end'],cycles=True)),dict(order=None),
                   dict(order=dict(w['order'],wait_first=0)),dict(order=dict(w['order'],same_frame=1443)),
                   dict(order=dict(w['order'],min_ns=-1)),dict(order=dict(w['order'],monitor_since_ms={})),
                   dict(clock_samples=0),dict(transfer=dict(transferred=5475972)),dict(tail_bytes=0),
                   dict(missing_callbacks=dict(errors=0,waiting=1)),
                   dict(first=dict(stamp_ms=40000,frame_ms=40050)),
                   dict(last=dict(stamp_ms=182300,frame_ms=182300))):
        with pytest.raises(ValueError):
            CASE.verify_counts(data,dict(w,**update),g)
    for wrong in ([],g+g,[dict(g[0],calls=1444)],[dict(g[0],logged=144)]):
        with pytest.raises(ValueError):
            CASE.verify_counts(data,w,wrong)


def test_frozen_stamp_does_not_prove_arrival_during_pause():
    for name in ('different_token','wrong_cid','frozen','missing','advanced','during','before','after',
                 'order','source','short','controls','accepted','moving','coasting','reason'):
        data,w,g=observed()
        p=data['details']['clock_pause']
        c=p['receipt']
        held=p['at_hold']
        if name=='different_token': c['token']=waits.UNREAD.TOKEN
        elif name=='wrong_cid': c['cid']=waits.UNREAD.CID
        elif name=='frozen': c['frozen']['ms']+=50
        elif name=='missing': held.pop()
        elif name=='advanced': p['simulation_advance_ms']=50
        elif name=='during': p['received_during_hold']=[held[1]]
        elif name=='before': held[0]['monotonic_ns']=c['begin_ns']
        elif name=='after': held[1]['monotonic_ns']=c['end_ns']-1
        elif name=='order': held[-1]['sequence']=held[-2]['sequence']
        elif name=='source': held[2]['stamp_ms']+=50
        elif name=='short': c['end_ns']-=1
        elif name=='controls': p['controls'].pop()
        elif name=='accepted': p['controls'][2]['accepted']=True
        elif name=='moving': p['controls'][3]['speed']=.1
        elif name=='coasting': p['controls'][1]['brake']=0.
        elif name=='reason': p['controls'][2]['reason']='accepted'
        with pytest.raises(ValueError):
            CASE.verify_counts(data,w,g)


def test_four_rejections_then_reaccepted_control_still_brakes():
    data,w,g=observed()
    controls=data['details']['clock_pause']['controls']
    assert [v['ms'] for v in controls[1:6]]==[40950,41000,41050,41100,41150]
    CASE.verify_counts(data,w,g)
    for i,field,value in [(4,'accepted',True),(4,'reason','accepted'),(4,'speed',.05),(4,'brake',0.),
                          (5,'sequence',850),(5,'accepted',False),(5,'speed',.05),(5,'brake',0.)]:
        wrong=deepcopy(data)
        wrong['details']['clock_pause']['controls'][i][field]=value
        with pytest.raises(ValueError):
            CASE.verify_counts(wrong,w,g)
    for i in range(1,5):
        for key in ('wall_only_expired','confirming_renewal'):
            wrong=deepcopy(data)
            age=wrong['details']['clock_pause']['controls'][i]['age']
            age[key]=not age[key]
            with pytest.raises(ValueError):
                CASE.verify_counts(wrong,w,g)


def ledger(db,monkeypatch):
    db.row_factory=sqlite3.Row
    db.executescript(SCHEMA)
    db.execute("INSERT INTO batches(id,stage) VALUES (?,'formal')",(BATCH,))
    ids=dict(zip(CASE.ORDER,CASE.TOKENS))
    def add(n,cid,kind,rep,halt=False,pending=False):
        token=ids.get(n,'token-'+str(n))
        result=dict(condition=cid,run_id=token,audit='verified',executed=True,locked=True,storage=True,
                    frame_count=3647,last_ms=182300,platform='通过',algorithm='失败')
        if halt:
            result.update(platform='证据不足',algorithm='证据不足',halt=CASE.WARNING if n==3801 else '旧组停派')
        if cid in (CASE.CLEAR,CASE.FORK):
            result.update(algorithm='未触发',triggered=False,outcome=dict(collision=False),reason='保留原判')
        if n==3801:
            monkeypatch.setattr(CASE,'RESULT',digest(result))
        data=None if pending else json.dumps(result,ensure_ascii=False)
        db.execute('INSERT INTO slots(slot,batch,cid,rep,side,kind,result) VALUES (?,?,?,?,0,?,?)',
                   (n,BATCH,cid,rep,kind,data))
        if data:
            db.execute('INSERT INTO attempts(id,slot,result) VALUES (?,?,?)',(token,n,data))
    old=waits.UNREAD.CID
    links=waits.UNREAD.LINKS
    halted={parent for parent,_ in links}|{3801}
    for first,cid in ((3682,old),(3703,CASE.CLEAR),(3715,CASE.FORK),(3799,CASE.CID)):
        for rep in range(1,4):
            n=first+rep-1
            add(n,cid,'original',rep,n in halted)
        db.execute('INSERT INTO formal_scenes(batch,cid) VALUES (?,?)',(BATCH,cid))
    for i in range(1,8):
        add(4247+i,old,'diagnostic',i,4247+i in halted)
        add(4257+i,CASE.CID,'diagnostic',i,pending=True)
    for rep,(parent,n) in enumerate(links,1):
        add(n,old,'retest',rep,n in halted)
        db.execute('INSERT INTO retests(slot,original) VALUES (?,?)',(n,parent))
        db.execute("INSERT INTO formal_repairs(original,retry,review) VALUES (?,?,'旧旁证')",(parent,n))
    monkeypatch.setattr(CASE,'verified',lambda:dict(verified='只作内存投影'))


def rollback_fail(db,sql,projected):
    db.execute('SAVEPOINT valid')
    db.execute(sql)
    with pytest.raises(ValueError):
        CASE.slots(db,projected=projected)
    db.execute('ROLLBACK TO valid')
    db.execute('RELEASE valid')


def test_3801_keeps_previous_repairs_and_its_own_seven_diagnostics(monkeypatch):
    assert waits.BY_SLOT[3801] is waits.CASES['s-q11-q4tdl6zz'] is CASE
    assert CASE.LINKS==((3801,4265),) and waits.UNREAD.LINKS[-1]==(4252,4257)
    assert CASE.account.__func__ is waits.WaitStop.account and not hasattr(CASE,'CAPACITY_PROOF')
    assert CASE.RECORDS-181==356 and CASE.FILES==14+5+3*12+4*11+1
    with closing(sqlite3.connect(':memory:')) as db:
        ledger(db,monkeypatch)
        CASE.stopped(db)
        for sql in ("UPDATE slots SET result=NULL WHERE slot=4257",
                    "UPDATE slots SET result=NULL WHERE slot=4253",
                    "DELETE FROM formal_repairs WHERE original=4252",
                    "UPDATE retests SET original=4256 WHERE slot=4257",
                    "UPDATE attempts SET result='{}' WHERE slot=4254",
                    "UPDATE attempts SET id='other' WHERE slot=3799",
                    "UPDATE slots SET result='误签' WHERE slot=4258",
                    "DELETE FROM slots WHERE slot=4264",
                    "INSERT INTO slots(slot,batch,cid,kind,rep,side) SELECT 4265,batch,cid,'retest',1,0 FROM slots WHERE slot=3703"):
            rollback_fail(db,sql,False)
        CASE.project(db)
        assert Ledger._repair_target(db,BATCH)==4265
        with pytest.raises(ValueError):
            CASE.slots(db,projected=False)
        for sql in ("UPDATE retests SET original=3800 WHERE slot=4265",
                    "UPDATE formal_repairs SET original=3799 WHERE retry=4265",
                    "UPDATE slots SET result='误签' WHERE slot=4265",
                    "UPDATE slots SET rep=7 WHERE slot=4265",
                    "DELETE FROM slots WHERE slot=4258"):
            rollback_fail(db,sql,True)



def test_stage_order_and_delayed_ordinary_rechecks(monkeypatch):
    import representative_stages as stages
    from representative_guard import pending
    clear,fork=[dict(trigger=label) for label in ('清障','备选')]
    monkeypatch.setattr(CASE,'CLEAR',digest(clear))
    monkeypatch.setattr(CASE,'FORK',digest(fork))
    with closing(sqlite3.connect(':memory:')) as db:
        ledger(db,monkeypatch)
        def group(first,cid,condition):
            return dict(first=first,cid=cid,condition=condition,slots=list(range(first,first+3)))
        section={cid:group(n,cid,c) for n,cid,c in (
            (3682,waits.UNREAD.CID,{}),(3703,CASE.CLEAR,clear),(3715,CASE.FORK,fork),(3799,CASE.CID,{}))}
        next_originals=[]
        blocked={}
        for n in (3823,3850,3901,3919,3943,3973,4003,4021):
            cid='S09-'+str(n)
            section[cid]=group(n,cid,{})
            next_originals.extend(section[cid]['slots'])
        for k in range(27):
            cid='waiting-'+str(k)
            blocked[cid]=group(1000+3*k,cid,{})
        for cid,g in {**blocked,**section}.items():
            if not cid.startswith(('waiting-','S09-')):
                continue
            for i,n in enumerate(g['slots'],1):
                db.execute("INSERT INTO slots(slot,batch,cid,kind,rep,side) VALUES (?,?,?,'original',?,0)",
                           (n,BATCH,cid,i))
        old={str(i):dict(slots=[]) for i in range(104-len(blocked)-len(section))}
        monkeypatch.setattr(stages,'inventory',lambda *args:([old,{},section],blocked))
        CASE.project(db)
        after=stages.schedule(db,None,None)
        bound=pending(db,section)
        assert [r['slot'] for r in bound]==[4265,*range(4258,4265)]
        assert after['queue']==[4265,*next_originals,*range(4258,4265)]
        originals=[3703,3704,3705,3715,3716,3717,3799,3800,3801,*next_originals]
        ticket=dict(next=4257,full_plan_next=4257,wait_retry=4257,stage_index=2,
                    available_originals=originals,pending_originals=originals,new_rechecks=[],
                    queue=[4257,*originals,4253,4254],scope=sorted(section),
                    blocked=deepcopy(after['blocked']),waiting_for_integration=81,selected_executed=197,
                    reopen=sorted([*after['reopen'],CASE.CLEAR,CASE.FORK,CASE.CID]))
        starts=dict(zip(CASE.ORDER,CASE.TOKENS))
        CASE.check_queue(ticket,after,starts,537)
        q=after['queue']
        for update in (dict(queue=q[1:]),dict(queue=q[:-1]),dict(queue=[4258,*q[1:-7],4265,*q[-6:]]),
                       dict(full_plan_next=4258),dict(next=3823),dict(new_rechecks=[dict(original=3703)]),
                       dict(waiting_for_integration=80),dict(selected_executed=207),dict(scope=[]),
                       dict(available_originals=next_originals[:-1]),dict(reopen=after['reopen']+[CASE.CID])):
            with pytest.raises(ValueError):
                CASE.check_queue(ticket,dict(after,**update),starts,537)
        for key,val in [('wait_retry',4256),('next',4253),('queue',ticket['queue'][:-1])]:
            with pytest.raises(ValueError):
                CASE.check_queue(dict(ticket,**{key:val}),after,starts,537)
        for wrong in (dict(reversed(list(starts.items()))),{**starts,4253:starts[4254]}):
            with pytest.raises(ValueError):
                CASE.check_queue(ticket,after,wrong,537)
        with pytest.raises(ValueError):
            CASE.check_queue(ticket,after,starts,536)
        # 假设此后均顺利且没有新增诊断，普通补测只能在队列全部完成后出现。
        for n in [4265,*range(4258,4265),*next_originals]:
            if n in (4265,4258,next_originals[0],next_originals[-1]):
                assert not stages.schedule(db,None,None)['new_rechecks']
            token='later-'+str(n)
            raw=json.dumps(dict(run_id=token,platform='通过',executed=True,audit='verified',
                                locked=True,storage=True,algorithm='失败'))
            db.execute('UPDATE slots SET result=? WHERE slot=?',(raw,n))
            db.execute('INSERT INTO attempts(id,slot,result) VALUES (?,?,?)',(token,n,raw))
        ordinary=stages.schedule(db,None,None)
        assert [r['original'] for r in ordinary['new_rechecks']]==[3703,3715]
        assert ordinary['queue']==[4266,4267]


def test_elapsed_counts_the_original_and_seal_once_but_not_the_pause(monkeypatch):
    from representative_guard import usage
    ticket=dict(used_ns=79313616935005)
    log=[]
    durations=(252606586856,249892279789,248167298432,156955043908,161957432447,156943448387,
               250989006710,251060910336,248404264975,252032178878,254503009027,244945166147)
    for i,(n,token,ns) in enumerate(zip(CASE.ORDER,CASE.TOKENS,durations)):
        now=(i+1)*10**12
        log.append(dict(event='派发预算',slot=n,completed=344+i))
        if n==3801:
            log.extend([dict(event='写盘超限待复核'),dict(event='写盘原地复核')])
        log.extend([dict(event='开始',slot=n,token=token,ns=now),
                    dict(event='回读',slot=n,token=token,ns=now+ns-100,audit='verified'),
                    dict(event='归档对账',ns=now+ns,result=dict(completed=1,warning=CASE.WARNING if n==3801 else ''))])
        if n==3705:
            log.append(dict(event='容量预测',completed=350))
    pause=dict(ns=log[-1]['ns']+1000)
    log.append(dict(event='异常',ns=pause['ns']+1,error=CASE.WARNING))
    boot=dict(id='id')
    monkeypatch.setattr(CASE,'EXTRA_NS',2_000_000_000)
    monkeypatch.setattr(CASE,'INPUTS','模拟原件')
    begin=dict(ns=log[-1]['ns']+10**12,boot='id',token=CASE.TOKEN,raw=CASE.RAW,wall=100.)
    seal=dict(begin=begin,end_ns=begin['ns']+CASE.EXTRA_NS,head=CASE.HEAD,inputs=CASE.INPUTS,wall=102.)
    assert usage(log[:-4],ticket['used_ns'])==CASE.BEFORE_NS==81797128394750
    assert CASE.ACTIVE_NS==log[-2]['ns']-log[-4]['ns']==244945166147
    assert CASE.elapsed(log,seal,pause,boot)==2_000_000_000
    for wrong in (dict(seal,wall=103.),dict(seal,head=waits.UNREAD.HEAD),
                  dict(seal,begin=dict(begin,token=waits.UNREAD.TOKEN)),
                  dict(seal,inputs='other'),dict(seal,end_ns=seal['end_ns']+1)):
        with pytest.raises(ValueError):
            CASE.elapsed(log,wrong,pause,boot)
