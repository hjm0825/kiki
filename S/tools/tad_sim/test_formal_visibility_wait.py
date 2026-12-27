"""盲区里程、业务冻结、独立路口访问和横穿漏检。"""
import gzip
import json
import math

import pytest
import yaml

from first_trace import T100
from formal_scene import _source
from formal_visibility_wait import Exposure, StopWatch
from probes.formal_cross_traffic_check import verify
from probes.formal_visibility_wait_check import contrast, exposure, junction

CAR = yaml.safe_load(T100.read_bytes())


@pytest.fixture(scope='module')
def rows():
    return [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions']
            if r['clause'] in ('Q22.23','Q22.24','Q22.25')]


def test_interrupted_is_not_occluded(rows):
    samples = [contrast(r['params'],CAR) for r in rows if 'visibility' in r['params']]
    assert [(r['first_seen_ms'],r['interrupted_frames']) for r in samples]==[(0,0),(600,0),(5000,100)]


def test_missing_and_truth(rows):
    checks = [verify(r['params'],CAR) for r in rows if r['params'].get('drop_s')]
    assert len(checks)==6
    for result in checks:
        assert result['drop_ms']==list(range(4100,4600,50))
        assert result['stopped_ms']==3100 and result['resume_ms']==8100
        assert result['finish_ms']==11100


def test_reference_visits(rows):
    groups = [junction(r['params']) for r in rows if r['clause']=='Q22.25']
    assert len(groups)==26 and sum(len(g) for g in groups)==28
    assert [g[1]['hold_ms'] for g in groups if len(g)==2]==[5000,2000]
    assert sum(bool(v['release_check']['pending']) for g in groups for v in g)==6


def test_same_visit_never_gets_new_start():
    watch = StopWatch()
    def step(t,visit):
        return watch.observe(t,visit,1000,at_line=True,confirmed=True,restrictions=['占用'],crossed=True)
    assert step(0,1)['pending']==['占用','强停计时']
    assert step(1000,1)['pending']==['占用']
    assert step(1000,2)['pending']==['占用','强停计时']
    with pytest.raises(ValueError):
        step(950,2)


def test_reentry_keeps_held_distance(rows):
    samples = [exposure(r['params']) for r in rows if r['cases'][0]=='S04-06-04']
    assert len(samples)==5 and all(r['trigger']['at_m']==.5 and
           abs(r['remaining_m']-.045)<1e-8 and r['timeout_ms']==r['stopped_ms']+5000 for r in samples)


def test_arc_exceeds_chord_and_no_clock_reset():
    clock = Exposure('ego','exit',2.,5000)
    def step(t,pose):
        return clock.observe(('ego','exit'),t,pose,stopped=False,insufficient=False,blocked=True)
    step(0,(0,0,0))
    value = step(50,(1,1,math.pi/2))
    assert value['travel_m']==pytest.approx(math.pi/2)
    assert step(50,(1,1,math.pi/2))==value
    with pytest.raises(ValueError):
        step(50,(2,1,math.pi/2))
    with pytest.raises(ValueError):
        step(150,(1,1,math.pi/2))


def test_timeout_is_sticky():
    clock = Exposure('ego','exit',1.,5000)
    def step(t,blocked):
        return clock.observe(('ego','exit'),t,(0,0,0),stopped=True,insufficient=True,blocked=blocked)
    for t in range(0,5000,50):
        assert step(t,True)['timeout_ms'] is None
    assert step(5000,True)['timeout_ms']==5000
    assert step(5050,False)['timeout_ms']==5000
    with pytest.raises(ValueError):
        clock.observe(('ego','exit'),5100,(.1,0,0),stopped=False,insufficient=False,blocked=False)
