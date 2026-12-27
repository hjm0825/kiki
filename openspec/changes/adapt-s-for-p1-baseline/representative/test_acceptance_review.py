"""仅在临时对象中注入缺失、错位和未完成，不更改采集材料。"""
from copy import deepcopy

import pytest

from acceptance_review import CATEGORIES,check_context,critical_coverage,physical,prerequisites,repeats,verify_totals


def test_context_cannot_reuse_stale_slot_or_run():
    v=dict(source='s',batch='b',ledger='l',snapshot='snap',signed_off=False)
    row=dict(first=256,slot=258,token='run')
    proof=dict(v,groups=[dict(first=256,rows=[row])])
    check_context(proof,v,[256],[row])
    for fields in (dict(snapshot='same-name-other'),dict(ledger='other'),dict(signed_off=True)):
        with pytest.raises(ValueError):
            check_context(proof,dict(v,**fields),[256],[row])
    for wrong in ([],[row,row],[dict(row,token='other')],[dict(row,first=625)],[dict(row,slot=257)]):
        with pytest.raises(ValueError):
            check_context(proof,v,[256],wrong)


def test_first_cases_and_frozen_inputs():
    assert prerequisites()=='a88431532924e73079d025e6018f350bf539f71e91d8d88327f78f3c8e1a9585'


def test_critical_rows_need_independent_observations_and_keep_actual_conflicts():
    identity=dict(source='test',batch='b',snapshot='s',ledger='l',signed_off=False)
    selected=dict(first=2740,cid='c',state='追加后仍未核清')
    runs=[dict(slot=n,executed=True) for n in (2740,2741,2742)]
    investigation=dict(identity,groups=[dict(selected,runs=runs)])
    row=dict(selected,rows=runs,observed=[2742],missing=[2740,2741],stopped=[2740,2741],conflicts=[2741])
    proof=dict(identity,groups=[row])
    assert critical_coverage(proof,investigation)==dict(groups=1,runs=3,stopped=2,conflicts=[2741])
    for change in (dict(stopped=[2740]),dict(observed=[]),dict(missing=[2740]),dict(cid='other'),
                   dict(rows=runs[:2]),dict(observed=[2741,2742])):
        with pytest.raises(ValueError):
            critical_coverage(dict(proof,groups=[dict(row,**change)]),investigation)
    for patch in (dict(signed_off=True),dict(snapshot='other'),dict(groups=[]),dict(groups=[row,row])):
        with pytest.raises(ValueError):
            critical_coverage(dict(proof,**patch),investigation)


def test_diagnostic_requires_each_independent_execution():
    rows=[dict(slot=i,kind='original',rep=i,result=dict(algorithm=s))
          for i,s in enumerate(('失败','失败','未触发'),1)]
    for n in range(1,8):
        rows.append(dict(slot=4026+n,rep=n,kind='diagnostic',result=dict(executed=True,locked=True,
                         audit='verified',run_id=str(n))))
    v=dict(records={str(i):dict(position=i+4026) for i in range(1,8)},links=0,unresolved_stops=[],
           inconsistent=1,diagnostic_groups=1,representative=dict(insufficient_rechecks=[],untriggered_rechecks=[]),
           coverage=dict(diagnostic=dict(executed=7),retest=dict(executed=0)))
    def compute(q):
        return repeats(dict(S01=dict(groups=[dict(slots=q)])),v)
    assert compute(rows)==[]
    for change in (dict(result=None),dict(rep=6),dict(result=dict(rows[-1]['result'],run_id='2')),
                   dict(result=dict(rows[-1]['result'],locked=False))):
        with pytest.raises(ValueError):
            compute([*rows[:-1],dict(rows[-1],**change)])


def test_crosscheck_demos_and_actual_failure_frames():
    v=dict(signed_off=False,source='test',ledger='ledger',files={'a':'abc'})
    failures=[dict(slot=91,arg='t1',ms=150,action='formal-report',ego=1,error_m=.001)]
    samples=[dict(category=cat,triggered=True,action='formal-sample',ego=1,error_m=.01) for cat in CATEGORIES]
    gaps=[dict(action='formal-gap',category='S07',label=i) for i in range(7)]
    evidence=[dict(action='formal-evidence',slot=94,arg='t4',ms=0,label='查看原始录制',ego=1,error_m=.016),
              dict(action='formal-evidence',slot=95,arg='t5',ms=0,label='回放判定帧',ego=1,error_m=.010)]
    snap,review='snapshot-R1-test','c'*64
    proof=dict(signed_off=False,source='test',ledger='ledger',report_files=v['files'],
               checked=failures+samples+evidence+gaps,snapshot=snap,review=review)
    reports={'失败用例':[dict(slot=91,result=dict(run_id='t1',ms=150))],
             '能力缺口':[dict(slot=94,result=dict(algorithm='证据不足',run_id='t4',ms=None)),
                         dict(slot=95,result=dict(algorithm='证据不足',run_id='t5',ms=0)),
                         dict(slot=96,result=dict(algorithm='不支持'))]}
    assert physical(v,proof,reports,snap,review)==dict(demos=9,failures=1,gaps=7,evidence=2,worst_mm=16.)
    for i,change in [(0,dict(ms=200)),(0,dict(arg='t2')),(0,dict(error_m=.02)),(1,dict(ego=2)),
                     (10,dict(ms=50)),(10,dict(label='回放判定帧')),(11,dict(label='查看原始录制')),
                     (10,dict(slot=95)),(11,dict(ego=0)),(10,dict(error_m=.02)),
                     (1,dict(triggered=False)),(-1,dict(label=0))]:
        bad=deepcopy(proof)
        bad['checked'][i].update(change)
        with pytest.raises(ValueError):
            physical(v,bad,reports,snap,review)
    for change in (dict(signed_off=True),dict(ledger='other'),dict(checked=proof['checked'][1:]),
                   dict(checked=failures+samples+gaps),dict(review='d'*64),dict(snapshot='snapshot-R1-other')):
        with pytest.raises(ValueError):
            physical(v,dict(proof,**change),reports,snap,review)
    for key in ['review','snapshot']:
        with pytest.raises(ValueError):
            physical(v,{k:d for k,d in proof.items() if k!=key},reports,snap,review)
    with pytest.raises(ValueError):
        physical(v,dict(proof,review=None),reports,snap,None)


def test_handoff_does_not_reduce_denominator_or_relabel_pending():
    cut=0
    items=[]
    for i,cat in enumerate(CATEGORIES):
        counts=dict(recorded=330 if i==0 else 0,deferred=3363-8*3 if i==0 else 3,
                    unsupported=252 if i==0 else 0,waiting=81 if i==0 else 0,pending=0)
        parts={}
        for k,n in counts.items():
            parts[k]=list(range(cut+1,cut+n+1))
            cut+=n
        items.append(dict(category=cat,positions=parts,counts=counts,planned=sum(counts.values()),
                          groups=sum(counts.values())//3,selected=311 if i==0 else 0,newly_run=230 if i==0 else 0,
                          valid=0,triggered=0,passed=0))
    v=dict(source='test',records=dict.fromkeys(range(330)),unresolved=3444,unresolved_stops=[],
           coverage=dict(original=dict(executed=330,unexecuted=252,planned=4026,valid=0,triggered=0,passed=0),
                         diagnostic=dict(executed=0),retest=dict(executed=0)),
           representative=dict(positions={'实跑':230,'待接入':81},deferred=3363,awaiting_recheck=[]))
    stage=dict(source='test',recorded=330,stages=[dict(remaining=[],eligible=i,originals=i) for i in (41,105,84)])
    assert verify_totals(items,v,stage)['waiting']==81
    for bad in (dict(stage,source='prior'),dict(stage,recorded=1)):
        with pytest.raises(ValueError):
            verify_totals(items,v,bad)
    for bad in (dict(v,unresolved_stops=[40]),dict(v,unresolved=3363)):
        with pytest.raises(ValueError):
            verify_totals(items,bad,stage)
    items[-1]['positions']['deferred'][0]=1
    with pytest.raises(ValueError):
        verify_totals(items,v,stage)
