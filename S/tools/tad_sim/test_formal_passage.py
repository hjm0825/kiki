"""Q21.1–5 使用冻结实物尺寸，验证门洞轴线、有限端面和前后车身。"""
from collections import Counter
from copy import deepcopy
import gzip
import json
import math

import pytest
import yaml

from first_trace import T100
from formal_passage import Passage, inputs, opening, supported
from formal_scene import _source
from probes.formal_placement import exercise


SHAPE=yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress(_source().read_bytes()))['conditions']


def passage(row):
    return Passage(row,inputs(row)['barriers'],SHAPE)


def tick(track,x,y=0.,heading=0.,speed=1.,steer=0.):
    a=track.axis
    c,s=math.cos(a.yaw),math.sin(a.yaw)
    track.observe(dict(sim_ms=50*len(track.samples),x=a.x+c*x-s*y,y=a.y+s*x+c*y,
                       yaw=a.yaw+heading,speed=speed,outputs={'steer_deg':steer}))


def end(track,markers=None):
    lower={'boundary':{'lower_m':.5}}
    lower.update({'object_'+str(k):dict(lower_m=(1+i)/10) for i,k in enumerate(track.ids)})
    return track.result(dict(frames=len(track.samples),minimum=lower,violations={},unresolved=[]),markers or {})


def test_coverage_and_both_initialization_ends(rows):
    selected=[r for r in rows if supported(r)]
    assert Counter(r['clause'] for r in selected)=={'Q21.1':13,'Q21.2':40,'Q21.3':18,'Q21.4':36,'Q21.5':13}
    for r in selected:
        cfg=inputs(r)
        track=Passage(r,cfg['barriers'],SHAPE)
        assert exercise(cfg['barriers'],[160,370,0],SHAPE)['accepted']
        assert track.depth==(40 if r['clause']=='Q21.5' else 1)
        assert not supported(dict(r,seed=7))
    with pytest.raises(ValueError):
        inputs(next(r for r in rows if r['clause']=='Q21.8'))


@pytest.mark.parametrize('key,value',[('yaw',.1),('x',199.5),('width',1.3),('id',99)])
def test_reload_must_not_shift_or_substitute_walls(rows,key,value):
    row=next(r for r in rows if r['clause']=='Q21.4')
    entries=deepcopy(inputs(row)['barriers'])
    entries[0]['command'][key]=value
    with pytest.raises(ValueError):
        Passage(row,entries,SHAPE)


def test_back_axle_is_not_entry_or_exit(rows):
    for r in rows:
        if not supported(r) or r['clause']=='Q21.5':
            continue
        p=passage(r)
        for step in range(-40,41):
            tick(p,step*.05,y=.01)
        report=end(p,{'ld_entry':{'ms':100}})
        marks=report['marks']
        assert marks['entry']['ms']==250
        assert marks['axle_entry']['ms'] in (2000,2050)
        assert marks['exit']['ms']==1250
        assert marks['cleared']['ms']==3850
        assert marks['entry']['heading_error_rad']==pytest.approx(0.)
        assert marks['entry']['lateral_error_m']==pytest.approx(.01)
        assert marks['ld_entry']['front_to_entry_m']==pytest.approx(1.9-SHAPE['front'])
        assert report['transit']['count']==72
        assert report['left_lower']['lower_m']==.1 and report['right_lower']['lower_m']==.2
        assert report['post']['peak_speed']['ms']>marks['cleared']['ms']


def test_finite_opening_and_angled_pose(rows):
    assert not opening([(-1,1),(1,2),(1,3),(-1,2)],0,.9)
    assert opening([(0,.9),(1,1),(1,2),(0,2)],0,.9)
    p=passage(next(r for r in rows if r['clause']=='Q21.3' and r['params']['yaw_deg']==-30))
    tick(p,-1.6,3.)
    assert not p.marks.get('entry')
    p=passage(next(r for r in rows if r['clause']=='Q21.3' and r['params']['yaw_deg']==30))
    tick(p,-1.65,-.01,heading=-.05)
    assert p.marks['entry']['heading_error_rad']==pytest.approx(-.05)
    assert 'cleared' not in p.marks


def test_stop_confirmation_and_recovery(rows):
    p=passage(next(r for r in rows if r['clause']=='Q21.1'))
    tick(p,-4.,speed=0.)
    tick(p,-4.)
    for _ in range(20):
        tick(p,-3.95,speed=.05)
    assert not p.stops
    tick(p,-3.9,speed=.051)
    for _ in range(21):
        tick(p,-3.9,speed=0.)
    tick(p,-3.9,speed=.1)
    report=end(p)
    stop,=report['stops']
    assert stop['first']['ms']==1150 and stop['confirmed']['ms']==2150
    assert stop['resumed']['ms']==2200 and stop['first']['front_to_entry_m']>0
    assert report['transit'] is None and report['post'] is None
    assert 'cleared' not in report['marks']


def test_long_corridor_view_and_dispersion(rows):
    p=passage(next(r for r in rows if r['clause']=='Q21.5'))
    for i in range(-40,851):
        tick(p,.05*i,y=.02,speed=.8 if i%2 else 1.,steer=.3 if i%2 else -.3)
    r=end(p)
    assert r['no_end_in_view_ms']==list(range(7050,17000,50))
    assert r['whole']['mean_abs_lateral_m']==pytest.approx(.02)
    assert r['transit']['max_steer_step_deg']==pytest.approx(.6)
    assert r['transit']['speed_mps']['low']==.8 and r['transit']['speed_mps']['high']==1.
    assert r['marks']['cleared']['axle_from_entry_m']==pytest.approx(40.85)
    # 后轴在 45 m 之后，偏航时一侧墙端仍在视野纵向范围内。
    other=passage(next(r for r in rows if r['clause']=='Q21.5'))
    tick(other,5.01,heading=.02)
    assert not other.blind
    with pytest.raises(ValueError):
        end(p,{'ld_entry':{'ms':5}})
