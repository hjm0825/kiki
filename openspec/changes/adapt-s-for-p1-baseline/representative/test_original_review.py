"""以 1791 尚未启动的真实关闭点核验分区、重放与缺项。"""
from copy import deepcopy

import pytest

import original_review as review


SOURCE = 's-q11-ovxjfpas'


@pytest.fixture(scope='module')
def views():
    return {k:review.inspect(SOURCE,k) for k in review.CATEGORIES}


def test_actual_partition(views):
    assert sum(v['planned'] for v in views.values())==4026
    assert sum(v['groups'] for v in views.values())==1342
    assert sum(v['selected'] for v in views.values())==311
    assert sum(v['newly_run'] for v in views.values())==94
    assert [sum(v['counts'][k] for v in views.values())
            for k in ('recorded','deferred','unsupported','waiting','pending')]==[194,3363,252,81,136]
    assert views['S03']['positions']['pending']==[1791]
    assert views['S03']['valid']==47 and views['S03']['triggered']==28
    for key,v in views.items():
        if key in ('S01','S02'):
            review.require_closed_selection(v)
        else:
            with pytest.raises(ValueError,match='尚未采集'):
                review.require_closed_selection(v)


def test_missing_row_is_not_complete(views):
    data=deepcopy(views['S03'])
    data['positions']['pending'].clear()
    with pytest.raises(ValueError,match='选样'):
        review.require_closed_selection(data)


def test_waiting_does_not_count_as_executed(views):
    result=views['S04']
    assert result['counts']['recorded']==0 and result['counts']['waiting']==72
    assert len(result['positions']['pending'])==51
    assert set(result['positions']['waiting']).isdisjoint(result['positions']['deferred'])


@pytest.mark.parametrize('field',('slot','rep','cid','id','seed','sensor_seed','params','trigger','retest_trigger',
                                   'reason','version','priority','related_group_starts'))
def test_deferred_cannot_drift(field):
    _,chosen,_,delayed,waiting=review.registries()
    plan=review.json.loads(review.gzip.decompress((review.EVIDENCE.parent/'conditions/plan.json.gz').read_bytes()))
    n=next(k for k,r in delayed.items() if r['id'].startswith('S03-'))
    slot=next(v for v in plan['slots'] if v['slot']==n)
    cond=next(v for v in plan['conditions'] if v['id']==slot['id'])
    delayed[n][field]=None
    with pytest.raises(ValueError,match='延期'):
        review.dispositions(slot,cond,None,chosen,delayed,waiting,{},set())


def test_failure_time_is_exact(monkeypatch):
    real=review.read
    def damaged(path):
        obj=real(path)
        if path.name=='replay-1.json':
            obj['mapping']['result']+=1
        return obj
    monkeypatch.setattr(review,'read',damaged)
    with pytest.raises(ValueError,match='回放'):
        review.inspect(SOURCE,'S01')
