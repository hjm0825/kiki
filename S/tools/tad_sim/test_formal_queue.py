"""双端回读排队、放行与未知停因，故障车不得被换号或静态化。"""
from copy import deepcopy
import gzip
import json

import pytest
import yaml

from first_trace import T100
from formal_queue import inputs, matches
from formal_scene import _source
from probes.formal_queue_check import verify

CAR = yaml.safe_load(T100.read_bytes())


@pytest.fixture(scope='module')
def rows():
    selected = [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if matches(r)]
    assert len(selected)==22
    return selected


@pytest.mark.parametrize('i,delta',[(3,5000),(8,-5000)])
def test_order(rows,i,delta):
    row = rows[i]
    result = verify(row,CAR,inputs(row,CAR))
    tx, = result['permit']
    front, = result['actors'].values()
    assert tx['ms']-front['resume_ms']==delta
    assert tx['visit']['entered_ms']==11000
    assert front['motion_ms']==front['resume_ms']+50


@pytest.mark.parametrize('i',[0,9,17,18,21])
def test_vehicles_keep_identity(rows,i):
    row = rows[i]
    result = verify(row,CAR,inputs(row,CAR))
    cars = list(result['actors'].values())
    assert not result['permit']
    if i==0:
        assert cars[1]['stopped_ms']<cars[0]['stopped_ms']
        assert cars[1]['resume_ms']<cars[0]['resume_ms']
    elif i<18:
        assert cars[0]['stopped_ms']==42000
        assert cars[0]['resume_ms']==42000+1000*row['params']['hold_s']
    else:
        assert result['world_failure'] and 'resume_ms' not in cars[0]


@pytest.mark.parametrize('edit',['swap','move','remove','static','reuse'])
def test_drift(rows,edit):
    row = rows[3]
    draft = deepcopy(inputs(row,CAR))
    e = draft['events']
    if edit=='swap':
        e['permission']['condition']['hold_ms'] -= 5000
    elif edit=='move':
        draft['added']['stop']['points'][0][0] += 1
    elif edit=='remove':
        del e['resume_22']
    elif edit=='static':
        e['add_22']['actions']['place']['command']['kind'] = 'static'
    else:
        e['new'] = e['add_22']
    with pytest.raises(ValueError,match='变化'):
        verify(row,CAR,draft)
