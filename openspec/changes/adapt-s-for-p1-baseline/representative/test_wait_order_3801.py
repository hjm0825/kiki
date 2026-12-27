"""合成 3801 的同帧逆序回调、发车复核、例行预测及其补测，完全隔离正式档案。"""
from copy import deepcopy
from unittest.mock import patch

import pytest

import audit_capture
import block_review
import migration_review
from review_index import digest
import wait_order_3801 as w


def trace():
    order=dict(wait_first=1444,same_frame=1444,min_ns=66581,max_ns=21725580,
               monitor_since_ms={'/nav_error_code':800.,'/obstime_count':600.})
    after=dict(cycles=1,waiting=1,first_glog_line=36516,last_glog_line=36518,
               first_wall_ns=1798267266703147000,last_wall_ns=1798267266703171000)
    body=dict(calls=1444,logged=1445,errors=1821,cycles=1821,offset=5475973,tail_bytes=9497,
              end_ms=182300,stamp=12749360291215,lines=5234,last_native_line=57526,last_glog_line=36518,
              clock_samples=4453,transfer=dict(offset=5475973,transferred=5475973),order=order,after_end=after,
              wall_bounds_ns=[1798267266691121213,1798267266691147418],
              dispatch_wall_bounds_ns=[1798267266691121504,1798267266691122453],
              tail_sha256='61287c7af79b0dcb02069e830817fb5ce39fb061a0c2ee9457e49e9d38a12628',
              missing_callbacks=dict(errors=0,waiting=0),
              first=dict(stamp_ms=40000,frame_ms=40000),last_error=[4,118102,12749306609790],
              last=dict(stamp_ms=182200,frame_ms=182250,sequence=118096,monotonic_ns=12749305482845),
              groups=[dict(calls=1445,logged=145,last=dict(line=36518))])
    end=2_001_580_438
    claim=dict(status='resumed',token=w.TOKEN,cid=w.CID,resume=dict(token=w.TOKEN,phase='running'),
               request=dict(due=40800,ms=40850,stamp=1,speed=0.),request_ns=2,begin_ns=100,end_ns=end,
               frozen=dict(due=40800,ms=40900,stamp=3,speed=0.))
    controls=[dict(ms=40900+i*50,stamp=end+i if i else 3,accepted=i==0 or i>4,
                   reason='control_not_allowed' if 1<=i<=4 else 'accepted',sequence=0 if 1<=i<=4 else (851 if i else 809),
                   age=dict(wall_only_expired=i in (1,2),confirming_renewal=i in (3,4)),
                   speed=0.,brake=1.) for i in range(21)]
    at=[dict(stamp_ms=40900,sequence=i,monotonic_ns=end+i if i else 5,point=[5000,i//10+1]) for i in range(22)]
    pause=dict(receipt=claim,controls=controls,elapsed_ns=end-100,at_hold=at,simulation_advance_ms=0,
               received_during_hold=[])
    return dict(details=dict(waiting=body,clock_pause=pause),frames=dict(last=182300),triggered=None,
                business_metrics={},drift=False,count=3647,sweep=dict(frames=3647,minimum={}))


def test_callback_order_and_post_frame_cycle_stay_separate():
    data=trace()
    w.check_trace(data)
    b=data['details']['waiting']
    p=data['details']['clock_pause']
    for item,changes in [(data,dict(triggered=False)),(data,dict(business_metrics={'x':1})),
                         (b,dict(after_frame={})),(b,dict(calls=1445)),(b,dict(cycles=1822)),
                         (b,dict(unread_before_end={})),(b,dict(tail_sha256='x')),
                         (b,dict(missing_callbacks=dict(errors=0,waiting=False))),
                         (b['order'],dict(wait_first=1443)),(b['order'],dict(same_frame=1443)),
                         (b['order'],dict(min_ns=-1)),(b['order'],dict(max_ns=0)),
                         (b['order']['monitor_since_ms'],{'/nav_error_code':600.}),
                         (b['after_end'],dict(cycles=True)),(b['after_end'],dict(first_glog_line=36515)),
                         (b['after_end'],dict(first_wall_ns=b['wall_bounds_ns'][0])),
                         (b,dict(dispatch_wall_bounds_ns=b['wall_bounds_ns'])),
                         (p,dict(simulation_advance_ms=50)),(p,dict(received_during_hold=[p['at_hold'][1]])),
                         (p['at_hold'][1],dict(monotonic_ns=200)),(p['controls'][1],dict(accepted=True)),
                         (p['controls'][4]['age'],dict(wall_only_expired=True)),(p['controls'][5],dict(sequence=0)),
                         (p['controls'][2],dict(speed=.1)),(p['at_hold'][20],dict(point=[5000,2])),
                         (b['last'],dict(sequence=118103)),
                         (p['receipt'],dict(token='wrong'))]:
        with patch.dict(item,changes),pytest.raises(ValueError,match='3801'):
            w.check_trace(data)


@pytest.fixture
def sample(tmp_path,monkeypatch):
    out=tmp_path/w.SOURCE
    writer=out/'S/tools/tad_sim/probes/representative_post.py'
    writer.parent.mkdir(parents=True)
    writer.write_bytes(b'fake')
    support='a06a792400a593829a0693d05fe30854d9029e77ec3d4b06fbaaae59d3bf813f'
    monkeypatch.setattr(audit_capture,'sha',lambda data:support if data==b'fake' else '')
    extra=8_000_000_000
    total=w.START_NS+sum(w.ELAPSED)+extra
    originals=[*w.ORDER[3:],*range(3823,3847)]
    reopen=[f'new-{i}' for i in range(8)]
    same=dict(stage_index=2,waiting_for_integration=81,new_rechecks=[],scope=[],blocked=[])
    ticket=dict(same,source=w.previous.SOURCE,out=w.SOURCE,next=4257,wait_retry=4257,full_plan_next=4257,
                support={'post':support},transition=w.previous.MIGRATION,queue=[4257,*originals,4253,4254],
                pending_originals=originals,available_originals=originals,selected_executed=197,
                reopen=sorted([*reopen,w.CIDS[3],w.CIDS[6],w.CID]),
                boot=dict(id='boot'),time_extension=dict(hours=28),used_ns=w.START_NS)
    queue=dict(same,next=4265,full_plan_next=4265,queue=[4265,*originals[9:],*range(4258,4265)],
               pending_originals=originals[9:],available_originals=originals[9:],selected_executed=206,reopen=reopen)
    chain=[]
    def add(source,point,slot,completed,used,wall):
        data=dict(source=source,point=point,slot=slot,completed=completed,used_ns=used,wall_ns=int(wall*1e9),
                  previous=chain[-1]['hash'] if chain else 'old',time_approval=digest(ticket['time_extension']),
                  time_limit_ns=28*3_600_000_000_000,limit=200*2**30)
        chain.append(dict(data=data,hash=digest(data)))
        return chain[-1]['hash']
    old=add(w.previous.SOURCE,'收尾',4257,344,w.START_NS,1)
    ticket['budget']=add(w.previous.SOURCE,'副本前',4257,344,w.START_NS,2)
    logs,cars,rows,files=[],[],{},{}
    for i,(n,token,rep,elapsed) in enumerate(zip(w.ORDER,w.TOKENS,[6,6,7]+[1,2,3]*3,w.ELAPSED)):
        used=w.START_NS+sum(w.ELAPSED[:i])
        head=add(w.SOURCE,'派发前',n,344+i,used,3+i)
        end=w.TERMINAL_NS-(11-i)*300_000_000_000
        ns=end-elapsed
        logs.append(dict(event='派发预算',slot=n,ns=ns-4,completed=344+i,head=head))
        if i==11:
            logs.extend([dict(event='写盘超限待复核',ns=ns-3,budget=head,ticket=digest(ticket),
                              nonce=w.WRITER['nonce'],used_ns=used,job=dict(slot=n)),
                         dict(event='写盘原地复核',ns=ns-2,nonce=w.WRITER['nonce'],hold=w.HOLD,
                              response=dict(hold=w.HOLD,count=536,records=w.HELD_RECORDS),
                              reserve=dict(used_ns=used,completed=355),stop=None)])
        logs.extend([dict(event='发车写盘检查',ns=ns-1,recheck=w.WRITER['nonce'],ok=True,max_ms=7.868),
                     dict(event='开始',ns=ns,slot=n,rep=rep,token=token,cid=w.CIDS[i]),
                     dict(event='回读',ns=ns+1),dict(event='归档对账',ns=end,
                          result=dict(warning='等待回调早于错误码' if i==11 else ''),
                          progress=dict(extra=238 if i==11 else 231))])
        cars.append(dict(slot=n,token=token,kind=w.KINDS[i],start_ns=ns,read_ns=ns+1,sealed_ns=end,
                         elapsed_ns=elapsed,frames=w.FRAMES[i],platform='通过' if i<11 else '证据不足',
                         algorithm=(['失败']*3+['未触发']*6+['失败']*2+['证据不足'])[i]))
        rows[n]=dict(slot=n,token=token,kind=w.KINDS[i],source=w.SOURCE,result_digest=([*w.RESULTS,w.RESULT])[i],
                     archive_digest='archive',manifest_sha256=w.MANIFEST)
        if n==3705:
            forecast=add(w.SOURCE,'每十次',n,350,used+elapsed,3+i+.5)
            logs.append(dict(event='容量预测',head=forecast,completed=350,ns=end+1))
        files[f'{n}.json']={'timing':n}
        files[f'log-receipt-{n}.json']={'log':token}
        if i<11:
            replay=files[f'replay-{n}.json']=dict(entry=dict(manifest='old'))
            ready=files[f'{n}.ready']=dict(slot=n,token=token,ticket=digest(ticket),manifest='old',
                replay=digest(replay),timing=digest(files[f'{n}.json']),log=digest(files[f'log-receipt-{n}.json']))
            logs.extend([dict(event='等待前车复核',slot=n,token=token,ns=end+2),
                         dict(event='前车复核完成',slot=n,token=token,ns=end+3,proof=digest(ready))])
    logs.append(dict(event='异常',error='等待回调早于错误码',ns=end+2))
    pause=dict(origin='本机服务异常',ns=end+1)
    begin=dict(boot='boot',ns=end+30_000_000_000,wall=10.,raw='raw',token=w.TOKEN)
    seal=dict(begin=begin,inputs='inputs',end_ns=begin['ns']+extra,wall=18.,head=head,archive='archive')
    close=add(w.SOURCE,'收尾',4265,356,total,20.)
    data=trace()
    entry=dict(slot=3801,origin=w.SOURCE,campaign=dict(kind='original',rep=3,cid=w.CID),
               manifest=w.MANIFEST,result=w.RESULT,archive='archive')
    safety=dict(token=w.TOKEN,entry=entry,frames=3647,intervals=3646,minimum={},algorithm_changed=False,
                violations=[],unresolved=[],rejected_in_motion_ms=[])
    pos=dict(slot=3801,kind='wait_order_review',source=w.SOURCE,original=w.TOKEN,raw='raw',frame_count=3647,
             platform='证据不足',algorithm='证据不足',result_sha256=w.RESULT,archive_sha256='archive',
             review_frames=data['frames'],control_rejections=[],
             wait_frames=dict(w.POINTS),
             seal=digest(seal),trace=digest(data),safety=digest(safety))
    repair=dict(original=w.TOKEN,retry_slot=4265,original_digest=digest(pos),trace=digest(data),safety=digest(safety))
    mapping={'last':182300,'review.last':182300,**{'wait.'+k:v for k,v in pos['wait_frames'].items()}}
    replay=dict(token=w.TOKEN,entry=entry,proof=digest(pos),mapping=mapping,
                samples={str(t):dict(speed=0.) for t in mapping.values()})
    ready=dict(slot=3801,token=w.TOKEN,ticket=digest(ticket),manifest=w.MANIFEST,replay=digest(replay),
               timing=digest(files['3801.json']),log=digest(files['log-receipt-3801.json']))
    pins=dict(inputs='inputs',raw='raw',supplement_ns=extra,seal=digest(seal),position=digest(pos),
              trace=digest(data),safety=digest(safety),repair=digest(repair))
    proof=dict(pins,source=w.SOURCE,original=w.TOKEN,slot=3801,retry=4265,active_ns=w.ELAPSED[-1])
    prior=dict(source=w.previous.SOURCE,representative=dict(used_ns=w.START_NS,budget=old))
    kinds=['original']*297+['diagnostic']*158+['retest']*69
    records=[dict(slot=i,kind=k) for i,k in enumerate(kinds,1)]
    records.append(dict(slot=4252,token=w.previous.TOKEN,result_digest=w.previous.RESULT,kind='diagnostic'))
    records.extend(rows.values())
    current=dict(source=w.SOURCE,previous=w.previous.SOURCE,records=records,last_event='异常',bindings=dict.fromkeys(range(102)),
                 repair_links=deepcopy(w.LINKS),recovery=proof,next_stage_digest=digest(queue),
                 representative=dict(used_ns=total,budget=close))
    budget={k:v for k,v in chain[-1]['data'].items() if k not in ('limit','previous','wall_ns')}
    summary=dict(recovery=proof,budget=budget,next=4265,pause_request=pause)
    files.update({'pause-request.json':pause,'seal-start-3801.json':begin,'seal-3801.json':seal,
                  'position-3801.json':pos,'wait-count-3801.json':data,'repair-3801.json':repair,
                  'safety-3801.json':safety,'next-stage.json':queue,'replay-3801.json':replay,'3801.ready':ready})
    for key,v in dict(LOG=digest(logs),TICKET=digest(ticket),HEAD=head,PINS=pins,READY=digest(ready),
                      FORECAST=forecast).items():
        monkeypatch.setattr(w,key,v)
    for module in (w,audit_capture):
        monkeypatch.setattr(module,'read',lambda p:files[p.name])
    timing=(ticket,prior,current,dict(cars=cars,used_ns=total),budget,chain)
    return (out,ticket,logs,current,summary,cars,rows,[deepcopy(w.WRITER)]),timing,files


def test_single_in_place_review_bound_to_frozen_history(sample):
    args,_,_=sample
    _,ticket,logs,_,_,cars,_,reviewed=args
    w.check_dispatch(ticket,logs,cars,reviewed)
    for item,change in [(logs[-7],dict(ticket='x')),(logs[-6]['response'],dict(records='x')),
                        (logs[-6]['reserve'],dict(used_ns=0)),(logs[-6],dict(stop='复核中止')),
                        (logs[-5],dict(ok=False)),(logs[-5],dict(ns=logs[-4]['ns'])),
                        (logs[-4],dict(rep=1)),(logs[-2]['progress'],dict(extra=231)),
                        (reviewed[0],dict(rounds_ms=[2.928]))]:
        with patch.dict(item,change),patch.object(w,'LOG',digest(logs)),pytest.raises(ValueError,match='3801'):
            w.check_dispatch(ticket,logs,cars,reviewed)
    for reviews in ([],reviewed+reviewed):
        with pytest.raises(ValueError):
            w.check_dispatch(ticket,logs,cars,reviews)


def test_supplement_and_eleven_ready_predecessors(sample):
    args,_,files=sample
    d,ticket,logs,current,summary,cars,rows,_=args
    for item,changes in [(cars[0],dict(kind='diagnostic')),(cars[-1],dict(kind='retest')),
                         (cars[1],dict(algorithm='通过')),(cars[2],dict(elapsed_ns=1)),
                         (rows[4257],dict(result_digest='replaced')),(current,dict(repair_links=[])),
                         (files['safety-3801.json'],dict(violations=['x'])),
                         (files['next-stage.json'],dict(next=4258)),(summary,dict(next=3801))]:
        with patch.dict(item,changes),pytest.raises(ValueError,match='3801'):
            w.inspect(*args)
    w.inspect(*args)
    report=audit_capture.serial_reviews(d,ticket,logs,cars)
    assert (report['verified'],report['completed_before_stop'],report['verified_after_incident'])==(12,11,[3801])
    assert [(v['slot'],v['next_slot']) for v in report['intervals']]==list(zip(w.ORDER,w.ORDER[1:]))
    with patch.object(w,'READY','wrong'),pytest.raises(ValueError,match='3801'):
        audit_capture.serial_reviews(d,ticket,logs,cars)
    with patch.dict(files['replay-3801.json']['mapping'],{'wait.cut':182150}),pytest.raises(ValueError):
        w.check_replay(files['position-3801.json'],files['wait-count-3801.json'],files['replay-3801.json'])
    run=dict(slot=3801,source=w.SOURCE,first=3799,token=w.TOKEN,result=w.RESULT,kind='original',
             platform='证据不足',algorithm='证据不足')
    rendered=block_review.render(dict(source=w.SOURCE,runs=[run],pending=[]))
    assert w.notice(run) in rendered and '5,234' in rendered and '4265' in rendered and '41,150' in rendered
    for obj,change in [(files['replay-3801.json']['mapping'],{'wait.control_accepted':40950}),
                       (files['replay-3801.json']['samples']['41150'],dict(speed=.1))]:
        with patch.dict(obj,change),pytest.raises(ValueError,match='3801'):
            w.check_replay(files['position-3801.json'],files['wait-count-3801.json'],files['replay-3801.json'])
    with pytest.raises(ValueError):
        w.notice(dict(run,frames=3647))


def test_budget_keeps_one_regular_forecast_and_no_seal_wait(sample,monkeypatch):
    args,timing,_=sample
    w.inspect(*args)
    monkeypatch.setattr('stage_review.check_time',lambda *a:28)
    report=migration_review.time_receipt(*timing)
    assert report['after_ns']==w.START_NS+sum(w.ELAPSED)+w.PINS['supplement_ns']
    assert 'forecast_340' not in report
    for error in ('repeated','supplement','wait','slot','old','late','extra','missing','recovered'):
        ticket,prior,current,capture,summary,rows=trial=deepcopy(timing)
        if error=='repeated': rows.insert(-1,rows[-2])
        if error=='supplement': current['recovery']['supplement_ns']-=1
        if error=='wait': capture['cars'][-1]['elapsed_ns']+=30_000_000_000
        if error=='slot': rows[3]['data']['slot']=4251
        if error=='old': rows[-1]['data']['previous']=w.previous.HEAD
        if error=='late': capture['cars'][-1]['sealed_wall']=21.
        if error=='missing': rows.pop(8)
        if error=='recovered': current['recovery']['forecast_350']=w.FORECAST
        if error=='extra': rows.insert(-1,dict(rows[-2],data=dict(rows[-2]['data'],point='每十次')))
        with pytest.raises(ValueError):
            migration_review.time_receipt(*trial)


def test_priority_retest_without_renumbering(sample):
    args,_,files=sample
    ticket=args[1]
    q=files['next-stage.json']
    w.check_queue(ticket,q)
    for queue in ([4265,*q['queue'][1:-1]],[*q['queue'][1:],4265],[4265,*q['queue'][1:-2],4264,4263]):
        with pytest.raises(ValueError,match='3801'):
            w.check_queue(ticket,dict(q,queue=queue))
    old=args[3]
    rows=old['records']
    links=[*old['repair_links'],dict(original=3801,retry=4265)]
    nxt=dict(previous=w.SOURCE,records=rows,repair_links=links)
    grant=dict(q,source=w.SOURCE,wait_retry=4265)
    w.check_successor(old,nxt,grant,[])
    w.check_successor(old,nxt,grant,[dict(slot=4265,kind='retest')])
    for point,change in [(nxt,dict(repair_links=links[:-1])),(grant,dict(wait_retry=4258)),
                         (rows[-13],dict(token='other')),(rows[-12],dict(result_digest='new')),
                         (rows[-1],dict(kind='diagnostic'))]:
        with patch.dict(point,change),pytest.raises(ValueError):
            w.check_successor(old,nxt,grant,[])
    with pytest.raises(ValueError):
        w.check_successor(old,nxt,grant,[dict(slot=4258,kind='diagnostic')])


def test_migration_does_not_reuse_previous_scope():
    names=migration_review.ORDER_FILES
    before={k:'old' for k in names}
    after={k:'new' for k in names}
    assert migration_review.changes(before,after,source=w.SOURCE).keys()==names
    for source,files in [(w.previous.SOURCE,after),(w.previous.previous.SOURCE,after),
                         (w.SOURCE,dict(after,unexpected='extra')),
                         (w.SOURCE,{k:v for k,v in after.items() if k!='adapter/tad_ros_runtime.py'})]:
        with pytest.raises(ValueError):
            migration_review.changes(before,files,source=source)


def test_migration_binds_all_537_tokens_and_installed_runtime(tmp_path,monkeypatch):
    before,after=tmp_path/w.SOURCE,tmp_path/'successor'
    files=[p/'S/adapter/tad_ros_runtime.py' for p in (before,after)]
    for path,body in zip(files,[b'old',b'next']):
        path.parent.mkdir(parents=True)
        path.write_bytes(body)
    old=dict(source=w.SOURCE,implementation='first',bindings={str(i):dict(seal='seal') for i in range(102)},
             records=[dict(token=str(n)) for n in range(537)])
    scenes={cid:dict(before=['old'],after=['new'],seal='seal',records={}) for cid in old['bindings']}
    for i,row in enumerate(old['records']):
        scenes[str(i%102)]['records'][row['token']]='R'
    entry=scenes['0']
    proof=dict(source=w.SOURCE,count=537,checkpoint=digest(old),previous='first',scenes=scenes,
               old_environment='old',new_environment='new',
               changed={'tad_ros_runtime.py':[w.sha(b'old'),w.sha(b'next')]})
    ticket=dict(source=w.SOURCE,out=after.name,implementation='second',stage_index=2,environments='new')
    previous=dict(environments='old')
    monkeypatch.setattr(w,'TICKET',digest(previous))
    monkeypatch.setattr(w,'RUNTIME',list(proof['changed']['tad_ros_runtime.py']))
    monkeypatch.setattr(w,'source_directory',lambda name:tmp_path/name)
    monkeypatch.setattr(w,'read',lambda path:previous if path.name=='prepare' else proof)
    def inspect():
        signed=digest(proof)
        with patch.object(w,'MIGRATION',signed):
            w.check_environment(after,dict(ticket,transition=signed),old,proof)
    inspect()
    for item,update in [(entry,dict(records={**entry['records'],'other':'bad'})),
                        (entry,dict(before=['new'])),(proof,dict(new_environment='old')),
                        (proof,dict(changed={'revision.py':['a','b']}))]:
        with patch.dict(item,update),pytest.raises(ValueError,match='3801'):
            inspect()
    files[-1].write_bytes(b'unexpected')
    with pytest.raises(ValueError,match='3801'):
        inspect()
