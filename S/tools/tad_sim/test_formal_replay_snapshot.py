"""在临时目录中核对只读报告复用。仅替换报告生成入口，不启动服务。"""
from hashlib import sha256
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from probes import formal_replay as replay


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def request(service, action='report', **options):
    if action != 'list':
        options.setdefault('batch', replay.BATCH)
    return service.browse('/api/v2/batches', dict(action=action, **options))


@pytest.fixture
def review(tmp_path, monkeypatch):
    root = tmp_path / 'S'
    source = root / 'runs/s-q11-00000001'
    view = root / 'runs/s-replay-00000002'
    db = 'S/runs/tad-sim/batches.sqlite'
    for folder in (source, view):
        (folder / db).parent.mkdir(parents=True)
        (folder / db).write_bytes(b'offline ledger')
    base = tmp_path / 'openspec/changes/adapt-s-for-p1-baseline/evidence/formal/snapshot-R1-test'
    (base / 'reports').mkdir(parents=True)
    reports = {name: [name] for name in '基线总览 九类专项 失败用例 能力缺口 稳定性 基线版本'.split()}
    files = {}
    for name, data in reports.items():
        record = dict(batch=replay.BATCH, report=name, data=data)
        raw = (json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
        path = base / 'reports' / (name + '.json')
        path.write_bytes(raw)
        files[path.name] = sha256(raw).hexdigest()
    ledger = sha256((source / db).read_bytes()).hexdigest()
    manifest = dict(batch=replay.BATCH, source=source.name, ledger=ledger, signed_off=False, files=files)
    write(base / 'verification.json', manifest)
    proof = dict(folder=source.name, ledger=ledger, catalog='fixture')
    proof['review'] = replay.review_snapshot(root, base.name, proof)
    write(view / 'viewer.json', proof)
    service = replay.Viewer.__new__(replay.Viewer)
    service.review = (view, proof)
    generate = Mock(side_effect=lambda _, body: {} if body['action'] == 'list' else reports)
    monkeypatch.setattr(replay, 'batch_request', generate)
    listing = request(service, 'list')
    assert listing['readonly'] is True
    generate.reset_mock()
    return SimpleNamespace(service=service, key=listing['review'], generate=generate, reports=reports,
                           source=source / db, copy=view / db, view=view, base=base, manifest=manifest)


def test_only_same_verified_session_can_reuse(review):
    r = review
    # 即使首次请求携带正确摘要，仍必须实际生成并核对全部六份报告。
    assert request(r.service, if_review=r.key) == r.reports
    assert request(r.service, if_review=r.key) == {'unchanged': r.key}
    assert r.generate.call_count == 1
    assert request(r.service, if_review='another') == r.reports
    fresh = replay.Viewer.__new__(replay.Viewer)
    fresh.review = r.service.review
    assert request(fresh, if_review=r.key) == r.reports
    unbound = replay.Viewer.__new__(replay.Viewer)
    assert request(unbound, if_review=r.key) == r.reports
    assert r.generate.call_count == 4
    assert 'review' not in request(unbound, 'list')
    for action, batch in [('report', 'other'), ('start', replay.BATCH), ('resume', replay.BATCH)]:
        with pytest.raises(ValueError, match='只读'):
            request(r.service, action, batch=batch, if_review=r.key)


def test_unverified_generated_report_never_becomes_reusable(review):
    review.reports['稳定性'].append('unexpected')
    for _ in range(2):
        with pytest.raises(ValueError, match='本机报告'):
            request(review.service, if_review=review.key)
    assert review.generate.call_count == 2


@pytest.mark.parametrize('fault', ['source', 'copy', 'wal', 'report', 'manifest', 'origin', 'signed', 'viewer'])
def test_changed_inputs_block_even_a_cache_hit(review, fault):
    r = review
    assert request(r.service) == r.reports
    if fault in ('source', 'copy'):
        getattr(r, fault).write_bytes(b'changed ledger')
    elif fault == 'wal':
        r.copy.with_suffix('.sqlite-wal').touch()
    elif fault == 'report':
        (r.base / 'reports/能力缺口.json').write_text('{}')
    elif fault == 'viewer':
        write(r.view / 'viewer.json', dict(r.service.review[1], catalog='other'))
    else:
        changes = {'manifest': dict(extra=True), 'origin': dict(source='s-q11-00000003'),
                   'signed': dict(signed_off=True)}
        write(r.base / 'verification.json', dict(r.manifest, **changes[fault]))
    with pytest.raises(ValueError, match='点验'):
        request(r.service, if_review=r.key)
    assert r.generate.call_count == 1
