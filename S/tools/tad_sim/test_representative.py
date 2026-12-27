"""代表集冻结与原始位置的守恒。需要 103 关闭台账，无需启动服务。"""
from collections import Counter
import json
import pytest

from formal import digest
from representative import CHANGE, SOURCE, build, export, read
from formal_archive import ReadLedger


def test_rebuild(tmp_path):
    root = CHANGE / 'representative'
    assert export(tmp_path) == 'd442235f96034ae8b36e0e21c54afc6abf95a7c96a24e9f6504bb0fbc716ae5b'
    for path in tmp_path.iterdir():
        assert path.read_bytes() == (root / path.name).read_bytes()
    (tmp_path / 'deferred.jsonl').write_text('[]')
    with pytest.raises(ValueError, match='不一致'):
        export(tmp_path)


def test_independent_partition():
    plan, deferred = build()
    with ReadLedger(SOURCE / 'S/runs/tad-sim').transaction() as db:
        actual = {n: (cid, rep, json.loads(result or 'null')) for n, cid, rep, result in db.execute(
            "SELECT slot,cid,rep,result FROM slots WHERE kind='original'")}
    positions = plan['positions']
    for label, executed in [('实跑', True), ('缺口', False)]:
        assert set(positions[label]) == {n for n, (_, _, v) in actual.items() if v and v['executed'] is executed}
    picks = {n: group for group in plan['groups'] for n in group['slots']}
    assert set(picks).isdisjoint(positions['延期'])
    assert set(picks) | set(positions['延期']) == {n for n, v in actual.items() if v[-1] is None}
    assert len(picks) == 311 and len(deferred) == 3363 and len(actual) == 4026
    assert [item['slot'] for item in deferred] == positions['延期']
    assert len(plan['groups']) == 104 and picks[104]['slots'] == [104, 105]
    assert all(v['slots'] == list(range(v['first'], v['first']+3)) for v in plan['groups'][1:])
    assert {g['focus'] for g in plan['groups']} | set(plan['existing_cases']) | set(plan['gap_only']) == {
        case for row in read(CHANGE/'representative/selection.json')['groups'] for case in row['condition']['cases']
    } | set(plan['existing_cases']) | set(plan['gap_only'])
    assert Counter(v['condition']['category'] for v in picks.values()) == dict(
        S01=20, S02=21, S03=54, S04=123, S05=21, S06=21, S07=6, S08=15, S09=30)
    for n, group in picks.items():
        assert actual[n][:2] == (digest(group['condition']), n-group['first']+1)
    for v in deferred:
        assert actual[v['slot']][:2] == (v['cid'], v['rep'])
        assert v['params'] and v['retest_trigger'] and v['priority'] in ('P0', 'P1', 'P2')
        assert any(set(v['cases']) & set(picks[max(k,104)]['condition']['cases']) for k in v['related_group_starts'])
    def params(n):
        return picks[n]['condition']['params']
    assert [params(n)['gaps_m'] for n in (271, 358)] == [[1], [30]]
    assert [params(n)['add']['front_gap_m'] for n in (259, 268)] == [5, 20]
    assert [params(n)['hold_s'] for n in (2332, 2344)] == [2, 30]
    assert params(2332)['low_mps'] == params(2344)['low_mps']
    assert params(652)['width_m'] == params(973)['width_m'] == 2
    assert params(1426)['widths_m'] == params(1429)['widths_m'][::-1]
