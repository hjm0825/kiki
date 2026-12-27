from math import pi

import numpy as np
import pytest

from adapter.adapter_core import Pose2D
from formal_bend import Arc
from formal_bend_sight import clear,faces,reference


def test_finite_arc_and_near_face():
    turn = Arc(Pose2D(0,0,0),1,4,2)
    origin = np.array([0.,0.])
    targets = np.array([[0,1],[0,2],[0,-2],[-1,3],[2,-1]],dtype=float)
    assert list(clear(origin,targets,tuple(faces([turn]))))==[True,False,False,True,False]
    with pytest.raises(ValueError):
        clear(origin,np.array([origin]),tuple(faces([turn])))


@pytest.mark.parametrize('sign',[1,-1])
def test_visibility_precedes_joint_but_not_range(sign):
    a = Arc(Pose2D(0,0,0),sign,4,1.6)
    b = Arc(a.pose(pi/2),-sign,4,1.6)
    data = reference([a,b])
    assert data['first_all_occluded']['in_view']>0
    assert data['first_all_occluded']['frame']==0
    assert sorted(v['frame'] for v in data['first_visible'].values())==[8,23]
