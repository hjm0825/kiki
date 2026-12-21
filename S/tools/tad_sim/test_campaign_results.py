import pytest
from campaign_results import assess,difference,pair,OUTCOMES
from test_campaign import inputs,recorded,run_part,Ledger

RULE=dict(limit=25,direction='lower',tolerance=1,unit='ms')
METRIC=dict(ms=400,unit='ms',value=20.1)
READY=dict(platform='通过',obligations=True,triggered=True,executed=True,condition='a')


def rate(rule=RULE,**fields):
    return assess(dict(READY,**fields),dict(lp=METRIC),dict(version='测试',metrics=dict(lp=rule)))


def test_independent():
    base=dict(METRIC,value=18.6)
    assert rate()['algorithm']=='通过'
    assert difference(base,METRIC,RULE)['change']=='退化'
    a,b=dict(RULE),dict(RULE)
    del a['tolerance']
    del b['limit']
    assert rate(a)['algorithm']=='通过' and difference(base,METRIC,a)['change']=='待判定'
    assert rate(b)['algorithm']=='待判定' and difference(base,METRIC,b)['change']=='退化'
    assert rate(injection='collision')['algorithm']=='通过'
    assert pair(rate(),rate(drift=True),{})['reason']=='条件不同'


@pytest.mark.parametrize('key',['collision','unauthorized','boundary','wrong_restart'])
def test_statuses(key):
    fail=rate(actual_failures={key:300})
    assert fail['platform']=='通过' and fail['ms']==300
    records=[rate(),fail,rate(unsupported='倒车',owner='算法',basis='报告'),rate(executed=False),
             rate({}),rate(triggered=False),rate(drift=True),rate(platform='执行中断')]
    assert [r['algorithm'] for r in records]==list(OUTCOMES)


def test_denominator(tmp_path):
    db=Ledger(tmp_path)
    db.create(db.save(*inputs(2)),'b')
    cid=db.positions('b')[-1]['cid']
    assert db.unsupported('b',cid,0,'算法','倒车','证据 #1')==3
    run_part(db,'a',lambda j:recorded(j,'失败' if j['rep']==2 else '通过'))
    assert db.progress('b')['extra']==7
    db.retest(db.positions('b')[1]['slot'])
    run_part(db,'b',recorded,8)
    p=db.progress('b')
    assert (p['planned'],p['passed'],p['failed'],p['remaining'],p['extra'])==(6,2,1,0,8)
    assert all(s['result'] for s in db.positions('b'))
