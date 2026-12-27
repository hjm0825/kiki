"""待接入不登记结果，逐一确认原位置、原因、引用和复核入口。"""
from collections import Counter
from copy import deepcopy
import pytest

from probes import representative_hold as hold
from representative import CHANGE,read


def test_held_and_in_scope_are_disjoint():
    rows=hold.verify()
    assert Counter(r['category'] for r in rows)==dict(S04=72,S08=3,S09=6)
    assert all(r['status']=='待接入' and 'result' not in r and r['checks'] for r in rows)
    assert {c['reason'] for r in rows for c in r['checks']}==hold.RECOVERY.keys()
    assert [r['slot'] for r in rows if r['category']=='S09']==[3892,3893,3894,3964,3965,3966]


def test_never_hold_a_different_case_or_unproven_reason():
    root=CHANGE/'representative'
    original=read(root/'intake.json')
    plan=read(root/'selection.json')
    intake=next(r for r in original['records'] if r['first']==2251)
    cid=intake['cid']
    info=dict(category='S04',first=2251,slots=deepcopy(intake['slots']),reasons=intake['blockers'])
    assert len(hold.records(plan,original,{cid:info}))==3
    for key,value in (('first',2252),('slots',[2250,2251,2252]),('reasons',[]),
                      ('reasons',['占位']),('category','S03')):
        with pytest.raises((KeyError,ValueError)):
            hold.records(plan,original,{cid:dict(info,**{key:value})})
    with pytest.raises(ValueError):
        hold.records(plan,original,{'not-selected':info})
