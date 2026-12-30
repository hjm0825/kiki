"""Synthetic receipt damage tests. No simulator, service or recording is started."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from copy import deepcopy
from product import drive_review as review
from product.service import Product


def frame(t):
    ctrl=dict(brake=.12,throttle=0.,steer=0.,reason='follow')
    ack=dict(state='absent',mapped=False,at_ms=t)
    lp=dict(target='3221225494',intent='FOLLOW',scores=[],diagnostics=[])
    reading=dict(source_ms=t,actor_id=3221225494,token='one',epoch=1,connected=True)
    d=dict(product=dict(actor_drive=ack,lp=lp))
    return dict(sim_ms=t,x=1.,y=0.,speed=.1,clearance=2.,swept_clearance_lower_m=1.9,acceleration=0.,
                actor_drive=dict(reading=reading),control=dict(ctrl,accepted=True,source_ms=t-50),
                p2=dict(decision=d,context=dict(task='one',epoch=1),protection='',
                        input=dict(scene=dict(actor_drive=None),observations=dict(objects=[])),
                        control=dict(ctrl,receipt=dict(accepted=True,stopped=False))))


def geometry(t):
    return dict(sim_ms=t,ego_x_m=1.,ego_mps=.1,ego_front_x_m=2.,lead_x_m=6.,lead_mps=1.,
                lead_rear_x_m=4.,side_mps=None,side_x_m=None,side_rear_minus_lead_front_m=None,
                longitudinal_slot_excess_m=None,section_blocked=False)


class DriveReview(TestCase):
    def test_only_existing_groups_with_unchanged_programs(self):
        from p2_product.cases import compile_case
        for slot in range(2266,2278):
            c=compile_case(slot)
            r=dict(complete=True,recomputed=True,passed=False,slot=slot,repeat=c['rep'],
                   case_id=c['case_id'],condition_hash=c['cid'])
            self.assertTrue(review.eligible(c,r))
            for k,v in [('complete',False),('repeat',True),('scope_issue','x'),('recomputed',False),
                        ('condition_hash','a'*64),('receipt_issue','x'),('passed',True)]:
                self.assertFalse(review.eligible(c,dict(r,**{k:v})))
            self.assertFalse(review.eligible(dict(c,program={}),r))
            self.assertFalse(review.eligible(dict(c,source='altered'),r))
        self.assertFalse(review._bound(compile_case(2251)))

    def test_command_is_not_an_application(self):
        a,b=frame(0),frame(50)
        values=dict(zip(review._NAMES,review._sample(b,a,geometry(50)),strict=True))
        self.assertEqual(len(values),41)
        self.assertEqual(values['applied_source_ms'],0)
        self.assertIsNone(values['offer'])
        self.assertIs(values['contact'],True)
        for k,v in [('source_ms',50),('brake',.3),('steer',.01),('reason','other')]:
            with self.subTest(k=k),self.assertRaises(ValueError):
                review._sample(dict(b,control=dict(b['control'],**{k:v})),a,geometry(50))

    def test_physical_contact_cannot_supply_the_planner_diagnosis(self):
        a,b=frame(0),frame(50)
        b['actor_drive']['reading']['connected']=False
        row=dict(zip(review._NAMES,review._sample(b,a,geometry(50)),strict=True))
        self.assertIs(row['contact'],False)
        self.assertIsNone(row['offer'])
        self.assertIsNone(row['cause'])
        self.assertIs(row['mapped'],False)
        b['p2']['decision']['product']['lp']['diagnostics']=['lead_stop:3221225494:disabled']
        with self.assertRaises(ValueError):review._sample(b,a,geometry(50))

    def test_damaged_source_and_score_cannot_be_shown(self):
        a,b=frame(0),frame(50)
        for key,val in [('source_ms',0),('token','other'),('epoch',3),('actor_id',42)]:
            x=deepcopy(b)
            x['actor_drive']['reading'][key]=val
            with self.assertRaises(ValueError):review._sample(x,a,geometry(50))
        b['p2']['decision']['product']['lp']['diagnostics']=['disabled_blocked:3221225494:bogus']
        with self.assertRaises(ValueError):review._sample(b,a,geometry(50))

    def test_service_rejects_other_modes_duplicate_or_foreign_parameters(self):
        t='a'*32
        catalog=SimpleNamespace(diagnostics=True)
        service=SimpleNamespace(catalog=catalog,historical=False)
        def fetch(**q):
            return Product.get(service,'/api/p2/drive-review',q)
        with patch.object(review,'read_drive',return_value='read') as get:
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
            with self.assertRaises(ValueError):review.read_drive(None,'b'*32)
        for token in ('','b'*31,'b'*32):
            with self.assertRaises(ValueError):review.read_drive(SimpleNamespace(),token)
