"""会车参考轨迹仅用于标定脚本。"""
import gzip
import json
from types import SimpleNamespace

import pytest
import yaml

from first_trace import T100
from formal_meeting import ORIGIN, Reference, inputs, matches
from formal_scene import _source
from probes.formal_meeting_check import trial

CAR = yaml.safe_load(T100.read_bytes())
SHAPE = CAR['envelope_m']


@pytest.fixture(scope='module')
def rows():
    cases = [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if matches(r)]
    assert len(cases)==43
    return cases


def test_drift(rows):
    for key,value in [('width_m',4.),('script_collision_stop',False),('right_wall_gap_m',.19)]:
        row = rows[4]
        with pytest.raises(ValueError,match='漂移'):
            inputs(dict(row,params={**row['params'],key:value}),CAR)


@pytest.mark.parametrize('yaw,expected',[(.04,50),(-.04,50),(0,100)])
def test_corner_once(rows,yaw,expected):
    script = Reference(rows[4],CAR)
    for i,shift in enumerate([-.06,-.01,.04,-.01,.04]):
        pose = SimpleNamespace(x=ORIGIN[0]+40-SHAPE['front']+shift,y=ORIGIN[1],yaw=yaw,speed=1.)
        actor = script.step(i*50,pose)
        assert actor['speed']==(1. if i*50>=expected else 0.)
    assert script.trigger==expected
    with pytest.raises(ValueError,match='时钟'):
        script.step(300,pose)


def test_no_trigger_when_already_inside(rows):
    script = Reference(rows[4],CAR)
    pose = SimpleNamespace(x=ORIGIN[0]+41,y=ORIGIN[1],yaw=0.,speed=0.)
    for t in (0,50,100):
        assert script.step(t,pose)['speed']==0
    assert script.trigger is None


def test_basic(rows):
    assert trial(rows[0],CAR,-2.)['past_ms']>0
    assert trial(rows[1],CAR)['past_ms']>0
    stop = trial(rows[2],CAR)
    reverse = trial(rows[3],CAR)
    assert stop['stop_ms']==reverse['stop_ms']
    assert 'reverse' not in stop and reverse['reverse']['route_yaw_rad'][1]==0


def test_all_widths_and_speeds(rows):
    for row in rows[4:]:
        p = row['params']
        centered = trial(row,CAR)
        assert 0<centered['stop_gap_m']<=(1.5+p['other_mps'])*.05+1e-8
        margin = (p['width_m']-.2)/2-CAR['dimensions']['width_m']
        assert (margin>0)==(p['width_m']>=3.1)
        if margin>0:
            out = trial(row,CAR,-SHAPE['left']-.1)
            assert out['past_ms']>out['meet_ms']>out['trigger_ms']
            assert out['between_m']==pytest.approx(margin)
            assert out['closing_mps']==1.5+p['other_mps']
