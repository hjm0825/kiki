import gzip
import json
import pytest

from formal_native_inputs import frozen_car
from formal_scene import _source
from probes import formal_cutout_check as cutout


def cases():
    rows = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    return [r for r in rows if r['clause']=='Q22.22' and 'at_m' in r['params']]


@pytest.mark.parametrize('row',cases(),ids=lambda r:r['id'])
def test_cutout(row):
    ticks,marks = cutout.trace(row,frozen_car())
    assert marks['trigger']==25000
    if 'ahead_gap_m' not in row['params']:
        assert all(len(tick[1])==1 for tick in ticks.values())
        assert 'full' not in marks
        return
    start,end = (28900,30100) if row['params']['shift_length_m']==8 else (30350,32200)
    assert marks['touch']<start==marks['partial']<end==marks['full']<marks['out']
    assert ticks[start-50][-1]==0<ticks[start][-1]<ticks[start][-2]
    assert ticks[end][-1]==pytest.approx(ticks[end][-2])


def test_bad_occlusion(monkeypatch):
    row = next(r for r in cases() if 'ahead_gap_m' in r['params'])
    cfg = cutout.observation()
    monkeypatch.setattr(cutout,'observation',lambda:dict(cfg,occlusion=False))
    with pytest.raises(ValueError,match='射线'):
        cutout.trace(row,frozen_car())


def test_outside_range():
    row = next(r for r in cases() if 'ahead_gap_m' in r['params'])
    tick = cutout.trace(row,frozen_car())[0][0]
    ego,(near,far) = tick[:2]
    with pytest.raises(ValueError,match='前视范围'):
        cutout.rays(ego,near,dict(far,x=ego.x+25))
