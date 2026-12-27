"""合成 4265 首车停派、补测关联和预算反例。全部使用合成对象和临时目录。"""
from copy import deepcopy
from unittest.mock import patch

import pytest

import audit_capture
import block_review
import migration_review
from review_index import digest
import wait_retry_4265 as w


def jobs():
    common=dict(stage_index=2,waiting_for_integration=81,pending_originals=w.PENDING,
                available_originals=w.PENDING,new_rechecks=[],scope=[],blocked=[],
                selected_executed=206,reopen=list(range(8)))
    ticket=dict(common,source=w.previous.SOURCE,out=w.SOURCE,next=4265,full_plan_next=4265,
                transition=w.previous.MIGRATION,wait_retry=4265,used_ns=w.BEFORE_NS,
                boot=dict(id='boot'),time_extension=dict(hours=28),
                queue=[4265,*w.PENDING,*range(4258,4265)])
    queue=dict(common,next=4266,full_plan_next=4266,queue=[4266,*w.PENDING,*range(4258,4265)])
    return ticket,queue


def history():
    prev=w.previous
    kinds=['original']*297+['diagnostic']*158+['retest']*69
    records=[dict(slot=i,kind=k) for i,k in enumerate(kinds,1)]
    records.append(dict(slot=4252,token=prev.previous.TOKEN,result_digest=prev.previous.RESULT,kind='diagnostic'))
    for n,k,token,result in zip(prev.ORDER,prev.KINDS,prev.TOKENS,[*prev.RESULTS,prev.RESULT]):
        records.append(dict(slot=n,source=prev.SOURCE,kind=k,token=token,result_digest=result))
    records.append(dict(slot=4265,source=w.SOURCE,kind='retest',token=w.TOKEN,result_digest=w.RESULT))
    return records


def test_4265_priority_history_and_retry_number(monkeypatch):
    ticket,q=jobs()
    w.check_queue(ticket,q)
    for field in [dict(queue=[4258,*q['queue'][1:]]),dict(queue=q['queue'][:-1]),
                  dict(queue=[*q['queue'][:-2],4264,4263]),dict(pending_originals=w.PENDING[1:]),
                  dict(reopen=[9]*8),dict(waiting_for_integration=80),dict(selected_executed=207)]:
        with pytest.raises(ValueError,match='4265'):
            w.check_queue(ticket,dict(q,**field))
    monkeypatch.setattr(w,'RESULT','current-result')
    rows={r['slot']:r for r in history()}
    w.check_history(rows)
    for item,changes in [(rows[4265],dict(kind='original')),(rows[3801],dict(result_digest='other')),
                         (rows[3801],dict(token=w.TOKEN)),(rows[4265],dict(token=w.previous.TOKEN))]:
        with patch.dict(item,changes),pytest.raises(ValueError):
            w.check_history(rows)
    with pytest.raises(ValueError):
        w.check_history({**rows,4266:{}})


def budget(monkeypatch):
    ticket,q=jobs()
    extra,active,end=8_000_000_000,240_000_000_000,400_000_000_000
    total=w.BEFORE_NS+active+extra
    chain=[]
    def add(source,point,slot,completed,used,wall):
        data=dict(source=source,point=point,slot=slot,completed=completed,used_ns=used,wall_ns=int(wall*1e9),
                  previous=chain[-1]['hash'] if chain else 'old',time_approval=digest(ticket['time_extension']),
                  time_limit_ns=28*3_600_000_000_000,limit=200*2**30)
        chain.append(dict(data=data,hash=digest(data)))
        return chain[-1]['hash']
    old=add(w.previous.SOURCE,'收尾',4265,356,w.BEFORE_NS,1)
    ticket['budget']=add(w.previous.SOURCE,'副本前',4265,356,w.BEFORE_NS,2)
    head=add(w.SOURCE,'派发前',4265,356,w.BEFORE_NS,3)
    closed=add(w.SOURCE,'收尾',4266,357,total,300)
    prior=dict(source=w.previous.SOURCE,representative=dict(used_ns=w.BEFORE_NS,budget=old))
    proof=dict(active_ns=active,supplement_ns=extra,seal='s')
    ck=dict(source=w.SOURCE,recovery=proof,representative=dict(used_ns=total,budget=closed))
    summary={k:v for k,v in chain[-1]['data'].items() if k not in ('limit','wall_ns','previous')}
    car=dict(slot=4265,kind='retest',token=w.TOKEN,start_ns=end-active,initial_receipt_ns=end,sealed_wall=295.,
             elapsed_ns=active+extra,supplement_ns=extra)
    capture=dict(cars=[car],used_ns=total)
    for key,value in dict(TERMINAL_NS=end,ACTIVE_NS=active,PINS=deepcopy(proof),HEAD=head,TICKET=digest(ticket)).items():
        monkeypatch.setattr(w,key,value)
    return ticket,prior,ck,capture,summary,chain


def test_357_not_an_extra_forecast_or_wait(monkeypatch):
    monkeypatch.setattr('stage_review.check_time',lambda *a:28)
    args=budget(monkeypatch)
    result=migration_review.time_receipt(*args)
    assert result['after_ns']==w.BEFORE_NS+w.ACTIVE_NS+w.PINS['supplement_ns']
    for error in ('duplicate','missing','supplement','wrong-terminal','wait','slot','old','late','extra'):
        ticket,_,ck,capture,summary,rows=trial=deepcopy(args)
        car=capture['cars'][0]
        if error=='duplicate': rows.insert(-1,rows[-2])
        if error=='missing': rows.pop(-2)
        if error=='supplement': ck['recovery']['supplement_ns']-=1
        if error=='wrong-terminal': car['initial_receipt_ns']-=1
        if error=='wait': car['elapsed_ns']+=30_000_000_000
        if error=='slot': rows[-2]['data']['slot']=4258
        if error=='old': rows[-1]['data']['previous']=w.previous.HEAD
        if error=='late': car['sealed_wall']=301.
        if error=='extra': ck['recovery']['forecast_357']='invented'
        with pytest.raises(ValueError):
            migration_review.time_receipt(*trial)


def incident(tmp_path, monkeypatch):
    ticket,_,_,capture,_,_=budget(monkeypatch)
    out=tmp_path/w.SOURCE
    post=out/'S/tools/tad_sim/probes/representative_post.py'
    post.parent.mkdir(parents=True)
    post.write_bytes(b'fake')
    support='a06a792400a593829a0693d05fe30854d9029e77ec3d4b06fbaaae59d3bf813f'
    monkeypatch.setattr(audit_capture,'sha',lambda data:support if data==b'fake' else '')
    ticket['support']=dict(post=support)
    car=capture['cars'][0]
    end=car.pop('initial_receipt_ns')
    ns=car['start_ns']
    car.update(elapsed_ns=w.ACTIVE_NS,read_ns=ns+1,sealed_ns=end,platform='证据不足',algorithm='证据不足')
    logs=[dict(event='派发预算',slot=4265,ns=ns-2,completed=356,head=w.HEAD),
          dict(event='发车写盘检查',ns=ns-1,ok=True),dict(event='开始',slot=4265,token=w.TOKEN,rep=1,cid=w.CID,ns=ns),
          dict(event='回读',ns=ns+1),dict(event='归档对账',ns=end,result=dict(warning=w.WARNING)),
          dict(event='异常',error=w.WARNING,ns=end+2)]
    pause=dict(origin='本机服务异常',ns=end+1)
    begin=dict(boot='boot',ns=end+30_000_000_000,wall=10.,raw='raw',token=w.TOKEN)
    seal=dict(begin=begin,inputs='inputs',end_ns=begin['ns']+w.PINS['supplement_ns'],wall=18.,head=w.HEAD,archive='a')
    proof=dict(w.PINS,raw='raw',inputs='inputs',seal=digest(seal))
    monkeypatch.setattr(w,'LOG',digest(logs))
    monkeypatch.setattr(w,'TICKET',digest(ticket))
    return out,ticket,logs,car,pause,begin,seal,proof


def test_4265_first_and_only_attempt(tmp_path,monkeypatch):
    d,ticket,logs,car,pause,begin,seal,proof=incident(tmp_path,monkeypatch)
    w.check_dispatch(ticket,logs,[car],[])
    args=(car,proof,seal,begin,pause,logs[-1],'boot')
    assert w.check_incident(*args)==w.PINS['supplement_ns']
    for what,change in [(proof,dict(supplement_ns=1)),(car,dict(elapsed_ns=1)),(car,dict(sealed_ns=w.TERMINAL_NS+1)),
                        (begin,dict(token=w.previous.TOKEN)),(begin,dict(ns=w.TERMINAL_NS)),(seal,dict(wall=19.)),
                        (pause,dict(ns=w.TERMINAL_NS)),(seal,dict(head=w.previous.HEAD))]:
        with patch.dict(what,change),pytest.raises(ValueError,match='4265'):
            w.check_incident(*args)
    for what,change in [(logs[-4],dict(rep=2)),(logs[-4],dict(cid='other')),(logs[-4],dict(token=w.previous.TOKEN)),
                        (logs[-6],dict(completed=357)),(logs[-1],dict(error='等待回调早于错误码')),
                        (car,dict(kind='original')),(car,dict(platform='通过'))]:
        with patch.dict(what,change),patch.object(w,'LOG',digest(logs)),pytest.raises(ValueError,match='4265'):
            w.check_dispatch(ticket,logs,[car],[])
    with pytest.raises(ValueError):
        w.check_dispatch(ticket,logs,[car,car],[])
    replay=dict(entry=dict(manifest='m'))
    files={'replay-4265.json':replay,'4265.json':{},'log-receipt-4265.json':{}}
    ready=files['4265.ready']=dict(slot=4265,token=w.TOKEN,ticket=digest(ticket),manifest='m',replay=digest(replay),
                                  timing=digest({}),log=digest({}))
    monkeypatch.setattr(w,'READY',digest(ready))
    monkeypatch.setattr(audit_capture,'read',lambda f:files[f.name])
    car.update(initial_receipt_ns=w.TERMINAL_NS,sealed_ns=seal['end_ns'])
    report=audit_capture.serial_reviews(d,ticket,logs,[car])
    assert report==dict(verified=1,completed_before_stop=0,intervals=[],verified_after_incident=[4265])
    bad=[*logs,dict(event='等待前车复核',slot=4265)]
    with patch.object(w,'LOG',digest(bad)),pytest.raises(ValueError,match='4265'):
        audit_capture.serial_reviews(d,ticket,bad,[car])
    with patch.object(w,'READY','wrong'),pytest.raises(ValueError,match='4265'):
        audit_capture.serial_reviews(d,ticket,logs,[car])


def trace():
    order=dict(error_first=1443,wait_first=0,same_frame=1440,min_ns=25873,max_ns=46610692,
               late_wait_cycles=list(range(409,415)),
               first_conflict=dict(frame_ms=41500,error_sequence=26238,wait_sequence=26239,lead_ns=44639),
               monitor_since_ms={'/nav_error_code':0.,'/obstime_count':0.})
    after=dict(cycles=1,waiting=1,first_glog_line=36515,last_glog_line=36517,
               first_wall_ns=1798269573662369000,last_wall_ns=1798269573662384000)
    body=dict(order=order,after_end=after,calls=1443,logged=1444,cycles=1821,errors=1821,
              offset=5475986,transfer=dict(offset=5475986,transferred=5475986),tail_bytes=8868,
              end_ms=182250,stamp=15056322277521,lines=5233,last_native_line=57525,last_glog_line=36517,
              clock_samples=4485,wall_bounds_ns=[1798269573653107443,1798269573653136939],
              dispatch_wall_bounds_ns=[1798269573653108206,1798269573653109500],
              tail_sha256='c95dfbf32afdca6ac93919d9a5e77434aa349c361af53d41cf1f973bae56dec2',
              sequence_sha256='b94aa2f40b2463d83b7419c07ecd37d928a35a6dd82c81dbadf6e38ec752486e',
              errors_sha256='b59cb690a5661ab151ca8c6ad4d7be513fe6356577727281312965674eb3ac4b',
              missing_callbacks=dict(errors=0,waiting=0),
              first=dict(stamp_ms=40050,frame_ms=40050),last_error=[4,118063,15056275486303],
              last=dict(stamp_ms=182150,frame_ms=182200,sequence=118064,monotonic_ns=15056275518948),
              groups=[dict(calls=1444,logged=145,last=dict(line=36517))])
    end=2_002_160_916
    receipt=dict(status='resumed',token=w.TOKEN,cid=w.CID,resume=dict(token=w.TOKEN,phase='running'),
                 request=dict(due=40900,ms=40900,stamp=1,speed=0.),request_ns=2,begin_ns=100,end_ns=end,
                 frozen=dict(due=40900,ms=40950,stamp=3,speed=0.))
    controls=[dict(ms=40950+i*50,stamp=end+i if i else 3,accepted=i==0 or i>4,
                   reason='control_not_allowed' if 1<=i<=4 else 'accepted',sequence=0 if 1<=i<=4 else (855 if i else 811),
                   age=dict(wall_only_expired=i in (1,2),confirming_renewal=i in (3,4)),
                   speed=0.,brake=1.) for i in range(21)]
    at=[dict(stamp_ms=40950,frame_ms=41500,branch_index=i+9,sequence=i+26218,
             monotonic_ns=end+i if i else 5,point=[5000,i//10+1]) for i in range(22)]
    pause=dict(receipt=receipt,controls=controls,elapsed_ns=end-100,at_hold=at,simulation_advance_ms=0,
               received_during_hold=[])
    return dict(details=dict(waiting=body,clock_pause=pause),frames=dict(last=182250),triggered=None,
                business_metrics={},drift=False,count=3646,sweep=dict(frames=3646,minimum={}))


def test_crossing_is_distinct_from_3801_and_end_of_recording():
    data=trace()
    w.check_trace(data)
    body=data['details']['waiting']
    order=body['order']
    hold=data['details']['clock_pause']
    for item,changes in [(data,dict(triggered=False)),(data,dict(business_metrics={'wrong':1})),
                         (order,dict(wait_first=1443)),(order,dict(same_frame=1443)),(order,dict(max_ns=1)),
                         (order,dict(late_wait_cycles=[31,32,33,34,35,36])),
                         (order['first_conflict'],dict(error_sequence=26239,wait_sequence=26238)),
                         (order['first_conflict'],dict(lead_ns=-44639)),
                         (order['monitor_since_ms'],{'/nav_error_code':False}),
                         (body,dict(after_frame={})),(body,dict(unread_before_end={})),(body,dict(errors=1822)),
                         (body,dict(errors_sha256='wrong')),(body,dict(sequence_sha256='wrong')),
                         (body,dict(tail_sha256='wrong')),(body['after_end'],dict(waiting=True)),
                         (hold,dict(simulation_advance_ms=50)),(hold,dict(received_during_hold=[hold['at_hold'][1]])),
                         (hold['at_hold'][-1],dict(branch_index=31)),(hold['at_hold'][1],dict(monotonic_ns=150)),
                         (hold['controls'][4]['age'],dict(wall_only_expired=True)),
                         (hold['controls'][1],dict(accepted=True)),(hold['controls'][5],dict(sequence=0)),
                         (hold['controls'][2],dict(speed=.1)),(hold['controls'][0],dict(brake=.9))]:
        with patch.dict(item,changes),pytest.raises(ValueError,match='4265'):
            w.check_trace(data)


def test_4265_closure_keeps_4266_pending(tmp_path,monkeypatch):
    d,ticket,logs,car,pause,begin,seal,p=incident(tmp_path,monkeypatch)
    q=jobs()[1]
    car['frames']=3646
    data=trace()
    marks=deepcopy(w.POINTS)
    entry=dict(slot=4265,origin=w.SOURCE,campaign=dict(slot=4265,kind='retest',rep=1,cid=w.CID),
               manifest=w.MANIFEST,result=w.RESULT,archive='a')
    safety=dict(token=w.TOKEN,entry=entry,frames=3646,intervals=3645,minimum={},algorithm_changed=False,
                violations=[],unresolved=[],rejected_in_motion_ms=[])
    pos=dict(slot=4265,kind='wait_interleave_review',source=w.SOURCE,original=w.TOKEN,raw='raw',frame_count=3646,
             platform='证据不足',algorithm='证据不足',result_sha256=w.RESULT,archive_sha256='a',
             review_frames=data['frames'],control_rejections=[],wait_frames=marks,
             seal=digest(seal),trace=digest(data),safety=digest(safety))
    repair=dict(original=w.TOKEN,retry_slot=4266,original_digest=digest(pos),trace=digest(data),safety=digest(safety))
    mapping={'last':182250,'review.last':182250,**{'wait.'+k:v for k,v in marks.items()}}
    replay=dict(token=w.TOKEN,entry=entry,proof=digest(pos),mapping=mapping,
                samples={str(t):dict(speed=0.) for t in mapping.values()})
    p.update(position=digest(pos),trace=digest(data),safety=digest(safety),repair=digest(repair))
    monkeypatch.setattr(w,'PINS',deepcopy(p))
    p.update(source=w.SOURCE,original=w.TOKEN,slot=4265,retry=4266,active_ns=w.ACTIVE_NS)
    records=history()
    records[-1].update(manifest_sha256=w.MANIFEST,archive_digest='a',replay=digest(replay))
    used=w.BEFORE_NS+w.ACTIVE_NS+p['supplement_ns']
    current=dict(source=w.SOURCE,previous=w.previous.SOURCE,records=records,last_event='异常',bindings=dict.fromkeys(range(102)),
                 repair_links=deepcopy(w.LINKS),recovery=p,next_stage_digest=digest(q),representative=dict(used_ns=used))
    summary=dict(recovery=p,budget=dict(used_ns=used,completed=357),next=4266,pause_request=pause)
    files={'pause-request.json':pause,'seal-start-4265.json':begin,'seal-4265.json':seal,
           'position-4265.json':pos,'wait-count-4265.json':data,'repair-4265.json':repair,
           'safety-4265.json':safety,'next-stage.json':q,'replay-4265.json':replay}
    monkeypatch.setattr(w,'read',lambda path:files[path.name])
    def inspect():
        cars=[deepcopy(car)]
        w.inspect(d,ticket,logs,current,summary,cars,{4265:records[-1]},[])
        return cars[0]
    assert inspect()['elapsed_ns']==used-w.BEFORE_NS
    run=dict(slot=4265,source=w.SOURCE,first=3799,token=w.TOKEN,result=w.RESULT,kind='retest',
             platform='证据不足',algorithm='证据不足')
    text=block_review.render(dict(source=w.SOURCE,runs=[run],pending=[4266]))
    assert w.notice(run) in text and '第 31–36 次' in text and '4266' in text and '待执行' in text
    for changes in (dict(frames=3646),dict(kind='diagnostic'),dict(token=w.previous.TOKEN)):
        with pytest.raises(ValueError,match='4265'):
            w.notice(dict(run,**changes))
    for item,changes in [(current,dict(repair_links=[*w.LINKS,dict(original=4265,retry=4266)])),
                         (p,dict(retry=4258)),(summary,dict(next=4258)),(p,dict(forecast_357='bad')),
                         (summary['budget'],dict(used_ns=used-1)),(summary['budget'],dict(completed=358)),
                         (entry['campaign'],dict(rep=2)),(records[-1],dict(replay='other'))]:
        with patch.dict(item,changes),pytest.raises(ValueError):
            inspect()
    for item,changes in [(mapping,{'wait.control_accepted':41150}),(mapping,{'wait.freeze_frozen':40900}),
                         (mapping,{'wait.last_receive':182150}),(mapping,{'review.last':182200}),
                         (replay['samples']['41200'],dict(speed=.1))]:
        with patch.dict(item,changes),pytest.raises(ValueError,match='4265'):
            w.check_replay(pos,data,replay)
