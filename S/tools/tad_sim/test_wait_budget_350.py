"""3801 的 350 正常预测与 4255 的 340 事后补算。仅使用内存记录。"""
from copy import copy,deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from formal import APPROVAL,BATCH,GIB,digest
import representative_budget as budget
import representative_capacity_recovery as recovery
import representative_guard as guard
import representative_wait_recovery as waits


HEAD350='794cdf6656e875b2d9ee901c40078d7f20c867afbecf63d82f8656f656a96924'
LIMIT=28*guard.HOUR_NS
DURATIONS=(252606586856,249892279789,248167298432,156955043908,161957432447,156943448387,
           250989006710,251060910336,248404264975,252032178878,254503009027,244945166147)


@pytest.fixture
def sample(monkeypatch):
    """生成 history 已读取后的最小结构。摘要标签仅供比对，不模拟落盘签发。"""
    def no_files(*args,**kwargs):
        raise AssertionError('本例不得访问实盘或发起补算')
    for module,key in ((budget,'append'),(budget,'history'),(budget.Capacity,'check'),
                       (recovery,'recover_340'),(recovery,'read'),(recovery,'append'),(recovery,'history')):
        monkeypatch.setattr(module,key,no_files)
    case=copy(waits.ORDERED)
    monkeypatch.setitem(waits.CASES,case.SOURCE,case)
    anchor=dict(source='授权锚点',budget='授权预算',used_ns=77557223393649)
    grant=dict(batch=BATCH,stage_index=2,total_hours=28,anchor=anchor,selection='本段',
               scope_digest=digest(['本段']),blocked_digest=digest(['未接入']))
    for module in (guard,budget):
        monkeypatch.setattr(module,'TIME_APPROVAL',digest(grant))
    policy=dict(time_approval=digest(grant),time_limit_ns=LIMIT)
    ticket=dict(out=case.SOURCE,source=case.PREVIOUS,budget='副本前',budget_format=2,used_ns=79313616935005,
                stage_index=2,scope=['本段'],blocked=['未接入'],selection='本段',boot={'id':'boot'},
                approval=APPROVAL,preview_only=False,time_extension=grant,wait_retry=4257,next=4257)
    chain=[dict(hash=anchor['budget'],data=dict(point='收尾',source=anchor['source'],used_ns=anchor['used_ns'])),
           dict(hash=ticket['budget'],data=dict(point='副本前',source=ticket['source'],completed=344,
                                                used_ns=ticket['used_ns'],**policy))]
    log=[]
    for i,(slot,token,span) in enumerate(zip(case.ORDER,case.TOKENS,DURATIONS)):
        head=case.HEAD if slot==3801 else '派发-'+str(slot)
        used=guard.usage(log,ticket['used_ns'])
        data=dict(point='派发前',slot=slot,source=case.SOURCE,used_ns=used,completed=344+i,
                  previous=chain[-1]['hash'],**policy)
        chain.append(dict(hash=head,data=data))
        log.append(dict(event='派发预算',slot=slot,completed=344+i,head=head))
        if slot==3801:
            log.extend([dict(event='写盘超限待复核'),dict(event='写盘原地复核')])
        now=(i+1)*10**12
        log.extend([dict(event='开始',slot=slot,token=token,ns=now),
                    dict(event='回读',slot=slot,token=token,audit='verified',ns=now+span-1),
                    dict(event='归档对账',result=dict(completed=1,warning=case.WARNING if slot==3801 else ''),
                         ns=now+span)])
        if slot==3705:
            forecast=dict(remaining=104,warning=False)
            data=dict(point='每十次',source=case.SOURCE,slot=slot,completed=350,
                      used_ns=guard.usage(log,ticket['used_ns']),previous=head,forecast=forecast,**policy)
            chain.append(dict(hash=HEAD350,data=data))
            log.append(dict(event='容量预测',completed=350,head=HEAD350,forecast=deepcopy(forecast)))
    pause=dict(ns=log[-1]['ns']+1)
    log.append(dict(event='异常',ns=pause['ns']+1,error=case.WARNING))
    begin=dict(ns=log[-1]['ns']+10**12,boot='boot',wall=100.,token=case.TOKEN,raw='原件')
    seal=dict(begin=begin,end_ns=begin['ns']+2*10**9,wall=102.,head=case.HEAD,inputs='补封原件')
    case.TICKET,case.LOG,case.SEAL=digest(ticket),digest(log),digest(seal)
    case.RAW,case.INPUTS,case.EXTRA_NS='原件','补封原件',2*10**9
    total=case.BEFORE_NS+case.ACTIVE_NS+case.EXTRA_NS
    final=dict(hash='本副本收尾',data=dict(point='收尾',source=case.SOURCE,previous=case.HEAD,
                                          slot=case.RETRY,completed=356,used_ns=total,**policy))
    return SimpleNamespace(case=case,ticket=ticket,chain=chain,log=log,seal=seal,pause=pause,final=final,
                           ri=next(i for i,r in enumerate(chain) if r['hash']==HEAD350),
                           li=next(i for i,m in enumerate(log) if m['event']=='容量预测'))


def reconcile(q,*,closing=True,repin=False):
    # 反例可同步修改合成进度摘要，专测预测次数、位置及固定预算头的独立约束。
    if repin:
        q.case.LOG=digest(q.log)
    chain=q.chain if closing else [*q.chain,q.final]
    budget.reconcile_budget(chain,q.ticket,q.log,closing=closing,supplement=q.seal)


def test_normal_forecast_then_nonmultiple_stop_uses_only_dispatch_and_seal(sample,monkeypatch):
    from probes import representative_run as controller
    q=sample
    old=Mock(side_effect=AssertionError('3801 不得借用 340 补算'))
    monkeypatch.setattr(recovery,'verify_forecast_340',old)
    before=deepcopy(q.chain)
    assert [r['data']['completed'] for r in q.chain if r['data']['point']=='每十次']==[350]
    assert q.chain[q.ri-1]['data']['slot']==3705 and q.chain[q.ri+1]['data']['slot']==3715
    assert q.chain[-1]['data']['completed']==355 and q.chain[-1]['hash']==q.case.HEAD
    assert guard.usage(q.log[:-4],q.ticket['used_ns'])==q.case.BEFORE_NS==81797128394750
    receipts={'seal-3801.json':q.seal,'seal-start-3801.json':q.seal['begin'],'pause-request.json':q.pause}
    monkeypatch.setattr(waits,'read',lambda p:receipts[p.name])
    monkeypatch.setattr(q.case,'verified',lambda:None)
    checked=Mock()
    monkeypatch.setattr(controller,'verify_review_order',checked)
    out=waits.ROOT/'runs'/q.case.SOURCE
    used,proof=q.case.account(out,q.ticket,q.chain,q.log,closing=True)
    assert used==q.final['data']['used_ns']==81797128394750+244945166147+2*10**9
    assert proof['slot']==3801 and proof['retry']==4265 and proof['supplement_ns']==2*10**9
    assert 'forecast_340' not in proof and 'forecast_350' not in proof
    closed=[*q.chain,q.final,dict(hash='后续副本',data=dict(point='副本前'))]
    assert q.case.account(out,q.ticket,closed,q.log,closing=False)==(used,proof)
    assert checked.call_count==2 and all(c.args[2]==q.log[:-4] for c in checked.call_args_list)
    assert q.chain==before and not old.called


@pytest.mark.parametrize('wrong',['lost_both','lost_log','lost_receipt','twice','wrong_head','340','356',
                                  'after_stop','old_source','wrong_time','fake_forecast','pause_charged'])
def test_350_must_be_logged_once_and_bound_to_real_history(sample,wrong):
    q=sample
    item,marker=q.chain[q.ri],q.log[q.li]
    if wrong in ('lost_both','lost_log'):
        q.log.pop(q.li)
    if wrong in ('lost_both','lost_receipt'):
        q.chain.pop(q.ri)
    if wrong=='twice':
        q.chain.insert(q.ri,deepcopy(item))
        q.log.insert(q.li,deepcopy(marker))
    elif wrong=='wrong_head':
        marker['head']=item['hash']=waits.REPEAT.CAPACITY_HEAD
    elif wrong in ('340','356'):
        marker['completed']=item['data']['completed']=int(wrong)
    elif wrong=='after_stop':
        q.chain.append(q.chain.pop(q.ri))
        q.log.pop(q.li)
    elif wrong=='old_source':
        item['data']['source']=waits.REPEAT.SOURCE
    elif wrong=='wrong_time':
        item['data']['used_ns']-=1
    elif wrong=='fake_forecast':
        item['data']['forecast']['remaining']+=1
    elif wrong=='pause_charged':
        q.chain[-1]['data']['used_ns']+=10**12
    with pytest.raises(ValueError):
        reconcile(q,repin=True)


@pytest.mark.parametrize('error',['source','head','inputs','prior','extra','short_clock','old_grant','too_late'])
def test_no_extra_forecast_340_or_356_and_no_budget_reset(sample,error):
    q=sample
    if error=='source':
        q.ticket['source']=waits.REPEAT.SOURCE
    elif error=='head':
        q.seal['head']=waits.REPEAT.CAPACITY_HEAD
        q.case.SEAL=digest(q.seal)
    elif error=='inputs':
        q.seal['inputs']=waits.REPEAT.INPUTS
    elif error=='prior':
        q.chain[1]['data']['completed']=339
    elif error=='extra':
        q.chain.append(dict(hash=waits.REPEAT.CAPACITY_HEAD,
                            data=dict(q.chain[q.ri]['data'],completed=356)))
    elif error=='short_clock':
        q.seal['end_ns']-=1
    elif error=='old_grant':
        q.chain[q.ri]['data']['time_limit_ns']=24*guard.HOUR_NS
    elif error=='too_late':
        q.chain[-1]['data']['used_ns']=LIMIT
    with pytest.raises(ValueError):
        reconcile(q)


def test_340_recovery_refuses_a_350_log_before_reading_files(sample):
    q=sample
    # 即便把表面来源改为历史 4255，340 的独立核验也会在读取实体凭证前拒绝。
    q.ticket.update(out=waits.REPEAT.SOURCE,source=waits.REPEAT.PREVIOUS,wait_retry=4255,next=4255)
    q.chain[1]['data']['source']=q.ticket['source']
    for entry in q.chain[2:]:
        entry['data']['source']=q.ticket['out']
    with pytest.raises(ValueError,match='340'):
        reconcile(q)


@pytest.mark.parametrize('field,value',[('source',waits.REPEAT.SOURCE),('previous',HEAD350),
                                       ('completed',350),('completed',355),('slot',4258),
                                       ('used_ns',81797128394750+244945166147)])
def test_closed_3801_must_not_reuse_the_350_head_or_omit_the_seal(sample,field,value):
    q=sample
    reconcile(q,closing=False)
    q.final['data'][field]=value
    with pytest.raises(ValueError):
        reconcile(q,closing=False)


def test_original_time_and_space_thresholds_remain_active(sample):
    q=sample
    assert guard.time_limit(q.ticket)==LIMIT
    assert budget.LIMIT==200*GIB
    assert budget.decision(LIMIT-1,0,100*GIB,GIB,ticket=q.ticket) is None
    assert '28 小时' in budget.decision(LIMIT,0,100*GIB,GIB,ticket=q.ticket)
    assert '200 GiB' in budget.decision(LIMIT-1,budget.LIMIT,100*GIB,GIB,ticket=q.ticket)
