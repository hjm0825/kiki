"""Opt-in, in-memory diagnostics for an immutable, completed engineering probe."""

import hashlib
import sys
from pathlib import Path

from .contract import ensure
from .live import ENGINEERING, PRODUCT, S


def available(state):
    if not state or not isinstance(state, Path):
        return False
    return state.parent == S/'runs' and bool(ENGINEERING.fullmatch(state.name))


def sources():
    base = PRODUCT/'adapters/simulation/p2_product'
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(base.glob('*.py'))}


def diagnose(catalog):
    ensure(available(catalog.state) and catalog.freeze.get('acceptance') is False,
           '独立复算仅用于已结束的 P2 工程录制')
    for folder in (S/'vendor/tad-python-sdk-1.0.0', PRODUCT/'tools'):
        if str(folder) not in sys.path:
            sys.path.insert(0,str(folder))
    before = sources()
    from p2_product.assessment import after_collection, compute
    with after_collection(catalog.state):
        result = compute(catalog.state)
        ensure(before == sources(), '复算期间评估器已变更，请重新核对')
        return Probe(catalog,result,before)


class Probe:
    """Reuse product checks on every presentation. Never write assessment.json."""
    def __init__(self, catalog, report, evaluator):
        self.evaluator = evaluator
        self.inner = catalog
        self.state, self.freeze = catalog.state, catalog.freeze
        self.report = report
        self.diagnostics = True
        self.entries = {r['run_id']:r for r in report['runs']}
        self.verify()

    def verify(self):
        from p2_product.catalog import hash_file, secure
        raw = self.report
        state, identity = self.state, self.freeze['versions']
        dispatched = self.inner.dispatched()
        ensure(available(state) and raw['campaign'] == state.name and
               self.freeze['acceptance'] is raw['acceptance'] is False and
               not any(r.get('passed') is not False for r in raw['runs']) and
               raw['source']['planning'] == identity['planning'] and raw['source']['control'] == identity['control'] and
               self.inner.header_hash == raw['freeze_sha256'] == hash_file(secure(state/'freeze.json', state)) and
               raw['dispatch_sha256'] == (hash_file(secure(state/'dispatch.jsonl',state)) if dispatched else None) and
               set(self.entries) == set(dispatched.values()) and len(self.entries) == len(raw['runs']) == len(dispatched),
               '工程复算与原始批次、派发表或版本不符')

    @property
    def reason(self):
        return self.inner.reason

    def get(self, ident):
        return self.inner.get(ident)

    def rows(self, *, use_assessment=True):
        from p2_product.catalog import ERRORS
        if not use_assessment:
            yield from self.inner.rows(use_assessment=False)
            return
        self.verify()
        for item, listing in self.inner.rows(use_assessment=False):
            if item['complete'] and listing:
                row = self.entries[item['run_id']]
                try:
                    ensure(row['complete'] and row['passed'] is False, row.get('reason') or '工程复算缺证')
                    self.inner._present(item, self.get(item['run_id']), row, listing)
                    item['recomputed'] = True
                    item['evidence']['review'] = dict(mode='engineering-only',sources=self.evaluator,
                                                       freeze_sha256=self.inner.header_hash)
                    case = self.inner.cases[item['slot']]
                    if 'speed_exercise' in case:
                        # Only the fresh, in-memory engineering recheck is eligible.
                        # Never trust a timeline supplied in the playlist or rewrite a verdict.
                        item['evidence']['review']['case_sha256'] = case['case_sha256']
                        proof = row['metrics']['supplementary'].get('speed_pause')
                        if isinstance(proof, dict):
                            item['evidence']['speed_pause'] = proof
                except ERRORS as exc:
                    item.update(verdict='工程实录 · 缺证', reason=item['reason']+' · '+str(exc))
            item.update(status=item['verdict'], focus_ms=item['at_ms'])
            yield item, listing
