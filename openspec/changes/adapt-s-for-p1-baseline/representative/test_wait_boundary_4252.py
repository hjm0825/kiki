"""合成停派、四次独立准入、回放及补测关系，不访问实际批次目录。"""
from copy import deepcopy
from unittest.mock import patch

import pytest

import audit_capture
import migration_review
from review_index import digest
import wait_boundary_4252 as w


def trace():
    stamp = 7475910686121
    last = 1798261993239984000
    lo,hi = 1798261993241516096,1798261993241530366
    drain = dict(ms=182250.,dispatch_ms=2250.,offset_before=5412358,offset_after=5413222,
                 sequence_before=117371,sequence_after=117379,start_ns=7475908421854,end_ns=7475910657703)
    unread = dict(read_rows=5164,unread_rows=3,cycles=1,waiting=1,first_glog_line=36089,last_glog_line=36091)
    body = dict(lines=5167,cycles=1801,errors=1800,logged=1422,calls=1421,stamp=stamp,end_ms=182250,
                offset=5413222,tail_bytes=9263,last_native_line=56859,last_glog_line=36091,
                transfer=dict(offset=5413222,transferred=5413222),last_wait_wall_ns=last,
                clock_samples=1,unread_before_end=unread,missing_callbacks=dict(errors=1,waiting=1),
                last_wait_before_frame_ns=[lo-last,hi-last],wall_bounds_ns=[lo,hi],
                last_error=[4,117316,7475830715682],
                first=dict(stamp_ms=2550,frame_ms=2600),last=dict(monotonic_ns=7475830734810,sequence=117317,
                    stamp_ms=182150,frame_ms=182200),drain=drain,
                groups=[dict(calls=2,logged=1,last=dict(line=220)),dict(calls=1420,logged=142,last=dict(line=36091))])
    return dict(details=dict(waiting=body),frames=dict(last=182250),triggered=None,
                business_metrics={},drift=False,count=3646,sweep=dict(frames=3646,minimum={}))


def test_unread_prefix_cannot_be_reclassified():
    data=trace()
    w.check_trace(data)
    b=data['details']['waiting']
    for item,changes in [(data,dict(triggered=False)),(data,dict(business_metrics={'x':1})),
                         (b,dict(after_frame={})),(b,dict(calls=1422)),(b,dict(cycles=1800)),
                         (b,dict(tail_bytes=0)),(b,dict(last_wait_before_frame_ns=[1,2])),
                         (b,dict(missing_callbacks=dict(errors=1,waiting=True))),
                         (b,dict(last_error=[4,117316,7475830734811])),(b['last'],dict(sequence=117318)),
                         (b['unread_before_end'],dict(read_rows=5167,unread_rows=0)),
                         (b['unread_before_end'],dict(first_glog_line=36090)),
                         (b['drain'],dict(sequence_after=117380)),(b['last'],dict(stamp_ms=182200)),
                         (b['transfer'],dict(transferred=5413223)),(b['drain'],dict(offset_after=5413223)),
                         (b['drain'],dict(end_ns=b['stamp']+1)),(b['drain'],dict(dispatch_ms=2300))]:
        with patch.dict(item,changes),pytest.raises(ValueError,match='4252'):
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
    originals=list(range(3703,3736))
    same=dict(stage_index=2,pending_originals=originals,available_originals=originals,selected_executed=197,
              waiting_for_integration=81,new_rechecks=[])
    ticket=dict(same,source=w.previous.SOURCE,out=w.SOURCE,next=4256,wait_retry=4256,full_plan_next=4256,
                support={'post':support},transition=w.previous.MIGRATION,queue=[4256,*originals,*range(4250,4255)],
                boot=dict(id='boot'),time_extension=dict(hours=28),used_ns=w.START_NS)
    queue=dict(same,next=4257,full_plan_next=4257,queue=[4257,*originals,4253,4254])
    chain=[]
    def add(source,point,slot,completed,used,wall):
        data=dict(source=source,point=point,slot=slot,completed=completed,used_ns=used,wall_ns=int(wall*1e9),
                  previous=chain[-1]['hash'] if chain else 'old',time_approval=digest(ticket['time_extension']),
                  time_limit_ns=28*3_600_000_000_000,limit=200*2**30)
        chain.append(dict(data=data,hash=digest(data)))
        return chain[-1]['hash']
    old=add(w.previous.SOURCE,'收尾',4256,340,w.START_NS,1)
    ticket['budget']=add(w.previous.SOURCE,'副本前',4256,340,w.START_NS,2)
    logs,cars,rows,files=[],[],{},{}
    for i,(n,token,rep,elapsed) in enumerate(zip(w.ORDER,w.TOKENS,[5,3,4,5],w.ELAPSED)):
        head=add(w.SOURCE,'派发前',n,340+i,w.START_NS+sum(w.ELAPSED[:i]),3+i)
        end=w.TERMINAL_NS-(3-i)*300_000_000_000
        ns=end-elapsed
        logs.extend([dict(event='派发预算',slot=n,ns=ns-2,completed=340+i,head=head),
                     dict(event='发车写盘检查',ns=ns-1),
                     dict(event='开始',ns=ns,slot=n,rep=rep,token=token,cid=w.first_wait.CID),
                     dict(event='回读',ns=ns+1),dict(event='归档对账',ns=end)])
        cars.append(dict(slot=n,token=token,kind='retest' if not i else 'diagnostic',start_ns=ns,read_ns=ns+1,
                         sealed_ns=end,elapsed_ns=elapsed,frames=3646,platform='通过' if i<3 else '证据不足',
                         algorithm='失败' if i<3 else '证据不足'))
        rows[n]=dict(slot=n,token=token,result_digest=([*w.RESULTS,w.RESULT])[i],archive_digest='archive',
                     manifest_sha256=w.MANIFEST)
        files[f'{n}.json']={'timing':n}
        files[f'log-receipt-{n}.json']={'log':token}
        if i<3:
            replay=files[f'replay-{n}.json']=dict(entry=dict(manifest='old'))
            ready=files[f'{n}.ready']=dict(slot=n,token=token,ticket=digest(ticket),manifest='old',
                replay=digest(replay),timing=digest(files[f'{n}.json']),log=digest(files[f'log-receipt-{n}.json']))
            logs.extend([dict(event='等待前车复核',slot=n,token=token,ns=end+1),
                         dict(event='前车复核完成',slot=n,token=token,ns=end+2,proof=digest(ready))])
    logs.append(dict(event='异常',error='附加等待日志与末帧时序不清',ns=end+2))
    pause=dict(origin='本机服务异常',ns=end+1)
    begin=dict(boot='boot',ns=end+30_000_000_000,wall=10.,raw='raw',token=w.TOKEN)
    seal=dict(begin=begin,inputs='inputs',end_ns=begin['ns']+extra,wall=18.,head=head,archive='archive')
    close=add(w.SOURCE,'收尾',4257,344,total,20.)
    data=trace()
    entry=dict(slot=4252,origin=w.SOURCE,campaign=dict(kind='diagnostic',rep=5,cid=w.first_wait.CID),
               manifest=w.MANIFEST,result=w.RESULT,archive='archive')
    safety=dict(token=w.TOKEN,entry=entry,frames=3646,intervals=3645,minimum={},algorithm_changed=False,
                violations=[],unresolved=[],rejected_in_motion_ms=[])
    pos=dict(slot=4252,kind='wait_unread_review',source=w.SOURCE,original=w.TOKEN,raw='raw',frame_count=3646,
             platform='证据不足',algorithm='证据不足',result_sha256=w.RESULT,archive_sha256='archive',
             review_frames=data['frames'],control_rejections=[],
             wait_frames=dict(first_wait=2550,first_receive=2600,first_observation=34450,low=40200,
                              second_wait=40350,stopped=41200,first_stopped_wait=41250,
                              last_wait=182150,last_receive=182200,cut=182250),
             seal=digest(seal),trace=digest(data),safety=digest(safety))
    repair=dict(original=w.TOKEN,retry_slot=4257,original_digest=digest(pos),trace=digest(data),safety=digest(safety))
    mapping={'last':182250,'review.last':182250,**{'wait.'+k:v for k,v in pos['wait_frames'].items()}}
    replay=dict(token=w.TOKEN,entry=entry,proof=digest(pos),mapping=mapping,samples={str(t):{} for t in mapping.values()})
    ready=dict(slot=4252,token=w.TOKEN,ticket=digest(ticket),manifest=w.MANIFEST,replay=digest(replay),
               timing=digest(files['4252.json']),log=digest(files['log-receipt-4252.json']))
    pins=dict(inputs='inputs',raw='raw',supplement_ns=extra,seal=digest(seal),position=digest(pos),
              trace=digest(data),safety=digest(safety),repair=digest(repair))
    proof=dict(pins,source=w.SOURCE,original=w.TOKEN,slot=4252,retry=4257,active_ns=w.ELAPSED[-1])
    prior=dict(source=w.previous.SOURCE,representative=dict(used_ns=w.START_NS,budget=old))
    current=dict(source=w.SOURCE,previous=w.previous.SOURCE,records=[None]*525,last_event='异常',
                 repair_links=deepcopy(w.LINKS),recovery=proof,next_stage_digest=digest(queue),
                 representative=dict(used_ns=total,budget=close))
    budget={k:v for k,v in chain[-1]['data'].items() if k not in ('limit','previous','wall_ns')}
    summary=dict(recovery=proof,budget=budget,next=4257,pause_request=pause)
    files.update({'pause-request.json':pause,'seal-start-4252.json':begin,'seal-4252.json':seal,
                  'position-4252.json':pos,'wait-count-4252.json':data,'repair-4252.json':repair,
                  'safety-4252.json':safety,'next-stage.json':queue,'replay-4252.json':replay,'4252.ready':ready})
    for key,v in dict(LOG=digest(logs),TICKET=digest(ticket),HEAD=head,PINS=pins,READY=digest(ready)).items():
        monkeypatch.setattr(w,key,v)
    for module in (w,audit_capture):
        monkeypatch.setattr(module,'read',lambda p:files[p.name])
    timing=(ticket,prior,current,dict(cars=cars,used_ns=total),budget,chain)
    return (out,ticket,logs,current,summary,cars,rows,[]),timing,files


def test_supplement_and_three_ready_predecessors(sample):
    args,_,files=sample
    d,ticket,logs,current,summary,cars,rows,_=args
    for item,changes in [(cars[0],dict(kind='diagnostic')),(cars[-1],dict(kind='retest')),
                         (cars[1],dict(algorithm='通过')),(cars[2],dict(elapsed_ns=1)),
                         (rows[4256],dict(result_digest='replaced')),(current,dict(repair_links=[])),
                         (files['safety-4252.json'],dict(violations=['x'])),
                         (files['next-stage.json'],dict(next=4253)),(summary,dict(next=4252))]:
        with patch.dict(item,changes),pytest.raises(ValueError,match='4252'):
            w.inspect(*args)
    w.inspect(*args)
    report=audit_capture.serial_reviews(d,ticket,logs,cars)
    assert (report['verified'],report['completed_before_stop'],report['verified_after_incident'])==(4,3,[4252])
    assert [(v['slot'],v['next_slot']) for v in report['intervals']]==[(4256,4250),(4250,4251),(4251,4252)]
    with patch.object(w,'READY','wrong'),pytest.raises(ValueError,match='4252'):
        audit_capture.serial_reviews(d,ticket,logs,cars)
    with patch.dict(files['replay-4252.json']['mapping'],{'wait.cut':182150}),pytest.raises(ValueError):
        w.check_replay(files['position-4252.json'],files['wait-count-4252.json'],files['replay-4252.json'])
    run=dict(slot=4252,source=w.SOURCE,first=3682,token=w.TOKEN,result=w.RESULT,kind='diagnostic',
             platform='证据不足',algorithm='证据不足')
    assert '5,164' in w.notice(run) and '4257' in w.notice(run)
    with pytest.raises(ValueError):
        w.notice(dict(run,frames=3646))


def test_budget_has_no_tenth_forecast_or_seal_wait(sample,monkeypatch):
    args,timing,_=sample
    w.inspect(*args)
    monkeypatch.setattr('stage_review.check_time',lambda *a:28)
    report=migration_review.time_receipt(*timing)
    assert report['after_ns']==w.START_NS+sum(w.ELAPSED)+w.PINS['supplement_ns']
    assert 'forecast_340' not in report
    for error in ('repeated','supplement','wait','slot','old','late','extra'):
        ticket,prior,current,capture,summary,rows=trial=deepcopy(timing)
        if error=='repeated': rows.insert(-1,rows[-2])
        if error=='supplement': current['recovery']['supplement_ns']-=1
        if error=='wait': capture['cars'][-1]['elapsed_ns']+=30_000_000_000
        if error=='slot': rows[3]['data']['slot']=4251
        if error=='old': rows[-1]['data']['previous']=w.previous.HEAD
        if error=='late': capture['cars'][-1]['sealed_wall']=21.
        if error=='extra': rows.insert(-1,dict(rows[-2],data=dict(rows[-2]['data'],point='每十次')))
        with pytest.raises(ValueError):
            migration_review.time_receipt(*trial)


def test_priority_retest_without_renumbering(sample):
    args,_,files=sample
    ticket=args[1]
    q=files['next-stage.json']
    w.check_queue(ticket,q)
    for queue in ([4257,*q['queue'][1:-1]],[*q['queue'][1:],4257],[4257,*q['queue'][1:-2],4252,4253]):
        with pytest.raises(ValueError,match='4252'):
            w.check_queue(ticket,dict(q,queue=queue))
    rows=[dict(slot=i) for i in range(1,521)]
    rows.append(dict(slot=4255,token=w.previous.TOKEN,result_digest=w.previous.RESULT))
    rows.extend(dict(v,kind='diagnostic' if n!=4256 else 'retest') for n,v in args[6].items())
    old=dict(source=w.SOURCE,records=rows,repair_links=deepcopy(w.LINKS))
    links=[*old['repair_links'],dict(original=4252,retry=4257)]
    nxt=dict(previous=w.SOURCE,records=rows,repair_links=links)
    grant=dict(q,source=w.SOURCE,wait_retry=4257)
    w.check_successor(old,nxt,grant,[])
    w.check_successor(old,nxt,grant,[dict(slot=4257,kind='retest')])
    for point,change in [(nxt,dict(repair_links=links[:-1])),(grant,dict(wait_retry=4256)),
                         (rows[-5],dict(token='other')),(rows[-4],dict(result_digest='new'))]:
        with patch.dict(point,change),pytest.raises(ValueError):
            w.check_successor(old,nxt,grant,[])
    with pytest.raises(ValueError):
        w.check_successor(old,nxt,grant,[dict(slot=4253,kind='diagnostic')])


def test_migration_does_not_reuse_previous_scope():
    names=migration_review.UNREAD_FILES
    before={k:'old' for k in names}
    after={k:'new' for k in names}
    assert migration_review.changes(before,after,source=w.SOURCE).keys()==names
    for source,files in [(w.previous.SOURCE,after),(w.first_wait.SOURCE,after),
                         (w.SOURCE,dict(after,unexpected='extra')),
                         (w.SOURCE,{k:v for k,v in after.items() if k!='adapter/tad_ros_runtime.py'})]:
        with pytest.raises(ValueError):
            migration_review.changes(before,files,source=source)


def test_migration_binds_all_525_tokens_and_installed_runtime(tmp_path,monkeypatch):
    before,after=tmp_path/w.SOURCE,tmp_path/'successor'
    files=[p/'S/adapter/tad_ros_runtime.py' for p in (before,after)]
    for path,body in zip(files,[b'old',b'next']):
        path.parent.mkdir(parents=True)
        path.write_bytes(body)
    old=dict(source=w.SOURCE,implementation='first',bindings={'cid':dict(seal='seal')},
             records=[dict(token=str(n)) for n in range(525)])
    entry=dict(before=['old'],after=['new'],seal='seal',records={r['token']:'R' for r in old['records']})
    proof=dict(source=w.SOURCE,count=525,checkpoint=digest(old),previous='first',scenes={'cid':entry},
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
        with patch.dict(item,update),pytest.raises(ValueError,match='4252'):
            inspect()
    files[-1].write_bytes(b'unexpected')
    with pytest.raises(ValueError,match='4252'):
        inspect()
