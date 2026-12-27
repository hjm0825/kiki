"""Q26.8 交接反例。全部在内存中生成，不改正式证据或调用调度。"""
from copy import deepcopy

import pytest

import acceptance_review as acceptance
import wait_listener_review as listener
import wait_retry_4259 as stop
from review_index import digest


def sample(monkeypatch):
    condition=dict(clause='Q26.8')
    cid=digest(condition)
    monkeypatch.setattr(stop,'CID',cid)
    pins={n:digest(n) for n,_,_ in stop.VALIDATION}
    monkeypatch.setattr(stop,'REVIEW_PINS',pins)
    v=dict(source='closed',ledger='ledger')
    ck=dict(source=v['source'],records=[],sha256={'S/runs/tad-sim/batches.sqlite':v['ledger']})
    stage=dict(source=v['source'],parts=[])
    block=dict(v,runs=[])
    group=dict(condition=condition,slots=[])
    report=dict(v,cid=cid,prior=[],stopped=[],runs=[],complete=True,signed_off=False,pending=[],unresolved=[],
                retry=dict(registered=True,executed=True,slot=4266,parent=4265),
                retry4259=dict(registered=True,executed=True,slot=4267,parent=4259))
    links={4265:3801,4266:4265,4267:4259}
    for n in (3799,3800,3801,4265,4266,4258,4259,4267,4260,4261,4262,4263,4264):
        token=f'{n:032x}'
        source=f'closed{n}'
        kind='original' if n<4027 else 'retest' if n in links else 'diagnostic'
        bad=n in (3801,4265,4259)
        result=dict(condition=cid,run_id=token,executed=True,locked=True,audit='verified',
                    platform='证据不足' if bad else '通过',algorithm='证据不足' if bad else '失败',
                    triggered=None if bad else True)
        row=dict(slot=n,kind=kind,cid=cid,result=result)
        if n in links:
            row['retest_of']=links[n]
        group['slots'].append(row)
        base=dict(slot=n,token=token)
        ck['records'].append(dict(base,source=source,kind=kind,result_digest=digest(result)))
        item=dict(base,result=digest(result),platform=result['platform'],algorithm=result['algorithm'])
        block['runs'].append(dict(item,first=3799,source=source,kind=kind,triggered=result['triggered']))
        if n in listener.NORMAL:
            report['runs'].append(dict(base,legacy=n in listener.OLD,source=source,report=digest(n)))
        else:
            report['prior' if n<4027 else 'stopped'].append(item)
        part=dict(source=source,implementation='old' if n in listener.OLD else 'new')
        if n in pins:
            part['validation']=dict(basis=stop.SOURCE,offset=list(pins).index(n),limit=1,
                                    origin='指定归档次数',archived=[n])
        stage['parts'].append(part)
    original=deepcopy(report)
    monkeypatch.setattr(listener,'group',lambda source:deepcopy(original))
    return v,ck,dict(groups=[group]),stage,block,report


def test_acceptance_compares_closed_reports_and_three_tickets(monkeypatch):
    args=sample(monkeypatch)
    assert acceptance.listener_coverage(*args)==digest(args[-1])
    for change in [
        lambda x:x[0].update(ledger='previous'),
        lambda x:x[1]['records'][-1].update(token='other'),
        lambda x:x[2]['groups'][0]['slots'][7].update(retest_of=4265),
        lambda x:x[2]['groups'][0]['slots'][6]['result'].update(platform='通过'),
        lambda x:x[3]['parts'][9]['validation'].update(archived=[4260]),
        lambda x:x[3]['parts'][8]['validation'].update(limit=2),
        lambda x:x[3]['parts'][-1].update(implementation='old'),
        lambda x:x[4]['runs'].pop(),
        lambda x:x[5]['runs'][0].update(legacy=False),
        lambda x:x[5]['runs'][-1].update(report='other'),
        lambda x:x[5]['runs'].append(dict(x[5]['runs'][0])),
        lambda x:x[5].update(signed_off=True),
        lambda x:x[5].update(pending=[4264]),
        lambda x:x[5].update(unresolved=[4259]),
        lambda x:x[5]['retry4259'].update(registered=False),
        lambda x:x[5]['stopped'].pop(),
        lambda x:x[5].update(complete=False),
    ]:
        case=deepcopy(args)
        change(case)
        with pytest.raises(ValueError):
            acceptance.listener_coverage(*case)
    monkeypatch.setitem(stop.REVIEW_PINS,4260,None)
    with pytest.raises(ValueError):
        acceptance.listener_coverage(*args)


def test_group_must_match_ledger_and_preexisting_incidents(monkeypatch):
    report=sample(monkeypatch)[-1]
    assert listener.partition(report)
    for change in (dict(prior=[]),dict(stopped=[]),dict(runs=report['runs']+[report['runs'][0]]),
                   dict(runs=[dict(slot=4259)])):
        with pytest.raises(ValueError):
            listener.partition(dict(report,**change))
    assert not listener.partition(dict(report,runs=report['runs'][:-1]))
    assert not listener.partition(dict(report,retry4259=dict(report['retry4259'],executed=False)))
