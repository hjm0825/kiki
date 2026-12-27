"""Q21.16 动作与清障时钟的反例。"""
from copy import deepcopy
import gzip
import json
import math
from types import SimpleNamespace

import pytest
import yaml

from first_trace import T100
from formal_narrow_block import ORIGIN, CheckClock, matches, placement, projection, reference
from formal_scene import _source
from probes.formal_narrow_block_check import trajectory, verify


@pytest.fixture(scope='module')
def cases():
    rows = [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if matches(r)]
    assert len(rows)==8
    return rows


SHAPE = yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.mark.parametrize('yaw',[-.06,0.,.035])
@pytest.mark.parametrize('lateral',[-.02,.07])
def test_projected_gap_and_road_direction(cases,yaw,lateral):
    pose = SimpleNamespace(x=ORIGIN[0]+50.042,y=ORIGIN[1]+lateral,yaw=yaw)
    for row in cases:
        cfg = placement(row,SHAPE,pose)
        assert cfg['y']==ORIGIN[1] and cfg['yaw']==0
        measured = projection(row,SHAPE,pose,cfg,reference(row,SHAPE,pose)['barriers'])
        assert measured['gap_m']==pytest.approx(row['params']['block']['front_gap_m'])
        assert measured['wall_gaps_m']==pytest.approx([.1,.1])


@pytest.mark.parametrize('key,v',[('x',49.99),('x',79.),('yaw',math.pi/2),('yaw',math.pi)])
def test_cannot_force_out_of_channel(cases,key,v):
    pose = SimpleNamespace(x=ORIGIN[0]+50,y=ORIGIN[1],yaw=0.)
    setattr(pose,key,v+ORIGIN[0] if key=='x' else v)
    with pytest.raises(ValueError):
        placement(cases[-1],SHAPE,pose)


def test_late_tick_or_stale_position_is_detected(cases):
    poses = list(trajectory(.04,False))
    row = cases[1]
    scene = reference(row,SHAPE,poses[4])
    with pytest.raises(ValueError,match='净距漂移'):
        verify(row,SHAPE,poses,scene)
    scene = reference(row,SHAPE,poses[3])
    for p in scene['draft']['events']['q21_block']['condition']['points']:
        p[0]+=.05
    with pytest.raises(ValueError,match='过线'):
        verify(row,SHAPE,poses,scene)


def test_wait_is_armed_by_actual_obstacle_and_resets_after_confirmation(cases):
    poses = list(trajectory(-.04,True))
    for row in cases[:2]:
        data = verify(row,SHAPE,poses,reference(row,SHAPE,poses[3]))
        c = data['clock']
        assert [s['excess_ms'] for s in c['resets']]==[700,3900]
        assert c['resets'][0]['confirmed_ms'] is None and c['resets'][1]['confirmed_ms']==1750
        assert (c['created'],c['low'],c['confirmed'])==(150,3950,4950)
        if 'clear' in row['params']:
            assert c['removed']==9950 and len(data['observations'][-1]['entities'])==2
        else:
            assert c['removed'] is None and len(data['observations'][-1]['entities'])==3


def test_never_triggered_is_not_treated_as_cleared(cases):
    poses = list(trajectory(0.,False))
    proof = verify(cases[1],SHAPE,poses[:2],reference(cases[1],SHAPE,poses[3]))
    assert proof['placement'] is None and not proof['events'] and proof['clock']['removed'] is None


@pytest.mark.parametrize('v',[.05,-.05])
def test_speed_inclusive_and_before_addition_does_not_count(v):
    clock = CheckClock()
    for t in range(0,12101,50):
        clock.observe(t,v,t==6100,t==12100,True)
    assert clock.low==6100 and clock.confirmed==7100 and clock.removed==12100


@pytest.mark.parametrize('when',[6950,7050,None])
def test_reject_early_late_and_missing_removal(when):
    clock = CheckClock()
    with pytest.raises(ValueError):
        for t in range(0,7101,50):
            clock.observe(t,0.,t==1000,t==when,True)


def test_more_than_threshold_in_reverse_and_missing_tick():
    clock = CheckClock()
    for t in range(0,6001,50):
        clock.observe(t,-.050001 if t==6000 else .04,t==0,False,True)
    assert clock.low is None and clock.removed is None and clock.resets[0]['confirmed_ms']==1000
    with pytest.raises(ValueError):
        clock.observe(6100,0.,False,False,True)


def test_mutated_obstacle_is_not_frozen(cases):
    row = deepcopy(cases[0])
    row['params']['block']['width_m']-=.01
    with pytest.raises(ValueError):
        placement(row,SHAPE,list(trajectory(0.,False))[3])
