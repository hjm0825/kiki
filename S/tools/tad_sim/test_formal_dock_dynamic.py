"""双侧月台不能复用单侧投影。异常不能冒充远距。"""
import math

import pytest
import yaml

from adapter.adapter_core import Pose2D
from first_trace import T100
from formal_dock import line
from formal_dock_dynamic import dynamic, measure, path, reading

SHAPE = yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.mark.parametrize('side',['左','右'])
@pytest.mark.parametrize('pattern',['逐渐靠近','逐渐远离','先靠近再远离'])
def test_variable_distance(side,pattern):
    summary = dynamic(dict(side=side,profile=pattern),SHAPE)
    assert 0<summary['minimum']['distance_m']<.05
    assert any(e['stop'] for e in summary['events'])
    if pattern=='先靠近再远离':
        assert summary['events'][-1]['limit_mps'] is None
        assert summary['minimum']['ms']<12500
        pose = dict(path(pattern,side))[10900]
        with pytest.raises(ValueError,match='越过'):
            measure(pose,SHAPE,side,line(side,1.2,SHAPE),'全方向')


@pytest.mark.parametrize('side,other',[('左','右'),('右','左')])
def test_direction(side,other):
    pose = Pose2D(195.,370.,0.)
    args = pose,SHAPE,side,line(side,.2,SHAPE)
    actual = measure(*args,'全方向')
    assert actual['sample']['limit_mps']==.1
    assert actual['sample']==measure(*args,'仅'+side+'侧')['sample']
    assert measure(*args,'仅'+other+'侧')['sample']==dict(status='方向排除')


@pytest.mark.parametrize('value',[None,math.inf,math.nan,-.001])
def test_no_fallback(value):
    for sample in [reading(value),reading(1.2,fresh=False),reading(1.2,available=False)]:
        assert 'limit_mps' not in sample and sample['status']!='有效'
    assert reading(1.2)['limit_mps'] is None
