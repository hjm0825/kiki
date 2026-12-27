from copy import deepcopy

import pytest

from formal_adjacent import detour,gaps,model,readback
from formal_native_inputs import frozen_car
from site_map import SiteMap


def vehicle():
    dims = frozen_car()['dimensions']
    return dict(x=190.,y=400.,yaw=0.,width=dims['width_m'],length=dims['length_m'])


def test_occupied():
    front = vehicle()
    width = front['width']
    assert max(gaps(front,None))>width
    assert max(gaps(front,dict(front,y=403.)))>width
    assert max(gaps(front,dict(front,y=402.5)))<width


@pytest.mark.parametrize('change',[dict(x=192.),dict(y=401.),dict(yaw=.1),dict(y=404.)])
def test_section(change):
    front = vehicle()
    with pytest.raises(ValueError):
        gaps(front,{**front,'y':402.5,**change})


def test_path():
    front = vehicle()
    car = deepcopy(frozen_car())
    assert detour(car,front)['lower_m']>.5
    car['equivalent_front_steer_limit_deg']=1.
    with pytest.raises(ValueError):
        detour(car,front)


def test_export(tmp_path):
    a,b = [SiteMap.publish(tmp_path,model(k)) for k in (False,True)]
    x,y = readback(a,False),readback(b,True)
    assert not x['issues'] and y['issues'] and x['xodr']==y['xodr']
    assert x['bundle']!=y['bundle'] and x['forward']!=y['forward']
    with pytest.raises(ValueError):
        readback(a,True)
