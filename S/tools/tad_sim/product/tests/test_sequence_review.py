"""Offline unit checks for read-only engineering review. No recorded inputs are written."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from product import sequence_review as review


def fixture():
    case=dict(slot=2092,rep=1,category='S04',layer='核心',clause='Q22.9',supported=True,
              source='S-Q28-R1',step_ms=50,timeout_ms=90000,case_id='example',cid='c'*64)
    row=dict(complete=True,recomputed=True,passed=False,slot=2092,case_id='example',
             repeat=1,condition_hash=case['cid'])
    return case,row


class SequenceInput(TestCase):
    def test_only_bound_engineering_rows_link(self):
        case,row=fixture()
        for first,(clause,ms) in review._SCOPE.items():
            for rep in (1,2,3):
                c=dict(case,slot=first+rep-1,rep=rep,clause=clause,timeout_ms=ms)
                self.assertTrue(review.eligible(c,dict(row,slot=c['slot'],repeat=rep)))
        for key,value in [('slot',2093),('repeat',True),('scope_issue','x'),('condition_issue','x'),
                          ('receipt_issue','x'),('complete',False),('recomputed',1),('passed',True),
                          ('condition_hash','d'*64),('case_id','unused')]:
            self.assertFalse(review.eligible(case,dict(row,**{key:value})))
        for key,value in [('slot',None),('clause','Q22.7'),('layer','新增'),('source','local'),
                          ('step_ms',100),('timeout_ms',50000),('supplement','x'),('supported',False)]:
            self.assertFalse(review.eligible(dict(case,**{key:value}),row))

    def test_no_missing_proof_is_replaced_with_an_increment(self):
        self.assertEqual(review._increments([],None),[])
        self.assertEqual(review._increments([],{}),[])

    def test_increased_brake_is_not_a_new_onset(self):
        def frame(t,s,v,a,b):
            return dict(sim_ms=t,objects=[dict(speed=s)],speed=v,acceleration=a,
                        p2=dict(control=dict(target_speed=s,throttle=0.,brake=b,
                            receipt=dict(accepted=True,header=dict(sequence=t//50+1)))),
                        control=dict(accepted=True,throttle=0.,brake=.1,source_ms=t-50))
        frames=[frame(0,1.,1.1,-.1,.01),frame(50,.9,1.095,-.1,.1),frame(100,.8,1.08,-.3,.13)]
        evidence=dict(cycles=[dict(brake_ms=50,stop_ms=100,measured_brake_ms=None)])
        view=review._increments(frames,evidence)[0]
        self.assertEqual((view['command_ms'],view['applied_ms'],view['sequence']),(50,100,2))
        self.assertIsNone(evidence['cycles'][0]['measured_brake_ms'])
        for key,value in [('brake',.08),('source_ms',100),('accepted',False),('throttle',.01)]:
            rows=deepcopy(frames)
            rows[-1]['control'][key]=value
            self.assertEqual(review._increments(rows,evidence),[None])

    def test_physical_motion_not_hold_anchor(self):
        pts=[dict(pose=dict(x=x,y=0.)) for x in (0.,.1)]
        hold=dict(state=4,intent='FOLLOW')
        self.assertEqual(review._speed_layers({},pts,hold,{})[-2:],[None,None])
        length,cap=review._speed_layers({},pts,dict(hold,state=3),{})[-2:]
        self.assertAlmostEqual(length,.1)
        self.assertAlmostEqual(cap,.03)

    def test_no_access_to_unbound_or_non_diagnostic_sources(self):
        for token in ('','0'*31,'b'*32):
            with self.assertRaises(ValueError):
                review.read_sequence(SimpleNamespace(),token)

    def test_first_frame_has_no_applied_request(self):
        control=dict(throttle=0.,brake=1.,receipt=dict(stopped=False,accepted=True))
        frame=dict(sim_ms=0,speed=0.,objects=[],control=dict(accepted=False,brake=1.,source_ms=None),
                   p2=dict(decision={},control=control))
        data=dict(zip(review._NAMES,review._motion(frame,None,None)))
        self.assertIsNone(data['applied_source_ms'])
        self.assertIsNone(data['target_mps'])
        self.assertIsNone(data['travel_m'])
        self.assertEqual(data['requested_brake'],1.)
        self.assertIsNone(data['applied_brake'])

