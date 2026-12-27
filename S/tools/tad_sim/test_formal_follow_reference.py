"""冻结的单前车候选引用。缺少回执、对象冲突与代次漂移必须拒绝。"""
import gzip
import json

import pytest
import yaml

from first_trace import T100
import formal_follow_reference as ref
from formal_scene import _source

SHAPE = yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.fixture(scope='module')
def rows():
    return [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if ref.matches(r)]


def test_no_extra_reference_for_constant_speed(rows):
    row = rows[0]
    result = ref.resolve(row,ref.inputs(row),SHAPE)
    assert not result['original_issues'] and not result['distance_events']


def test_reference_separate_from_native(rows):
    row = rows[25]
    script = ref.inputs(row)
    result = ref.resolve(row,script,SHAPE)
    assert not result['native_ids'] and not result['candidate_issues']
    assert result['distance_events']==['q22_segment_001'] and len(result['original_issues'])==1
    with pytest.raises(ValueError,match='原生交通'):
        ref.resolve(row,script,SHAPE,native=[dict(id=result['script_id'])])


@pytest.mark.parametrize('edit',['actor','disabled','twice','time','until','route','target'])
def test_ambiguous_reference(rows,edit):
    row = rows[25]
    script = ref.inputs(row)
    events = script['draft']['events']
    spawn = events['q22_follow']
    event = events['q22_segment_001']
    action = event['actions']['v1']
    if edit=='actor':
        event['condition']['actor'] += 1
    elif edit=='disabled':
        spawn['enabled'] = False
    elif edit=='twice':
        spawn['limit'] = 2
    elif edit=='time':
        spawn['condition']['ms'] = 50
    elif edit=='until':
        action['until'] = dict(type='time',ms=0)
    elif edit=='route':
        action['command']['route'] = [[5,5]]
    else:
        action['command']['id'] += 1
    with pytest.raises(ValueError):
        ref.declaration(script)
    with pytest.raises(ValueError,match='漂移'):
        ref.resolve(row,script,SHAPE)


@pytest.mark.parametrize('edit',['lost','missing','source','epoch','clock','gap','delayed'])
def test_readback_required(rows,monkeypatch,edit):
    replay = ref.replay_start
    row = rows[25]
    def damaged(*args):
        for ms,actions,objects in replay(*args):
            if edit=='lost' and not ms:
                continue
            if edit=='missing':
                actions = []
            elif edit=='source':
                objects[0]['source'] = 'Traffic'
            elif edit=='epoch':
                objects[0]['created_ms'] = ms
            elif edit=='clock':
                objects[0]['source_ms'] = 0
            elif edit=='gap':
                objects[0]['x'] += .01
            elif edit=='delayed' and not ms:
                actions[0]['effective_ms'] = 50
            yield ms,actions,objects
    monkeypatch.setattr(ref,'replay_start',damaged)
    with pytest.raises(ValueError):
        ref.resolve(row,ref.inputs(row),SHAPE)
