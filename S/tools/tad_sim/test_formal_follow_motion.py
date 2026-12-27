import pytest

from formal_follow_motion import describe,motion


def series():
    return [dict(ms=t,ego=float(1000<=t<3000 or 4050<=t<89000),front=1.,gap=5.,
                 closing=0.,accel=3. if t==1000 else 0.,gap_minus_threshold=3.,
                 accepted=True,plan_status='waiting',plan=None,target=None)
            for t in range(0,90001,50)]


def test_stop_and_window():
    data = motion(series(),500,1000)
    assert data['stops_after_start']==[dict(begin_ms=3000,confirmed_ms=4000,resumed_ms=4050),
                                       dict(begin_ms=89000,confirmed_ms=90000,resumed_ms=None)]
    assert data['jerk_abs']==dict(value=60.,ms=1050)
    assert data['windows']['moving_onward']['stats']['ego']['n']==1781
    assert data['windows']['dispatched']['stats']['target']==dict(n=0)
    assert data['windows']['whole']['within_reference']==0


def test_exclude_short_interruption_and_missing():
    rows = series()
    rows[80]['ego']=.05001
    rows[80]['target']=0.
    assert len(motion(rows,500,1000)['stops_after_start'])==1
    assert describe(rows,'target')['n']==1
    with pytest.raises(ValueError):
        motion(rows[:-1],500,1000)
    rows[55]['front']=0.
    with pytest.raises(ValueError):
        motion(rows,500,1000)
