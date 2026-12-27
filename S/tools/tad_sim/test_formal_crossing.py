"""Q21.9 行人出现、开口遮挡与前角触发。仅使用参考位姿。"""
from copy import deepcopy
import gzip
import json
from types import SimpleNamespace

import pytest
import yaml

from adapter.editable_world import box
from first_trace import T100
from formal_crossing import ORIGIN, gap, inputs, matches
from formal_scene import _source
from probes.formal_crossing_check import approach, compare, datum, expected_motion, replay


@pytest.fixture(scope='module')
def cases():
    rows = [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if matches(r)]
    assert len(rows)==17
    return rows


SHAPE = yaml.safe_load(T100.read_bytes())['envelope_m']


def test_same_four_walls_and_no_pedestrian_in_reference(cases):
    ref = inputs(cases[0],SHAPE)
    assert not ref['draft'] and cases[0]['params']['pedestrian'] is None
    assert all(inputs(row,SHAPE)['barriers']==ref['barriers'] for row in cases)
    x,y = ORIGIN
    for i,entry in enumerate(ref['barriers']):
        xx,yy = zip(*box(entry['command']))
        assert [min(xx)-x,max(xx)-x]==pytest.approx(([40,59.4],[60.6,80])[i%2])
        assert [min(yy)-y,max(yy)-y]==pytest.approx(([1,3],[-3,-1])[i//2])
    pose = SimpleNamespace(x=x+10,y=y,yaw=0.,speed=0.)
    for _,_,targets,events in replay(cases[0],SHAPE,ref,[pose,pose]):
        assert len(targets)==4 and all(t['kind']=='static' for t in targets) and not events


@pytest.mark.parametrize('yaw,expected', [(0.,100),(.04,50),(-.04,50)])
def test_projection_and_fixed_trigger_may_disagree(cases,yaw,expected):
    for row in cases[1:]:
        threshold = row['params']['pedestrian']['front_gap_m']
        poses = approach(SHAPE,threshold,yaw)
        result = compare(row,SHAPE,inputs(row,SHAPE),poses)
        assert result['line_ms']==100 and result['front_ms']==expected
        assert result['status']==('对齐' if not yaw else '条件漂移')
        assert [gap(p,SHAPE) for p in poses]==pytest.approx([datum(p,SHAPE) for p in poses])


def test_approach_not_reached_does_not_force_crossing(cases):
    row = cases[1]
    poses = approach(SHAPE,2.,0.)
    actual = compare(row,SHAPE,inputs(row,SHAPE),[poses[0],poses[1],poses[1]])
    assert actual['line_ms'] is actual['front_ms'] is None
    assert actual['status']=='未触发'


@pytest.mark.parametrize('direction',[-2,2])
@pytest.mark.parametrize('hold',[0,5])
def test_discrete_arrival_five_seconds_and_one_shot(cases,direction,hold):
    row = next(r for r in cases[1:] if r['params']['pedestrian']['offset_m'][0]==direction
               and r['params']['pedestrian']['center_hold_s']==hold)
    actor = row['params']['pedestrian']
    start = approach(SHAPE,actor['front_gap_m'],0.)
    state = SimpleNamespace(**dict(vars(start[-1]),speed=0.))
    commands,times,stopped = [],[],[]
    for t,_,targets,events in replay(row,SHAPE,inputs(row,SHAPE),start+[state]*158):
        person, = [o for o in targets if o['kind']=='pedestrian']
        commands.extend(e['event'] for e in events)
        times.extend(e['effective_ms'] for e in events)
        y,v = expected_motion(actor,t-100)
        assert person['y']-ORIGIN[1]==pytest.approx(y) and person['speed']==v
        if person['y']==ORIGIN[1] and person['speed']==0:
            stopped.append(t)
    assert times==([0,100,6450] if hold else [0,100])
    assert len(commands)==len(set(commands))
    assert stopped==(list(range(1450,6450,50)) if hold else [])
    assert person['y']==ORIGIN[1]-direction and not person['speed']


@pytest.mark.parametrize('field,value', [('opening_width_m',1.21),('occlusion',False),('preset_narrow',True),
                                        ('width_m',2.1),('pedestrian',{'speed_mps':1.4})])
def test_refuse_similar_case(cases,field,value):
    row = deepcopy(cases[1])
    row['params'][field]=value
    with pytest.raises(ValueError):
        inputs(row,SHAPE)
