"""按实际前车里程及动作回执核对脚本，禁止用脚本试验替代跟车实测。"""
from collections import Counter
import gzip
import json

import pytest
import yaml

from first_trace import T100
from formal_follow import ORIGIN,inputs,matches
from formal_scene import _source
from pilot_events import build
from probes.formal_follow_check import verify


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress(_source().read_bytes()))['conditions']


def check(row,script=None):
    return verify(row,yaml.safe_load(T100.read_bytes()),script or inputs(row))


def test_freeze_and_scope(rows):
    assert Counter(r['clause'] for r in rows if matches(r))=={
        'Q22.2':25,'Q22.3':9,'Q22.4':9,'Q22.5':12,'Q22.6':9,'Q22.9':18,'Q22.10':15,'Q22.11':15}
    for index in (600,665,737,1058):
        with pytest.raises(ValueError):
            inputs(rows[index])
    with pytest.raises(ValueError):
        inputs(dict(rows[601],seed=0))


@pytest.mark.parametrize('i',[601,613,625])
def test_pilot_intersection(rows,i):
    row=rows[i]
    assert inputs(row)==build(row,*ORIGIN)
    receipt=check(row)
    assert not receipt['business_issues'] and receipt['frames']==1801
    assert receipt['travel_m']==pytest.approx(90*row['params']['front_mps'])
    assert receipt['trigger_ms'] is None and receipt['actions']==1


@pytest.mark.parametrize('i,segments',[(626,1),(635,1),(644,1),(656,6),(695,1),(707,2),(722,6)])
def test_trigger_and_speed_receipts(rows,i,segments):
    row=rows[i]
    p=row['params']
    receipt=check(row)
    assert receipt['trigger_distance_m']>=p['at_m']
    assert receipt['trigger_ms']==(40050 if p['front_mps']==.8 else 40000)
    assert len(receipt['spans'])==segments
    assert receipt['frames']==p['observe_s']*20+1
    # 原生清单为空。业务层尚不接受依赖脚本对象的里程触发条件。
    assert receipt['business_issues']==[dict(object='event/q22_segment_001',error='关联原生对象 3221225494 缺失')]
    if 'hold_s' in p:
        for stop,restart in zip(receipt['spans'][::2],receipt['spans'][1::2]):
            assert stop['to_mps']==restart['from_mps']==0
            assert restart['start_ms']-stop['end_ms']==p['hold_s']*1000


@pytest.mark.parametrize('problem',['early','late','wrong_rate','initial'])
def test_tampering(rows,problem):
    row=rows[707]
    cfg=inputs(row)
    events=cfg['draft']['events']
    first=events['q22_segment_001']
    if problem=='initial':
        events['q22_follow']['actions']['spawn']['command']['x']+=.02
    elif problem=='wrong_rate':
        first['actions']['v1']['command']['speed']-=.01
    else:
        first['condition']['value']+=.5 if problem=='late' else -.5
    with pytest.raises(ValueError):
        check(row,cfg)
