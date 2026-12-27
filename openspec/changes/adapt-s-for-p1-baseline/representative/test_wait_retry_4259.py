"""4259 单车停派、真实补算点和后续三票的离线反例。不打开录制、实库或实采预算。"""
from copy import deepcopy
import json
from unittest.mock import patch

import pytest

import audit_capture as capture
import stage_review as stage
import wait_retry_4259 as w
from review_index import HERE, digest, read, sha


def save(path,value):
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
    return path


def history():
    p = w.previous.previous
    kinds = ['original']*297+['diagnostic']*158+['retest']*69
    rows = [dict(slot=i,kind=k,token=f'old{i}') for i,k in enumerate(kinds,1)]
    rows.append(dict(slot=4252,token=p.previous.TOKEN,result_digest=p.previous.RESULT,kind='diagnostic'))
    for n,k,token,result in zip(p.ORDER,p.KINDS,p.TOKENS,[*p.RESULTS,p.RESULT]):
        rows.append(dict(slot=n,source=p.SOURCE,kind=k,token=token,result_digest=result))
    rows.extend([
        dict(slot=4265,source=w.previous.SOURCE,kind='retest',token=w.previous.TOKEN,result_digest=w.previous.RESULT),
        dict(slot=4266,source='s-q11-nhbconvi',kind='retest',token='fb4f9762fa264a2d8ca3894b1e58ab9a',
             result_digest='2f639fe289a2f4a173f8c249462b673f6943f80f4c4a60264e08789af9e9db3e'),
        dict(slot=4258,source=w.PREVIOUS,kind='diagnostic',token='69347929bd5d4a4c9c0efb3bd0ac90ba',
             result_digest='54df61d54b4cb86294f62a0d6309466e4517056adf1740ae3b9bfbb512e874ec'),
        dict(slot=4259,source=w.SOURCE,kind='diagnostic',token=w.TOKEN,result_digest=w.RESULT,
             manifest_sha256=w.MANIFEST,archive_digest='a')])
    return rows


def schedule(count):
    first = [4259,4267,4260,4261,4262][count+1]
    queue = ([4267] if count==0 else [])+[*w.PENDING,*range(4259 if count<0 else 4259+max(count,1),4265)]
    return dict(next=first,full_plan_next=first,queue=queue,scope=[w.CID],blocked=[],new_rechecks=[],
                pending_originals=list(w.PENDING),available_originals=list(w.PENDING),stage_index=2,
                selected_executed=206,waiting_for_integration=81,reopen=list(range(8)))


def incident_ticket():
    return dict(schedule(-1),source=w.PREVIOUS,out=w.SOURCE,pause_after=1,preview_only=False,
                transition=None,environments='before',used_ns=w.BEFORE_NS,checkpoint='ck',
                approval='approval',implementation='old',revision='revision',support={},selection='selection',
                writer_review='writer',
                boot=dict(id='boot'),time_extension=dict(hours=28))


def incident_log():
    end = w.TERMINAL_NS
    start = end-w.ACTIVE_NS
    return [dict(event='派发预算',slot=4259,head=w.HEAD,completed=359,ns=start-2),
            dict(event='发车写盘检查',ns=start-1),
            dict(event='开始',slot=4259,token=w.TOKEN,cid=w.CID,rep=2,ns=start),
            dict(event='回读',ns=start+1),dict(event='归档对账',ns=end,result=dict(warning=w.WARNING)),
            dict(event='异常',ns=end+2,wall=120,error=w.WARNING)]


def incident_car():
    end = w.TERMINAL_NS
    start = end-w.ACTIVE_NS
    return dict(slot=4259,kind='diagnostic',token=w.TOKEN,start_ns=start,read_ns=start+1,sealed_ns=end,
                elapsed_ns=w.ACTIVE_NS,algorithm='证据不足',platform='证据不足',frames=3646)


def test_original_third_ticket_cannot_be_success_or_other_source(tmp_path,monkeypatch):
    ticket,logs,car = incident_ticket(),incident_log(),incident_car()
    d = tmp_path/w.SOURCE
    monkeypatch.setattr(w,'TICKET',digest(ticket))
    monkeypatch.setattr(w,'LOG',digest(logs))
    assert capture.validation_for(d,ticket,logs,540,'unused')==(None,None)
    w.check_dispatch(ticket,logs,[car],[])
    w.check_queue(ticket,schedule(0))
    with pytest.raises(ValueError):
        capture.validation_for(tmp_path/'other',ticket,logs,540,'unused')
    for value,change in [(car,dict(platform='通过')),(car,dict(kind='retest')),(logs[2],dict(rep=3)),
                         (logs[-1],dict(event='暂停')),(logs[0],dict(completed=360)),
                         (logs[-2],dict(ns=logs[-2]['ns']-1)),(logs[-1],dict(error='等待回调早于错误码'))]:
        with patch.dict(value,change),patch.object(w,'LOG',digest(logs)),pytest.raises(ValueError):
            w.check_dispatch(ticket,logs,[car],[])
    for field in [dict(next=4260),dict(queue=[4267,*w.PENDING,*range(4259,4265)]),
                  dict(available_originals=w.PENDING[1:]),dict(new_rechecks=[1]),dict(waiting_for_integration=80)]:
        with pytest.raises(ValueError):
            w.check_queue(ticket,dict(schedule(0),**field))
    records = {row['slot']:row for row in history()}
    w.check_history(records)
    for slot in [4259,4258,4266,4265,3801]:
        with patch.dict(records[slot],token='elsewhere'),pytest.raises(ValueError):
            w.check_history(records)
    pause = dict(origin='本机服务异常',ns=w.TERMINAL_NS+1)
    begin = dict(ns=w.TERMINAL_NS+100,wall=180,boot='boot',token=w.TOKEN,raw=w.PINS['raw'])
    seal = dict(begin=begin,end_ns=begin['ns']+w.PINS['supplement_ns'],wall=180+w.PINS['supplement_ns']/1e9,
                head=w.HEAD,inputs=w.PINS['inputs'])
    p = dict(w.PINS,seal=digest(seal),active_ns=w.ACTIVE_NS)
    args = (car,p,seal,begin,pause,logs[-1],'boot')
    monkeypatch.setattr(w,'PINS',deepcopy(p))
    assert w.check_incident(*args)==9345290359
    for value,change in [(car,dict(elapsed_ns=1)),(p,dict(supplement_ns=1)),(begin,dict(token=w.previous.TOKEN)),
                         (pause,dict(ns=w.TERMINAL_NS)),(seal,dict(head=w.previous.HEAD))]:
        with patch.dict(value,change),pytest.raises(ValueError):
            w.check_incident(*args)


def test_separate_ready_after_incident(tmp_path,monkeypatch):
    d = tmp_path/w.SOURCE
    ticket,logs,car = incident_ticket(),incident_log(),incident_car()
    post = d/'S/tools/tad_sim/probes/representative_post.py'
    original = type(post).read_bytes
    monkeypatch.setattr(type(post),'read_bytes',lambda p:b'post' if p==post else original(p))
    support = 'a06a792400a593829a0693d05fe30854d9029e77ec3d4b06fbaaae59d3bf813f'
    ticket['support'] = dict(post=support)
    monkeypatch.setattr(capture,'sha',lambda b:support if b==b'post' else '')
    replay = dict(entry=dict(manifest=w.MANIFEST))
    ready = dict(slot=4259,token=w.TOKEN,ticket=digest(ticket),manifest=w.MANIFEST,
                 replay=digest(replay),timing=digest({}),log=digest({}))
    files = {'replay-4259.json':replay,'4259.json':{},'4259.ready':ready,'log-receipt-4259.json':{}}
    monkeypatch.setattr(capture,'read',lambda f:files[f.name])
    monkeypatch.setattr(w,'LOG',digest(logs))
    monkeypatch.setattr(w,'READY',digest(ready))
    car.update(initial_receipt_ns=w.TERMINAL_NS,sealed_ns=w.TERMINAL_NS+1000)
    actual = capture.serial_reviews(d,ticket,logs,[car])
    assert actual==dict(verified=1,completed_before_stop=0,intervals=[],verified_after_incident=[4259])
    with patch.object(w,'READY',w.previous.READY),pytest.raises(ValueError):
        capture.serial_reviews(d,ticket,logs,[car])
    bad = [*logs,dict(event='等待前车复核',slot=4259)]
    with patch.object(w,'LOG',digest(bad)),pytest.raises(ValueError):
        capture.serial_reviews(d,ticket,bad,[car])


def trace():
    # 只利用既有的三份小型只读诊断概要，合成可变的补封旁证。
    report,stopped,audit = w._original()
    ns = 1_000_000
    end = ns+stopped['pause']['elapsed_ns']
    receipt = dict(token=w.TOKEN,cid=w.CID,status='resumed',resume=dict(token=w.TOKEN,phase='running'),
                   request=dict(ms=40800,due=40800,speed=0,stamp=1),request_ns=2,begin_ns=ns,end_ns=end,
                   frozen=dict(ms=40850,due=40800,speed=0,stamp=3))
    controls = [dict(ms=40850+i*50,stamp=end+i if i else 3,accepted=i==0 or i>4,brake=1,speed=0,
                     reason='control_not_allowed' if 1<=i<=4 else 'accepted',
                     sequence=0 if 1<=i<=4 else 858 if i else 807,
                     age=dict(wall_only_expired=i in (1,2),confirming_renewal=i in (3,4))) for i in range(21)]
    held = [dict(stamp_ms=40850,sequence=80+i,monotonic_ns=end+10+i) for i in range(22)]
    pause = dict(receipt=receipt,controls=controls,elapsed_ns=end-ns,simulation_advance_ms=0,received_during_hold=[],
                 at_hold=held)
    wait = dict(errors=1821,cycles=1822,logged=1445,calls=1444,missing_cycle=1822,
                stamp=21529074326627,end_ms=182250,offset=5479016,tail_bytes=6748,lines=5234,
                last_native_line=57526,last_glog_line=36518,clock_samples=4550,
                last_wait_wall_ns=1798276046399935000,groups=stopped['groups'],transfer=stopped['transfer'],
                tail_sha256=audit['tail_sha256'],last_error=[4,118023,21529011588672],
                log_hashes=dict(native=audit['raw_sha256'],glog=audit['glog_sha256']),
                order=dict(error_first=1444,same_frame=1444,min_ns=136294,max_ns=801229,
                           monitor_since_ms={'/nav_error_code':0.,'/obstime_count':0.}),
                first=dict(stamp_ms=39950,frame_ms=39950,sequence=24798,monotonic_ns=21384681777520),
                last=dict(stamp_ms=182150,frame_ms=182200,sequence=118024,monotonic_ns=21529011856063),
                missing_callbacks=dict(errors=1,waiting=1),source_sha256=report['observed_prefix']['source_sha256'],
                sequence_sha256='b6ad033bb3f1a70e618012d287b3996a5d6de07d9fa933ff980720d8a113e808',
                errors_sha256='afd66217da28449f5a4b03e58ad1a55516d0879db5d21da73c17804bd27e502b',
                wall_bounds_ns=stopped['end_wall_bounds_ns'],dispatch_wall_bounds_ns=stopped['dispatch_wall_bounds_ns'],
                conservative_bounds_ns=audit['envelope_ns'],last_wait_before_frame_ns=[5221570,5255190],
                wait_call_before_end=None)
    return dict(triggered=None,drift=False,business_metrics={},count=3646,sweep=dict(frames=3646),
                frames=dict(last=182250),details=dict(waiting=wait,clock_pause=pause))


def test_preserve_unobserved_pair_and_frozen_receipts():
    data = trace()
    w.check_trace(data)
    q = data['details']['waiting']
    hold = data['details']['clock_pause']
    for value,change in [(q,dict(calls=1445)),(q,dict(errors=1822)),(q,dict(after_frame={})),
                         (q,dict(unread_before_end=3)),(q,dict(wait_call_before_end=True)),
                         (q,dict(missing_cycle=1821)),(q,dict(source_sha256='other')),
                         (q['missing_callbacks'],dict(errors=0)),(q,dict(last_error=[4,118025,1])),
                         (q,dict(conservative_bounds_ns=q['wall_bounds_ns'])),(data,dict(triggered=False)),
                         (hold,dict(received_during_hold=[9])),(hold['at_hold'][0],dict(monotonic_ns=80000)),
                         (hold['controls'][4],dict(accepted=True)),(hold['controls'][5],dict(sequence=855))]:
        with patch.dict(value,change),pytest.raises(ValueError):
            w.check_trace(data)


def budget_row(chain, point, source, slot, count, used, reason=None):
    forecast = dict(by_category={'S08':dict(archived=count,remaining=105)},remaining=105,
                    reference=dict(original=306,diagnostic=163,retest=72,long_samples=396),peak_increment=2**30)
    data = dict(previous=chain[-1]['hash'] if chain else sha(b'initial'),point=point,source=source,slot=slot,
                completed=count,used_ns=used,wall_ns=(10000+len(chain))*10**9,stop=reason,
                time_limit_ns=28*3_600_000_000_000,time_approval=digest(dict(hours=28)),limit=200*2**30,
                allocated={},bytes=0,remaining_bytes=200*2**30,forecast=forecast,required_bytes=2**30,
                shortage_bytes=0,disk_shortage_bytes=0)
    chain.append(dict(hash=digest(data),data=data))
    return chain[-1]['hash']


def summary_of(row):
    return {k:v for k,v in row['data'].items() if k not in ('limit','wall_ns','previous','version')}


@pytest.fixture
def base(tmp_path,monkeypatch):
    monkeypatch.setattr(w,'HERE',tmp_path)
    monkeypatch.setattr(w,'REVIEW_PINS',dict.fromkeys([4267,4260,4261]))
    for module in (w,capture,stage):
        monkeypatch.setattr(module,'EVIDENCE',tmp_path)
    monkeypatch.setattr(w,'source_directory',lambda name:tmp_path/name)
    monkeypatch.setattr(stage.retry_wait,'check_forecast',lambda r:None)
    (tmp_path/'checkpoint-103.json').write_bytes(b'initial')
    chain = []
    for i in range(10,360,10):
        budget_row(chain,'每十次',w.PREVIOUS,i,i,i)
    previous_head = budget_row(chain,'收尾',w.PREVIOUS,4259,359,w.BEFORE_NS)
    ticket = incident_ticket()
    ticket['budget'] = budget_row(chain,'副本前',w.PREVIOUS,4259,359,w.BEFORE_NS)
    dispatch = budget_row(chain,'派发前',w.SOURCE,4259,359,w.BEFORE_NS)
    extra = budget_row(chain,'每十次',w.SOURCE,4259,360,w.CLOSED_NS)
    closed = budget_row(chain,'收尾',w.SOURCE,4267,360,w.CLOSED_NS)
    proof = dict(record=chain[-2],source=w.SOURCE,slot=4259,token=w.TOKEN,ticket=digest(ticket),closed_log=w.LOG,
                 checkpoint=ticket['checkpoint'],original_head=dispatch,head=extra,terminal_ns=w.TERMINAL_NS,
                 original_used_ns=w.BEFORE_NS,active_ns=w.ACTIVE_NS,supplement_ns=w.PINS['supplement_ns'],
                 seal=w.PINS['seal'],used_ns=w.CLOSED_NS)
    save(tmp_path/'capacity-recovery-360.json',proof)
    monkeypatch.setattr(w,'PINS',dict(w.PINS,forecast_360=digest(proof)))
    monkeypatch.setattr(w,'TICKET',digest(ticket))
    monkeypatch.setattr(w,'HEAD',dispatch)
    monkeypatch.setattr(w,'CAPACITY_HEAD',extra)
    d = tmp_path/w.SOURCE
    save(d/'prepare',ticket)
    save(d/'next-stage.json',schedule(0))
    old = dict(source=w.SOURCE,previous=w.PREVIOUS,batch='B',records=history(),implementation='old',
               repair_links=deepcopy(w.LINKS),last_event='异常',next_stage_digest=digest(schedule(0)),
               representative=dict(ticket=digest(ticket),used_ns=w.CLOSED_NS,budget=closed),
               recovery=dict(w.PINS,active_ns=w.ACTIVE_NS,source=w.SOURCE,slot=4259,original=w.TOKEN,retry=4267),
               bindings={str(i):dict(seal=f'old{i}') for i in range(102)})
    save(tmp_path/f'checkpoint-R1-{w.SOURCE}.json',old)
    car = dict(incident_car(),initial_receipt_ns=w.TERMINAL_NS,supplement_ns=w.PINS['supplement_ns'],
               sealed_wall=500,elapsed_ns=w.ACTIVE_NS+w.PINS['supplement_ns'])
    seg = dict(cars=[car],used_ns=w.CLOSED_NS,source=w.SOURCE,head=closed)
    first = dict(source=w.PREVIOUS,head=previous_head,cars=[dict(slot=i) for i in range(1,360)],used_ns=w.BEFORE_NS)
    return chain,first,(ticket,old,seg,summary_of(chain[-1]))


def test_charge_only_once_after_incident(base):
    chain,first,incident = base
    parts = [first,incident[2]]
    assert w.CLOSED_NS==83073899281881 and w.check_budget(*incident,chain[-4:])==w.PINS['forecast_360']
    assert stage.budget(map(json.dumps,chain),parts,chain[-1]['hash'],[incident])['forecasts']==36
    for fault in ('missing','duplicate','prior','car','head','extra','wrong-slot','late','count','time','space'):
        ticket,ck,part,summary,rows = args = deepcopy((*incident,chain[-4:]))
        if fault=='missing': rows.pop(-2)
        if fault=='duplicate': rows.insert(-1,rows[-2])
        if fault=='prior': ck['recovery']['forecast_360']='340'
        if fault=='car': part['cars'][0]['kind']='retest'
        if fault=='head': rows[2]['data']['previous']=ticket['budget']
        if fault=='extra': part['cars'][0]['elapsed_ns']+=100
        if fault=='wrong-slot': rows[2]['data']['slot']=4255
        if fault=='late': part['cars'][0]['sealed_wall']=20000
        if fault=='count': rows[2]['data']['completed']=340
        if fault=='time': rows[2]['data']['time_limit_ns']+=1
        if fault=='space': rows[2]['data']['limit']+=1
        with pytest.raises(ValueError):
            w.check_budget(*args)


def test_4259_closed_as_old_third_ticket_never_counts_as_a_success(base,tmp_path,monkeypatch):
    chain,_,(ticket,ck,part,budget) = base
    d = tmp_path/w.SOURCE
    with patch.object(w,'HERE',HERE),patch.object(w,'TICKET',read(HERE/'stopped4259/audit-4259.json')['ticket']):
        data = trace()
        original = w._original()
    monkeypatch.setattr(w,'_original',lambda:original)
    monkeypatch.setattr(w.previous,'source_directory',lambda name:tmp_path/name)
    pause = dict(origin='本机服务异常',ns=w.TERMINAL_NS+1)
    begin = dict(ns=w.TERMINAL_NS+100,wall=180,boot='boot',token=w.TOKEN,raw=w.PINS['raw'])
    seal = dict(begin=begin,end_ns=begin['ns']+w.PINS['supplement_ns'],wall=180+w.PINS['supplement_ns']/1e9,
                head=w.HEAD,inputs=w.PINS['inputs'],archive='a')
    job = dict(batch='B',slot=4259,cid=w.CID,kind='diagnostic',rep=2,side=0)
    entry = dict(slot=4259,origin=w.SOURCE,campaign=job,archive='a',result=w.RESULT,manifest=w.MANIFEST)
    safety = dict(entry=entry,token=w.TOKEN,frames=3646,intervals=3645,minimum={},violations={},
                  unresolved=[],rejected_in_motion_ms=[],algorithm_changed=False)
    data['sweep']['minimum'] = {}
    pos = dict(slot=4259,original=w.TOKEN,source=w.SOURCE,kind=w.KIND,frame_count=3646,archive_sha256='a',
               control_rejections=[],platform='证据不足',algorithm='证据不足',trace=digest(data),safety=digest(safety),
               result_sha256=w.RESULT,seal=digest(seal),raw=w.PINS['raw'],review_frames=data['frames'],
               wait_frames=w.POINTS)
    repair = dict(original=w.TOKEN,original_digest=digest(pos),retry_slot=4267,trace=digest(data),safety=digest(safety))
    mapping = {'last':182250,'review.last':182250,**{'wait.'+k:v for k,v in w.POINTS.items()}}
    replay = dict(entry=entry,proof=digest(pos),token=w.TOKEN,platform='证据不足',algorithm='证据不足',
                  mapping=mapping,samples={str(t):dict(speed=0) for t in mapping.values()})
    ck['records'][-1]['replay'] = digest(replay)
    save(d/'pause-request.json',pause)
    for tag,v in [('seal',seal),('seal-start',begin),('position',pos),('replay',replay)]:
        save(d/f'verified/{tag}-4259.json',v)
    for tag,v in [('wait-count',data),('position',pos),('safety',safety),('repair',repair)]:
        save(tmp_path/f'{tag}-4259.json',v)
    logs = incident_log()
    monkeypatch.setattr(w,'LOG',digest(logs))
    forecast = tmp_path/'capacity-recovery-360.json'
    proof = dict(read(forecast),seal=digest(seal),closed_log=w.LOG)
    save(forecast,proof)
    w.PINS.update(seal=digest(seal),trace=digest(data),position=digest(pos),safety=digest(safety),
                  repair=digest(repair),forecast_360=digest(proof))
    ck['recovery'].update(w.PINS)
    summary = dict(recovery=ck['recovery'],pause_request=pause,next=4267,budget=budget)
    part['cars'] = [incident_car()]
    args = (d,ticket,logs,ck,summary,part['cars'],{4259:ck['records'][-1]},[])
    w.inspect(*args)
    assert part['cars'][0]['initial_receipt_ns']==w.TERMINAL_NS
    assert part['cars'][0]['sealed_ns']==seal['end_ns']
    assert w.check_budget(ticket,ck,part,budget,chain[-4:])==digest(proof)
    prior_ticket = dict(ticket,out=w.PREVIOUS,source='s-q11-nhbconvi')
    save(tmp_path/w.PREVIOUS/'prepare',prior_ticket)
    save(tmp_path/w.PREVIOUS/'next-stage.json',schedule(-1))
    prior = dict(source=w.PREVIOUS,batch='B',implementation='old',repair_links=w.LINKS,bindings=ck['bindings'],
                 records=ck['records'][:-1],representative=dict(ticket=digest(prior_ticket),used_ns=w.BEFORE_NS))
    before = dict(serial=1,validation=dict(limit=1,offset=1,archived=[4258],origin='指定归档次数',
                                          outcomes=[dict(platform='通过')]))
    assert stage.validation_chain([before],d,prior,ck,ticket,part)
    for obj,update in [(part,dict(validation=dict(offset=2))),(ck,dict(last_event='暂停')),
                       (before['validation'],dict(offset=0)),(before,dict(serial=0))]:
        with patch.dict(obj,update),pytest.raises(ValueError):
            stage.validation_chain([before],d,prior,ck,ticket,part)
    with patch.dict(ck,repair_links=[*w.LINKS,w.LINK]),pytest.raises(ValueError):
        w.inspect(*args)


@pytest.fixture
def plan(base,tmp_path,monkeypatch):
    chain,first,incident = base
    old = incident[1]
    scenes = {cid:dict(seal=v['seal'],before=['A'],after=['B'],records={}) for cid,v in old['bindings'].items()}
    for i,row in enumerate(old['records']):
        scenes[str(i%102)]['records'][row['token']]='lock'
    deployed = {}
    changed = {}
    for name,key in [('tad_ros_runtime.py','RUNTIME'),('recording.py','RECORDING')]:
        files = [f'{v}-{name}'.encode() for v in ('before','after')]
        for folder,raw in zip((w.SOURCE,'s-q11-copy0'),files):
            deployed[tmp_path/folder/'S/adapter'/name] = raw
        changed[name] = list(map(sha,files))
        monkeypatch.setattr(w,key,list(changed[name]))
    # 合成部署只在内存生成，不能写入或加载任何模拟源码。
    path_type = type(tmp_path)
    regular,original = path_type.is_file,path_type.read_bytes
    monkeypatch.setattr(path_type,'is_file',lambda p:p in deployed or regular(p))
    monkeypatch.setattr(path_type,'read_bytes',lambda p:deployed[p] if p in deployed else original(p))
    proof = dict(source=w.SOURCE,count=541,checkpoint=digest(old),previous='old',scenes=scenes,
                 old_environment='before',new_environment='after',changed=changed)
    save(tmp_path/f'migration-R1-{w.SOURCE}.json',proof)
    save(tmp_path/'s-q11-copy0/S/runs/tad-sim/representative-migration.json',proof)
    monkeypatch.setattr(w,'MIGRATION',digest(proof))

    def segment(prior,num,offset,actual=True):
        d = tmp_path/f's-q11-copy{num}'
        q = schedule(offset+int(actual))
        used = prior['representative']['used_ns']
        start = budget_row(chain,'副本前',prior['source'],schedule(offset)['next'],360+offset,used)
        ticket = dict(schedule(offset),source=prior['source'],out=d.name,pause_after=1,preview_only=False,
                      used_ns=used,budget=start,transition=None,implementation='new',selection='selection',
                      approval='approval',revision='revision',support={},writer_review='writer',environments='after',
                      time_extension=dict(hours=28))
        if prior['source']==w.SOURCE:
            ticket.update(wait_retry=4267,transition=w.MIGRATION)
        save(d/'prepare',ticket)
        save(d/'next-stage.json',q)
        ck = dict(source=d.name,previous=prior['source'],implementation='new',batch='B',last_event='暂停',
                  records=deepcopy(prior['records']),repair_links=[*w.LINKS,w.LINK],
                  bindings={str(i):dict(seal=f'new{i}') for i in range(102)})
        slot,kind,rep = [(4267,'retest',3),(4260,'diagnostic',3),(4261,'diagnostic',4)][offset]
        head = budget_row(chain,'派发前',d.name,slot,360+offset,used)
        logs = [dict(event='派发预算',head=head,slot=slot,completed=360+offset)]
        cars = []
        if actual:
            token = f'token-{slot}'
            logs.extend([dict(event='开始',slot=slot,token=token,cid=w.CID,rep=rep,recover=False),
                         dict(event='等待前车复核',slot=slot,ns=40)])
            used += 15
            cars.append(dict(slot=slot,kind=kind,token=token,elapsed_ns=15,sealed_ns=20,sealed_wall=500,
                             platform='通过',algorithm='失败'))
            job = dict(slot=slot,kind=kind,rep=rep,cid=w.CID,batch='B',side=0)
            entry = dict(slot=slot,origin=d.name,campaign=job,result=f'result-{slot}',manifest='m',archive='a')
            replay = dict(token=token,entry=entry,platform='通过',algorithm='失败')
            save(d/f'verified/replay-{slot}.json',replay)
            ck['records'].append(dict(slot=slot,token=token,kind=kind,source=d.name,replay=digest(replay),
                                      manifest_sha256='m',archive_digest='a',result_digest=entry['result']))
        reason = '收到暂停' if actual else '写盘延迟超限'
        pause = dict(origin='指定归档次数' if actual else reason,ns=30)
        (d/'pause').touch()
        save(d/'pause-request.json',pause)
        logs.append(dict(event='暂停',reason=reason,ns=60,budget=head))
        closed = budget_row(chain,'收尾',d.name,q['next'],360+offset+int(actual),used,reason)
        ck['representative'] = dict(ticket=digest(ticket),used_ns=used,budget=closed)
        save(tmp_path/f'checkpoint-R1-{d.name}.json',ck)
        summary = dict(source=d.name,reason=reason,sealed=len(cars),pause_request=pause,next=q['next'],
                       budget=summary_of(chain[-1]))
        return d,ticket,logs,ck,summary,cars
    return segment,chain,first,incident,proof,deployed


def review(args, prior, parts):
    d,ticket,logs,ck,summary,cars = args
    family,dispatched = capture.validation_for(d,ticket,logs,len(prior['records']),'R1-'+prior['source'])
    assert family is w
    stop = family.validation_stop(*args,dispatched)
    seg = dict(source=d.name,cars=cars,validation=stop,head=ck['representative']['budget'],
               used_ns=summary['budget']['used_ns'],serial=len(cars))
    assert stage.validation_chain(parts,d,prior,ck,ticket,seg)
    parts.append(seg)
    return ticket,ck,seg,summary['budget']


def pin(item):
    ticket,ck,seg,_ = item
    car, = seg['cars']
    row = ck['records'][-1]
    slot = car['slot']
    wait = dict(seg['validation']['outcomes'][0],rep={4267:3,4260:3,4261:4}[slot],
                parent=4259 if slot==4267 else None,triggered=True,source=ck['source'],
                source_time=dict(ok=True),manifest=row['manifest_sha256'],result=row['result_digest'])
    report = dict(wait=wait,slot=slot,token=car['token'],source=ck['source'],implementation=ticket['implementation'],
                  validation=seg['validation'],concerns=[],signed_off=False,
                  terminal=dict(token=car['token'],applicable=True,new_monitor=True,listener=dict(ok=True)))
    path = save(w.HERE/f"wait-listener-{slot}-{ck['source']}.json",report)
    w.REVIEW_PINS[slot] = digest(report)
    return path


@pytest.mark.parametrize('empty_at',[None,0,1,2])
def test_three_successive_cars_include_zero_car_pause_but_never_count_it(plan,empty_at):
    segment,chain,first,incident,proof,deployed = plan
    prior = incident[1]
    parts = [first,incident[2]]
    items = [incident]
    for offset,slot in enumerate((4267,4260,4261)):
        if empty_at==offset:
            args = segment(prior,len(items)-1,offset,False)
            item = review(args,prior,parts)
            state = item[2]['validation']
            assert state['archived']==[] and state['unstarted']==state['next']==slot
            assert item[1]['representative']['used_ns']==prior['representative']['used_ns']
            items.append(item)
            prior = item[1]
        args = segment(prior,len(items)-1,offset)
        # 实跑前核完此前所有车，当前票不需要自己尚未生成的报告。
        assert w.REVIEW_PINS[slot] is None
        item = review(args,prior,parts)
        state = item[2]['validation']
        assert state['basis']==w.SOURCE and state['archived']==[slot] and state['offset']==offset
        assert state['forecast'] is None and state['outcomes'][0]['algorithm']=='失败'
        items.append(item)
        prior = item[1]
        next_ticket = dict(source=prior['source'],implementation='new',used_ns=prior['representative']['used_ns'])
        with pytest.raises(ValueError,match='独立逐车报告'):
            w.validation_offset(prior,next_ticket)
        pin(item)
        if offset<2:
            with pytest.raises(ValueError,match='逐票一车'):
                w.validation_offset(prior,next_ticket)
    assert w.validation_offset(prior,next_ticket) is None
    assert capture.validation_for(w.HERE/'batch',next_ticket,[],544,'R1-'+prior['source'])==(None,None)
    result = stage.budget(map(json.dumps,chain),parts,chain[-1]['hash'],items)
    assert result['forecasts']==36 and result['used_ns']==w.CLOSED_NS+45
    for slot in (4267,4260,4261):
        with patch.dict(w.REVIEW_PINS,{slot:None}),pytest.raises(ValueError):
            w.validation_offset(prior,next_ticket)


def test_failed_review_or_wrong_prefix_never_enables_following_car(plan):
    segment,chain,first,incident,_,_ = plan
    parts = [first,incident[2]]
    item = review(segment(incident[1],0,0),incident[1],parts)
    path = pin(item)
    prior = item[1]
    ticket = segment(prior,1,1)[1]
    assert w.validation_offset(prior,ticket)==1
    original = read(path)
    for key,change in [(None,dict(concerns=['unresolved'])),(None,dict(source='s-q11-other')),
                       (None,dict(signed_off=True)),(None,dict(implementation='old')),
                       ('terminal',dict(applicable=False)),('terminal',dict(listener=dict(ok=False))),
                       ('wait',dict(source_time=dict(ok=False))),('wait',dict(platform='证据不足')),
                       ('wait',dict(parent=4265)),('wait',dict(triggered=False)),
                       ('validation',dict(basis=w.previous.SOURCE)),('validation',dict(origin='外部暂停'))]:
        trial = deepcopy(original)
        (trial if key is None else trial[key]).update(change)
        save(path,trial)
        with patch.dict(w.REVIEW_PINS,{4267:digest(trial)}),pytest.raises(ValueError):
            w.validation_offset(prior,ticket)
    save(path,original)
    for row,change in [(prior['records'][-1],dict(slot=4260)),(prior['records'][-1],dict(slot=4262)),
                       (prior['records'][-1],dict(result_digest='other')),(prior,dict(repair_links=w.LINKS)),
                       (ticket,dict(implementation='old')),(ticket,dict(wait_retry=4267))]:
        with patch.dict(row,change),pytest.raises(ValueError):
            w.validation_offset(prior,ticket)


def test_no_second_transition_no_forecast_for_361_and_real_files(plan):
    segment,chain,first,incident,proof,deployed = plan
    prior = incident[1]
    args = segment(prior,0,0,False)
    d,ticket,logs,current,summary,cars = args
    w.check_environment(d,ticket,prior,proof)
    for path in deployed:
        with patch.dict(deployed,{path:b'changed'}),pytest.raises(ValueError):
            w.check_environment(d,ticket,prior,proof)
    with patch.dict(proof['changed'],{'unrelated.py':['x','y']}),patch.object(w,'MIGRATION',digest(proof)), \
            patch.dict(ticket,transition=digest(proof)),pytest.raises(ValueError):
        w.check_environment(d,ticket,prior,proof)
    for change in [dict(transition=None),dict(pause_after=2),dict(pause_after=True),
                   dict(wait_retry=4266),dict(next=4260),dict(pending_originals=w.PENDING[1:])]:
        with pytest.raises(ValueError):
            w.validation_log(dict(ticket,**change),logs)
    for event in ('复核后复测','容量预测','异常','拒控留档'):
        with pytest.raises(ValueError):
            w.validation_log(ticket,[*logs[:-1],dict(event=event),logs[-1]])
    parts = [first,incident[2]]
    review(args,prior,parts)
    attempt = segment(current,1,0)
    for change in [dict(transition=w.MIGRATION),dict(wait_retry=4267),dict(used_ns=w.CLOSED_NS+1)]:
        with patch.dict(attempt[1],change),pytest.raises(ValueError):
            w.validation_offset(current,attempt[1])
    item = review(attempt,current,parts)
    valid = chain[-3:]
    w.validation_budget(*item,valid)
    with pytest.raises(ValueError):
        w.validation_budget(*item,[*valid[:-1],chain[0],valid[-1]])
    for changes in (dict(archived=[]),dict(unstarted=4267),dict(forecast='unearned'),dict(next=4262)):
        with patch.dict(item[2]['validation'],changes),pytest.raises(ValueError):
            w.validation_budget(*item,valid)
    with patch.dict(item[1]['records'][-1],manifest_sha256='other'),pytest.raises(ValueError):
        w.check_successor(current,item[1],item[0],item[2]['cars'])
