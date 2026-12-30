"""Assessment invariants checked against existing engineering recordings."""
from copy import deepcopy
import fcntl
from pathlib import Path
import tempfile
import unittest
from P2.tools import assess
from P2.tools.catalog import Catalog, read


class CheckAssessment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state=assess.S/'runs/p2-probe-8okjhomr'
        data=cls.state/'assessment.json'
        if not data.exists():
            raise unittest.SkipTest('missing unmodified engineering probe C')
        cls.rows=read(data)['runs']

    def test_legacy_denials_not_counted(self):
        report=assess.aggregate(self.rows)
        self.assertEqual(report['recorded'],6)
        self.assertEqual(report['expected'],3)
        self.assertEqual(report['safety_unknown'],3)
        self.assertEqual(report['runs_with_missing_metrics'],6)
        self.assertEqual(report['triggers'],3)

    def test_missing_not_equivalent_to_inapplicable(self):
        for index,key in ((2,'clearance'),(0,'collision'),(0,'unauthorized'),(0,'wrong_restart')):
            item=deepcopy(self.rows[index])
            q=item['metrics']
            q['metrics'][key]['verdict']='缺证'
            assess.judge(item,item['functional'],q)
            self.assertFalse(item['expected'])
            self.assertFalse(item['safety']['known'])

    def test_violation_overrides_arrival(self):
        item=deepcopy(self.rows[0])
        q=item['metrics']
        q['metrics']['collision'].update(verdict='失败',ms=450)
        assess.judge(item,item['functional'],q)
        self.assertEqual(item['verdict'],'失败')
        self.assertTrue(item['safety']['observed'])
        self.assertFalse(item['expected'])
        self.assertEqual(item['at_ms'],450)

    def test_host_detects_extra_coordinator(self):
        h=assess.check_host(self.state,Catalog(self.state))
        self.assertFalse(h['ok'])
        self.assertGreater(h['max_process_counts']['txsim-local-ser'],1)

    def test_repeated_result_bytes_cannot_replace_prior_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'example.json'
            assess.preserve(path,b'original')
            assess.preserve(path,b'original')
            with self.assertRaises(ValueError):
                assess.preserve(path,b'replaced')
            self.assertEqual(path.read_bytes(),b'original')

    def test_non_dispatched_slots_and_duplicate_ids(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            (path/'freeze.json').write_bytes((self.state/'freeze.json').read_bytes())
            c=Catalog(path)
            slots=list(c.rows())
            self.assertEqual(len(slots),6)
            self.assertTrue(all(r['verdict']=='未执行' and not r['complete'] and not x for r,x in slots))
            line=(self.state/'dispatch.jsonl').read_text().splitlines()[0]
            (path/'dispatch.jsonl').write_text((line+'\n')*2)
            with self.assertRaises(ValueError):
                c.dispatched()

    def test_interruption_does_not_imply_success_or_hide_earlier_recordings(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d,patch.object(assess,'S',Path(d)):
            path=Path(d)
            (path/'runs').mkdir()
            (path/'freeze.json').write_bytes((self.state/'freeze.json').read_bytes())
            (path/'active.json').write_text('{"token":"orphan"}')
            (path/'host.jsonl').write_text('{"kind":"host"}\n')
            line=(self.state/'dispatch.jsonl').read_text().splitlines()[0]
            (path/'dispatch.jsonl').write_text(line+'\n{"case_id":')
            c=Catalog(path)
            prior=c.dispatched()
            self.assertEqual(len(prior),1)
            with assess.after_collection(path):
                self.assertFalse(assess.check_host(path,c)['ok'])
                self.assertEqual(list(c.rows())[1][0]['verdict'],'派发缺证')
            root=path/'runs'/next(iter(prior.values()))
            root.mkdir(parents=True)
            with (root/'.writer').open('wb') as f:
                fcntl.flock(f,fcntl.LOCK_EX)
                with self.assertRaises(BlockingIOError):
                    with assess.after_collection(path):
                        self.fail('live writer')
            with assess.after_collection(path):
                self.assertTrue((path/'active.json').exists())

    def test_one_broken_index_keeps_other_rows(self):
        import sqlite3
        from unittest.mock import patch
        c=Catalog(self.state)
        token=self.rows[0]['run_id']
        real=c.get
        def get(t):
            if t==token:
                raise sqlite3.DatabaseError('damaged index')
            return real(t)
        with patch.object(c,'get',get),patch.object(c,'verify',return_value=(True,'')):
            rows=[r for r,_ in c.rows()]
            self.assertFalse(rows[0]['complete'])
            self.assertTrue(all(r['complete'] for r in rows[1:]))
