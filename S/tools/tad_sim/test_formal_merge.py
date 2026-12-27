"""横移用纵向速度参数化，整车首次压线单独测量。"""
import gzip
import json
import math

import pytest
import yaml

from first_trace import T100
from formal_merge import Merge, offset
from formal_scene import _source
from probes.formal_merge_check import verify

CAR = yaml.safe_load(T100.read_bytes())


@pytest.fixture(scope='module')
def rows():
    return [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if r['clause']=='Q22.22']


@pytest.mark.parametrize('i',[0,12,24,28,32,33,36,37])
def test_shift(rows,i):
    p = rows[i]['params']
    sign = 1 if p['side']=='左' else -1
    length = p.get('shift_length_m',8)
    y0 = 0 if 'at_m' in p else sign*3
    y1 = y0+(sign if 'at_m' in p else -sign)*p['shift_m']
    assert offset(p,0)==(y0,0)
    y,slope = offset(p,length/2)
    assert y==pytest.approx((y0+y1)/2)
    assert slope==pytest.approx((y1-y0)*math.pi/(2*length))
    assert offset(p,length)==(y1,0)
    if 'out_back_m' in p:
        assert offset(p,2*length)==(y0,0)
    result = verify(rows[i],CAR)
    if p['shift_m']==3:
        assert result['events']['touch']['ms']>result['trigger_ms']
    else:
        assert 'touch' not in result['events']


def test_not_triggered_by_clock(rows):
    from types import SimpleNamespace
    model = Merge(rows[0]['params'],CAR)
    for ms in range(0,30001,50):
        obj, = model.step(ms,SimpleNamespace(x=10,y=0,yaw=0))
        assert obj['y']==3
    assert model.start is None
