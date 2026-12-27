import pytest
import yaml
from first_trace import T100
from formal_branch_reference import bypass,options,timer
from probes.formal_branch_reference_check import clock


def test_fork_entry():
    entry = dict(front_to_fork_m=.01,rear_to_fork_m=1.78,remaining_reference_m=dict(B=101,C=141))
    p = dict(route_b='禁止',route_c='可用')
    assert options(p,entry)==dict(blocked=['A'],prohibited=['B'],remaining_m=dict(C=141),
                                  authorization=None,submitted=None)
    with pytest.raises(ValueError,match='分岔'):
        options(p,dict(entry,front_to_fork_m=0))


def test_shape_changes_invalidate_margin():
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    assert 0<bypass(shape,True)['road_lower_m']<.1
    with pytest.raises(ValueError,match='余量'):
        bypass(dict(shape,front=2),True)


@pytest.mark.parametrize('reason',['仿真暂停','导航暂停','Traffic 等待','前车正常排队'])
def test_no_time_from_business_wait(reason):
    assert not clock(dict(wait_reason=reason,freeze_clock=reason=='仿真暂停'))['reference']['due']


def test_recheck_and_freeze():
    rows = [(t,True,True) for t in range(0,10000,50)]
    assert not timer(rows+[(9950,True,True)]*100)['due']
    assert timer(rows+[(10000,True,True)])['due']
    assert not timer(rows+[(10000,False,True),(10050,True,True)])['due']
    with pytest.raises(ValueError,match='非连续'):
        timer(rows+[(10050,True,True)])
