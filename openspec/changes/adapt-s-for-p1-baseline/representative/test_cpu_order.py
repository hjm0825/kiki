"""只用内存反例检查旧复核起点与 CPU 取样时标对齐。"""
from copy import deepcopy
import pytest
from delivery4283.cpu_order import timing, EARLIEST_NS


def sample():
    rows=[dict(sim_ms=i*50,sdk_ms=i*50,monotonic_ns=n,resources={} if not i else dict(cpu_pct=float(v)))
          for i,(n,v) in enumerate([(12,0),(20,100),(32,100.1),(50,102),(60,60)])]
    cpu=dict(samples=4,value=102.,ms=150,unit='%',verdict='失败')
    clock=dict(start_ns=1,start_wall_ns=100,read_ns=2*EARLIEST_NS,read_wall_ns=2*EARLIEST_NS+99)
    return rows,cpu,clock,[[15,114],[55,154],[EARLIEST_NS+1,EARLIEST_NS+100]],100


def test_strict_limit_and_bracket():
    data=timing(*sample())
    assert data['first']['ms']==100 and data['first']['following_ns']==50
    assert data['first']['before_observed_gate'] is True
    assert data['peak']['ms']==150 and data['peak']['before_observed_gate'] is False


def test_missing_successor_is_unknown():
    rows,cpu,clock,pressure,limit=sample()
    rows.pop()
    cpu['samples']-=1
    proof=timing(rows,cpu,clock,pressure,limit)
    assert proof['peak']['before_observed_gate'] is None
    assert timing(rows,cpu,clock,[[10,109],[49,148]],limit)['first']['before_observed_gate'] is None


@pytest.mark.parametrize('fault',['sdk','skip','resource','reverse','count','peak','verdict','pressure','metric'])
def test_clock_or_measurement_mismatch(fault):
    rows,cpu,clock,pressure,limit=deepcopy(sample())
    if fault=='sdk':rows[1]['sdk_ms']+=50
    if fault=='skip':rows.pop(2)
    if fault=='resource':rows[0]['resources']={'cpu_pct':0}
    if fault=='reverse':rows[2]['monotonic_ns']=19
    if fault=='count':cpu['samples']+=1
    if fault=='peak':cpu['ms']=100
    if fault=='verdict':cpu['verdict']='通过'
    if fault=='pressure':pressure[1][1]=114
    if fault=='metric':rows[2]['resources']['cpu_pct']=float('nan')
    with pytest.raises(ValueError):
        timing(rows,cpu,clock,pressure,limit)


def test_wall_and_monotonic_both_required():
    rows,cpu,clock,pressure,limit=sample()
    pressure[1][1]=EARLIEST_NS+100
    pressure[2][1]+=1
    assert timing(rows,cpu,clock,pressure,limit)['first']['before_observed_gate'] is False
