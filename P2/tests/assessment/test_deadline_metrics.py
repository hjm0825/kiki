"""Failure cases at the raw timing evidence -> Q28 boundary."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from P2.tests.assessment import metrics
from P2.tests.assessment.test_deadline_audit import inputs, encode


class DeadlineMetrics(TestCase):
    def setUp(self):
        self.run,self.frames,self.diag,self.counts,self.docs=inputs()

    def report(self, *, missing_counts=False):
        subject=metrics._Report(self.frames,self.run.manifest)
        before=deepcopy(self.diag)
        with patch.object(Path,'is_symlink',lambda p:False), \
                patch.object(Path,'is_file',lambda p:p.name in self.docs), \
                patch.object(Path,'read_bytes',lambda p:encode(self.docs[p.name])):
            subject.performance(self.diag,self.run,None if missing_counts else self.counts)
        self.assertEqual(before,self.diag)
        return subject

    def test_only_direct_kernel_receipts_fill_all_missing_native_flags(self):
        out=self.report()
        evidence=out.supplement['deadline_evidence']
        self.assertTrue(evidence['verified'])
        self.assertEqual(evidence['native_flags'],'absent')
        for role in ['control','planning']:
            mark=out.metrics[role+'.timeout']
            self.assertEqual((mark['value'],mark['samples'],mark['verdict']),(0.,10,'通过'))
            self.assertIn('timerfd',mark['method'])

    def test_partial_or_invalid_native_field_never_backfilled(self):
        for value in (False,None,0,1,True):
            with self.subTest(value=value):
                self.diag[0]['value']['packet']['moduleStatus'][1]['timeout']=value
                out=self.report()
                self.assertEqual(out.supplement['deadline_evidence']['native_flags'],'partial')
                for role in ['control','planning']:
                    expected='失败' if value is True and role=='planning' else '缺证'
                    self.assertEqual(out.metrics[role+'.timeout']['verdict'],expected)

    def test_native_negative_cannot_rescue_partial_or_contradictory_evidence(self):
        for participants in (1,2):
            self.setUp()
            for i,sample in enumerate(self.diag):
                for mod in sample['value']['packet']['moduleStatus'][:participants]:
                    mod['timeout']=False
            out=self.report()
            self.assertFalse(out.supplement['deadline_evidence']['verified'])
            for role in ['control','planning']:
                self.assertEqual(out.metrics[role+'.timeout']['verdict'],'缺证')

    def test_native_timeout_never_hidden_by_independent_receipts(self):
        for i,s in enumerate(self.diag):
            for j,mod in enumerate(s['value']['packet']['moduleStatus']):
                mod['timeout']=j==1 and i==1
        out=self.report()
        self.assertEqual(out.supplement['deadline_evidence']['native_flags'],'complete')
        mark=out.metrics['planning.timeout']
        self.assertEqual((mark['value'],mark['ms'],mark['verdict']),(10.,50,'失败'))
        self.assertNotIn('timerfd',mark['method'])

    def test_lost_or_expired_witness_cannot_authorize_either_module(self):
        for fault in ('missing','expired','counts','replayed'):
            self.setUp()
            if fault=='missing':
                self.docs.pop('dispatch-deadlines.json')
            if fault=='expired':
                self.docs['planning-deadlines.json']['steps'][-1]['timer']['timeout']=True
            if fault=='replayed':
                self.docs['control-deadlines.json']['token']='0'*32
            out=self.report(missing_counts=fault=='counts')
            self.assertFalse(out.supplement['deadline_evidence']['verified'])
            for role in ['control','planning']:
                self.assertEqual(out.metrics[role+'.timeout']['verdict'],'缺证')
