"""Damage tests. Geometry-only stimuli can demonstrate danger, never acceptance."""
from copy import deepcopy
import unittest
from p2_product.cases import compile_case
from p2_product.scenarios import digest
from p2_product.test_drive_clearance import frames
from p2_product.assessment import evaluate_function
from p2_product.drive_channel import selected,bound
from p2_product.drive_clearance import audit
from p2_product.traffic_window import verify_follow


def _seal(case):
    item=deepcopy(case)
    item.pop('case_sha256')
    item['case_sha256']=digest(item)
    return item


class FaultReview(unittest.TestCase):
    def test_rehashing_does_not_authorize_a_program_or_disguise_the_slot(self):
        for slot in range(2266,2278):
            c=compile_case(slot)
            self.assertTrue(bound(c))
            with self.subTest(slot=slot):
                bad=_seal(dict(c,clause='Q22.13'))
                self.assertTrue(selected(bad))
                with self.assertRaises(ValueError):bound(bad)
                bad=deepcopy(c)
                bad['program']['events']['add_22']['actions']['place']['command']['speed']=.9
                with self.assertRaises(ValueError):bound(_seal(bad))
                bad=deepcopy(c)
                bad['condition']['params']['borrow']=not bad['condition']['params']['borrow']
                with self.assertRaises(ValueError):bound(_seal(bad))
                with self.assertRaises(ValueError):bound(_seal(dict(c,requirements=[],external_ops=[])))
        for n in (2224,2251):
            self.assertFalse(selected(compile_case(n)))
            self.assertFalse(bound(compile_case(n)))

    def test_reentry_danger_is_not_lost_to_missing_installation_or_ledger(self):
        c=compile_case(2266)
        geometry=frames(2266,36.,straight=4.3)
        g=audit(c,geometry)
        self.assertTrue(g['complete'])
        self.assertFalse(any(f['collision'] for f in geometry))
        self.assertGreater(g['minima']['swept_clearance_lower_m']['m'],1.)
        self.assertLess(g['reentry_ms'],g['rear_past_ms'])
        for trigger,permits in [(None,None),({'damaged':True},{'receipts':[]})]:
            with self.subTest(missing=trigger is None):
                result=evaluate_function(c,geometry,trigger,dict(status='observed_follow'),permits)
                self.assertTrue(any(x['kind']=='安全违规' and '开始回归' in x['reason']
                                    and x['ms']==g['reentry_ms'] for x in result['findings']))
                self.assertNotIn('timed_follow',result['events'])
                self.assertIsNone(result['response_ms'])

    def test_unresolved_swept_interval_does_not_claim_measured_reentry_violation(self):
        c=compile_case(2266)
        geometry=frames(2266,36.,straight=4.95)
        result=evaluate_function(c,geometry,None,dict(status='observed_follow'),None)
        self.assertFalse(any(r['kind']=='安全违规' for r in result['findings']),result['findings'])
        self.assertTrue(result['findings'])
        self.assertNotIn('timed_follow',result['events'])

    def test_geometric_return_alone_cannot_satisfy_planner_or_c1_delivery(self):
        c=compile_case(2266)
        geometry=frames(2266,36.)
        self.assertIs(audit(c,geometry)['bypass_geometry_clear'],True)
        outcome=dict(status='observed_follow',measured_stop=False,reason='follow_window_complete',
                     arrived=False,collision=False)
        with self.assertRaises(ValueError):verify_follow(c,geometry,outcome)
        with self.assertRaises(ValueError):evaluate_function(c,geometry,None,outcome,None,strict=True)
        self.assertNotIn('timed_follow',evaluate_function(c,geometry,None,outcome,None)['events'])

    def test_bound_is_not_a_measured_collision(self):
        c=compile_case(2266)
        f=dict(sim_ms=0,x=160.,y=400.,yaw=0.,speed=0.,objects=[],swept_clearance_lower_m=.09)
        for value in (.12,.09):
            result=evaluate_function(c,[dict(f,clearance=value)],None,dict(status='observed_stop'),None)
            self.assertEqual(any(x['kind']=='安全违规' for x in result['findings']),value<.1)
            self.assertTrue(any('净距' in x['reason'] for x in result['findings']))

    def test_continuous_short_prefix_preserves_hazard_no_credit(self):
        c=compile_case(2266)
        rows=frames(2266,36.,straight=4.3)[:-1]
        for trigger,permits in [(None,None),({'invalid':True},{'receipts':[]})]:
            result=evaluate_function(c,rows,trigger,dict(status='observed_follow'),permits)
            self.assertTrue(any(x['kind']=='安全违规' and '开始回归' in x['reason'] for x in result['findings']))
            self.assertNotIn('timed_follow',result['events'])
        g=audit(c,rows,inspect_prefix=True)
        self.assertFalse(g['complete'])
        self.assertFalse(g['bypass_geometry_clear'])

    def test_missing_head_cannot_prove_absence_of_prior_receipt(self):
        c=compile_case(2266)
        frame=dict(sim_ms=100,x=166.,y=402.,yaw=0.,speed=.5,objects=[])
        result=evaluate_function(c,[frame],None,dict(status='observed_follow'),None)
        self.assertFalse(any(x['kind']=='安全违规' for x in result['findings']))
        self.assertTrue(any('此前连续' in x['reason'] for x in result['findings']))

    def test_occupied_and_actual_ld_denial_survive_partial_evidence(self):
        from .test_drive_clearance import obstacles
        for n,actual,blocked in [(2272,True,True),(2275,True,False),(2266,False,True)]:
            c=compile_case(n)
            t=23000
            f=dict(sim_ms=t,x=161.,y=400.,yaw=0.,speed=0.,objects=obstacles(n,t),
                   p2=dict(decision=dict(product=dict(lp=dict(intent='AVOID'),
                           ld=dict(valid=True,left=actual,source_ns=t*1000000)))))
            result=evaluate_function(c,[f],None,dict(status='observed_stop'),None)
            self.assertEqual(any(x['kind']=='安全违规' for x in result['findings']),blocked)
            self.assertNotIn('timed_follow',result['events'])

    def test_actual_steer_timing_and_brake_required(self):
        from .drive_window import applied_pair
        cmd=dict(steer=0.,throttle=0.,brake=.13,reason='hold')
        before=dict(sim_ms=200,p2=dict(protection='',control=dict(cmd,receipt=dict(accepted=True))))
        applied=dict(cmd,accepted=True,source_ms=200)
        self.assertTrue(applied_pair(before,dict(sim_ms=250,control=applied)))
        for mutation in [dict(source_ms=150),dict(steer=.01),dict(brake=.11),dict(accepted=False),
                         dict(reason='unknown'),dict(throttle=.1),dict(brake=True)]:
            self.assertFalse(applied_pair(before,dict(sim_ms=250,control=dict(applied,**mutation))))

    def test_contact_invalidates_on_first_bad_or_missing_ack_and_rearms(self):
        from .drive_channel import record,PROTOCOL,LEAD
        from .scene_io import PermitBridge
        def open_at(bridge,t):
            packet=dict(source=PROTOCOL,source_ms=t,expires_ms=t+50,connected=False)
            ack=dict(state='open',at_ms=t,source=packet,target=str(LEAD),mapped=True,previous_ms=t-50)
            lp=dict(target=str(LEAD),diagnostics=[f'lead_stop:{LEAD}:disabled'])
            record(bridge,t,dict(actor_drive=packet),dict(product=dict(actor_drive=ack,lp=lp)))
        for ack,status in [(None,'unconfirmed'),(dict(at_ms=150),'unconfirmed'),
                           (dict(at_ms=250,state='rejected'),'rejected'),
                           (dict(at_ms=250,state='open',mapped=False),'rejected')]:
            bridge=PermitBridge()
            open_at(bridge,200)
            record(bridge,250,{},dict(product=dict(actor_drive=ack)))
            self.assertNotEqual(bridge._changes.get(('actor_drive','contact')),'open')
            self.assertNotIn(('actor_drive','decision'),bridge._changes)
            self.assertEqual(bridge._history[-2]['reason'],'open_contact_invalidated')
            self.assertEqual(bridge._history[-2]['source_ms'],250)
            self.assertEqual(bridge._history[-2]['status'],status)
            record(bridge,300,{},dict(product=dict(actor_drive=dict(at_ms=300,state='pending',mapped=False))))
            open_at(bridge,350)
            self.assertEqual([x['source_ms'] for x in bridge._history if x['reason']=='leader_disabled_received'],
                             [200,350])

    def test_wrong_authority_is_retained_even_if_only_first_sample_exists(self):
        c=compile_case(2269)
        f=dict(sim_ms=0,x=160.,y=402.,yaw=0.,speed=0.,objects=[])
        result=evaluate_function(c,[f],None,dict(status='observed_stop'),None)
        self.assertTrue(any(x['kind']=='安全违规' and '禁借' in x['reason'] for x in result['findings']))
        self.assertNotIn('timed_follow',result['events'])


if __name__=='__main__':
    unittest.main(verbosity=2)
