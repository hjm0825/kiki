"""对照保存的实际进程时钟证据。禁止把额外观察解释为原始实收。"""
from copy import deepcopy
import pytest

from review_index import HERE, read
from wait_terminal_probe import E, W, EXECUTOR
from wait_space_4259 import split, verify


def compare(row):
    t0, t1 = row['t0'], row['t1']
    assert row['merge_into_original'] is False
    assert row['unrelated_callbacks_during']==0
    assert row['unrelated_after']==[['guard',1],['sub',7],['task',1]]
    assert t0[0]<=t0[2]<=row['probe_start'][0]<t1[0]<=t1[2] and t0[1]<t1[1]
    assert row['extra_work_ns']==t1[0]-row['probe_start'][0]
    points=sorted(row['observations'],key=lambda x:x['sequence'])
    assert [r['sequence'] for r in points]==list(range(1,len(points)+1))
    assert [r['topic'] for r in points if r['origin']=='t1']==row['observed']
    for r in points:
        assert r['actual_source_ns']<=r['received_ns']<=r['take_ns']
        assert (r['origin']=='t0')==(r['take_ns']<t0[1])==(r['wire_mono_ns']<t0[0])
        assert (r['origin']=='later')==(r['take_ns']>t1[1])==(r['wire_mono_ns']>t1[2])
    a,b=row['original'],row['comparison']
    for view,origins in ((a,{'t0'}),(b,{'t0','t1'})):
        assert view['callbacks']==[sum(r['topic']==k and r['origin'] in origins for r in points)
                                   for k in (E,W)]
    mode=row['mode']
    if mode in ('busy','split','after_end_W'):
        assert a['align'] is False and b['align'] and b['callbacks']==[2,2]
        w,=[r for r in points if r['topic']==W and r['slot']==2]
        assert w['origin']=='t1'
        if mode=='after_end_W':
            assert w['actual_source_ns']>t0[1]
        else:
            assert all(r['received_ns']<t0[1] for r in points)
    elif mode=='two':
        assert not b['align'] and b['callbacks']==[2,2] and b['logged']==3
    elif mode=='adjacent':
        assert [r['slot'] for r in points if r['origin']=='t1']==[3,2] and not b['align']
    elif mode=='after_selection':
        assert not row['observed'] and a['outside']==1 and b['unread']==3
    else:
        assert mode=='early' and a['align'] and not row['observed']
    return mode,a,b


def test_only_observation():
    projections=[]
    for n in (1,2):
        trial=read(HERE/f'stopped4259/observe-{n}.json')
        assert trial['synthetic'] and not trial['committed'] and trial['comparison_only']
        assert trial['executor']==EXECUTOR and trial['rmw']=='rmw_fastrtps_cpp'
        rows=trial['cases']
        assert {r['mode'] for r in rows}=={'early','busy','split','after_end_W','two','adjacent','after_selection'}
        projections.append([compare(row) for row in rows])
    assert projections[0]==projections[1]


@pytest.mark.parametrize('key', ['merge','source','order','cut','side'])
def test_changed_comparison(key):
    raw=read(HERE/'stopped4259/observe-1.json')
    item=next(r for r in raw['cases'] if r['mode']=='after_end_W')
    if key=='merge':
        item['merge_into_original']=True
    if key=='source':
        item['observations'][-1]['actual_source_ns']=item['t0'][1]-1
    if key=='order':
        item['observations'][-1]['sequence']=1
    if key=='cut':
        item['t0']=item['t1']
    if key=='side':
        item['unrelated_callbacks_during']=1
    with pytest.raises(AssertionError):
        compare(item)


def test_space_separate_and_preserve_high_water():
    actual=read(HERE/'stopped4259/space.json')
    verify(actual)
    changed=deepcopy(actual)
    changed['raw_in_copies']['reports']+=512
    with pytest.raises(ValueError):
        verify(changed)
    raw=dict(original=2,diagnostic=4,retest=0,copies=8,reports=1,monitoring=2)
    moved,conservative=split(raw,3,dict(raw,copies=7,original=4))
    assert moved['copies']==5 and moved['diagnostic']==7 and sum(moved.values())==sum(raw.values())
    assert conservative['copies']==7 and conservative['original']==4
    with pytest.raises(ValueError):
        split(raw,9,raw)
