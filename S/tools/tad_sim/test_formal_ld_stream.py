import pytest
from probes.formal_ld_stream_check import inspect


def lines():
    seq=[]
    for ms in range(0,6550,50):
        age=ms-450 if 500<=ms<1500 else 0
        state=('static_obstacle_stop' if ms<1000 else 'perception_stale' if ms<1500 else 'no_target')
        flag=int(state!='perception_stale')
        seq.append(f'1000 {ms} {age} {int(ms<1500)} {flag} {flag} {state}')
    return seq


@pytest.mark.parametrize('index,change',[
    (10,'1000 500 0 0 1 1 no_target'),
    (19,'1000 950 500 1 0 0 perception_stale'),
    (20,'1000 1000 550 1 1 1 static_obstacle_stop'),
    (30,'1000 1500 1050 1 0 0 perception_stale'),
    (1,'1000 0 0 1 1 1 static_obstacle_stop')])
def test_input_age(index,change):
    data=lines()
    assert inspect(1000,data)['stale_frames']==10
    data[index]=change
    with pytest.raises(ValueError):
        inspect(1000,data)
