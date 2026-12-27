import pytest

from probes.formal_context_check import verify
from probes.formal_lp_result_check import matched,validated


def test_slots():
    matched({1:(100,150),2:(200,250)},{100:None,200:None})
    with pytest.raises(ValueError):
        matched({1:(100,150),2:(200,250)},{100:None,250:None})


@pytest.mark.parametrize('change',[dict(ms=100),dict(target=.1),dict(brake=0),dict(sequence=3)])
def test_accepted(change):
    record = dict(at_ms=100,platform='protective',trajectory=dict(count=10,zero=True,received=150),
                  accepted=[dict(sequence=i,target=0,brake=1,ms=i*50) for i in (3,4)])
    validated([record])
    record['accepted'][1].update(change)
    with pytest.raises(ValueError):
        validated([record])


@pytest.mark.parametrize('mode',['navigation','disabled','suspended'])
def test_gate(mode):
    rows = []
    for t in range(0,601,50):
        closed = mode=='disabled' and t>=200
        gap = mode!='navigation' and 400<=t<500
        allowed = not closed and not (mode=='suspended' and 200<=t<500)
        rows.append(dict(ms=t,closed=closed,cleared=gap,brake=int(not allowed),throttle=int(allowed),
                         reason='tracking' if allowed else 'stale_trajectory' if gap and not closed else 'no_task_lease'))
    verify(mode,rows)
    rows[8]['cleared'] = not rows[8]['cleared']
    with pytest.raises(ValueError):
        verify(mode,rows)
