"""4252 的内存反例。无实录或实库访问，不写预算。"""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from formal import BATCH, digest
from representative_guard import usage
import representative_wait_recovery as waits


CASE=waits.UNREAD


def test_not_yet_read_is_distinct_from_missing_inside_and_after_terminal():
    data=dict(triggered=None,business_metrics={})
    groups=[dict(calls=2,logged=1,last=dict(line=220)),dict(calls=1420,logged=142,last=dict(line=36091))]
    drain=dict(ms=182250.,dispatch_ms=2250.,offset_before=5412358,offset_after=5413222,
               sequence_before=117371,sequence_after=117379,start_ns=7475908421854,end_ns=7475910657703)
    unread=dict(read_rows=5164,unread_rows=3,cycles=1,waiting=1,first_glog_line=36089,last_glog_line=36091)
    wait=dict(cycles=1801,errors=1800,logged=1422,calls=1421,lines=5167,last_native_line=56859,last_glog_line=36091,
              last_wait_wall_ns=1798261993239984000,wall_bounds_ns=[1798261993241516096,1798261993241530366],
              stamp=7475910686121,end_ms=182250,offset=5413222,transfer=dict(transferred=5413222),tail_bytes=9263,
              first=dict(stamp_ms=2550,frame_ms=2600),last=dict(stamp_ms=182150,frame_ms=182200),
              missing_callbacks=dict(errors=1,waiting=1),unread_before_end=unread,drain=drain)
    CASE.verify_counts(data,wait,groups)
    # 仅日志时间落在收取区间内，回调是否到达或已就绪仍不明。
    lower,upper=[wait['stamp']+wait['last_wait_wall_ns']-t for t in reversed(wait['wall_bounds_ns'])]
    assert drain['start_ns']<lower<=upper<drain['end_ns']<wait['stamp']
    for wrong in (dict(data,triggered=True),dict(data,triggered=False),dict(data,business_metrics={'wait':142})):
        with pytest.raises(ValueError):
            CASE.verify_counts(wrong,wait,groups)
    for update in (dict(after_frame=dict(after_calls=1)),dict(after_frame={}),dict(calls=1422),dict(errors=1801),
                   dict(missing_callbacks=dict(errors=0,waiting=0)),dict(last_wait_wall_ns=wait['wall_bounds_ns'][0]),
                   dict(transfer=dict(transferred=5412358)),dict(unread_before_end=dict(unread,read_rows=5167)),
                   dict(unread_before_end=dict(unread,waiting=True)),dict(unread_before_end=None),
                   dict(drain=dict(drain,sequence_after=117380)),dict(drain=dict(drain,offset_before=5413222)),
                   dict(drain=dict(drain,end_ns=lower)),dict(drain=None),dict(last=dict(stamp_ms=182200,frame_ms=182250))):
        with pytest.raises(ValueError):
            CASE.verify_counts(data,dict(wait,**update),groups)
    for wrong in (groups[::-1],groups[:1],[groups[0],dict(groups[1],last=dict(line=36088))]):
        with pytest.raises(ValueError):
            CASE.verify_counts(data,wait,wrong)


def test_unread_is_a_diagnostic_distinct_from_the_4255_retest():
    assert waits.BY_SLOT[4252] is waits.CASES['s-q11-uuxh597u'] is CASE
    assert CASE.LINKS==((3682,4245),(4245,4246),(4246,4247),(4249,4255),(4255,4256),(4252,4257))
    assert CASE.account.__func__ is waits.WaitStop.account
    assert not hasattr(CASE,'CAPACITY_PROOF')
    with closing(sqlite3.connect(':memory:')) as db:
        db.executescript('''
            CREATE TABLE slots(batch,cid,slot,kind,rep,side,result);
            CREATE TABLE retests(original,slot);
            CREATE TABLE formal_repairs(original,retry);
        ''')
        def add(n,kind,rep,pending=False):
            db.execute('INSERT INTO slots VALUES (?,?,?,?,?,0,?)',
                       (BATCH,CASE.CID,n,kind,rep,None if pending else 'locked'))
        def repair(n,origin,rep,pending=False):
            add(n,'retest',rep,pending)
            db.execute('INSERT INTO retests VALUES (?,?)',(origin,n))
            db.execute('INSERT INTO formal_repairs VALUES (?,?)',(origin,n))
        for i in range(1,4):
            add(3681+i,'original',i)
        for i in range(1,8):
            add(4247+i,'diagnostic',i,i>5)
        for rep,(origin,n) in enumerate(CASE.LINKS[:-1],1):
            repair(n,origin,rep)
        CASE.slots(db,projected=False)
        with pytest.raises(ValueError):
            waits.REPEAT.slots(db,projected=False)
        repair(4257,4252,6,True)
        CASE.slots(db,projected=True)
        with pytest.raises(ValueError):
            CASE.slots(db,projected=False)
        for sql in ("UPDATE slots SET result=NULL WHERE slot=4256",
                    "UPDATE slots SET result=NULL WHERE slot=4252",
                    "UPDATE slots SET result='locked' WHERE slot=4253",
                    "UPDATE slots SET result='locked' WHERE slot=4257",
                    "UPDATE slots SET rep=5 WHERE slot=4257",
                    "UPDATE retests SET original=4255 WHERE slot=4257",
                    "UPDATE formal_repairs SET original=4252 WHERE retry=4256",
                    "UPDATE formal_repairs SET original=4256 WHERE retry=4257"):
            db.execute('SAVEPOINT valid')
            db.execute(sql)
            with pytest.raises(ValueError):
                CASE.slots(db,projected=True)
            db.execute('ROLLBACK TO valid')
            db.execute('RELEASE valid')


def test_priority_does_not_consume_pending_diagnostics_or_the_33_originals():
    pending=[n+i for n in (3703,3715,3799,3823,3850,3901,3919,3943,3973,4003,4021) for i in range(3)]
    ticket=dict(next=4256,full_plan_next=4256,wait_retry=4256,stage_index=2,queue=[4256,*pending,*range(4250,4255)])
    starts=dict(zip(CASE.ORDER,CASE.TOKENS))
    q=[4257,*pending,4253,4254]
    after=dict(next=4257,full_plan_next=4257,new_rechecks=[],pending_originals=pending,
               available_originals=pending,queue=q,stage_index=2)
    CASE.check_queue(ticket,after,starts,525)
    for wrong in (q[:-1],q+[4257],q[1:]+[4257],q[:1]+q[2:],q[:-2]+[4252,4253,4254]):
        with pytest.raises(ValueError):
            CASE.check_queue(ticket,dict(after,queue=wrong),starts,525)
    for bad in (dict(ticket,wait_retry=4255),dict(ticket,full_plan_next=4252),dict(ticket,queue=ticket['queue'][1:])):
        with pytest.raises(ValueError):
            CASE.check_queue(bad,after,starts,525)
    for changed in (dict(reversed(list(starts.items()))),dict(starts,**{'4252':CASE.TOKEN}),
                    {**starts,4256:CASE.TOKEN},{**starts,4250:starts[4251]}):
        with pytest.raises(ValueError):
            CASE.check_queue(ticket,after,changed,525)
    with pytest.raises(ValueError):
        CASE.check_queue(ticket,after,starts,524)


def controls(monkeypatch):
    """构造第 340 次预测之后的派发 341–344，末次仅计实际补封。"""
    from probes import representative_run
    ticket=dict(source=CASE.PREVIOUS,out=CASE.SOURCE,budget='before',budget_format=2,used_ns=78315475778733,
                boot={'id':'boot'})
    chain=[dict(hash='before',data=dict(point='副本前',source=CASE.PREVIOUS,used_ns=ticket['used_ns'],completed=340))]
    log=[]
    for i,(n,token,span) in enumerate(zip(CASE.ORDER,CASE.TOKENS,
            (249174999744,248852567919,249920359440,240740737651))):
        ns=10**12*(i+1)
        head=str(i) if i!=3 else CASE.HEAD
        data=dict(point='派发前',source=CASE.SOURCE,used_ns=usage(log,ticket['used_ns']),completed=340+i,slot=n)
        chain.append(dict(hash=head,data=data))
        log.extend([dict(event='派发预算',head=head,slot=n,completed=340+i),
                    dict(event='开始',slot=n,token=token,ns=ns),
                    dict(event='回读',slot=n,token=token,ns=ns+span-1,audit='verified'),
                    dict(event='归档对账',ns=ns+span,result=dict(completed=1,warning=CASE.WARNING if i==3 else ''))])
    paused=dict(ns=log[-1]['ns']+100)
    log.append(dict(event='异常',error=CASE.WARNING,ns=paused['ns']+1))
    begin=dict(ns=log[-1]['ns']+10**12,wall=100.,boot='boot',token=CASE.TOKEN,raw='raw')
    seal=dict(begin=begin,head=CASE.HEAD,inputs='inputs',end_ns=begin['ns']+2*10**9,wall=102.)
    for name,value in dict(TICKET=digest(ticket),LOG=digest(log),RAW='raw',INPUTS='inputs',
                           EXTRA_NS=2*10**9,SEAL=digest(seal)).items():
        monkeypatch.setattr(CASE,name,value)
    receipts={'pause-request.json':paused,'seal-start-4252.json':begin,'seal-4252.json':seal}
    monkeypatch.setattr(waits,'read',lambda p:receipts[p.name])
    monkeypatch.setattr(CASE,'verified',lambda:None)
    def verify(out,t,rows,evidence):
        assert t==ticket and rows==log[:-4] and [r['slot'] for r in rows if r['event']=='开始']==[4256,4250,4251]
    monkeypatch.setattr(representative_run,'verify_review_order',verify)
    return ticket,chain,log,paused,seal


def test_actual_time_excludes_idle_and_does_not_create_forecast_344(monkeypatch):
    ticket,chain,log,pause,seal=controls(monkeypatch)
    out=waits.ROOT/'runs'/CASE.SOURCE
    assert usage(log[:-4],ticket['used_ns'])==CASE.BEFORE_NS==79063423705836
    used,proof=CASE.account(out,ticket,chain,log,closing=True)
    assert used==79063423705836+240740737651+2*10**9 and 'forecast_340' not in proof
    assert proof['slot']==4252 and proof['retry']==4257 and proof['supplement_ns']==2*10**9
    closed=chain+[dict(hash='closed',data=dict(point='收尾',source=CASE.SOURCE,used_ns=used,completed=344))]
    assert CASE.account(out,ticket,closed,log,closing=False)==(used,proof)
    for index,key,value in [(0,'completed',339),(2,'slot',4256),(4,'used_ns',CASE.BEFORE_NS+1)]:
        bad=deepcopy(chain)
        bad[index]['data'][key]=value
        with pytest.raises(ValueError):
            CASE.account(out,ticket,bad,log,closing=True)
    with pytest.raises(ValueError):
        CASE.account(out,ticket,chain+[dict(hash='extra',data=dict(chain[-1]['data'],point='每十次'))],log,closing=True)
    for bad in (dict(seal,head='other'),dict(seal,end_ns=seal['end_ns']+1),
                dict(seal,wall=103.),dict(seal,inputs='other')):
        with pytest.raises(ValueError):
            CASE.elapsed(log,bad,pause,ticket['boot'])
