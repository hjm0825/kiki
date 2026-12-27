"""前置接入检查。选择清单原文、脚本、业务草稿和身份必须同时匹配。"""
from collections import Counter
from copy import deepcopy
from types import SimpleNamespace

import pytest

from formal import PLAN, approved, digest
from representative import SOURCE, CHANGE, read
import representative_cases as cases


@pytest.fixture(scope='module')
def schedule():
    conditions,candidates,_,_ = approved(SOURCE/'S/runs/tad-sim')
    return conditions,candidates


def test_routes_do_not_extend_scope(schedule):
    rows,candidates = schedule
    items = {r['cid']:r for r in read(CHANGE/'representative/selection.json')['groups'] if r['stage']=='待接入'}
    assert len(items)==len(cases.selected())==90
    assert set(cases.selected())==set(items)
    assert set(items).isdisjoint(candidates)
    for r in rows:
        key=digest(r)
        if key not in items:
            assert not cases.eligible(r,candidates)
            continue
        assert cases.by_cid(key)==r
        assert cases.selected()[key][0]==items[key]['first']
        assert not cases.eligible(r,candidates|{key})
        assert not cases.eligible(dict(r,seed=54),candidates)
    with pytest.raises(TypeError):
        cases.selected()['extra']=1
    with pytest.raises(ValueError):
        cases.by_cid('unknown')


def fixtures(r):
    impl=cases.driver(r)
    data=impl.inputs(r)
    info=dict(condition_id=r['id'],condition_sha256=digest(r),source=PLAN)
    if r['category']=='S04':
        info['s04']=impl.definition(r)
    elif r['category']=='S03':
        trigger=impl.trigger(r)
        if trigger:
            info['obstacle_trigger']=trigger
        if data.get('s03_walls'):
            info['s03_walls']=data['s03_walls']
    else:
        info.update(business_inputs=digest(data),business_selection=impl.SELECTION)
    snap=dict(bundle_id=impl.hashes(r)[0],barriers=data['barriers'],
              business=dict(draft=data['draft'],elements=data['draft'].get('added',{})))
    if 's03_walls' in info:
        snap['s03_walls']=data['s03_walls']
    return info,snap


def test_actual_program_uses_only_approved_inputs(schedule):
    rows,candidates=schedule
    tested=Counter()
    for r in rows:
        if not cases.eligible(r,candidates):
            continue
        tested[r['category']]+=1
        info,snap=fixtures(r)
        m=dict(formal=info,campaign=dict(cid=digest(r)),mode='formal',recording='locked',record=True)
        assert cases.active_row(m)==r
        expected=cases.world_program(snap,info,r)
        assert expected['events']==snap['business']['draft'].get('events',{})
        assert expected['elements']==snap['business']['elements']
        with pytest.raises(ValueError):
            cases.world_program(dict(snap,bundle_id='wrong'),info,r)
        with pytest.raises(ValueError):
            cases.active_row(dict(m,mode='pilot'))
        with pytest.raises(ValueError):
            cases.world_program(snap,dict(info,condition_sha256='wrong'),r)
        with pytest.raises(ValueError):
            cases.world_program(dict(snap,business=dict(draft={'added':{'forged':{}}})),info,r)
    assert set(tested)==set(cases.SEGMENTS[1]+cases.SEGMENTS[2])
    assert tested['S04']>=17 and tested['S03']>=5


def test_saved_business_is_immutable(schedule):
    rows,candidates=schedule
    r=next(r for r in rows if r['category']=='S05' and cases.eligible(r,candidates))
    impl=cases.driver(r)
    ego=dict(kind='ego',id='ego',xy=impl.positions(r)['start']['pose'][:2])
    contents=dict(revision=0,bundle=impl.hashes(r)[0],base={},draft={},actors=[ego],issues=[])
    written=[]
    def request(body):
        if body['action']=='save_elements':
            written.append(body)
            contents.update(revision=1,draft=deepcopy(body['draft']))
        return deepcopy(contents)
    service=SimpleNamespace(scene_config=request)
    cases.save_business(service,42,r)
    cases.save_business(service,42,r)
    assert len(written)==1
    contents['draft']['added'].clear()
    with pytest.raises(ValueError,match='业务场景'):
        cases.save_business(service,42,r)
    assert len(written)==1
