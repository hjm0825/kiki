"""Counterexamples only. No generated frame is counted as platform evidence."""
import unittest

from .attempt import AFTER_STOP, allow_attempt
from .cases import compile_case


class TestAttempt(unittest.TestCase):
    def test_original_remains_distinct(self):
        for slot in (4003,4004,4005):
            source=compile_case(slot)
            alt=compile_case(slot,supplement=AFTER_STOP)
            self.assertNotIn('supplement',source)
            self.assertEqual(alt['layer'],'新增')
            self.assertEqual(source['cid'],alt['cid'])
            self.assertNotEqual(alt['case_sha256'],source['case_sha256'])
            self.assertTrue(allow_attempt(source,1000,{},None))
        for slot in (4000,4006):
            with self.assertRaises((ValueError,RuntimeError,AssertionError)):
                compile_case(slot,supplement=AFTER_STOP)

    def test_previous_receipt_is_required(self):
        case=dict(supplement=AFTER_STOP)
        h=dict(source='c1',stamp_ms=1500,expires_ms=1600,context={'task':'a'})
        r=dict(header=h,grant=3,accepted=True,stopped=True)
        decision=dict(permission=dict(phase='held',move=False,grant=3,context=h['context']))
        def check(receipt,previous=decision):
            return allow_attempt(case,1550,dict(speed=0.,execution_receipt=receipt),previous)
        self.assertTrue(check(r))
        self.assertFalse(check(r,dict(permission=dict(decision['permission'],phase='stopping'))))
        for key,val in (('grant',1),('accepted',False),('stopped',False)):
            self.assertFalse(check(dict(r,**{key:val})))
        for key,val in (('context',{'task':'b'}),('stamp_ms',1450),('expires_ms',1550),('source','lp')):
            self.assertFalse(check(dict(r,header=dict(h,**{key:val}))))
