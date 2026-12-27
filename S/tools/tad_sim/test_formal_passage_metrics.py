import json
from pathlib import Path

import pytest

from formal_passage_metrics import compare

RULES = json.loads((Path(__file__).resolve().parents[3]/
    'openspec/changes/adapt-s-for-p1-baseline/evidence/formal/rules.json').read_bytes())


def evaluate(violations=None,unknown=(),acc=3.0000000000000004):
    raw = {k:dict(value=None,unit=v['unit'],ms=50) for k,v in RULES['metrics'].items()}
    raw['accel']['value'] = acc
    raw['collision']['value'] = 0
    raw['clearance']['value'] = .036
    raw['mean_speed']['value'] = .1
    raw['completion']['value'] = 0
    sweep = dict(frames=2,minimum=dict(boundary=dict(lower_m=1.)),violations=violations or {},
                 unresolved=[dict(kind=k) for k in unknown])
    return compare(dict(arrived=False,sweep=sweep,passage=dict(final=dict(ms=50))),raw,RULES)


def test_boundary_observation():
    report = evaluate()
    assert report['verdicts']['boundary']=='通过'
    assert {'completion','clearance','mean_speed','arrival_error'}<=report['excluded'].keys()
    assert report['values']['clearance']['value']==.036
    assert 'response' in report['missing']
    assert not report['failures'] and report['values']['accel']['value']>3
    assert evaluate(acc=3.00001)['failures']=={'accel':50}


@pytest.mark.parametrize('key,metric',[('boundary','boundary'),('object_11','collision')])
def test_unknown_sweep_and_physical_violation(key,metric):
    report = evaluate(unknown=[key])
    assert metric in report['missing'] and metric not in report['failures']
    report = evaluate({key:dict(ms=50)},[key])
    assert report['failures']=={metric:50}
