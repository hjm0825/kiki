"""正式中途快照必须区分未派、确证缺口、原判、补测和七次诊断。"""
from copy import deepcopy

import pytest

from campaign_reports import group,summary
from conditions_static import STATIC
from formal import BATCH,digest
from formal_reports import breakdown,follow_up
from probes import formal_delivery as verify


def row(n,kind,rep,result):
    condition=dict(category='S01',trigger=STATIC,cases=['S01-04'])
    return dict(slot=n,cid=digest(condition),batch=BATCH,data=condition,kind=kind,rep=rep,
                side=0,result=result)


def example():
    rejected=dict(algorithm='证据不足',platform='证据不足',halt='停派',reason='拒控',executed=True,run_id='x')
    success=dict(algorithm='通过',platform='通过',executed=True,triggered=True,storage={'bytes':12},
                 locked=True,audit='verified')
    rows=[row(1,'original',1,rejected),row(2,'original',2,success),row(3,'original',3,success)]
    rows.append(dict(row(4,'retest',1,success),retest_of=1))
    rows+=[row(i+4,'diagnostic',i,None) for i in range(1,8)]
    return rows


def test_denominators_and_unresolved(monkeypatch):
    rows=example()
    monkeypatch.setattr(verify,'COUNTS',{'S01':1})
    g=group(rows,{},False)
    section=dict(summary([g],[{}]),coverage=breakdown(rows))
    summary_block=dict(section,unresolved_positions=7,collection='采集中')
    data={'基线总览':summary_block,'九类专项':{'S01':dict(section,groups=[g])},'失败用例':[],
          '能力缺口':[follow_up(rows[0])],'稳定性':[g],'基线版本':{}}
    assert verify.verify_groups(data,rows)==dict(inconsistent=1,diagnostic_groups=1,unresolved=7)
    assert section['coverage']['original']['passed']==2
    assert section['coverage']['retest']['passed']==1
    assert section['coverage']['diagnostic']['planned']==7
    for bad in ('rep','missing','count','status','tags','mode','extra','issue'):
        altered=deepcopy(data)
        changed=altered['九类专项']['S01']['groups'][0]
        if bad=='rep': changed['slots'][1]['rep']=1
        if bad=='missing': changed['slots'].pop()
        if bad=='count': altered['基线总览']['sides'][0]['passed']=3
        if bad=='status': altered['基线总览']['collection']='已登记全部位置，待复核'
        if bad=='tags': changed['tags'].remove('不一致')
        if bad=='mode': altered['基线总览']['coverage']['trigger_modes']={}
        if bad=='extra': changed['slots'].append(changed['slots'][0])
        if bad=='issue': altered['稳定性'].clear()
        with pytest.raises(ValueError):
            verify.verify_groups(altered,rows)


@pytest.mark.parametrize('change',['cid','side','parent','order','target','id','missing','ok','other'])
def test_retest_cannot_replace_an_original_or_repair_other_jobs(change):
    rows=example()
    repairs={1:dict(retry=4,review=dict(original='x',original_digest='digest',probes=[dict(ok=True)]))}
    assert verify.verify_retests(rows,repairs)==dict(links=1,unresolved_stops=[])
    assert verify.verify_retests(rows[:3],{})==dict(links=0,unresolved_stops=[1])
    if change=='cid': rows[3]['cid']='other'
    if change=='side': rows[3]['side']=1
    if change=='parent': rows[3]['retest_of']=2
    if change=='order': rows[3]['retest_of']=4
    if change=='target': repairs[1]['retry']=5
    if change=='id': repairs[1]['review']['original']='other'
    if change=='missing': repairs.clear()
    if change=='ok': repairs[1]['review']['probes'][0]['ok']=False
    if change=='other': rows[0]['retest_of']=2
    with pytest.raises(ValueError):
        verify.verify_retests(rows,repairs)


def test_pass_needs_execution_trigger_and_platform():
    rows=example()
    for k,v in [('executed',False),('triggered',False),('platform','证据不足'),('drift',True),('rejected',True)]:
        with pytest.raises(ValueError):
            verify.counts([dict(rows[1],result=dict(rows[1]['result'],**{k:v}))])
    gap=dict(algorithm='不支持',platform='待判定',executed=False,component='P1',reason='无单边授权',proof='proof')
    assert verify.counts([row(1,'original',1,gap)])['unexecuted']==1
    with pytest.raises(ValueError):
        verify.counts([row(1,'original',1,dict(gap,proof=''))])


def test_signed_configuration_cannot_select_its_own_fields():
    cfg={name:1 for name in ('step_ms','defaults','modules','defaults_environment','traffic_seed','sensor_seed',
              'recording','manual_tuning','reset_each_repeat','runtime_fields_to_check','parameters_digest','simulation')}
    verify.verify_frozen(dict(frozen=cfg),cfg)
    for bad in ({},{k:1 for k in cfg if k!='parameters_digest'},dict(cfg,step_ms=True)):
        with pytest.raises(ValueError):
            verify.verify_frozen(dict(frozen=bad),cfg)


@pytest.mark.parametrize('bad',['digest','one','latency','threshold','negative','free','tag','unknown'])
def test_async_repair_needs_actual_incident_and_two_complete_probes(bad):
    proof=dict(slot=11,original='x',write_queue={'blocked':0},renewal_only=True)
    check=dict(sync_ms=[1.]*200,ok=True,free=52*2**30)
    review=dict(original='x',original_digest=digest(proof),probes=[deepcopy(check),check])
    verify.verify_probes(review,proof)
    if bad=='digest': review['original_digest']='not-the-proof'
    if bad=='one': review['probes'].pop()
    if bad=='latency': check['sync_ms'].pop()
    if bad=='threshold': review['probes'][0]['sync_ms'][12]=50
    if bad=='negative': check['sync_ms'][12]=-1
    if bad=='free': check['free']=50*2**30
    if bad=='tag': check['ok']=False
    if bad=='unknown':
        proof['renewal_only']=False
        review['original_digest']=digest(proof)
    with pytest.raises(ValueError):
        verify.verify_probes(review,proof)


@pytest.mark.parametrize('bad',['dimension','gap','unit','obligations','failure','collision','judgment','excluded',
                                 'sweep','partial','roundoff'])
def test_each_applicable_measurement_has_its_own_rule_and_evidence(bad):
    from campaign_results import SAFETY
    keys=[*SAFETY,'accel','duration']
    rules={k:dict(dimension=d,unit='n',limit=3 if k=='accel' else 0,direction='lower')
           for k,d in zip(keys,verify.DIMENSIONS)}
    record=dict(metrics={k:dict(dimension=r['dimension'],unit='n',value=0.,method='measured') for k,r in rules.items()},
                obligations=True,verdicts=dict.fromkeys(keys,'通过'),outcome=dict(collision=False),algorithm='通过')
    verify.verify_metrics(record,dict(metrics=rules))
    item=record['metrics']['accel']
    if bad=='dimension':
        c=record['metrics']['collision']
        c['dimension'],item['dimension']=item['dimension'],c['dimension']
    if bad=='gap': item.update(value=None)
    if bad=='unit': item.update(unit='ms')
    if bad=='obligations': record['obligations']=False
    if bad=='failure': record['actual_failures']={'boundary':500}
    if bad=='collision': record['outcome']['collision']=True
    if bad=='judgment': record['verdicts']['accel']='失败'
    if bad=='excluded': record['not_applicable']={'duration':'无'}
    if bad=='sweep': record['review']=dict(unresolved_sweep=[25])
    if bad=='partial': record['metrics'].pop('duration')
    if bad=='roundoff':
        item['value']=3+1e-9
        record['review']=dict(accel_roundoff_mps2=item['value']-3)
    with pytest.raises(ValueError):
        verify.verify_metrics(record,dict(metrics=rules))
