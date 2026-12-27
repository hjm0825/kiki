"""仅从历史窗口或模拟整机计数核验排程等待，无实际写盘探测。"""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from writer_timing import reference,delays
from probes import representative_server as server


def test_historical_pressure_bounds():
    cases=[reference(n) for n in ('s-q11-81bs8nwi','s-q11-f5avs3yy')]
    assert {v['budget_used_ns'] for v in cases}=={35983221814052}
    windows=[w for case in cases for w in case['windows']]
    assert len(windows)==6 and sum(w['ok'] for w in windows)==2
    assert min(w['full_15s_ms'][0] for w in windows if not w['ok'])>200
    assert max(w['full_15s_ms'][1] for w in windows if w['ok'])<12


@pytest.mark.parametrize('mode',['quiet','limit','unavailable'])
def test_wait_proof_and_tampering(monkeypatch,mode):
    clock=[0]
    monkeypatch.setattr(server,'time',SimpleNamespace(monotonic=lambda:clock[0],
        sleep=lambda d:clock.__setitem__(0,clock[0]+d)))
    monkeypatch.setattr(server,'dirty_bytes',lambda:int(clock[0]*(90<<20)))
    def io():
        if mode=='unavailable' and clock[0]>=181:
            return None
        return (1,int((min(clock[0],180) if mode=='quiet' else clock[0])*32000))
    monkeypatch.setattr(server,'host_io',io)
    stop,proof=server.settle_io(lambda:None,None,first_car=True)
    assert not stop
    events=[dict(event='写盘超限待复核',scheduling=proof),
            dict(event='写盘原地复核',before_rounds=proof),
            dict(event='发车写盘检查',scheduling=proof)]
    reports=delays(events)
    assert len(reports)==3 and reports[0]['sleep_s']=={'quiet':14,'limit':120,'unavailable':1}[mode]
    for k,v in [('begin_ns',179_999_999_999),('sleep_ns',120_000_000_001),
                ('full_us',200000),('samples',[]),('end','已通过')]:
        altered=deepcopy(proof)
        altered['pressure_wait'][k]=v
        with pytest.raises(ValueError):
            delays([dict(event='发车写盘检查',scheduling=altered)])


@pytest.mark.parametrize('source,offset,peak',[
    ('s-q11-u885bc7t',56.499226313,409.613),
    ('s-q11-oepipp_2',21.122502738,419.22),
])
def test_first_possible_window_and_later_counterexample(source,offset,peak):
    from writer_timing import replay_quiet,read,HERE
    report=replay_quiet(source)
    probe=read(HERE/f'io-{source}-4167-probe.json')
    samples=[]
    for row in probe['rows']:
        if row[0]<report['first_ns']:
            continue
        samples.append([row[0]-report['first_ns'],row[1],row[5]])
        proof=server.quiet_window(samples)
        if proof:break
    assert (row[0]-report['admission_ns'])/1e9==report['first']['at_s']==offset
    assert proof['full_us']==report['first']['full_us']<=50000
    assert report['first']['following_us']<50000<500000<report['worst_after']['following_us']
    assert report['actual_s']>=300 and report['peak_ms']==peak
    event=dict(event='发车写盘检查',scheduling=dict(quiet_window=proof,waited_ms=round(samples[-1][0]/1e6)))
    assert delays([event])[0]['end']=='提前检查'


@pytest.mark.parametrize('bad',['start','elapsed','full','dirty','bursts','rows','time','later','both'])
def test_early_record_tampering(bad):
    rows=[[i*10**9,0,min(i,13)*(40<<20)] for i in range(16)]
    proof=server.quiet_window(rows)
    timing=dict(quiet_window=proof,waited_ms=15000)
    if bad=='start':proof['start']+=1
    if bad=='elapsed':timing['waited_ms']=14999-1
    if bad=='full':proof['full_us']+=100
    if bad=='dirty':proof['dirty_bytes']+=1
    if bad=='bursts':proof['bursts']-=1
    if bad=='rows':rows[-1][1]=50001
    if bad=='time':rows[2][0]=0
    if bad=='later':
        rows.append([16*10**9,0,rows[-1][-1]])
        timing.update(quiet_window=server.quiet_window(rows),waited_ms=16000)
    if bad=='both':timing['pressure_wait']=None
    with pytest.raises(ValueError):
        delays([dict(event='发车写盘检查',scheduling=timing)])
