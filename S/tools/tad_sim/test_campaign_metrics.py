import pytest
from campaign_metrics import metrics


def trajectory():
    return [dict(sim_ms=i*50,task_start_ms=100,x=i*.1,y=0,speed=2,yaw_rate=i/100,
                 collision=False,clearance=abs(i-20)*.1+.25,acceleration=i*.05,
                 waiting=i<4,avoidance=dict(region='弯道',effective_side='left' if i<20 else
                    'right' if i<70 else 'center',completed=i==99,reference_m=9),
                 cycles=dict(planning=dict(ms=i+1,timeout=i>97)),
                 resources=dict(cpu_pct=i,rss_mib=500-i)) for i in range(100)]


def test_values():
    values=metrics(trajectory())
    for key,v,t in [('clearance',.25,1000),('lat_acc',1.98,4950),('switches',1,1000),
                    ('planning.p95',95,4700),('planning.p99',99,4900),('planning.timeout',2,4900),
                    ('duration',4.85,4950),('mean_speed',2,4950),('wait',.1,4950),
                    ('detour',.9,4950),('cpu_pct',99,4950),('rss_mib',500,0)]:
        assert values[key]['value']==pytest.approx(v) and values[key]['ms']==t
    assert values['jerk']['value']==pytest.approx(1)
    assert len({v['dimension'] for v in values.values()})==6
    assert all(v['unit'] and v['method'] for v in values.values())


def test_missing():
    rows=trajectory()
    del rows[7]['cycles']['planning']['ms']
    del rows[8]['resources']['rss_mib']
    del rows[9]['clearance']
    values=metrics(rows)
    for k in ('planning.p95','rss_mib','clearance','control.mean','response'):
        assert values[k]['value'] is None and values[k]['reason']
    assert values['planning.timeout']['value']==2
    del rows[20]
    assert '不连续' in metrics(rows)['switches']['reason']


def test_stop_feedback_is_not_a_control_cycle():
    from campaign_metrics import attach_cycles
    manifest=dict(version=dict(id='P1'),control=dict(id='C1'))
    planning=dict(name='P1',ec=0,elapsedTime=31)
    control=dict(name='C1',ec=0,elapsedTime=4)
    def run(first,last):
        frames=[dict(f,sdk_ms=f['sim_ms']) for f in trajectory()[:3]]
        samples=[dict(sim_ms=t,value=dict(packet=dict(ec=code,stepMessage=dict(timestamp=t),moduleStatus=rows)))
                 for t,code,rows in [(0,0,first),(50,0,[planning,control]),(100,900,last)]]
        attach_cycles(frames,samples,manifest)
        return metrics(frames)
    last=[dict(planning,ec=1,elapsedTime=73),dict(planning,feedback='结束回执',elapsedTime=0)]
    result=run([planning,control],last)
    assert result['planning.p99']['value']==73 and result['planning.p99']['ms']==100
    assert result['control.mean']['value']==4 and result['control.mean']['samples']==2
    assert result['planning.timeout']['value'] is None
    assert run([planning],last)['control.mean']['value'] is None
    assert run([planning,control],[planning])['control.mean']['value'] is None
    assert run([planning,control],last+[planning])['planning.max']['value'] is None
