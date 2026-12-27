"""只用正式关闭录制验证演示清单，未实际操作桌面。"""
from copy import deepcopy

import pytest

import demo_plan
from review_index import EVIDENCE, HERE, read


def test_partial_stage_never_supplies_missing_demo():
    snap=EVIDENCE/'snapshot-R1-4111'
    plan=demo_plan.validated(snap)
    assert plan['missing']==['S04','S05','S06','S07','S08','S09']
    assert {p['slot'] for p in plan['points']}=={259,586,653}
    assert {p['ms'] for p in plan['points'] if p['slot']==653}=={116300,126300,152150}
    with pytest.raises(ValueError,match='演示清单'):
        demo_plan.tasks(snap,plan)


@pytest.mark.parametrize('reason',['lost','diagnosis','expired','not_triggered','not_selected','foreign'])
def test_unsupported_candidates_do_not_become_actual_demo(reason):
    snap=EVIDENCE/'snapshot-R1-4111'
    src='s-q11-2pt0dlfo'
    lease=read(HERE/f'lease-{src}.json')
    r=next(v for v in lease['runs'] if v['slot']==653)
    candidate=dict(kind='原始',token=r['token'],platform='通过',triggered=True,
                   slot=653,selection='展示',first=652,cid='abc',frames=[[116300,['review.entry']]])
    data=dict(source=src,conditions={'abc':{'category':'S03'}},rows=[candidate],snapshot=snap.name)
    assert demo_plan.candidates(data,lease)['points']
    if reason=='lost':
        candidate['platform']='证据不足'
    elif reason=='diagnosis':
        candidate['kind']='诊断'
    elif reason=='expired':
        r['stale']=[dict(first=5100,last=5300,moving=True)]
    elif reason=='not_triggered':
        candidate['triggered']=False
    elif reason=='not_selected':
        candidate.pop('selection')
    else:
        item=deepcopy(candidate)
        item['token']='another'
        with pytest.raises(ValueError):
            demo_plan.candidates(dict(data,rows=[item]),lease)
        return
    assert not demo_plan.candidates(data,lease)['points']
