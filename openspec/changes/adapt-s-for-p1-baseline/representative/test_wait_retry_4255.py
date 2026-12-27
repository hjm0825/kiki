"""自造票据、日志和预算行。无需实采目录、台账、GUI 或 ROS。"""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest

import audit_capture
import migration_review
import stage_review
import wait_retry_4255 as w
from review_index import digest


def trace():
    stamp = 1798258553802070000
    detail = dict(calls=1422, logged=1423, errors=1800, cycles=1801, offset=5378934, end_ms=182300,
                  stamp=4036471894267, lines=5169, last_native_line=56859, last_glog_line=36092,
                  last_wait_wall_ns=stamp, last_count_wall_ns=stamp+28000, clock_samples=2,
                  wall_bounds_ns=[stamp+40000,stamp+41000], last_wait_before_frame_ns=[40000,41000],
                  missing_callbacks=dict(errors=1,waiting=1),transfer=dict(offset=5378934,transferred=5378980),
                  groups=[dict(calls=2,logged=1,last=dict(line=219)),dict(calls=1421,logged=143,last=dict(line=36091))],
                  last=dict(sequence=117382,monotonic_ns=4036383067432),last_error=[4,117381,4036383043936])
    return dict(details=dict(waiting=detail), triggered=None,business_metrics={},drift=False,count=3647,
                frames=dict(last=182300),sweep=dict(frames=3647,minimum={}))


def test_complete_line_offset_and_transferred_are_distinct():
    data = trace()
    w.check_trace(data)
    detail = data['details']['waiting']
    for values in [dict(after_frame=None),dict(logged=1422),dict(calls=1423),dict(errors=1801),
                   dict(cycles=1800), dict(last_count_wall_ns=detail['last_wait_wall_ns']),
                   dict(transfer=dict(offset=5378980,transferred=5378980)),
                   dict(transfer=dict(offset=5378934,transferred=5378934)),
                   dict(groups=[dict(calls=1423,logged=144,last=dict(line=36091))]),dict(last_error=[4,117383,4036383067410]),
                   dict(missing_callbacks=dict(errors=1,waiting=True))]:
        with patch.dict(detail,values), pytest.raises(ValueError,match='4255'):
            w.check_trace(data)
    for changes in [dict(triggered=True),dict(triggered=False),dict(business_metrics=dict(duration=10))]:
        with pytest.raises(ValueError,match='4255'):
            w.check_trace(dict(data,**changes))


@pytest.fixture
def sample(monkeypatch):
    first = w.TERMINAL_NS - w.ACTIVE_NS
    extra = 9_000_000_000
    total = w.BEFORE_NS + w.ACTIVE_NS + extra
    begin = dict(boot='boot',token=w.TOKEN,raw='raw',ns=w.TERMINAL_NS + 500_000_000_000,wall=700.)
    pause = dict(origin='本机服务异常',ns=w.TERMINAL_NS+1)
    logs = [dict(event='派发预算',ns=first-2,slot=4255,completed=339),dict(event='发车写盘检查',ns=first-1),
            dict(event='开始',slot=4255,token=w.TOKEN,rep=4,cid=w.prior.CID,ns=first),
            dict(event='回读',ns=first+1),dict(event='归档对账',ns=w.TERMINAL_NS),
            dict(event='异常',ns=w.TERMINAL_NS+2,error='两份原始控制、错误与等待日志不符')]
    originals = list(range(3703,3736))
    common = dict(stage_index=2,pending_originals=originals,available_originals=originals,
                  waiting_for_integration=81,selected_executed=197,new_rechecks=[])
    ticket = dict(common,source=w.prior.SOURCE,out=w.SOURCE,boot=dict(id='boot'),checkpoint='prior',
                  used_ns=w.BEFORE_NS,next=4255,wait_retry=4255,full_plan_next=4255,time_extension={'hours':28},
                  support={'post':'a06a792400a593829a0693d05fe30854d9029e77ec3d4b06fbaaae59d3bf813f'},
                  queue=[4255,*originals,*range(4250,4255)])
    q = dict(common,next=4256,full_plan_next=4256,queue=[4256,*ticket['queue'][1:]])
    rows = []
    def add(source, point, slot, count, used, wall):
        data = dict(source=source,point=point,slot=slot,completed=count,used_ns=used,wall_ns=int(wall*1e9),
                    stop=None,time_approval=digest(ticket['time_extension']),time_limit_ns=28*3_600_000_000_000,
                    limit=200*2**30,previous=rows[-1]['hash'] if rows else 'first')
        rows.append(dict(hash=digest(data),data=data))
        return rows[-1]['hash']
    old = add(w.prior.SOURCE,'收尾',4255,339,w.BEFORE_NS,1)
    ticket['budget'] = add(w.prior.SOURCE,'副本前',4255,339,w.BEFORE_NS,2)
    head = logs[0]['head'] = add(w.SOURCE,'派发前',4255,339,w.BEFORE_NS,3)
    forecast = add(w.SOURCE,'每十次',4255,340,total,710)
    close = add(w.SOURCE,'收尾',4256,340,total,711)
    seal = dict(begin=begin,head=head,inputs='inputs',archive='archive',end_ns=begin['ns']+extra,wall=709.)
    f = dict(scope='sample',source=w.SOURCE,slot=4255,token=w.TOKEN,ticket=digest(ticket),closed_log=digest(logs),
             original_head=head,head=forecast,checkpoint='prior',terminal_ns=w.TERMINAL_NS,original_used_ns=w.BEFORE_NS,
             active_ns=w.ACTIVE_NS,supplement_ns=extra,seal=digest(seal),used_ns=total,record=deepcopy(rows[-2]))
    data = trace()
    entry = dict(slot=4255,origin=w.SOURCE,campaign=dict(kind='retest',rep=4,cid=w.prior.CID),
                 result=w.RESULT,archive='archive',manifest=w.MANIFEST)
    safety = dict(entry=entry,token=w.TOKEN,frames=3647,intervals=3646,minimum={},violations=[],unresolved=[],
                  algorithm_changed=False,rejected_in_motion_ms=[])
    marks = dict(first_wait=2600,first_receive=2650,first_observation=34400,low=40150,
                 second_wait=40300,stopped=41150,first_stopped_wait=41200,last_wait=182200,last_receive=182200,cut=182300)
    pos = dict(kind='wait_missing_review',slot=4255,source=w.SOURCE,original=w.TOKEN,raw='raw',
               platform='证据不足',algorithm='证据不足',result_sha256=w.RESULT,archive_sha256='archive',
               trace=digest(data),safety=digest(safety),seal=digest(seal),control_rejections=[],
               wait_frames=marks,review_frames=data['frames'],frame_count=3647)
    repair = dict(original=w.TOKEN,original_digest=digest(pos),retry_slot=4256,trace=digest(data),safety=digest(safety))
    times = {'last':182300,'review.last':182300,**{'wait.'+k:v for k,v in marks.items()}}
    replay = dict(proof=digest(pos),token=w.TOKEN,mapping=times,samples={str(v):{} for v in times.values()},entry=entry)
    proof = dict(source=w.SOURCE,original=w.TOKEN,slot=4255,retry=4256,inputs='inputs',raw='raw',
                 active_ns=w.ACTIVE_NS,supplement_ns=extra,seal=digest(seal),trace=digest(data),safety=digest(safety),
                 position=digest(pos),repair=digest(repair),forecast_340=digest(f))
    car = dict(slot=4255,kind='retest',token=w.TOKEN,start_ns=first,read_ns=first+1,sealed_ns=w.TERMINAL_NS,
               elapsed_ns=w.ACTIVE_NS,frames=3647,platform='证据不足',algorithm='证据不足')
    prior = dict(source=w.prior.SOURCE,representative=dict(budget=old,used_ns=w.BEFORE_NS))
    current = dict(source=w.SOURCE,records=[None]*521,repair_links=[dict(original=4249,retry=4255)],last_event='异常',
                   recovery=proof,next_stage_digest=digest(q),representative=dict(used_ns=total,budget=close))
    budget = {k:v for k,v in rows[-1]['data'].items() if k not in ('version','previous','wall_ns','limit')}
    summary = dict(recovery=proof,budget=budget,next=4256,pause_request=pause)
    files = {'seal-start-4255.json':begin,'seal-4255.json':seal,'pause-request.json':pause,'next-stage.json':q,
             'capacity-recovery-340.json':f,'position-4255.json':pos,'repair-4255.json':repair,'wait-count-4255.json':data,
             'replay-4255.json':replay,'safety-4255.json':safety}
    monkeypatch.setattr(w,'read',lambda p:files[p.name])
    for name,value in dict(PINS={k:proof[k] for k in w.PINS},TICKET=digest(ticket),LOG=digest(logs),
                           HEAD=head,CAPACITY_HEAD=forecast).items():
        monkeypatch.setattr(w,name,value)
    capture = dict(used_ns=total,cars=[car])
    archived = {4255:dict(manifest_sha256=w.MANIFEST,result_digest=w.RESULT,archive_digest='archive')}
    args = (Path(w.SOURCE),ticket,logs,current,summary,capture['cars'],archived,[])
    return args,(ticket,prior,current,capture,budget,rows),files


def test_first_attempt_stopped_and_sealed_once(sample):
    args,timing,files = sample
    replay = files['replay-4255.json']
    for item,changes in [(replay['mapping'],{'wait.last_receive':182300}),
                         (files['seal-4255.json'],dict(head=w.CAPACITY_HEAD)),
                         (files['next-stage.json'],dict(next=4250)),
                         (args[3]['recovery'],dict(active_ns=0)),
                         (args[3]['recovery'],dict(forecast_340=w.CAPACITY_HEAD)),
                         (args[5][0],dict(kind='diagnostic'))]:
        with patch.dict(item,changes), pytest.raises(ValueError,match='4255'):
            w.inspect(*args)
    with pytest.raises(ValueError,match='4255'):
        w.inspect(*args[:-1],[dict(slot=4255)])
    w.inspect(*args)
    car, = args[5]
    assert car['initial_receipt_ns'] == w.TERMINAL_NS and car['sealed_ns'] == files['seal-4255.json']['end_ns']
    assert car['elapsed_ns'] == w.ACTIVE_NS + 9_000_000_000
    with pytest.raises(ValueError,match='4255'):
        w.inspect(*args)
    run = dict(car,source=w.SOURCE,first=3682,result=w.RESULT)
    run.pop('frames')
    assert '1,422' in w.notice(run)
    with pytest.raises(ValueError,match='4255'):
        w.notice(dict(run,frames=3647))


def test_migration_counts_dispatch_forecast_and_close_separately(sample,monkeypatch):
    args,timing,files = sample
    w.inspect(*args)
    monkeypatch.setattr(stage_review,'check_time',lambda *a:28)
    result = migration_review.time_receipt(*timing)
    assert result['after_ns'] == w.BEFORE_NS+w.ACTIVE_NS+9_000_000_000
    assert result['forecast_340'] == digest(files['capacity-recovery-340.json'])
    for error in ['missing','repeat','retimed','wrong-head','wrong-seal','late','overcount','summary','ticket']:
        ticket,_,current,capture,budget,rows = trial = deepcopy(timing)
        if error=='missing': rows.pop(-2)
        if error=='repeat': rows.insert(-1,rows[-2])
        if error=='retimed': rows[-2]['data']['used_ns'] -= 9_000_000_000
        if error=='wrong-head': rows[-1]['data']['previous'] = w.HEAD
        if error=='wrong-seal': current['recovery']['seal'] = 'different'
        if error=='late': capture['cars'][0]['sealed_wall'] = 710.
        if error=='overcount': capture['cars'][0]['elapsed_ns'] += 500_000_000_000
        if error=='summary': budget['completed'] = 339
        if error=='ticket': ticket['checkpoint'] = 'unrelated'
        with pytest.raises(ValueError,match='4255'):
            migration_review.time_receipt(*trial)


def test_no_preceding_car_but_ready_still_required(sample,monkeypatch,tmp_path):
    args,_,files = sample
    w.inspect(*args)
    _,ticket,logs,_,_,cars,_,_ = args
    out = tmp_path/w.SOURCE
    script = out/'S/tools/tad_sim/probes/representative_post.py'
    script.parent.mkdir(parents=True)
    script.write_bytes(b'sample')
    monkeypatch.setattr(audit_capture,'sha',lambda data:ticket['support']['post'] if data==b'sample' else '')
    files['4255.json'] = {'frames':3647}
    files['log-receipt-4255.json'] = {'token':w.TOKEN}
    ready = files['4255.ready'] = dict(slot=4255,token=w.TOKEN,ticket=digest(ticket),manifest=w.MANIFEST,
                                       timing=digest(files['4255.json']),replay=digest(files['replay-4255.json']),
                                       log=digest(files['log-receipt-4255.json']))
    monkeypatch.setattr(audit_capture,'read',lambda p:files[p.name])
    monkeypatch.setattr(w,'READY',digest(ready))
    assert audit_capture.serial_reviews(out,ticket,logs,cars) == dict(
        verified=1,completed_before_stop=0,intervals=[],verified_after_incident=[4255])
    for k in ('ticket','replay','log','timing','token','manifest'):
        with patch.dict(ready,{k:'wrong'}),pytest.raises(ValueError):
            audit_capture.serial_reviews(out,ticket,logs,cars)
    for changes in [[],cars+cars]:
        with pytest.raises(ValueError):
            audit_capture.serial_reviews(out,ticket,logs,changes)
    with patch.dict(files['4255.json'],frames=3646),patch.dict(ready,timing=digest(files['4255.json'])),pytest.raises(ValueError):
        audit_capture.serial_reviews(out,ticket,logs,cars)
    with pytest.raises(ValueError):
        audit_capture.serial_reviews(out,ticket,logs+[dict(event='前车复核完成',slot=4255)],cars)


def test_queue_and_followup_allow_pre_dispatch_pause_only(sample):
    args,_,files = sample
    q = files['next-stage.json']
    w.check_queue(args[1],q)
    for bad in [dict(q,queue=q['queue'][:-1]),dict(q,queue=q['queue'][1:]+[4256]),dict(q,next=4250),
                dict(q,new_rechecks=[4255]),dict(q,selected_executed=198),dict(q,waiting_for_integration=80)]:
        with pytest.raises(ValueError,match='4255'):
            w.check_queue(args[1],bad)
    old = dict(source=w.SOURCE,repair_links=[dict(original=4249,retry=4255)],
               records=[dict(slot=4255,token=w.TOKEN,kind='retest')])
    ck = dict(previous=w.SOURCE,records=old['records'],repair_links=old['repair_links']+[dict(original=4255,retry=4256)])
    ticket = dict(q,source=w.SOURCE,wait_retry=4256)
    cars = [dict(slot=4256,kind='retest')]
    w.check_successor(old,ck,ticket,[])
    w.check_successor(old,dict(ck,records=[*old['records'],*cars]),ticket,cars)
    for check,grant,runs in [(dict(ck,records=old['records']+cars),ticket,[]),
                             (dict(ck,repair_links=[dict(original=4249,retry=4256)]),ticket,cars),
                             (ck,dict(ticket,wait_retry=4255),cars),(ck,ticket,[dict(slot=4256,kind='diagnostic')])]:
        with pytest.raises(ValueError,match='4255'):
            w.check_successor(old,check,grant,runs)


def test_retry_migration_cannot_expand_file_list():
    old = {k:'a' for k in migration_review.RETRY_FILES | migration_review.DESKTOP}
    new = {**old, **{k:'b' for k in migration_review.RETRY_FILES | migration_review.RETRY_NEW}}
    assert len(migration_review.changes(old,new,source=w.SOURCE)) == 9
    with pytest.raises(ValueError):
        migration_review.changes(old,new,source=w.prior.SOURCE)
    for k in new:
        broken = dict(new)
        if k in migration_review.RETRY_NEW: broken.pop(k)
        elif k in migration_review.DESKTOP: broken[k] = 'unexpected'
        else: broken[k] = old[k]
        with pytest.raises(ValueError):
            migration_review.changes(old,broken,source=w.SOURCE)


def test_runtime_change_rebinds_only_checked_and_implementation():
    a = dict(frozen_cid='cid',scene_id=1,checked=['before'],implementation='old',parameters={'seed':8})
    b = dict(a,checked=['after'],implementation='new')
    original = dict(a,checked=['earlier'],implementation='initial')
    tokens = {'token':'cid'}
    old = ({'cid':a},{'token':original},tokens)
    new = ({'cid':b},{'token':deepcopy(original)},tokens)
    move = dict(seal=digest(a),before=['before'],after=['after'],records={'token':digest(original)})
    prior = dict(source=w.SOURCE,implementation='old',records=[dict(slot=4249,token='token',manifest_sha256='m')])
    row = [4249,'token','m',digest(original),'after']
    proof = dict(scenes={'cid':move},count=1,records_sha256=digest([row]))
    args = prior, dict(implementation='new'), proof, old, new, {'cid':b}
    assert migration_review.bindings(*args)['cid']['checked']=='after'
    for item,update in [(b,dict(parameters={'seed':7})),(move,dict(after=['before'])),
                        (prior,dict(source=w.prior.SOURCE)),(new[1],{'token':a}),
                        (proof,dict(records_sha256=digest([row[:-1]+['before']])))]:
        with patch.dict(item,update),pytest.raises(ValueError):
            migration_review.bindings(*args)


def test_environment_is_exclusive_to_signed_runtime_change(tmp_path,monkeypatch):
    old = dict(source=w.SOURCE,implementation='old',records=[dict(token=str(i)) for i in range(521)],
               bindings={'cid':{'seal':'signed'}})
    source,target = tmp_path/w.SOURCE,tmp_path/'next'
    paths = [root/'S/adapter/tad_ros_runtime.py' for root in (source,target)]
    for p,content in zip(paths,[b'old',b'new']):
        p.parent.mkdir(parents=True)
        p.write_bytes(content)
    before = dict(environments='old')
    proof = dict(source=w.SOURCE,checkpoint=digest(old),previous='old',old_environment='old',new_environment='new',
                 count=521,changed={'tad_ros_runtime.py':[w.sha(b'old'),w.sha(b'new')]},
                 scenes={'cid':dict(before=['a'],after=['b'],seal='signed',records={r['token']:'saved' for r in old['records']})})
    ticket = dict(source=w.SOURCE,out=target.name,implementation='new',environments='new',stage_index=2,
                  transition=digest(proof))
    monkeypatch.setattr(w,'MIGRATION',digest(proof))
    monkeypatch.setattr(w,'TICKET',digest(before))
    monkeypatch.setattr(w,'source_directory',lambda name:tmp_path/name)
    monkeypatch.setattr(w,'read',lambda path:before if path.name=='prepare' else proof)
    w.check_environment(target,ticket,old,proof)
    with pytest.raises(ValueError):
        w.check_environment(target,dict(ticket,transition='wrong'),old,proof)
    paths[-1].write_bytes(b'changed')
    with pytest.raises(ValueError):
        w.check_environment(target,ticket,old,proof)


def test_diagnostic_stop_and_failed_retest_remain_visible_until_repair():
    from category_review import retest_chains
    stop = dict(platform='证据不足',algorithm='证据不足',halt='stop',storage=True,audit='verified',locked=True)
    common = dict(cid=w.prior.CID,batch='batch',side=0)
    rows = [dict(common,slot=4249,kind='diagnostic',result=stop),
            dict(common,slot=4255,kind='retest',retest_of=4249,result=stop)]
    report = dict(links=1,unresolved_stops=[4255],representative=dict(untriggered_rechecks=[],insufficient_rechecks=[]))
    chain, = retest_chains(rows,report)
    assert not chain['resolved'] and chain['slots']==[4249,4255] and chain['start']=='diagnostic'
    rows.append(dict(common,slot=4256,kind='retest',retest_of=4255,
                     result=dict(stop,halt=None,platform='通过',algorithm='失败')))
    chain, = retest_chains(rows,dict(report,links=2,unresolved_stops=[]))
    assert chain == dict(slots=[4249,4255,4256],start='diagnostic',resolved=True,result='失败')
    assert [r['result']['platform'] for r in rows]==['证据不足','证据不足','通过']
