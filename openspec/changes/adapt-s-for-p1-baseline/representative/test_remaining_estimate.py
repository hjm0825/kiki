"""用相邻两个真实关闭点验证从预计到已登记的转换。测试不连接活动库。"""
from copy import deepcopy

import pytest

from remaining_estimate import (EVIDENCE,HERE,STATE,ReadLedger,classify,disk,estimate,read,source_directory)


def test_estimates_do_not_double_count_linked_or_diagnostic():
    before=estimate('s-q11-_05zkq36')
    after=estimate('s-q11-1pxwxwon')
    b,a=before['positions'],after['positions']
    assert b['linked']==[4156] and b['diagnostic_if_completed']==[1561] and not b['registered']
    assert a['registered']==list(range(4160,4165)) and not a['linked'] and not a['diagnostic_if_completed']
    assert b['recheck']==a['recheck']==[1516,1558]
    assert len(a['waiting'])==len(b['waiting'])==81
    assert set(b['original'])-set(a['original'])=={1563}
    assert not set(a['original'])&set(a['waiting'])
    assert before['expected_runs']==160+1+7+2
    assert after['expected_runs']==159+5+2
    assert after['remaining_h']<before['remaining_h'] and after['remaining_GiB']<before['remaining_GiB']
    assert after['disk']['known']['additional_runs']==7
    assert after['disk']['historic_ratio']['additional_runs']>=7


@pytest.mark.parametrize('fault',['wait','duplicate','missing','cross','recovery','identity'])
def test_untrusted_input_fails_closed(fault):
    d=source_directory('s-q11-_05zkq36')
    groups={v['cid']:v for v in read(HERE/'selection.json')['groups']}
    plan=read(d/'next-stage.json')
    recovery=read(EVIDENCE/f'checkpoint-R1-{d.name}.json')['recovery']
    if fault=='wait':
        plan['waiting_for_integration']-=3
    if fault=='duplicate':
        plan['blocked'][0]=deepcopy(plan['blocked'][1])
    if fault=='missing':
        plan['available_originals'].pop()
    if fault=='cross':
        plan['blocked'][0]['slots'][0]=plan['available_originals'][0]
    if fault=='recovery':
        recovery['retry']=4157
    if fault=='identity':
        next(iter(groups.values()))['condition']['seed']+=1
    with ReadLedger(d/STATE).transaction() as db, pytest.raises(ValueError):
        classify(db,groups,plan,recovery)


def test_disk_handles_zero_jobs_and_overshoot():
    budget=read(source_directory('s-q11-1pxwxwon')/'summary.json')['budget']
    empty=disk(budget,{},0)
    assert empty['known']['additional_runs']==0
    assert disk(budget,{},500)['known']['shortfall_GiB']>0
    assert disk(budget,{'S04':51},0)['historic_ratio']['additional_runs']>0
