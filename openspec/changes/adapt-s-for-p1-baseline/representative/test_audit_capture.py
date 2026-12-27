"""跨开机时序的离线反例。只读测试，不进入调度。"""
import copy
import json
from uuid import uuid4

import pytest

import audit_capture as audit


def test_clock_incident_charges_only_offline_sealing_and_keeps_prior_lease():
    d=audit.source_directory('s-q11-70ywb3rd')
    receipt=audit.read(audit.EVIDENCE/f'checkpoint-R1-{d.name}.json')
    data=audit.capture(d,receipt,488,'unused')
    review=data['independent_reviews']
    assert review['verified']==19 and review['completed_before_stop']==18
    assert review['verified_after_incident']==[4238] and data['used_ns']==75470788880863
    earlier,=[v for v in data['cars'] if v['slot']==3678]
    assert earlier['sealed_ns']-earlier['initial_receipt_ns']==10318661770
    last=data['cars'][-1]
    assert last['elapsed_ns']==125989388515+4897834150
    assert last['initial_receipt_ns']-last['start_ns']==125989388515
    assert last['sealed_ns']-last['start_ns']>last['elapsed_ns']
    for key,value in [('slot',3678),('active_ns',last['elapsed_ns']),('supplement_ns',0),('retry',4239)]:
        changed=dict(receipt,recovery=dict(receipt['recovery'],**{key:value}))
        with pytest.raises(ValueError,match='4238'):
            audit.capture(d,changed,488,'unused')


def test_pre_round_heartbeat_timeout_is_unstarted_and_not_a_retry():
    d=audit.source_directory('s-q11-joloof6i')
    receipt=audit.read(audit.EVIDENCE/f'checkpoint-R1-{d.name}.json')
    report=audit.capture(d,receipt,449,'unused')
    assert report['used_ns']==66849268723989
    assert [c['slot'] for c in report['cars']]==[3272,3273,3382,4211,3383,3384,4212,4219]
    assert report['independent_reviews']['completed_before_stop']==8
    assert sum(c['frames'] for c in report['cars'])==18348
    assert report['blocked_before_start']['slot']==4213
    review=report['writer_reviews'][-1]
    assert review['interrupted'] and review['initial_ms']==441.759
    assert not review['rounds_ms'] and 'formal_ms' not in review
    assert receipt['last_event']=='异常' and 'recovery' not in receipt
    logs=[json.loads(line) for line in (d/'progress.jsonl').read_bytes().splitlines()]
    summary=audit.read(d/'summary.json')
    for bad in [dict(summary,next=3406),dict(summary,reason='暂停'),dict(summary,recovery={}),
                dict(summary,writer_interruption=dict(summary['writer_interruption'],rounds=2))]:
        with pytest.raises(ValueError):
            audit.dispatch_checks(logs,bad,receipt)
    bad=dict(receipt,records=receipt['records']+[dict(slot=4213)])
    with pytest.raises(ValueError):
        audit.dispatch_checks(logs,summary,bad)


@pytest.mark.parametrize('case',['ok','failed','terminal','round','mismatch','wrong_job','wrong_ticket','omitted'])
def test_held_writer_has_one_budget_and_one_formal_recheck(tmp_path,case):
    def probe(v):
        return dict(ok=v<50,sync_ms=[1.0]*199+[v])
    def save(path,item):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(item))
    d=tmp_path
    f=d/'S/tools/tad_sim/probes/representative_writer.py'
    save(f,dict(test=True))
    ticket=dict(writer_review=audit.sha(f.read_bytes()),scope=['c'])
    save(d/'deployment.json',ticket)
    nonce=uuid4().hex
    log=[dict(event='派发预算',ns=1,head='h',slot=1558,completed=113),dict(event='磁盘预警',ns=2)]
    e=dict(event='写盘超限待复核',ns=3,nonce=nonce,job=dict(slot=1558,rep=1,cid='c'),probe=probe(50.),
           prefix=audit.digest(log),budget='h',completed=113,used_ns=7,
           ticket=audit.digest(ticket),deployment=audit.digest(ticket))
    log.append(e)
    resp=dict(hold=audit.digest(e),count=294)
    save(d/f'writer-{nonce}.json',resp)
    reason='同盘复检超限' if case=='failed' else '写盘延迟超限' if case=='terminal' else None
    v=dict(event='写盘原地复核',ns=9,nonce=nonce,hold=audit.digest(e),response=resp,checked_ns=4,
           rounds=[dict(ns=5,probe=probe(1.)),dict(ns=6,probe=probe(50. if case in ('failed','round') else 2.))],
           reserve=dict(slot=1558,stop=None,completed=113,used_ns=7),admitted_ns=7,final_ns=8,
           stop=reason if case=='failed' else None)
    log.append(v)
    if case!='failed':
        highest=50. if case=='terminal' else 49.999
        v['final']=probe(highest)
        log.append(dict(event='发车写盘检查',ns=10,max_ms=highest,ok=highest<50,frames=200,
                        probe=v['final'],recheck=nonce))
    log.append(dict(event='暂停',reason=reason,ns=11,budget='h') if reason else
               dict(event='开始',slot=1558,ns=11,cid='c',rep=1))
    if case=='mismatch': resp['count']=293
    if case=='wrong_job': log[-1]['cid']='d'
    if case=='wrong_ticket': ticket['scope']=[]
    if case=='omitted': log.pop(3)
    if case not in ('ok','terminal','failed'):
        with pytest.raises(ValueError):
            audit.writer_reviews(d,ticket,log)
        return
    result=audit.writer_reviews(d,ticket,log)
    checks,stopped=audit.dispatch_checks(log,dict(reason=reason,next=1558,budget=dict(slot=1558,stop=reason)),
                                         dict(records=[],last_event='暂停'))
    assert len(result)==1 and len(checks)==int(case=='ok')
    assert (stopped and stopped['reason'])==reason


@pytest.mark.parametrize('name,previous,slots,retry,used,active,recovered',[
    ('s-q11-yo2qfkhd',237,[4117,973],4121,13846489308189,1035828287597,False),
    ('s-q11-_05zkq36',294,[1558,1559,1560,1561,1562],4156,34515012489894,264634587099,True),
    ('s-q11-kkgwuo1_',332,[1791,1837],4165,44930382305496,117275543292,True),
    ('s-q11-9ptpqmuf',338,[4167,4168,4169,4170,4171],4173,46045238327863,122121961782,True),
    ('s-q11-kq7um376',343,[4173,4172,*range(1891,1894),*range(1930,1933),*range(1954,1957),*range(1981,1984),
                 *range(2020,2023),*range(2092,2095),*range(2119,2122),*range(2149,2152),*range(2194,2197),
                 4181,*range(4174,4181),*range(2224,2227),*range(2269,2272),2740],
     4182,53821278929633,249576423920,True),
    ('s-q11-pqel1gul',387,[4182,4183,2741,4184],4185,54659084066582,230356472034,True),
    ('s-q11-x972ftk0',477,[3501],4227,70096027059117,226882312220,True),
    ('s-q11-lx78f4s3',478,[4227,*range(4220,4227),3517,3518],4228,72368027444652,213895874102,True),
])
def test_terminal_review_is_not_a_normal_continuation(name,previous,slots,retry,used,active,recovered):
    d=audit.source_directory(name)
    receipt=audit.read(audit.EVIDENCE/f'checkpoint-R1-{d.name}.json')
    report=audit.capture(d,receipt,previous,'unused')
    assert report['used_ns']==used
    assert [c['slot'] for c in report['cars']]==slots
    assert report['independent_reviews']['verified_after_incident']==slots[-1:]
    assert report['independent_reviews']['completed_before_stop']==len(slots)-1
    assert report['cars'][-1]['elapsed_ns']==active
    assert receipt['recovery']['terminal_recovered'] is recovered
    if name=='s-q11-_05zkq36':
        item,=report['writer_reviews']
        assert item['slot']==1561 and item['initial_ms']==111.984
        assert item['rounds_ms']==[14.113,25.355] and item['formal_ms']==8.12
    if name=='s-q11-9ptpqmuf':
        assert [r['slot'] for r in report['writer_reviews']]==[4167,4169]
        assert [r['formal_ms'] for r in report['writer_reviews']]==[13.904,14.084]
        assert [r['waited_s'] for r in report['pressure_waits']]==[
            15.302235572,19.343373102,71.301395492,23.453196959]
    if name=='s-q11-kq7um376':
        assert [r['slot'] for r in report['writer_reviews']]==[4172,1955,4181]
        assert report['cars'][28]['slot']==2196 and report['cars'][28]['elapsed_ns']==246201585475
        assert report['cars'][29]['slot']==4181 and report['cars'][29]['elapsed_ns']==273350414173
    if name=='s-q11-pqel1gul':
        assert [r['slot'] for r in report['writer_reviews']]==[2741]
        assert report['writer_reviews'][0]['formal_ms']==16.09
        broken=copy.deepcopy(receipt)
        broken['recovery'].pop('forecast_210')
        with pytest.raises(ValueError):
            audit.capture(d,broken,previous,'unused')
    logs=[audit.json.loads(v) for v in (d/'progress.jsonl').read_bytes().splitlines()]
    ticket=audit.read(d/'prepare')
    for bad in (logs[:-1],logs+[dict(event='派发预算',slot=retry)],logs[:-3]+logs[-2:]):
        with pytest.raises(ValueError):
            audit.serial_reviews(d,ticket,bad,report['cars'])
    for key in ('active_ns','incident_ns','terminal_recovered','retry','lease','safety','repair','position'):
        broken=copy.deepcopy(receipt)
        broken['recovery'][key]='other'
        with pytest.raises(ValueError):
            audit.capture(d,broken,previous,'unused')


def consecutive():
    old = dict(source='first', boot=dict(id=str(uuid4())),
               cars=[dict(sealed_ns=30_000_000_000, sealed_wall=1000.5)])
    new = dict(previous='first', boot=dict(id=str(uuid4()), wall=1010),
               cars=[dict(start_ns=10_000_000_000, start_wall=1020.0)])
    return old, new


def test_reboot_has_different_monotonic_origin():
    old, new = consecutive()
    audit.check_order(old, new)
    # 新启动的单调读数即使更大，也必须核实两次开机间的先后顺序。
    new['cars'][0]['start_ns'] = 40_000_000_000
    new['boot']['wall'] = 999
    with pytest.raises(ValueError, match='跨重启'):
        audit.check_order(old, new)


@pytest.mark.parametrize('fault', ['slot','budget','ok','frames','limit','recorded','after','earlier','reason'])
def test_writer_stop_is_separate_from_a_dispatched_car(fault):
    d=audit.source_directory('s-q11-2pt0dlfo')
    logs=[audit.json.loads(v) for v in (d/'progress.jsonl').read_bytes().splitlines()]
    summary=audit.read(d/'summary.json')
    receipt=audit.read(audit.EVIDENCE/f'checkpoint-R1-{d.name}.json')
    tests,stop=audit.dispatch_checks(logs,summary,receipt)
    assert len(tests)==4 and stop['slot']==4112 and stop['peak_ms']==83.429
    if fault=='slot':
        summary['next']=4113
    elif fault=='budget':
        logs[-1]['budget']=''
    elif fault=='ok':
        logs[-2]['ok']=True
    elif fault=='frames':
        logs[-2]['frames']=199
    elif fault=='limit':
        logs[-2]['max_ms']=49.999
    elif fault=='recorded':
        receipt['records'].append(dict(slot=4112))
    elif fault=='after':
        logs.append(dict(event='开始'))
    elif fault=='earlier':
        tests[0]['ok']=False
    else:
        summary['reason']='其他暂停'
    with pytest.raises(ValueError):
        audit.dispatch_checks(logs,summary,receipt)


@pytest.mark.parametrize('fault', ['same', 'no_old', 'no_new', 'no_wall', 'early', 'late', 'parent'])
def test_overlap_and_missing_proof(fault):
    old, new = consecutive()
    if fault == 'same':
        new['boot']['id'] = old['boot']['id']
    elif fault == 'no_old':
        old['boot'] = None
    elif fault == 'no_new':
        new['boot'] = None
    elif fault == 'no_wall':
        new['boot'].pop('wall')
    elif fault == 'early':
        new['boot']['wall'] = 1000
    elif fault == 'late':
        new['boot']['wall'] = 1021
    else:
        new['previous'] = 'other'
    with pytest.raises(ValueError):
        audit.check_order(old, new)


def test_old_capture_and_tampered_receipt():
    source = 's-q11-odu3az9p'
    result = audit.audit(source)
    assert result['executed'] == 44 and result['frames'] == 155106
    last = result['segments'][-1]
    assert last['cars'][0]['slot'] == 652
    d = audit.source_directory(source)
    receipt = audit.read(audit.EVIDENCE / f'checkpoint-R1-{source}.json')
    first = audit.read(audit.EVIDENCE / 'checkpoint-103.json')
    for field, key in [('sha256', 'progress.jsonl'), ('representative', 'ticket')]:
        wrong = copy.deepcopy(receipt)
        wrong[field][key] = '0' * 64
        with pytest.raises(ValueError):
            audit.capture(d, wrong, 224, first['source'])


def test_first_probe_stop_has_no_new_car_or_charged_duration():
    name='s-q11-_q94r3tn'
    source=audit.source_directory(name)
    ck=audit.read(audit.EVIDENCE/f'checkpoint-R1-{name}.json')
    old=audit.read(audit.EVIDENCE/f"checkpoint-R1-{ck['previous']}.json")
    first=audit.read(audit.EVIDENCE/'checkpoint-103.json')
    args=len(old['records']),first['source']
    record=audit.capture(source,ck,*args)
    assert record['cars']==[] and record['used_ns']==old['representative']['used_ns']
    assert record['blocked_before_start']['slot']==4117
    assert record['independent_reviews']==dict(verified=0,completed_before_stop=0,intervals=[])
    bad=copy.deepcopy(ck)
    bad['records'][0]['token']='unrelated'
    with pytest.raises(ValueError,match='首车前'):
        audit.capture(source,bad,*args)
    later=dict(previous=record['source'],boot=record['boot'],cars=[
        dict(start_ns=record['empty_window']['sealed_ns']+100)])
    audit.check_order(record,later)
    later['cars'][0]['start_ns']-=100
    with pytest.raises(ValueError,match='重叠'):
        audit.check_order(record,later)


def test_stop_after_preparing_one_lease_retry(tmp_path):
    d=audit.source_directory('s-q11-51e0noif')
    ck=audit.read(audit.EVIDENCE/f'checkpoint-R1-{d.name}.json')
    prior=audit.read(audit.EVIDENCE/f"checkpoint-R1-{ck['previous']}.json")
    ticket=audit.read(d/'prepare')
    held,=[e for e in map(json.loads,(d/'progress.jsonl').read_bytes().splitlines())
           if e['event']=='写盘超限待复核']
    assert audit.empty_repairs(d,ticket,prior,ck,held)
    assert ck['records']==prior['records'] and len(ck['records'])==387
    assert ck['representative']['used_ns']==prior['representative']['used_ns']==53821278929633
    for changed in (dict(ticket,lease_retry=4183),dict(ticket,queue=[2741]),dict(ticket,source='wrong')):
        with pytest.raises(ValueError,match='首车前补测'):
            audit.empty_repairs(d,changed,prior,ck,held)
    for links in (prior['repair_links'],ck['repair_links']+[ck['repair_links'][-1]]):
        with pytest.raises(ValueError,match='首车前补测'):
            audit.empty_repairs(d,ticket,prior,dict(ck,repair_links=links),held)
    with pytest.raises(ValueError,match='首车前补测'):
        audit.empty_repairs(d,ticket,prior,ck,dict(held,job=dict(held['job'],rep=2)))

    # 只篡改临时副本，重算文件摘要以验证逐行核对确实生效。
    key='S/runs/tad-sim/batches.sqlite'
    path=tmp_path/key
    path.parent.mkdir(parents=True)
    path.write_bytes((d/key).read_bytes())
    for query,restore,error in [
            ("UPDATE slots SET result='{}' WHERE slot=4182","UPDATE slots SET result=NULL WHERE slot=4182",'登记错误'),
            ("UPDATE retests SET original=2741 WHERE slot=4182","UPDATE retests SET original=2740 WHERE slot=4182",'登记错误'),
            ("UPDATE attempts SET created=0 WHERE slot=2740",None,'改写历史')]:
        with audit.closing(audit.sqlite3.connect(path)) as db:
            db.execute(query)
            db.commit()
        damaged=dict(ck,sha256={**ck['sha256'],key:audit.sha(path.read_bytes())})
        with pytest.raises(ValueError,match=error):
            audit.empty_repairs(tmp_path,ticket,prior,damaged,held)
        if restore:
            with audit.closing(audit.sqlite3.connect(path)) as db:
                db.execute(restore)
                db.commit()


@pytest.mark.parametrize('fault',['old','new','hash','reopened','entry','ticket','records'])
def test_prior_binding_changes_only_with_verified_migration(fault):
    d=audit.source_directory('s-q11-fxnpdip0')
    ck=audit.read(audit.EVIDENCE/f'checkpoint-R1-{d.name}.json')
    prior=audit.read(audit.EVIDENCE/f"checkpoint-R1-{ck['previous']}.json")
    q=audit.read(d/'prepare')
    raw=[audit.json.loads(v) for v in (d/'progress.jsonl').read_bytes().splitlines()]
    entries=[v for v in raw if v['event']=='原场景重开']
    assert not [v for v in raw if v['event']=='开始']
    assert len(entries)==50 and len(prior['records'])==len(ck['records'])==256
    assert audit.empty_bindings(d,q,prior,ck,entries)
    cid=entries[0]['entry']['frozen_cid']
    if fault=='old':
        prior['bindings'][cid]['seal']='bad'
    elif fault=='new':
        ck['bindings'][cid]['implementation']=prior['implementation']
    elif fault=='hash':
        ck['sha256']['S/runs/tad-sim/batches.sqlite']='0'*64
    elif fault=='reopened':
        entries.pop()
    elif fault=='entry':
        entries[0]['entry']['seed']+=1
    elif fault=='ticket':
        q['transition']='other'
    else:
        prior['records'][0]['manifest_sha256']='0'*64
    with pytest.raises(ValueError,match='首车前'):
        audit.empty_bindings(d,q,prior,ck,entries)


@pytest.mark.parametrize('fault', ['missing','overlap','token','digest','wrong','duplicate','reordered'])
def test_ready_must_precede_next_budget(tmp_path,monkeypatch,fault):
    src=audit.source_directory('s-q11-svbugocf')
    ticket=audit.read(src/'dispatch')
    code='S/tools/tad_sim/probes/representative_post.py'
    live=audit.HERE.parents[3]/code
    target=tmp_path/code
    # 只模拟隔离副本的读路径。临时目录不需要落地可执行源码。
    raw=live.read_bytes()
    native=type(target).read_bytes
    monkeypatch.setattr(type(target),'read_bytes',lambda f:raw if f==target else native(f))
    ticket['support']['post']=audit.sha(raw)
    for f in ['timing/4120.json','verified/replay-4120.json']:
        (tmp_path/f).parent.mkdir(exist_ok=True)
        (tmp_path/f).write_bytes((src/f).read_bytes())
    replay=audit.read(tmp_path/'verified/replay-4120.json')
    n,token=4120,replay['token']
    meta=dict(slot=n,token=token,manifest=replay['entry']['manifest'],ticket=audit.digest(ticket),
              replay=audit.digest(replay),timing=audit.digest(audit.read(tmp_path/'timing/4120.json')),
              log=audit.digest(audit.read(audit.EVIDENCE/'log-receipt-4120.json')))
    ready=tmp_path/'timing/4120.ready'
    ready.write_text(audit.json.dumps(meta))
    logs=[dict(event='派发预算',slot=n,ns=1),dict(event='等待前车复核',slot=n,token=token,ns=7),
          dict(event='前车复核完成',slot=n,token=token,proof=audit.digest(meta),ns=9),
          dict(event='派发预算',slot=4117,ns=11),dict(event='暂停',ns=15)]
    cars=[dict(slot=n,token=token,start_ns=2,sealed_ns=5)]
    checked=audit.serial_reviews(tmp_path,ticket,logs,cars)
    assert checked['verified']==1 and checked['intervals'][0]['next_slot']==4117
    assert audit.serial_reviews(tmp_path,ticket,logs[:2]+logs[-1:],cars)['completed_before_stop']==0
    if fault=='overlap':
        logs[2]['ns']=logs[3]['ns']
    elif fault=='missing':
        logs.pop(2)
    elif fault=='token':
        logs[2]['token']='bad'
    elif fault=='digest':
        logs[2]['proof']='other'
    elif fault=='wrong':
        ready.write_text(audit.json.dumps(dict(meta,slot=9)))
    elif fault=='duplicate':
        logs.insert(1,logs[1])
    else:
        logs[1]['ns']=4
    with pytest.raises(ValueError):
        audit.serial_reviews(tmp_path,ticket,logs,cars)
