import math

import pytest

from formal_bend import arcs
from formal_bend_limit import forward_limit
from formal_bend_offset import course,solve
from formal_native_inputs import frozen_car
from probes.formal_bend_limit_check import check_course
from test_formal_s03_scene import rows


@pytest.mark.parametrize('radius',[4,6,8,10,15,20])
def test_limit(radius):
    shape = frozen_car()['envelope_m']
    result = forward_limit(radius,1.6,shape)
    if radius<=8:
        assert result['required_m']>result['upper_m']>0 and min(result['diagonal_excess_m2'])>0
    else:
        assert result is None
    for w in (1.8,2.,2.2,2.4):
        assert forward_limit(radius,w,shape) is None


@pytest.mark.parametrize('sign',[-1,1])
def test_spiral(rows,sign):
    r = next(r for r in rows if r['clause']=='Q21.7' and r['params']['radius_m']==4 and
             r['params']['width_m']==1.8 and r['params']['turns_deg'][0]==sign*90)
    assert len(arcs(r))==2
    result = solve(r,frozen_car())
    path = course(4.,result['offset_m'],sign,result['ramp_m'])
    assert path.L>0 and min(min(pair) for pair in result['lower_m'])>0 and check_course(path)<1e-7
    p = path.pose(path.half)
    assert math.dist((p.x,p.y),(4.,4.*sign))<1e-10
    for at in [path.arc,path.arc+path.L,path.half]:
        eps = 1.e-5
        a,b,c = [path.pose(at+x) for x in (-eps,0,eps)]
        assert abs((a.yaw+c.yaw-2*b.yaw)/eps)<1e-4
        assert math.dist(((c.x-a.x)/2/eps,(c.y-a.y)/2/eps),(math.cos(b.yaw),math.sin(b.yaw)))<1e-6


def test_no_negative_middle_or_unverified_turn():
    assert course(4.,0.,1,2.) is None
    with pytest.raises(ValueError):
        course(4.,.1,1,4.)
