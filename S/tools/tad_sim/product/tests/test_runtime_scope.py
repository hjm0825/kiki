"""The private native player reads a catalog listing before the asynchronous markers."""
from types import SimpleNamespace
from unittest import TestCase

from product import ledger


class SpeedRows(TestCase):
    def fixture(self, name):
        from product.live import bootstrap
        bootstrap()
        from p2_product.cases import compile_case
        c = compile_case(1, supplement=name)
        snap = dict(p2_product=dict(layer=c['layer']))
        raw = dict(snapshot=snap, speed_profile='untrusted')
        item = dict(slot=1, case_id=c['case_id'], condition_hash=c['cid'], repeat=1)
        freeze = dict(cases=[c], acceptance=False, supplement=name)
        return SimpleNamespace(freeze=freeze, rows=lambda: [(item, raw)]), raw

    def test_bound_all_four_registered_profiles(self):
        for mode in ('switch', 'reject', 'native', 'capped'):
            key = 'P2-speed-'+mode+'-v1'
            catalog, original = self.fixture(key)
            (row, entry), = ledger.scoped_rows(catalog)
            self.assertNotIn('scope_issue', row)
            self.assertEqual(entry['speed_profile'], key)
            self.assertEqual(original['speed_profile'], 'untrusted')
            catalog.freeze['supplement'] = 'wrong'
            (row, entry), = ledger.scoped_rows(catalog)
            self.assertIn('scope_issue', row)
            self.assertNotIn('speed_profile', entry)

    def test_never_infer_a_profile_from_generic_lp_metadata(self):
        catalog, _ = self.fixture(None)
        (_, entry), = ledger.scoped_rows(catalog)
        self.assertNotIn('speed_profile', entry)

    def test_recomputed_scope_never_trusts_a_playlist_flag(self):
        catalog, original = self.fixture('P2-speed-switch-v1')
        original['speed_review'] = True
        (item, _), = catalog.rows()
        def eligible():
            (_, listing), = ledger.scoped_rows(catalog)
            return listing.get('speed_review')
        self.assertIsNone(eligible())
        catalog.diagnostics = True
        case, = catalog.freeze['cases']
        item.update(complete=True, passed=False, recomputed=True,
                    evidence=dict(review=dict(case_sha256=case['case_sha256'])))
        catalog.rows = lambda: [(item, original)]
        self.assertIs(eligible(), True)
        for key, value in [('complete', False), ('recomputed', 1), ('passed', True),
                           ('evidence', dict(review=dict(case_sha256='other')))]:
            with self.subTest(key=key):
                saved = item[key]
                item[key] = value
                self.assertIsNone(eligible())
                item[key] = saved
        self.assertIs(original['speed_review'], True)
