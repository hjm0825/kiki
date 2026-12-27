"""仅用自造的历史和新增车次验证迁移核验，不读取正式库或录制。"""
from copy import deepcopy
import pytest

import migration_review as review
from review_index import digest


def example():
    a = dict(frozen_cid='one', implementation='old', scene_id=1, checked=['x'], params=dict(seed=55))
    b = dict(frozen_cid='two', implementation='old', scene_id=2, checked=['y'], params=dict(seed=55))
    old_scenes = {'one':a, 'two':b}
    tokens = {'first':'one', 'second':'one', 'third':'two'}
    saved = {'first':dict(a, implementation='earlier', checked=['z'])}
    prior = dict(implementation='old', records=[dict(slot=i, token=t, manifest_sha256=t+'-manifest')
                                                 for i,t in enumerate(tokens, 1)])
    target = dict(implementation='new')
    moved = {t:deepcopy(saved.get(t, old_scenes[cid])) for t,cid in tokens.items()}
    neo = {cid:deepcopy(dict(v, implementation='new')) for cid,v in old_scenes.items()}
    moves = {cid:dict(seal=digest(v), before=list(v['checked']), after=list(v['checked']),
                      records={t:digest(moved[t]) for t,c in tokens.items() if c == cid})
             for cid,v in old_scenes.items()}
    rows = [[r['slot'], r['token'], r['manifest_sha256'], digest(moved[r['token']]),
             old_scenes[tokens[r['token']]]['checked'][0]] for r in prior['records']]
    proof = dict(count=3, scenes=moves, records_sha256=digest(rows))
    targets = dict(neo, three=dict(frozen_cid='three', implementation='new', scene_id=3))
    return prior, target, proof, (old_scenes, saved, tokens), (targets, moved, dict(tokens, added='three')), deepcopy(neo)


def test_previously_migrated_token_keeps_its_own_binding():
    args = example()
    assert args[4][1]['first']['implementation'] == 'earlier'
    data = review.bindings(*args)
    assert data.keys() == {'one','two'} and data['one']['runs'] == 2
    assert data['one']['before'] != data['one']['after'] and data['one']['checked'] == 'x'


@pytest.mark.parametrize('fault', ['scope','forget','orphan','replace','token','clone','checked','slot',
                                   'manifest','count','parameters','environment','order','implementation'])
def test_drift_is_rejected(fault):
    prior, target, proof, old, new, opened = args = example()
    if fault == 'scope':
        opened.pop('two')
    elif fault == 'forget':
        new[1].pop('first')
    elif fault == 'orphan':
        new[1]['added'] = new[0]['three']
    elif fault == 'replace':
        new[1]['first'] = old[0]['one']
    elif fault == 'token':
        new[2]['first'] = 'two'
    elif fault == 'clone':
        proof['scenes']['two']['records']['first'] = digest(old[1]['first'])
    elif fault == 'checked':
        proof['scenes']['one']['before'] = ['z']
    elif fault == 'slot':
        prior['records'][0]['slot'] = 7
    elif fault == 'manifest':
        prior['records'][0]['manifest_sha256'] = 'changed'
    elif fault == 'count':
        proof['count'] = 2
    elif fault == 'parameters':
        new[0]['one']['params']['seed'] = 56
        opened['one']['params']['seed'] = 56
    elif fault == 'environment':
        opened['one']['checked'] = ['q']
        new[0]['one']['checked'] = ['q']
        proof['scenes']['one']['after'] = ['q']
    elif fault == 'order':
        prior['records'].reverse()
    elif fault == 'implementation':
        target['implementation'] = 'old'
    with pytest.raises(ValueError):
        review.bindings(*args)


def test_only_declared_code_diff_is_allowed():
    files = review.REQUIRED | review.DESKTOP | {'adapter/worker.py'}
    old = dict.fromkeys(files, 'old')
    new = dict(old)
    new.update(dict.fromkeys(review.REQUIRED | review.NEW, 'new'))
    new.update(dict.fromkeys(review.DESKTOP, 'desktop'))
    delta = review.changes(old, new)
    assert delta.keys() == review.REQUIRED | review.NEW | review.DESKTOP
    assert all(delta[k] == [None, 'new'] for k in review.NEW)
    for key in new:
        partial = dict(new)
        del partial[key]
        with pytest.raises(ValueError):
            review.changes(old, partial)
        if key in review.REQUIRED | review.DESKTOP:
            with pytest.raises(ValueError):
                review.changes(old, dict(new, **{key:old[key]}))
    for blocked in [dict(new, **{'adapter/worker.py':'changed'}), dict(new, other='unknown'), old]:
        with pytest.raises(ValueError):
            review.changes(old, blocked)


def test_time_lines_and_cars(monkeypatch):
    import stage_review

    def policy(ticket, cars, summary, closures):
        assert ('old', 'closed', 100) in closures
        assert ticket['used_ns'] + sum(c['elapsed_ns'] for c in cars) == summary['used_ns']
        return 28

    monkeypatch.setattr(stage_review, 'check_time', policy, raising=False)
    t = dict(budget='start', used_ns=100, time_extension={'simulated':True})
    a = dict(source='old', representative=dict(budget='closed', used_ns=100))
    b = dict(source='new', representative=dict(budget='end', used_ns=115))
    capture = dict(used_ns=115, cars=[dict(slot=1, elapsed_ns=10), dict(slot=4100, elapsed_ns=5)])
    policy = dict(time_approval=digest(t['time_extension']), time_limit_ns=28*3_600_000_000_000, limit=200*2**30)
    summary = dict(policy, used_ns=115)

    def item(head, point, source, used, slot=None):
        return dict(hash=head, data=dict(policy, source=source, used_ns=used, point=point, slot=slot))

    lines = [item('closed','收尾','old',100), item('start','副本前','old',100),
             item('a','派发前','new',100,1), item('b','派发前','new',110,4100),
             item('end','收尾','new',115)]
    assert review.time_receipt(t, a, b, capture, summary, lines)['after_ns'] == 115
    for patch in [dict(time_limit_ns=0), dict(time_approval='changed'), dict(limit=0),
                  dict(used_ns=109), dict(slot=4101)]:
        wrong = deepcopy(lines)
        wrong[3]['data'].update(patch)
        with pytest.raises(ValueError):
            review.time_receipt(t, a, b, capture, summary, wrong)
