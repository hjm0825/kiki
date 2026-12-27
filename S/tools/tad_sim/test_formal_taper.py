"""Q21.8 断面、实体、墙端与场景接收分别检查。"""
from copy import deepcopy
import gzip
import json
import math

import pytest
import yaml

from adapter.adapter_core import Pose2D
from adapter.editable_world import ego_box
from first_trace import T100
from formal_scene import _source
from formal_taper import ORIGIN, candidate, matches, profile, stations, verify, width
from probes.formal_placement import exercise
from probes.formal_taper_check import reference


@pytest.fixture(scope='module')
def rows():
    records = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    pick = [r for r in records if matches(r)]
    assert len(pick)==50 and all(r['clause']=='Q21.8' for r in pick)
    return {(min(r['params']['widths_m']),r['params']['transition_m'],r['cases'][0]):r for r in pick}


@pytest.mark.parametrize('d',[0,2,5,10,20])
def test_mirror_profiles_and_joint(d,rows):
    for w in (1.6,1.8,2.,2.2,2.4):
        p,q = [profile(rows[w,d,c]) for c in ('S03-05','S03-06')]
        assert len(p)==len(q)==(3 if d else 2)
        assert p[0][1]==60-d/2 and p[-1][0]==60+d/2
        assert width(p,39.999)==width(q,80.001)==6
        assert width(p,60)==width(q,60)==(pytest.approx((3+w)/2) if d else w)
        for k in (40,50,56.423,59.9999,60.0001,65,80):
            assert width(p,k)==pytest.approx(width(q,120-k))
        if not d:
            assert width(p,60+1.e-9)==3 and width(q,60+1.e-9)==w


def test_cover_does_not_certify_placement(rows):
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    for (w,d,c),row in rows.items():
        entries = candidate(row)
        result = verify(row,entries)
        assert result['area_by_side_m2']==pytest.approx(120-10*(w+3))
        assert result['max_intrusion_m']<1.e-8
        assert (max(result['overhang_m'])>1.e-6)==bool(d)
        pose = reference(row,shape)
        assert pose['whole_front_out'] and not pose['whole_out']
        proof = exercise(entries,[ORIGIN[0]+10,ORIGIN[1],0.],shape)
        assert not proof['accepted'] and proof['ms']==0
        assert [e['command']['id'] for e in proof['errors']]==([2,5] if d else [2,4])
        assert all('冲突' in e['error'] and e['effective_ms'] is None for e in proof['errors'])


@pytest.mark.parametrize('key,delta',[('width',-1.e-5),('width',1.e-5),('x',-.001),
                                       ('length',-.001),('yaw',.0001),('y',.001),('id',5)])
def test_no_approximate_ramp_or_patched_gap(key,delta,rows):
    row = rows[1.6,2,'S03-06']
    items = candidate(row)
    items[1]['command'][key] += delta
    with pytest.raises(ValueError):
        verify(row,items)


def test_zero_step_has_two_real_endpoints(rows):
    row = rows[2.,0,'S03-05']
    entries = candidate(row)
    entries[0]['command']['length']-=.00001
    with pytest.raises(ValueError):
        verify(row,entries)
    bad = deepcopy(row)
    bad['params']['preset_narrow']=True
    assert not matches(bad)
    with pytest.raises(ValueError):
        candidate(bad)


def test_front_and_rear_are_separate_under_rotation(rows):
    row = rows[2.,20,'S03-05']
    shape = dict(front=2.,rear=1.,left=.75,right=.6)
    poly = ego_box(Pose2D(51.1,0.,math.pi/6),shape)
    value = stations(row,poly)
    assert value['narrow_m']==[40.,50.] and value['whole_front_out']
    assert value['first_tail_m']>50>value['last_tail_m'] and not value['whole_tail_out']
    poly = ego_box(Pose2D(51.,0.,0.),shape)
    assert not stations(row,poly)['whole_out']
    poly = ego_box(Pose2D(51.001,0.,0.),shape)
    assert stations(row,poly)['whole_out']
