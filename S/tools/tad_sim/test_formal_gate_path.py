import math

import pytest

from formal_door import inputs
from formal_gate_path import poses,segments,solve
from formal_gate_section import cover,section
from formal_native_inputs import frozen_car
from probes.formal_gate_support_check import extent,verify
from test_formal_s03_scene import rows


def test_inner_extremum():
    assert extent(2.,0.,-.7,.7)[1]==2.
    assert extent(0.,-3.,2.,1.)[0]==-3.


def test_path_invalid():
    for path in [[(79.,0.)],[(.1,.5)],[(-1.,0.)]]:
        with pytest.raises(ValueError):
            list(poses(path,2.57))


@pytest.mark.parametrize('offset,yaw',[(1.5,45),(-1.5,-45),(1.5,-45),(-1.5,45)])
def test_turn_cut(rows,offset,yaw):
    car = frozen_car()
    q = car['envelope_m']
    body = (q['front']+q['rear'])/2,(q['left']+q['right'])/2
    def pick(d):
        return next(r for r in rows if r['clause']=='Q21.4' and r['params']['offset_m']==d
                    and r['params']['yaw_deg']==yaw)
    r = pick(offset)
    proof = section(r,q)
    assert proof and proof['minimum_proof_margin_m']>0 and set(proof['excluded_cells'])=={'road','left','right'}
    # 邻近可行条件，重新生成其两侧墙，不能复用待排除条件的外延尺寸。
    other = math.copysign(1.,offset)
    walls = []
    for k,v in zip((1,-1),inputs(pick(other))['barriers'],strict=True):
        w = v['command']['width']/2
        walls.append((str(k),k*(.9+w),w))
    assert cover(proof['section_m'],other,math.radians(yaw),body,walls) is None
    assert cover(proof['section_m'],offset,math.radians(yaw),body,walls,limit=1) is None


@pytest.mark.parametrize('clause',['Q21.1','Q21.5'])
def test_width(rows,clause):
    car = frozen_car()
    for width in (1.4,1.5):
        row = next(r for r in rows if r['clause']==clause and r['params']['width_m']==width)
        result = solve(row,car)
        if width==1.4:
            assert result['status']=='截面不足' and .026<result['shortfall_m']<.027
            with pytest.raises(ValueError):
                verify(row,car,[(80.,0.)])
        else:
            assert verify(row,car,result['segments'])['support_lower_m']>.03


def test_turn_limits(rows):
    row = next(r for r in rows if r['clause']=='Q21.3' and r['params']['yaw_deg']==45)
    car = frozen_car()
    result = solve(row,car)
    checked = verify(row,car,result['segments'])
    assert 0<checked['max_steer_deg']<=25
    with pytest.raises(ValueError):
        verify(row,car,[(80.,0.)])
    with pytest.raises(ValueError):
        verify(row,car,segments(0.,.6,1.,1.,1.,0.))
