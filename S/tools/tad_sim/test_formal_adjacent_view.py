import gzip
import json
import pytest

from probes.formal_adjacent_view_check import coverage,window
from formal_native_inputs import frozen_car
from formal_scene import _source


@pytest.mark.parametrize('x,w,v',[(-6.,2.,0.),(-5.,2.,1.),(-4.,2.,2.),(24.,2.,2.),(25.,2.,1.),(26.,2.,0.)])
def test_range(x,w,v):
    assert coverage(x,w)==v


@pytest.mark.parametrize('gap',[20,23])
def test_occlusion(gap):
    rows = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    row, = [r for r in rows if r['clause']=='Q22.20' and r['params']['head_gap_m']==gap
            and r['params']['oncoming_mps']==1.]
    ticks,marks = window(row,frozen_car())
    assert marks['detected']==marks['in_range']==0 and marks['full']>0
    assert ticks[0][-1]<ticks[0][-2]
    if gap==20:
        assert ticks[0][-2]==pytest.approx(ticks[0][2]['length'])
    else:
        assert ticks[0][-2]==pytest.approx(.232,abs=1e-6)
