import pytest
from probes.formal_wait_branch_check import verify


def sequence():
    return [f'{m} {v}' for m,last in enumerate(['-','pause1','traffic_wait','pause1']) for v in
            ('1 0 0 0 obstacle_stop','100 99 10 0 obstacle_stop','101 100 10 0 obstacle_stop',
             '50000 49999 5000 0 obstacle_stop','50001 -1 -1 1 obstacle_stop','0 -1 -1 0 '+last)]


def test_branch():
    assert len(verify(sequence()))==24


@pytest.mark.parametrize('i,val',[(1,'100 99 9 0 obstacle_stop'),(3,'50000 -1 -1 1 obstacle_stop'),
    (6,'1 0 0 0 pause1'),(17,'0 -1 -1 0 -'),(23,'0 -1 -1 0 traffic_wait')])
def test_bad(i,val):
    lines = sequence()
    lines[i]=val
    with pytest.raises(ValueError):
        verify(lines)
