import pytest

from formal_recovery_reference import freshness,lease_reference,stops,switch


def test_lease_reset():
    rows = lease_reference()
    assert rows[1]['confirming'] and not rows[1]['valid'] and rows[2]['valid']
    assert rows[3]['closed'] and not rows[3]['valid']
    assert [r['reason'] for r in rows[4:7]]==['context_mismatch','context_mismatch','stale_on_arrival']
    assert not rows[-1]['received'] and rows[-1]['valid']
    assert [r['fresh'] for r in freshness()]==[True,False,False,False]


def test_two_stop_windows():
    frames = [dict(sim_ms=i*50,speed=-.05 if i<21 else .005) for i in range(42)]
    assert stops(frames)==dict(frames=42,plan_ms=[1000],strict_speed_only_ms=[2050])
    frames[20]['speed'] = .051
    assert stops(frames)['plan_ms']==[2050]
    with pytest.raises(ValueError,match='跳步'):
        stops(frames[:10]+frames[11:])


def test_formal_source_direction():
    assert [switch(x)['desired'] for x in (179.95,180,209.95,210)]==['室外','室内','室内','室外']
