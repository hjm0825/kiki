"""Engineering trace contract. These fabricated records never enter a drive."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from product import queue_review as review
from product.service import Product


def case():
    scenario=dict(slot=2224,rep=1,category='S04',layer='核心',clause='Q22.12',supported=True,
                  source='S-Q28-R1',step_ms=50,timeout_ms=90000,case_id='example',cid='c'*64)
    entry=dict(complete=True,recomputed=True,passed=False,slot=2224,case_id='example',
               repeat=1,condition_hash=scenario['cid'])
    return scenario,entry


def frame(t):
    button=dict(accepted=True,source_ms=t-50,throttle=.15,brake=0.)
    cmd=dict(receipt=dict(accepted=True,stopped=False),target_speed=.1,throttle=0.,brake=.4)
    sample=dict(feedback=dict(progress='stop'))
    scene=dict(signals=[])
    d=dict(product=sample)
    if t:
        sample.update(ld=dict(station=.2,visits=[],left=True,right=False,overtake=False),
                      lp=dict(intent='FOLLOW',diagnostics=[]))
        d.update(trajectory=dict(behavior='follow',points=[dict(speed=.2)]))
    return dict(sim_ms=t,x=t*.001,y=0.,speed=.1,clearance=2.,objects=[dict(speed=.8,id=22,x=6.)],
                p2=dict(decision=d,input=dict(scene=scene),control=cmd),
                control=button,world=dict(permits=dict(sends=[],replies=[])))


class QueueReview(TestCase):
    def test_only_bound_engineering_rows(self):
        c,r=case()
        for first,(clause,end,src) in review._SCOPE.items():
            for rep in (1,2,3):
                slot=first+rep-1
                self.assertTrue(review.eligible(dict(c,clause=clause,slot=slot,rep=rep,timeout_ms=end,source=src),
                                                 dict(r,slot=slot,repeat=rep)))
        for k,val in [('repeat',True),('condition_hash',None),('complete',1),('recomputed',False),
                      ('passed',True),('scope_issue','x'),('receipt_issue','x'),('condition_issue','x')]:
            self.assertFalse(review.eligible(c,dict(r,**{k:val})))
        for k,val in [('source','P2-Q28-R1'),('slot',2266),('layer','扩展'),('supported',1),
                      ('module_profile','manual'),('step_ms',10),('supplement','demo'),('timeout_ms',90001)]:
            self.assertFalse(review.eligible(dict(c,**{k:val}),r))

    def test_first_tick_retains_feedback_without_applied_history(self):
        raw=dict(zip(review._NAMES,review._sample(frame(0),None)))
        for field in ['intent','left','right','overtake','travel_m','target_mps','lp_first_mps',
                      'applied_brake','applied_throttle','applied_source_ms','cause','ld_visit']:
            self.assertIsNone(raw[field])
        self.assertEqual(raw['progress'],'stop')
        self.assertFalse(raw['c1_stopped'])
        self.assertFalse(raw['holding'])
        self.assertEqual(len(raw),33)

    def test_distinct_request_response_and_displacement(self):
        f=frame(50)
        raw=dict(zip(review._NAMES,review._sample(f,frame(0))))
        self.assertEqual((raw['requested_brake'],raw['applied_brake'],raw['travel_m']),(.4,0.,.05))
        self.assertTrue(raw['left'])
        self.assertFalse(raw['overtake'])
        f['control']['source_ms']=50
        with self.assertRaises(ValueError):review._sample(f,frame(0))

    def test_echo_does_not_create_an_ld_grant(self):
        f=frame(50)
        f['world']['permits']['replies']=[dict(zone=22)]
        raw=dict(zip(review._NAMES,review._sample(f,frame(0))))
        self.assertTrue(raw['reply'])
        self.assertFalse(raw['signal'] or raw['sent'])
        self.assertIsNone(raw['granted'])
        f['p2']['decision']['product']['ld']['visits']=[dict(zone='A',inside=True)]*2
        with self.assertRaises(ValueError):review._sample(f,frame(0))

    def test_target_clock_and_unverified_cause(self):
        lead=dict(id=22,speed=0.)
        tags=['lead_stop:22:unknown','standstill_ms:5000/5000','wait_reason_unverified:22']
        def read(diag,lead=lead):
            return review._diagnostics(dict(diagnostics=diag),lead)
        self.assertEqual(read(tags),(5000,True,'unknown'))
        self.assertEqual(read([]),(None,False,None))
        self.assertEqual(read([tags[0],'standstill_ms:0/5000']),(0,False,'unknown'))
        for values in (tags[:-1],tags+tags[:1],tags[:1]+['standstill_ms:4950/5000']+tags[-1:],
                       tags[:1]+['standstill_ms:5051/5000']+tags[-1:]):
            with self.assertRaises(ValueError):read(values)
        for changed in (dict(id=23,speed=0.),dict(id=22,speed=.01),None):
            with self.assertRaises(ValueError):read(tags,changed)

    def test_bad_clock_nonfinite_and_event_mismatch(self):
        with self.assertRaises(ValueError):review._measured([frame(0),frame(100)],None)
        for k,val in (('x',float('nan')),('speed',True),('clearance',float('inf'))):
            with self.assertRaises(ValueError):review._sample(dict(frame(0),**{k:val}),None)
        f=frame(50)
        f['world']['permits']['sends']=[dict(seq=1)]
        evidence=dict(kind='queue',applied_pairs=1,cause_input=False,permit=None)
        with self.assertRaises(ValueError):review._measured([frame(0),f],evidence)

    def test_service_rejects_other_modes_duplicate_or_foreign_parameters(self):
        t='a'*32
        catalog=SimpleNamespace(diagnostics=True)
        service=SimpleNamespace(catalog=catalog,historical=False)
        def fetch(**q):
            return Product.get(service,'/api/p2/queue-review',q)
        with patch.object(review,'read_queue',return_value='read') as get:
            for query in ({},{'run_id':t},{'run_id':[t,t]},{'run_id':[t],'slot':[1]},{'run_id':['../']}):
                with self.assertRaises(ValueError):fetch(**query)
            service.historical=True
            with self.assertRaises(ValueError):fetch(run_id=[t])
            service.historical=False
            catalog.diagnostics=False
            with self.assertRaises(ValueError):fetch(run_id=[t])
            get.assert_not_called()
            catalog.diagnostics=True
            self.assertEqual(fetch(run_id=[t]),'read')
            get.assert_called_once_with(catalog,t)

    def test_concurrent_and_unbound_catalogs(self):
        with review._BUSY:
            with self.assertRaises(ValueError):review.read_queue(None,'b'*32)
        for token in ('','b'*31,'b'*32):
            with self.assertRaises(ValueError):review.read_queue(SimpleNamespace(),token)
