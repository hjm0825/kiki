"""只用构造的审计事实测判定分支，绝不把离线样本纳入正式台账。"""
import json
import gzip
from pathlib import Path
import pytest

from campaign_metrics import metrics
from formal_review import verdict
from formal_reports import breakdown,mode
from probes.formal_delivery import verify_level,verify_metrics
from probes.formal_audit import timeline
from representative_evidence import mode as expected

DOCS=Path(__file__).resolve().parents[3]/'openspec/changes/adapt-s-for-p1-baseline/evidence'


@pytest.fixture(scope='module')
def cases():
    return json.loads(gzip.decompress((DOCS/'conditions/plan.json.gz').read_bytes()))['conditions']


def sample(cases,n=652):
    row=cases[(n-1)//3]
    rules=json.loads((DOCS/'formal/rules.json').read_bytes())
    values=metrics([])
    for k,value in (('collision',0),('accel',3.0000000000000004),('cpu_pct',20000.0),('completion',0)):
        metric=values[k]
        metric.update(value=value,ms=50,samples=1)
        metric.pop('reason',None)
    scan=dict(frames=3,minimum={'boundary':dict(lower_m=.7,ms=50)},contacts={},unresolved=[])
    data=dict(arrived=False,frames=dict(last=100,dispatch=0),count=3,sweep=scan,
              mode=expected(row),issues=[],triggered=True,drift=False,observed=True)
    result=dict(executed=True,last_ms=100.,outcome=dict(status='timeout',arrived=False,collision=False))
    return row,result,values,rules,data


def checked(items):
    row,result,values,rules,data=items
    outcome=verdict(*items)
    assert len(outcome['metrics'])==len(values)==33
    verify_metrics(outcome,rules)
    assert all(type(t) is int for t in timeline(outcome,{}).values())
    assert mode(row)=='待绑定' and mode(row,outcome)==expected(row)
    records=[dict(kind='original',data=row,result=outcome),dict(kind='original',data=row,result=None)]
    coverage=breakdown(records)
    verify_level(dict(coverage=coverage,sides=[dict(coverage['original'],rate=0.)]),records)
    return outcome


@pytest.mark.parametrize('n',[652,1516,1564,1789,1837,2224,2740,3004,3181,3499,3661,3682,3919])
def test_six_dimensions_timeout_and_scope(cases,n):
    items=sample(cases,n)
    out=checked(items)
    assert out['platform']=='通过' and out['algorithm']=='失败' and out['ms']==50
    assert out['reason'].startswith('cpu_pct') and not out['task_failed']
    assert out['verdicts']['accel']=='通过' and out['metrics']['accel']['value']>3
    assert out['metrics']['boundary']['value']==0
    assert 'duration' in out['not_applicable'] and 'arrival_error' in out['not_applicable']
    assert 'response' in out['review']['pending_metrics']
    assert 'completion' not in out['verdicts']


@pytest.mark.parametrize('hit,key',[('object_10','collision'),('wall_arc','collision'),
                                    ('boundary','boundary'),('no_borrow','unauthorized')])
def test_safety_overrides_drift_and_no_trigger(cases,hit,key):
    items=sample(cases,1891)
    data=items[-1]
    data.update(triggered=False,drift=True,issues=['脚本越界'])
    sweep=data['sweep']
    sweep['minimum'][hit]=dict(lower_m=-.1,ms=50)
    sweep['contacts'][hit]=dict(ms=50,interval_start=0,fraction=.3)
    outcome=checked(items)
    assert outcome['platform']=='场景无效' and outcome['halt'] and outcome['algorithm']=='失败'
    assert outcome['actual_failures']=={key:50}
    assert (outcome['reason'],outcome['ms'])==(key,50)
    if key=='collision':
        assert outcome['metrics']['collision']['raw_value']==0
        assert outcome['metrics']['clearance']['value']==0


def test_unresolved_no_invention(cases):
    items=sample(cases)
    items[-1]['sweep']['unresolved']=[dict(key='wall_arc',ms=50)]
    out=checked(items)
    assert out['platform']=='证据不足' and out['halt']
    assert out['metrics']['collision']['value'] is None and out['verdicts']['collision']=='证据不足'


def test_incomplete_event_kept_separate(cases):
    items=sample(cases,1564)
    items[-1].update(triggered=False,issues=['both_in'])
    out=checked(items)
    assert out['algorithm']=='未触发' and out['verdicts']['cpu_pct']=='失败'


def test_regional_and_physical_authorization(cases):
    items=sample(cases,2224)
    data=items[-1]
    data['sweep']['minimum']['no_borrow']=dict(lower_m=.15,ms=50)
    data['business_metrics']=dict(unauthorized=dict(ms=50,samples=3,value=1,method='逐次核对访问与许可'))
    out=checked(items)
    assert out['algorithm']=='失败' and out['reason']=='unauthorized' and out['ms']==50
    assert out['metrics']['boundary']['value']==0


def test_observation_expired_is_not_a_task_failure(cases):
    items=sample(cases,1837)
    items[1]['outcome']['status']='observed'
    items[2]['cpu_pct']['value']=1.
    out=checked(items)
    assert out['algorithm']=='证据不足' and not out['task_failed'] and not out['obligations']


def test_real_safety_not_zeroed(cases):
    items=sample(cases)
    items[2]['boundary'].update(value=1,ms=0)
    assert checked(items)['actual_failures']==dict(boundary=0)


def test_reject_cross_clock_and_unknown_mode(cases):
    items=sample(cases)
    items[-1]['frames']['trigger']=79
    with pytest.raises(ValueError):
        verdict(*items)
    with pytest.raises(ValueError):
        mode(items[0],dict(executed=True,review=dict(mode='按条件触发')))
