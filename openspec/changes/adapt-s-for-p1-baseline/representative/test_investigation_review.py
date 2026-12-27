"""只用自造小样本核对代表集追查，不访问现场目录或台账。"""
from copy import deepcopy

import pytest

import investigation_review as inv


def condition(first):
    return dict(name=f'自造 {first}', category='S08', clause='Q26.2', trigger='清障',
                evidence=['停稳、阻塞确认、清障'], params={'time': 50})


def plan_group(first, selected):
    c = condition(first)
    return dict(first=first, slots=selected, condition=c, cid=inv.digest(c))


def row(n, rep, status, kind='original', parent=None, halt=False, first=103):
    cid = inv.digest(condition(first))
    r = dict(slot=n, kind=kind, side=0, rep=rep, cid=cid, batch='测试', result=None)
    if parent is not None:
        r['retest_of'] = parent
    if status is not None:
        r['result'] = dict(algorithm=status, reason='原判 | 测试', triggered=status != '未触发',
                           platform='证据不足' if halt else '通过', halt='拒控' if halt else None,
                           condition=cid, executed=True, locked=True, audit='verified', storage=True,
                           run_id=str(n), last_ms=100, ms=None if status == '未触发' else 50,
                           review=dict(frames=dict(stopped=50, remove=50)),
                           verdicts=dict(wait='证据不足'), metrics=dict(wait=dict(ms=50)))
    return r


def example():
    g = plan_group(103, [104, 105])
    blocked = plan_group(106, [106, 107, 108])
    plan = dict(batch='测试', groups=[g, blocked])
    rows = [row(n, n-102, '未触发') for n in range(103, 106)]
    rows.append(row(4108, 1, '未触发', 'retest', 103))
    records = []
    versions = {}
    for r in rows:
        n, u = r['slot'], r['result']
        records.append(dict(slot=n, token=str(n)))
        versions[str(n)] = dict(slot=n, condition=g['cid'], kind=r['kind'], rep=r['rep'],
                                result_digest=inv.digest(u), key_frames=u['review']['frames'], decision_ms=u['ms'])
    c = g['condition']
    investigation = dict(first=103, category='S08', cid=g['cid'], state='追加后仍未核清',
                         trigger=c['trigger'], evidence=c['evidence'], original=[103, 104, 105],
                         pending=[], retests=[4108], diagnostics=[])
    primary = dict(condition=c, slots=rows)
    groups = [primary] + [dict(condition=condition(k), slots=[row(k+i, i+1, None, first=k) for i in range(3)])
                          for k in (106, 109)]
    access = dict(实跑=[104, 105], 待接入=[106, 107, 108])
    overview = dict(access=dict(positions=access), investigations=[investigation], needs_review=[104, 105])
    section = dict(groups=groups, representative=dict(investigations=[deepcopy(investigation)]))
    version = dict(representative=dict(selection=inv.digest(plan)), recordings=versions)
    reports = {'基线总览':dict(representative=overview), '九类专项':{'S08':section}, '稳定性':[deepcopy(primary)],
               '能力缺口':[], '失败用例':[], '基线版本':version}
    v = dict(batch='测试', links=0, unresolved_stops=[], stopped_safety=[], records=dict.fromkeys(versions),
             representative=dict(untriggered_rechecks=[4108], insufficient_rechecks=[],
                                 investigations=1, awaiting_recheck=[]))
    return plan, {106, 107, 108}, v, dict(records=records), reports


def recording(row, result, v, ck):
    assert ck['slot'] == row['slot'] and ck['token'] == result['run_id']
    return dict(origin='测试', brief={}, frames=[[0, ['start']], [50, ['review.stopped', 'review.remove',
                'metric.wait']], [100, ['last']]], links={k:k + '.json' for k in ('原始清单','参数回读','位置凭证','回放时刻')})


def example_review(monkeypatch):
    monkeypatch.setattr(inv, 'recording', recording)
    data = inv.investigate(*example())
    links = {k:k + '.json' for k in ('基线总览','九类专项','能力缺口','稳定性','基线版本','复算凭证','关闭断点')}
    return dict(data, source='测试', snapshot='snapshot-R1-test', links=links)


def test_platform_valid_still_unresolved(monkeypatch):
    data = example_review(monkeypatch)
    assert data['selected'] == 5 and data['executed'] == 2 and data['waiting'] == 3
    assert data['investigations'] == 1 and not data['awaiting_recheck']
    item, = data['groups']
    assert item['state'] == '追加后仍未核清'
    chain, = item['chains']
    assert chain['resolved'] and chain['result'] == '未触发' and chain['slots'] == [103, 4108]
    assert [r['slot'] for r in item['runs']] == [103, 104, 105, 4108]
    md = inv.render(data)
    assert '沿用' in md and '末次平台有效，末次算法未触发' in md and '待核指标 等待时间' in md
    assert '无判定时刻' in md and 'remove 50' in md and 'stopped 50' in md and '原判 &#124; 测试' in md
    assert 'NAV' in md and '因果' in md and '自造 106' not in md and '自造 109' not in md


def test_pending_position_has_no_invented_links(monkeypatch):
    data = example_review(monkeypatch)
    r = row(4108, 1, None, 'retest', 103)
    missing = inv.evidence(r, set(), {}, {}, {}, {}, {}, {})
    assert not missing['executed'] and 'links' not in missing
    data['groups'][0]['runs'][-1] = missing
    line, = [s for s in inv.render(data).splitlines() if s.startswith('| 4108 |')]
    assert '待执行' in line and '](' not in line


@pytest.mark.parametrize('status', ['未触发','证据不足'])
def test_missing_ordinary_and_repeated_halt(status):
    g = plan_group(103, [104, 105])
    items = [row(n, n-102, status) for n in range(103, 106)]
    assert inv.classify(g, items)['state'] == f'三次均{status}，待补测'
    items.extend([row(4108, 1, '证据不足', 'retest', 103, True), row(4109, 1, None, 'retest', 4108)])
    assert inv.classify(g, items)['pending'] == [4109]
    items[-1] = row(4109, 1, '失败', 'retest', 4108)
    result = inv.classify(g, items)
    assert result['state'] == inv.EXTRA_RESULT and result['original'] == [103, 104, 105]
    assert result['retests'] == [4108, 4109] and items[0]['result']['algorithm'] == status


def test_diagnostic_needs_seven_and_preserves_original():
    g = plan_group(103, [104, 105])
    items = [row(n, n-102, '失败' if n == 104 else '证据不足') for n in range(103, 106)]
    items.extend(row(4150+i, i+1, '未触发', 'diagnostic') for i in range(7))
    assert inv.classify(g, items)['state'] == '追加后仍未核清'
    items[-1] = row(4156, 7, '失败', 'diagnostic')
    assert inv.classify(g, items)['original'] == [103, 105]
    for r in items[:3]:
        if r['result']['algorithm'] == '证据不足':
            r['result']['algorithm'] = '通过'
    assert inv.classify(g, items) is None
    items.pop()
    with pytest.raises(ValueError, match='诊断次数'):
        inv.classify(g, items)


@pytest.mark.parametrize('fault', ['overview', 'section', 'count', 'wrong-parent', 'wait', 'duplicate',
                                   'stable', 'version', 'gap', 'missing', 'unexpected', 'stale', 'origin', 'pending'])
def test_incomplete_or_mixed_origins_fail(monkeypatch, fault):
    monkeypatch.setattr(inv, 'recording', recording)
    plan, waiting, v, ck, reports = example()
    overview = reports['基线总览']['representative']
    section = reports['九类专项']['S08']
    rows = section['groups'][0]['slots']
    if fault == 'overview':
        overview['investigations'].clear()
    elif fault == 'section':
        section['representative']['investigations'][0]['original'].pop()
    elif fault == 'count':
        v['representative']['investigations'] = 2
    elif fault == 'wrong-parent':
        rows[-1]['retest_of'] = 104
        reports['稳定性'][0] = deepcopy(section['groups'][0])
    elif fault == 'wait':
        waiting.remove(108)
    elif fault == 'duplicate':
        rows.append(deepcopy(rows[-1]))
    elif fault == 'stable':
        reports['稳定性'].clear()
    elif fault == 'version':
        reports['基线版本']['recordings']['103']['result_digest'] = '不一致'
    elif fault == 'gap':
        reports['能力缺口'] = [dict(slot=104, cid=rows[1]['cid'], result=rows[1]['result'])]
    elif fault == 'missing':
        ck['records'].pop()
    elif fault == 'unexpected':
        v['stopped_safety'] = [dict(token='103')]
    elif fault == 'stale':
        plan['groups'][0]['first'] = 106
    elif fault == 'origin':
        rows[0]['batch'] = '新批次'
    elif fault == 'pending':
        v['representative']['awaiting_recheck'].append(103)
    with pytest.raises(ValueError):
        inv.investigate(plan, waiting, v, ck, reports)


@pytest.mark.parametrize('fault', ['duplicate', 'stamp', 'metric', 'decision', 'out-of-step', 'last'])
def test_incomplete_key_frames_rejected(fault):
    row_ = row(103, 1, '未触发')
    r = row_['result']
    frames = recording(row_, r, None, dict(slot=103, token='103'))['frames']
    if fault == 'duplicate':
        frames[0][1].append('review.remove')
    elif fault == 'stamp':
        r['review']['frames']['stopped'] = 100
    elif fault == 'metric':
        r['metrics']['wait']['ms'] = 100
    elif fault == 'decision':
        frames[1][1].append('result')
    elif fault == 'out-of-step':
        frames[1][0] = 49
    elif fault == 'last':
        frames.pop()
    with pytest.raises(ValueError):
        inv.key_frames(r, frames, 103)


def test_halt_requires_verified_proof_and_gap(monkeypatch):
    monkeypatch.setattr(inv, 'recording', recording)
    item = row(103, 1, '证据不足', halt=True)
    result = item['result']
    result['ms'] = None
    result['review']['issues'] = ['控制拒绝']
    index = dict(slot=103, condition=item['cid'], kind='original', rep=1, result_digest=inv.digest(result),
                 key_frames=result['review']['frames'], decision_ms=None)
    record = dict(slot=103, token='103')
    audit = dict(entry=dict(slot=103, result=index['result_digest']), violations={}, unresolved=['未决区间'])
    gap = dict(cid=item['cid'], result=result, verification=dict(target='证据复查', requirement='核对控制恢复'))

    def run():
        return inv.evidence(item, set(), dict(recordings={'103':index}), {103:record}, {}, {103:gap}, {}, {'103':audit})

    actual = run()
    assert actual['safety']['unresolved'] == ['未决区间']
    assert '控制拒绝' in inv.reasons(actual) and '未决区间' in inv.reasons(actual)
    audit['violations']['boundary'] = 50
    with pytest.raises(ValueError, match='安全复核'):
        run()
    audit['violations'].clear()
    gap['verification'] = {}
    with pytest.raises(ValueError, match='核验要求'):
        run()


def test_extra_gap_not_counted_as_original_investigation(monkeypatch):
    monkeypatch.setattr(inv, 'recording', recording)
    plan, waiting, v, ck, reports = example()
    overview = reports['基线总览']['representative']
    overview.update(investigations=[], needs_review=[])
    section = reports['九类专项']['S08']
    section['representative']['investigations'] = []
    v['representative'].update(untriggered_rechecks=[], investigations=0)
    rows = [row(n, n-102, '失败' if n == 104 else '通过') for n in range(103, 106)]
    rows.extend(row(n, n-4107, '证据不足' if n == 4108 else '通过', 'diagnostic') for n in range(4108, 4115))
    section['groups'][0]['slots'] = rows
    reports['稳定性'] = [deepcopy(section['groups'][0])]
    reports['能力缺口'] = [dict(rows[3], verification=dict(target='证据复查', requirement='核对原件'))]
    reports['失败用例'] = [rows[1]]
    versions = {}
    ck['records'] = []
    for r in rows:
        n, u = r['slot'], r['result']
        u['ms'] = None
        ck['records'].append(dict(slot=n, token=str(n)))
        versions[str(n)] = dict(slot=n, condition=r['cid'], kind=r['kind'], rep=r['rep'],
                                result_digest=inv.digest(u), key_frames=u['review']['frames'], decision_ms=u['ms'])
    reports['稳定性'] = [deepcopy(section['groups'][0])]
    reports['基线版本']['recordings'] = versions
    v['records'] = dict.fromkeys(versions)
    data = inv.investigate(plan, waiting, v, ck, reports)
    assert data['supplementary'] == 1 and data['investigations'] == 0
    group, = data['groups']
    assert group['state'] == inv.EXTRA_ONLY and group['investigation'] is None
    assert group['runs'][3]['algorithm'] == '证据不足'


def test_check_mode_resists_stale_report(monkeypatch):
    class MemoryFolder:
        def __init__(self):
            self.files = {}

        def __truediv__(self, name):
            from types import SimpleNamespace
            return SimpleNamespace(name=name, write_bytes=lambda raw:self.files.update({name:raw}),
                                   read_bytes=lambda:self.files[name])

    folder = MemoryFolder()
    data = example_review(monkeypatch)
    inv.publish(data, folder, False)
    inv.publish(data, folder, True)
    old = deepcopy(folder.files)
    data['source'] = '其他来源'
    with pytest.raises(ValueError, match='快照不一致'):
        inv.publish(data, folder, True)
    assert folder.files == old
