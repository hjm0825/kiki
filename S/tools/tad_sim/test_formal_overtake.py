"""超车仅核对脚本和实际投影。未达到阶段、投放冲突时不能产生假结果。"""
import gzip
import json

import pytest
import yaml

from first_trace import T100
from formal_overtake import Trial, matches, profile
from formal_scene import _source
from probes.formal_overtake_check import check_row, sample

CAR = yaml.safe_load(T100.read_bytes())


@pytest.fixture(scope='module')
def rows():
    selected = [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if matches(r)]
    assert len(selected)==153
    return selected


def test_no_forced_phase(rows):
    for row in rows:
        if row['clause'] not in ('Q22.15','Q22.21'):
            continue
        trial = Trial(row,CAR)
        for ms in range(0,2050,50):
            actors = trial.step(ms,sample(10,ms,False))
            assert trial.trigger is None and not {3,4} & actors.keys()
        with pytest.raises(ValueError,match='帧序'):
            trial.step(2150,sample(10,2150,False))


def test_no_partial_insert(rows):
    trial = Trial(next(r for r in rows if 'behind_lead_gap_m' in r['params']),CAR)
    ego = sample(10,0,False)
    trial.step(0,ego)
    good = trial.command(3,25,1.,True,True)
    bad = trial.command(4,10,.4)
    with pytest.raises(ValueError,match='冲突'):
        trial.place([good,bad],ego,0)
    assert set(trial.live)=={1}


def test_actual_body_trigger(rows):
    events = [check_row(r,CAR) for r in rows if r['clause']=='Q22.15']
    assert [r['trigger_ms'] for r in events]==[750,5000,7600,10200]*2
    assert all(r['change_ms']==r['trigger_ms']+50 for r in events)


def test_side_and_rear_visibility(rows):
    visible = {r['params']['rear_gap_m']:check_row(r,CAR)['rear_visible_m']
               for r in rows if r['clause']=='Q22.19'}
    assert visible==pytest.approx({1:2.58743936,3:1.18056058,4:.18056058,5:0.,10:0.})


def test_discrete_opening(rows):
    for row in rows:
        p = row['params']
        if 'target_gap_m' not in p:
            continue
        speeds = profile(p)
        assert max(speeds)==1.2 and speeds[-1]==.4
        assert sum(v-.4 for v in speeds)*.05+p['ahead_gap_m']==pytest.approx(15.)
        with pytest.raises(ValueError,match='整数步'):
            profile(dict(p,target_gap_m=15.01))


def test_reject_wrong_condition(rows):
    with pytest.raises(ValueError,match='非冻结'):
        Trial(dict(rows[0],params=dict(rows[0]['params'],borrow=False)),CAR)
