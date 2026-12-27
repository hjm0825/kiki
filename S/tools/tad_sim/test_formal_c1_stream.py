import pytest
from probes.formal_c1_stream_check import verify


def sample(channel='feedback'):
    return dict(channel=channel,first_ms=500,end_ms=5500,observed_until_ms=6500,frames=131,
                changes=[dict(ms=t,reason=r,brake=1.,throttle=0.) for t,r in
                         [(0,'trajectory_stop'),(1000,'stage_arrived')]],
                events=[dict(ms=1000,code=2,withheld=True)])


@pytest.mark.parametrize('mode',['duplicate','late','lost','unmasked','cut'])
def test_feedback(mode):
    data=sample()
    verify(data,True)
    if mode=='duplicate':
        data['events']*=2
    elif mode=='late':
        data['events'][0]['ms']=5500
    elif mode=='lost':
        data['events'].clear()
    elif mode=='cut':
        data['frames']-=1
    else:
        data['events'][0]['withheld']=False
    with pytest.raises(ValueError):
        verify(data,True)


@pytest.mark.parametrize('channel',['odom','trajectory'])
def test_age(channel):
    data=sample(channel)
    data['events']=[]
    data['changes']=[dict(ms=t,reason=r,brake=int(t==1000),throttle=0.) for t,r in
                     [(0,'tracking'),(1000,'stale_state' if channel=='odom' else 'stale_trajectory'),
                      (5500,'tracking')]]
    verify(data)
    data['changes'][1]['ms']=950
    with pytest.raises(ValueError):
        verify(data)
