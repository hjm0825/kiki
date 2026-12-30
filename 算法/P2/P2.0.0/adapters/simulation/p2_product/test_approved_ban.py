"""Offline S08 contract tests. No operator result, SDK run or acceptance record is generated."""
from copy import deepcopy
import unittest

from .cases import compile_case,verify
from .cases.reroute import APPROVED_BAN,COMPACT,REACHABLE,Reroute
from .verdict_reroute import _confirmed_review


class ApprovedBanInput(unittest.TestCase):
    def test_identity_and_each_repetition_remain_separate(self):
        hashes=set()
        for slot in range(3814,3817):
            original=compile_case(slot)
            earlier=compile_case(slot,supplement=COMPACT)
            extra=compile_case(slot,supplement=APPROVED_BAN)
            for item in (original,earlier,extra):
                verify(item)
                hashes.add(item['case_sha256'])
            self.assertEqual(extra['display_id'],original['display_id']+'-'+APPROVED_BAN)
            self.assertEqual((extra['source'],extra['layer']),('P2-'+APPROVED_BAN,'新增'))
            for name in ('slot','rep','cid','condition','inputs','positions','graph','sensor',
                         'timeout_ms','map_sha256','seed','sensor_seed','step_ms','program'):
                self.assertEqual(extra[name],original[name],name)
            self.assertEqual(extra['objects'],earlier['objects'])
            self.assertNotIn('commit_rule',earlier['reroute_profile'])
            self.assertEqual(extra['reroute_profile']['commit_rule'],'authorize_with_new_candidate_edge_ban')
            self.assertEqual(extra['external_ops'],['replan_fault'])
        self.assertEqual(len(hashes),9)

    def test_reject_wrong_clause_and_changed_challenge(self):
        for slot in (3733,3760,3796,3799,3811,3817,3820):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                compile_case(slot,supplement=APPROVED_BAN)
        with self.assertRaises(ValueError):
            compile_case(3814,supplement=REACHABLE)
        altered=compile_case(3814,supplement=APPROVED_BAN)
        altered['reroute_profile']['branch_edges']=['pilot_a']
        with self.assertRaises(ValueError):verify(altered)

    def test_missing_real_request_never_offers_authorization(self):
        case=compile_case(3814,supplement=APPROVED_BAN)
        r=Reroute(case,1)
        self.assertEqual(r._next(0,{},{}),{})
        r.registered=10000
        r.selected='test-only'
        self.assertEqual(r._next(10000,{},{}),{})
        cmd=r._next(10050,{},{})
        self.assertEqual((cmd['op'],cmd['forbidden']),('request',[]))
        self.assertNotIn('ticket',cmd)
        self.assertEqual(r._next(10100,{},{}),{})
        self.assertEqual(r._next(10150,{},{}),{})
        self.assertIn('live_candidate_for_authorized_recheck',r.summary()['missing'])
        self.assertEqual(r.summary()['unconfirmed'],[cmd['id']])
        self.assertFalse(any(e['kind']=='ack' for e in r.summary()['states']))

    def test_old_probe_still_cannot_request_authorization(self):
        for version in (None,COMPACT):
            r=Reroute(compile_case(3814,supplement=version),1)
            r.selected='test-only'
            cmd=r._next(10050,{},{})
            self.assertEqual((cmd['op'],cmd['value'],cmd['forbidden']),('fault','候选提交失败',[]))
            self.assertEqual(r._next(10100,{},{}),{})

    def test_witness_schema_rejects_false_incomplete_or_mismatched_fields(self):
        # Pure schema inputs only. These are not an ACK or a recorded frame.
        ticket=dict(request='unit-id',digest='unit-digest')
        edge='pilot_b3'
        witness=dict(**ticket,approved=True,ld_ready=True,lp_ready=True,attempted=True,
                     blocked_edge=edge,result='revalidation_failed')
        self.assertTrue(_confirmed_review(witness,ticket,edge))
        for key in witness:
            broken=deepcopy(witness)
            del broken[key]
            self.assertFalse(_confirmed_review(broken,ticket,edge),key)
            for bad in (None,False,1,'true','other'):
                broken[key]=bad
                self.assertFalse(_confirmed_review(broken,ticket,edge),(key,bad))
        for name in ('not_prepared_or_approved','stale_or_different_ticket','approval_mismatch','committed'):
            self.assertFalse(_confirmed_review(dict(witness,result=name),ticket,edge))
        self.assertFalse(_confirmed_review(witness,ticket,'pilot_c3'))
        self.assertFalse(_confirmed_review({},ticket,edge))
        self.assertFalse(_confirmed_review(None,ticket,edge))


if __name__=='__main__':
    unittest.main()
