"""以 103 的只读库验证覆盖，不在历史报告上追写选样信息。"""
from copy import deepcopy
import pytest

from campaign_reports import reports
from formal import BATCH
from formal_archive import ReadLedger
from representative import CHANGE, SOURCE
from representative_coverage import attach, partition, source
from probes.formal_delivery import verify_groups


@pytest.fixture(scope='module')
def baseline():
    state = SOURCE/'S/runs/tad-sim'
    assert source(state) is None
    ledger = ReadLedger(state)
    data = reports(ledger,BATCH)
    assert 'representative' not in data['基线总览']
    with ledger.transaction() as db:
        rows = ledger._positions(db,BATCH)
        links = dict(db.execute('SELECT slot,original FROM retests'))
        for r in rows:
            if r['kind']=='retest':
                r['retest_of']=links[r['slot']]
    return data, rows


def test_sections_and_denominator(baseline):
    data, rows = baseline
    before = deepcopy(data['基线总览']['sides'])
    attach(CHANGE/'representative',rows,data)
    verify_groups(data,rows)
    overall = data['基线总览']['representative']
    assert overall['selected']['planned']==311 and overall['selected']['executed']==0
    assert len(overall['pending_first'])==41 and len(overall['pending_later'])==270
    assert overall['historical']['executed']==100 and overall['historical']['unexecuted']==252
    assert overall['deferred']==3363 and sum(overall['priority'].values())==3363
    assert before==data['基线总览']['sides'] and before[0]['planned']==4026
    by_cat = [d['representative'] for d in data['九类专项'].values()]
    assert [s['selected']['planned'] for s in by_cat]==[20,21,54,123,21,21,6,15,30]
    assert sum(s['deferred'] for s in by_cat)==3363
    assert len(data['基线版本']['representative']['groups'])==104


@pytest.mark.parametrize('position,update',[(106,dict(result=dict(executed=True))),
    (1,dict(result=None)), (104,dict(cid='bad')), (105,dict(rep=2)), (104,dict(result=dict(executed=False)))])
def test_bad_partitions(baseline,position,update):
    _,rows=baseline
    altered=[dict(r,**update) if r['slot']==position else r for r in rows]
    with pytest.raises(ValueError):
        partition(CHANGE/'representative',altered)
