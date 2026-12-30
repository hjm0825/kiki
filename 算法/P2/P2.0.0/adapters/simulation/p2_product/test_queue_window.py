"""Adversarial cases for the observation gate. All ego and C1 inputs are unit vectors."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from .cases import compile_case
from .dispatch_guard import _receipt_gate
from .queue_window import selected, bind, verify_road, _policy, _inputs, _receipt
from .scenarios import context, digest
from .test_sequence_follow import command
from .test_queue_actors import _samples
from .traffic_window import complete_follow, verify_follow


class TestQueueWindow(TestCase):
    def test_group_binding_and_rehashed_mismatch(self):
        for slot in range(2212,2278):
            case=compile_case(slot)
            take=2224<=slot<=2226 or 2251<=slot<=2253
            self.assertIs(selected(case),take)
            ctx=context('c'*32,case,'a'*64)
            if not take:
                self.assertRaises(ValueError,bind,case,ctx)
                continue
            self.assertEqual(bind(case,ctx),(case['clause'],case['timeout_ms']))
            for change in (dict(slot=slot+1),dict(rep=True),dict(layer='扩展'),dict(timeout_ms=30000),
                           dict(external_ops=[]),dict(sensor_seed=2),dict(supplement='alternate')):
                changed=dict(case,**change)
                del changed['case_sha256']
                changed['case_sha256']=digest(changed)
                self.assertRaises(ValueError,bind,changed,context('c'*32,changed,'a'*64))
            self.assertRaises(ValueError,bind,case,dict(ctx,vehicle=1))
        self.assertFalse(selected(dict(slot=2224.)))
        self.assertFalse(selected(dict(slot=True)))

    def test_only_controlled_groups_require_traffic_receipt(self):
        for n in range(2212,2239,3):
            case=compile_case(n)
            need=['traffic_permit'] if 'permission_interval_s' in case['condition']['params'] else []
            self.assertEqual(case['requirements'],need)
            self.assertEqual(case['external_ops'],need)

    def test_road_does_not_lend_right_or_allow_missing_link(self):
        for n in (2224,2251):
            case=compile_case(n)
            edge,=case['graph']['edges']
            pts=[dict(edge='pilot_follow',s=s,pose=dict(x=160.+s,y=400.,yaw=0.),
                      **{k:edge[k] for k in ('left','right','borrow_left','borrow_right','speed_limit')})
                 for s in (0.,90.,180.)]
            road=dict(edges=['pilot_follow'],samples=pts)
            verify_road(case,road)
            for diff in (dict(borrow_left=n!=2251),dict(borrow_right=True),dict(right=3.),
                         dict(speed_limit=1.6),dict(edge='other'),dict(s=90.2)):
                bad=deepcopy(road)
                bad['samples'][1].update(diff)
                self.assertRaises(ValueError,verify_road,case,bad)

    def test_receipt_and_inputs(self):
        case=compile_case(2251)
        ctx=context('a'*32,case,'1'*64)
        proof=_receipt(case,ctx,None,None)
        trigger=dict(receipts=[proof],permit_sends=0,permit_replies=0)
        archive=dict(receipts=[proof],sends=[],pending=[],received=[],replies_pending=0,publications_pending=0)
        self.assertEqual(_receipt(case,ctx,trigger,archive)['status'],'applied')
        for diff in (dict(source_ms=100),dict(status='rejected'),dict(id='borrowing_permission/road/100'),
                     dict(evidence=dict(proof['evidence'],source_ns=0)),
                     dict(evidence=dict(proof['evidence'],actual=dict(left=False,right=True,
                                                                   avoid=True,overtake=False)))):
            receipts=[dict(proof,**diff)]
            self.assertRaises(ValueError,_receipt,case,ctx,dict(trigger,receipts=receipts),archive)
            self.assertRaises(ValueError,_receipt,case,ctx,trigger,dict(archive,receipts=receipts))
        from .scene_io import build_scene
        scene=build_scene(case,ctx,50,dict(objects=[dict(id='3221225494',kind='vehicle')]),
                          dict(sim_ms=50),dict(ms=50),None)
        ld=dict(source_ns=50000000,deadline_ns=150000000,left=True,right=False,reverse=False,avoid=True,
                overtake=False,state=0,reason='clear',visits=[],station=.1,speed_limit=1.5)
        f=dict(x=160.1,world=dict(permits=dict(visits={},sends=[],replies=[],last_send=None,last_reply=None)),
               p2=dict(input=dict(scene=scene),decision=dict(product=dict(ld=ld,constraints=[]),constraints={})))
        _inputs(case,f,ctx,50)
        for mutate in (lambda a:a['input']['scene']['tracks'][0].update(halt='disabled'),
                       lambda a:a['input']['scene'].update(signals=[{}]),
                       lambda a:a['input']['scene']['road_policy'].update(overtake=True),
                       lambda a:a['decision']['product']['ld'].update(source_ns=0),
                       lambda a:a['decision']['product']['ld'].update(left=False,right=True)):
            bad=deepcopy(f)
            mutate(bad['p2'])
            self.assertRaises(ValueError,_inputs,case,bad,ctx,50)

    def test_missing_ledger_cannot_mask_early_crossing(self):
        from .queue_report import assess
        from .verdict_traffic import Audit
        a=Audit(compile_case(2224),{},None,None)
        a.frames=[SimpleNamespace(ld={},lp={},body=[(180.2,400.)],x=180.2,t=16500)]
        assess(a)
        self.assertEqual([x['kind'] for x in a.result['findings']],['安全违规','缺证'])
        self.assertFalse(a.events)
        a.strict=True
        self.assertRaises(ValueError,assess,a)

    def test_complete_endpoint_never_excuses_an_incomplete_interval(self):
        for n in (2224,2251):
            case,frames,ctx,trigger=_samples(n)
            f=frames[-1]
            end=f['sim_ms']
            u,v=command(f,ctx,3221225494,False)
            ld=u['product']['ld']
            ld.update(left=n==2251,state=0,visits=[])
            u.update(constraints={})
            u['product'].update(constraints=[])
            # _samples uses a tiny steering input so raw clearance and
            # station-based longitudinal reserve may differ.
            from .scenarios import SPEC
            actor,=f['objects']
            room=actor['x']-actor['length']/2-f['x']-SPEC['envelope_m']['front']-1.
            cap=max(0.,1.+.45*(room-1.5))
            lp=u['product']['lp']
            lp['headway'][0].update(available_m=room,original_mps=cap,limited_mps=cap)
            lp.update(terminal_s=1.+room,behavior_cap_mps=min(cap,1.2))
            args=(case,end,f,u,v)
            starts=trigger['events_first_ms']
            self.assertTrue(complete_follow(*args,event_starts=starts))
            self.assertFalse(complete_follow(*args,event_starts={}))
            self.assertFalse(complete_follow(case,end-50,f,u,v,event_starts=starts))
            for change in (lambda a,b:a['product']['ld'].update(left=n!=2251),
                           lambda a,b:a['product']['lp'].update(target='3221225496'),
                           lambda a,b:a['product']['lp'].update(intent='OVERTAKE'),
                           lambda a,b:b['receipt'].update(stopped=True)):
                d,c=deepcopy((u,v))
                change(d,c)
                self.assertFalse(complete_follow(case,end,f,d,c,event_starts=starts))
            for status in ('observed_stop','failed','observed_follow'):
                run=SimpleNamespace(manifest={'condition':case},outcome=dict(status=status))
                with patch('p2_product.route_chain.trace'), patch('p2_product.receipt_audit.verify_continuation') as gate:
                    self.assertRaises(ValueError,_receipt_gate,run,[{}],{})
                    gate.assert_not_called()
