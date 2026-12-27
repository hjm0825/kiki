import math
import pytest
from probes.formal_opposite_check import coordinates,paired,roads,REVERSE,ROAD
from site_map import SiteMap


def test_directions(tmp_path):
    site = SiteMap.publish(tmp_path,paired())
    refs = roads(site)
    reverse = [(0.,2.),(2.,2.),(2.,4.),(0.,4.)]
    assert coordinates(reverse,refs[REVERSE])==pytest.approx((198.,200.,-1.,1.))
    with pytest.raises(ValueError):
        coordinates(reverse,refs[ROAD])
    assert refs[REVERSE]['linked']==[] and refs[ROAD]['issues']


@pytest.mark.parametrize('x,y',[(-.01,3.),(200.01,3.),(40.,1.49),(40.,4.51)])
def test_outside(x,y):
    with pytest.raises(ValueError):
        coordinates([(x,y),(40.,2.),(41.,2.),(41.,3.)],dict(start=[350.,403.],heading=math.pi))
