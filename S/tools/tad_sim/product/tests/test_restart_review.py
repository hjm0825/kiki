"""Synthetic inputs exercise isolation and presentation only."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from copy import deepcopy
from product import restart_review as review
from product.service import Product
from p2_product.cases import compile_case
from p2_product.scenarios import digest


def frame():
    lead=dict(id=(3<<30)+1,speed=0.,x=168.,source_ms=0,kind='vehicle')
    world=dict(ms=0,token='a',epoch=1,entities=[deepcopy(lead)],
               s04=dict(projected=dict(zip(review._PROJECTIONS,[-.75,-5.,-7.5,-10.],strict=True))))
    u=dict(receipt=dict(accepted=True,stopped=False),throttle=0.,brake=1.)
    return dict(sim_ms=0,x=160.,y=400.,speed=0.,acceleration=0.,objects=[lead],world=world,
                clearance=5.,swept_clearance_lower_m=5.,control=dict(accepted=False,source_ms=None),
                p2=dict(context=dict(task='a',epoch=1),decision=dict(product={}),control=u))


class RestartReview(TestCase):
    def test_first_tick_does_not_invent_motion_or_permission(self):
        row=dict(zip(review._NAMES,review._sample(frame(),None),strict=True))
        self.assertEqual(len(row),33)
        for key in ('left','right','overtake','cause','intent','station_m','block','elapsed_ms',
                    'lp_target','target_mps','applied_source_ms','applied_brake','travel_m'):
            self.assertIsNone(row[key],key)
        self.assertEqual([row[x] for x in ('line_m','head_tail_m','head_head_m','tail_head_m')],
                         [-.75,-5.,-7.5,-10.])

    def test_world_or_cursor_not_a_source_of_lp_decisions(self):
        for change in (lambda x:x['world'].update(token='b'),lambda x:x['world'].update(ms=50),
                       lambda x:x['objects'][0].update(id=2),lambda x:x['objects'][0].update(speed=1),
                       lambda x:x['world']['s04']['projected'].update({'两车头平齐':False}),
                       lambda x:x['p2']['decision']['product'].update(lp={'diagnostics':
                             ['wait_reason_unverified:3221225473','wait_reason_unverified:3221225473']})):
            f=frame()
            change(f)
            with self.assertRaises(ValueError):
                review._sample(f,None)

    def test_slots_keep_their_own_layer_and_repeat(self):
        for n in range(2278,2302):
            c=compile_case(n)
            row=dict(slot=n,repeat=c['rep'],case_id=c['case_id'],condition_hash=c['cid'],layer=c['layer'],
                     complete=True,recomputed=True,passed=False)
            self.assertTrue(review.eligible(c,row))
            for k,v in [('layer','扩展' if row['layer']=='核心' else '核心'),('slot',n+1),('repeat',True),
                        ('passed',True),('complete',False),('recomputed',False),('condition_issue','wrong'),
                        ('receipt_issue','changed'),('scope_issue','different')]:
                self.assertFalse(review.eligible(c,dict(row,**{k:v})),k)
            bad=dict(c,requirements=[])
            bad.pop('case_sha256')
            bad['case_sha256']=digest(bad)
            self.assertFalse(review.eligible(bad,row))

    def test_endpoint_requires_one_engineering_record(self):
        name='b'*32
        service=SimpleNamespace(historical=False,catalog=SimpleNamespace(diagnostics=True))
        with patch.object(review,'read_restart',return_value={'sample':1}) as read:
            for bad in ({},{'run_id':['..']},{'run_id':[name,name]},{'run_id':[name],'other':[]},
                        {'run_id':name}):
                with self.assertRaises(ValueError):
                    Product.get(service,'/api/p2/restart-review',bad)
            service.historical=True
            with self.assertRaises(ValueError):
                Product.get(service,'/api/p2/restart-review',{'run_id':[name]})
            service.historical=False
            service.catalog.diagnostics=False
            with self.assertRaises(ValueError):
                Product.get(service,'/api/p2/restart-review',{'run_id':[name]})
            read.assert_not_called()
            service.catalog.diagnostics=True
            self.assertEqual(Product.get(service,'/api/p2/restart-review',{'run_id':[name]}),{'sample':1})
            read.assert_called_once_with(service.catalog,name)

    def test_untrusted_catalog_is_rejected(self):
        for catalog in (None,SimpleNamespace(diagnostics=True)):
            with self.assertRaises(ValueError):
                review.read_restart(catalog,'d'*32)
