"""首轮复检前的单次监测中断。不得创建复测、改写预算或允许其它中断继续。"""
from copy import deepcopy

import pytest

from formal import digest
from probes import representative_run as controller
from probes.representative_writer import audit
from representative import ROOT,read
from representative_budget import history
from representative_guard import events

OUT=ROOT/'runs'/'s-q11-joloof6i'


def test_original_monitor_stop_requires_specific_review():
    log=events(OUT)
    ticket=read(OUT/'prepare')
    with pytest.raises(ValueError,match='复核结果顺序'):
        audit(ticket,log)
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    end=next(i+1 for i,v in enumerate(chain) if v['hash']==controller.INTERRUPT_HEAD)
    used,proof=controller.account(OUT,ticket,chain[:end],log,closing=True)
    assert digest(proof)=='4ff4ecb71e3ac13e13bc9025081e21377012ec5e2c1690a55f196199a693272a'
    assert proof['rounds']==0 and not proof['dispatched'] and proof['response']['count']==457
    assert used==66849268723989 and proof['pause_ns']-proof['watch_ns']==15008123236
    assert [v['slot'] for v in log if v['event']=='开始']==[3272,3273,3382,4211,3383,3384,4212,4219]
    data=controller.schedule(OUT)
    assert data['next']==data['full_plan_next']==4213 and data['queue'][-6:]==list(range(4213,4219))
    assert data['queue'][0]==3406 and digest(data)==controller.INTERRUPT_QUEUE
    with pytest.raises(ValueError):
        controller.account(OUT,ticket,chain[:end-1],log,closing=True)


def test_closed_checkpoint_cannot_be_closed_twice_or_reorder_its_schedule():
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    ticket,log=read(OUT/'prepare'),events(OUT)
    ck=read(controller.checkpoint('R1-'+OUT.name))
    after=read(OUT/'next-stage.json')
    summary=read(OUT/'summary.json')
    used,proof=controller.account(OUT,ticket,chain,log,closing=False)
    assert used==66849268723989 and proof==ck['writer_interruption']
    with pytest.raises(ValueError):
        controller.account(OUT,ticket,chain,log,closing=True)
    controller.check_interrupted_stage(ck,summary,after,proof)
    for bad in [dict(after,next=3406),dict(after,queue=after['queue'][1:]),dict(after,full_plan_next=4214)]:
        with pytest.raises(ValueError):
            controller.check_interrupted_stage(ck,summary,bad,proof)
    prev=OUT.parent/ticket['source']
    with pytest.raises(ValueError):
        controller.account(prev,read(prev/'prepare'),chain,log,closing=False)


@pytest.mark.parametrize('case',['job','nonce','ticket','elapsed','error','budget','reordered','later',
                                 'missing','response','replaced','source','recheck','pass'])
def test_forged_interruption_is_never_accepted(case):
    ticket=read(OUT/'prepare')
    log=events(OUT)
    held=log[-2]
    if case=='job':held['job']['slot']=4214
    if case=='nonce':held['nonce']=log[142]['nonce']
    if case=='ticket':ticket['stage_index']=1
    if case=='elapsed':held['used_ns']-=1
    if case=='error':log[-1]['error']='其他异常'
    if case=='budget':log[-3]['head']=ticket['budget']
    if case=='reordered':log[-1],log[-2]=log[-2],log[-1]
    if case=='later':log.append(dict(event='开始',slot=4213))
    if case=='missing':log.pop(-2)
    if case=='response':next(v for v in log if v['event']=='写盘原地复核')['response']['count']-=1
    if case=='replaced':log[-1]['event']='暂停'
    if case=='recheck':log.insert(-1,deepcopy(next(v for v in log if v['event']=='写盘原地复核')))
    if case=='pass':held['probe']['ok']=True
    out=OUT.parent/ticket['source'] if case=='source' else OUT
    with pytest.raises(ValueError,match='监测中断'):
        controller.interrupted_review(out,ticket,log)
