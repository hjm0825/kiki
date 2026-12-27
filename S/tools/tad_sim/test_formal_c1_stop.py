import pytest
from probes.formal_c1_stop_check import verify


def samples():
    return [dict(ms=t,reason='tracking',target=1,throttle=.15,brake=0) for t in range(0,850,50)]


def stop(row,why):
    row.update(reason=why,target=0,throttle=0,brake=1)


def test_short_gap():
    data = samples()
    verify(data,'missing',100)
    with pytest.raises(ValueError):
        verify(data,'zero',100)


@pytest.mark.parametrize('invalid',[dict(reason='trajectory_stop'),dict(brake=.99),dict(throttle=.1),dict(target=.01),dict(ms=450)])
def test_stop(invalid):
    data = samples()
    for row in data[10:12]:
        stop(row,'planner_stop')
    verify(data,'estop',100)
    data[10].update(invalid)
    with pytest.raises(ValueError):
        verify(data,'estop',100)


def test_fault_persists():
    data = samples()
    for row in data[10:]:
        stop(row,'unsupported task command')
    verify(data,'unsupported',100)
    data[-1] = samples()[-1]
    with pytest.raises(ValueError):
        verify(data,'unsupported',100)
