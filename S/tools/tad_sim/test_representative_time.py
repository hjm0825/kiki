"""第三段时限追加只用冻结文件和内存中的预算记录验证，不启动仿真。"""
from copy import deepcopy
import json
import time

import pytest

from formal import APPROVAL, GIB, digest
from representative import CHANGE, read
from representative_budget import decision, reconcile_budget, time_record
from representative_guard import BUDGET, HOUR_NS, TIME_APPROVAL, WATCHERS, permit, reason, time_limit, usage


@pytest.fixture
def ticket():
    grant = read(CHANGE/'representative/time-extension.json')
    ready = read(CHANGE/'representative/integration-ready.json')
    scope = sorted(v['cid'] for v in ready['records'] if v['category'] >= 'S05')
    return dict(approval=APPROVAL, preview_only=False, used_ns=grant['anchor']['used_ns'],
                stage_index=2, blocked=ready['blocked'], selection=grant['selection'],
                scope=scope, time_extension=grant, budget_format=2,
                budget='before', source=grant['anchor']['source'], out='test')


def test_authorized_time_does_not_reset_other_limits(ticket, tmp_path, monkeypatch):
    assert BUDGET == 24 * HOUR_NS
    assert time_limit(ticket) == 28 * HOUR_NS
    old = dict(ticket)
    old.pop('time_extension')
    assert time_limit(old) == BUDGET
    assert '24 小时' in decision(BUDGET, 0, 300*GIB, GIB, ticket=old)
    assert decision(BUDGET, 0, 300*GIB, GIB, ticket=ticket) is None
    assert '200 GiB' in decision(BUDGET, 200*GIB, 300*GIB, 1, ticket=ticket)
    assert '临时空间' in decision(BUDGET, 0, 51*GIB-1, GIB, ticket=ticket)
    assert '首次' in decision(BUDGET, 0, 80*GIB-1, GIB, first=True, ticket=ticket)
    assert '暂停' in reason(BUDGET, True, 100*GIB, True, ticket=ticket)
    with pytest.raises(RuntimeError, match='监测'):
        reason(BUDGET, False, 100*GIB, False, ticket=ticket)
    limit = 28 * HOUR_NS
    monkeypatch.setattr('representative_guard.shutil.disk_usage', lambda _: type('Disk', (), {'free':100*GIB}))
    (tmp_path/'dispatch').write_text(json.dumps(ticket))
    (tmp_path/'watch.json').write_text(json.dumps(dict(ticket=digest(ticket), ns=time.monotonic_ns(), alive=WATCHERS)))
    assert permit(tmp_path, ticket, limit-1) is None
    assert '28 小时' in permit(tmp_path, ticket, limit)
    log = [dict(event='开始', slot=3703, ns=7), dict(event='归档对账', ns=19,
           result=dict(completed=1, warning=None))]
    spent = usage(log, limit-1)
    assert spent == limit+11 and '28 小时' in permit(tmp_path, ticket, spent)
    assert '28 小时' in decision(spent, 0, 300*GIB, GIB, ticket=dict(ticket, used_ns=spent))


@pytest.mark.parametrize('field', ['approval', 'selection', 'stage_index', 'scope', 'blocked',
                                   'used_ns', 'preview_only', 'time_extension', 'anchor'])
def test_wrong_scope_or_time_is_not_authorized(ticket, field):
    if field == 'time_extension':
        ticket[field]['total_hours'] = 32
    elif field == 'anchor':
        ticket['time_extension']['anchor']['budget'] = 'other'
    elif field in ('scope', 'blocked'):
        ticket[field].pop()
    else:
        ticket[field] = {'stage_index':1, 'used_ns':ticket['used_ns']-1, 'preview_only':True}.get(field)
    with pytest.raises(ValueError, match='追加采集时限'):
        decision(BUDGET, 0, 300*GIB, GIB, ticket=ticket)


def test_time_receipts_must_match_original_closure_and_dispatch(ticket):
    anchor = ticket['time_extension']['anchor']
    with pytest.raises(ValueError, match='原关闭预算'):
        time_record(ticket, [])
    chain = [dict(hash=anchor['budget'], data=dict(source=anchor['source'], point='收尾', used_ns=anchor['used_ns']))]
    marker = time_record(ticket, chain)
    assert marker == dict(time_limit_ns=28*HOUR_NS, time_approval=TIME_APPROVAL)
    chain.append(dict(hash='before', data=dict(source=ticket['source'], point='副本前',
                                              used_ns=ticket['used_ns'], completed=337, **marker)))
    chain.append(dict(hash='start', data=dict(source='test', point='派发前', slot=4248,
                                             used_ns=ticket['used_ns'], completed=337, **marker)))
    log = [dict(event='派发预算', slot=4248, head='start', completed=337),
           dict(event='开始', slot=4248), dict(event='暂停', budget='start')]
    reconcile_budget(chain, ticket, log, closing=True)
    chain.append(dict(hash='end', data=dict(source='test', point='收尾', **marker)))
    reconcile_budget(chain, ticket, log, closing=False)
    for n in (1, 2, 3):
        bad = deepcopy(chain)
        bad[n]['data'].pop('time_approval')
        with pytest.raises(ValueError, match='时限'):
            reconcile_budget(bad, ticket, log, closing=False)
    chain[2]['data']['used_ns'] += 1
    with pytest.raises(ValueError, match='已归档耗时'):
        reconcile_budget(chain, ticket, log, closing=False)
    chain[2]['data']['used_ns'] = 28*HOUR_NS
    with pytest.raises(ValueError, match='超出累计时限'):
        reconcile_budget(chain, ticket, log, closing=False)
