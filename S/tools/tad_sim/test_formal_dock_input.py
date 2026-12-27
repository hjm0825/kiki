import gzip
import json

import pytest

from adapter.adapter_core import Pose2D
from formal_dock_input import DockInput
from formal_scene import _source


@pytest.fixture(scope='module')
def rows():
    return [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if r['category']=='S06']


def test_both_sides_use_actual_distance(rows):
    for r in rows:
        if r['clause']!='Q24.3':
            continue
        unit = DockInput(r)
        sign = 1 if unit.side=='左' else -1
        assert (unit.slab[-1][1]-unit.edge[0][1])==sign
        s = unit.step(0,Pose2D(190.,370.-.02*sign,0.))
        assert s['input_m']==s['measured_m']==pytest.approx(unit.nominal+.02)
        assert s['source']=='S轮廓复算' and unit.side+'侧' in s['faces']
        with pytest.raises(ValueError):
            unit.step(50,Pose2D(190.,370.+(unit.nominal+.01)*sign,0.))


def test_float_threshold_and_endpoint(rows):
    exact = [r for r in rows if r['clause']=='Q24.2']
    assert len(exact)==12
    for r in exact:
        unit = DockInput(r)
        s = unit.step(0,Pose2D(195.,369.99,0.))
        assert s['input_m']==r['params']['clearance_m']
        assert s['expected_mps']==r['params']['expected_dock_limit_mps']
        assert s['measured_m']==pytest.approx(unit.nominal+.01)
        with pytest.raises(ValueError):
            unit.step(100,Pose2D(195.,370.,0.))
        before = DockInput(r).step(0,Pose2D(170.,370.,0.))
        assert before['input_m']==before['measured_m']>unit.nominal and not before['parallel']


def test_outside_frozen_scope(rows):
    for r in rows:
        if r['clause'] not in ('Q24.2','Q24.3'):
            with pytest.raises(ValueError):
                DockInput(r)
        else:
            with pytest.raises(ValueError):
                DockInput(dict(r,seed=56))
