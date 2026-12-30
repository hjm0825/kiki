"""S08 input and journal counterexamples. No SDK, controller or acceptance record."""
from copy import deepcopy
import unittest

from adapter.editable_world import object_id
from formal import digest
from .compiler import compile_case, verify
from .reroute import COMPACT, REACHABLE, Reroute, configure


class TestReachableInputs(unittest.TestCase):
    def test_original_and_both_supplements_have_independent_identities(self):
        ids=set()
        for slot in range(3733,3736):
            original=compile_case(slot)
            self.assertEqual(original['layer'],'能力缺口')
            self.assertEqual(original['rep'],slot-3732)
            self.assertNotIn('supplement',original)
            ids.add(original['case_sha256'])
            for version in (REACHABLE,COMPACT):
                extra=compile_case(slot,supplement=version)
                verify(extra)
                self.assertEqual((extra['layer'],extra['source']),('新增','P2-'+version))
                self.assertEqual(extra['display_id'],original['display_id']+'-'+version)
                profile=extra['reroute_profile']
                self.assertEqual(profile['original_slot'],slot)
                self.assertEqual(profile['reference_sha256'],digest(original['objects']))
                self.assertEqual(profile['fixture_sha256'],digest(extra['objects']))
                for name in ('slot','rep','cid','condition','inputs','positions','graph','sensor',
                             'timeout_ms','map_sha256','seed','sensor_seed','step_ms','program'):
                    self.assertEqual(extra[name],original[name],name)
                ids.add(extra['case_sha256'])
            self.assertEqual(original,compile_case(slot))
        self.assertEqual(len(ids),9)

    def test_compact_preserves_wall_and_does_not_cut_across_fork(self):
        original=compile_case(3733)
        first=compile_case(3733,supplement=REACHABLE)
        second=compile_case(3733,supplement=COMPACT)
        wall,post=second['objects']
        self.assertEqual([wall],original['objects'])
        self.assertNotEqual(first['objects'],[wall])
        self.assertNotEqual(wall['event'],post['event'])
        self.assertNotEqual(object_id(wall['command']),object_id(post['command']))
        edges={e['source_id']:e for e in second['graph']['edges']}
        main=edges['pilot_a_in']
        self.assertEqual(main['from'],edges['pilot_b0']['from'])
        self.assertEqual(main['from'],edges['pilot_c0']['from'])
        start,end=main['center'][0],main['center'][-1]
        obj=post['command']
        self.assertEqual((obj['yaw'],post['at_ms']),(0.,0))
        self.assertLess(start['x'],obj['x']-obj['length']/2)
        self.assertLess(obj['x']+obj['length']/2,end['x'])
        self.assertGreater(obj['y']-obj['width']/2,start['y']-main['right'])
        self.assertAlmostEqual(start['y']-(obj['y']+obj['width']/2),.87)
        self.assertGreater(wall['command']['x']-wall['command']['length']/2,end['x'])
        # This is the registered fixture, not proof that NAV used the alternative.
        self.assertEqual(digest(second['objects']),
                         '21891cb22a941744a6f76c95e31ca8aee0a8a96a3b4bf4557484646d9bfa851c')

    def test_reject_unregistered_and_relabelled_inputs(self):
        with self.assertRaises(ValueError):
            compile_case(3703,supplement=COMPACT)
        with self.assertRaises(ValueError):
            compile_case(3733,supplement='Q26-reachable-v3')
        altered=compile_case(3733)
        next(e for e in altered['graph']['edges'] if e['source_id']=='pilot_b0')['from']='other'
        with self.assertRaises(ValueError):
            configure(altered,COMPACT)
        for key,value in (('layer','能力缺口'),('supplement',REACHABLE),('rep',2)):
            case=compile_case(3733,supplement=COMPACT)
            case[key]=value
            case.pop('case_sha256')
            case['case_sha256']=digest(case)
            with self.assertRaises(ValueError):
                verify(case)


class TestTicketInputs(unittest.TestCase):
    """Exercise the stimulus boundary using small, explicit NAV readback fixtures."""
    def start(self,slot):
        r=Reroute(compile_case(slot,supplement=COMPACT),7)
        ctx=dict(map=11,stage=2,scene=9)
        pose=dict(x=191.8724,y=510.,yaw=0.,speed=0.)
        record=dict(id='closure-A',map=11,edge=r.edge,evidence=str(object_id(r.primary)),begin=.3,end=.37)
        def tick(ms,objects=None,**state):
            seen=dict(complete=True,header=dict(source='perception',context=ctx,stamp_ms=ms,expires_ms=ms+50),
                      objects=[dict(id=object_id(r.primary))] if objects is None else objects)
            cmd=r.next(ms,ctx,seen,pose)
            events=r.observe(ms,ctx,seen,pose,dict(product=dict(reroute=state,blocked_since_ns=44950000000)))
            return cmd,events
        self.assertEqual(tick(54900,active=[dict(record,evidence='other')]),({},[]))
        self.assertEqual(tick(54950,active=[record]),({},[]))
        self.assertEqual(r.selected,record['id'])
        return r,tick

    def ticket(self,slot):
        r,tick=self.start(slot)
        original=dict(context=dict(map=11,stage=2,scene=9),request='request/1',
                      from_route=1,digest='a'*32,expires_ns=65000000000)
        cmd,events=tick(55000,pending=deepcopy(original))
        self.assertEqual(cmd['op'],'request')
        self.assertEqual(events,[])
        self.assertIn(cmd['id'],r.summary()['unconfirmed'])
        return r,tick,original

    def test_no_invented_ticket_authorization_or_receipt(self):
        r,tick=self.start(3733)
        request,events=tick(55000)
        self.assertEqual(events,[])
        self.assertEqual(tick(55050),({},[]))
        self.assertIn('pending_authorization',r.summary()['missing'])
        self.assertEqual(r.summary()['unconfirmed'],[request['id']])
        self.assertFalse(any(s['kind']=='ack' for s in r.trace))
        r,tick,ticket=self.ticket(3739)
        self.assertEqual(tick(55050,pending=ticket),({},[]))
        self.assertEqual(set(r.sent),{'request'})

    def test_one_stale_selector_at_a_time(self):
        for slot,path in ((3742,'context.stage'),(3745,'from_route'),(3748,'context.map'),
                          (3751,'context.scene'),(3754,'request'),(3757,'digest')):
            with self.subTest(slot=slot):
                r,tick,ticket=self.ticket(slot)
                cmd,events=tick(55050)
                self.assertEqual(events,[])
                self.assertEqual(cmd['op'],'authorize')
                self.assertEqual(r.first_ticket,ticket)
                altered=deepcopy(cmd['ticket'])
                left,right=altered,ticket
                keys=path.split('.')
                for k in keys[:-1]:
                    left,right=left[k],right[k]
                self.assertNotEqual(left[keys[-1]],right[keys[-1]])
                left[keys[-1]]=right[keys[-1]]
                self.assertEqual(altered,ticket)

    def test_expired_and_repeated_actions_retain_exact_issued_ticket(self):
        r,tick,ticket=self.ticket(3760)
        for ms in range(55050,65000,50):
            self.assertEqual(tick(ms),({},[]))
        expired,events=tick(65000)
        self.assertEqual(expired['ticket'],ticket)
        self.assertEqual(events,[])
        self.assertEqual(expired['source_ms']*1000000,ticket['expires_ns'])
        r,tick,ticket=self.ticket(3763)
        initial,events=tick(55050)
        again,repeat_events=tick(55100)
        self.assertEqual((initial['ticket'],again['ticket']),(ticket,ticket))
        self.assertNotEqual(initial['id'],again['id'])
        self.assertEqual(events+repeat_events,[])
        self.assertIn(again['id'],r.summary()['unconfirmed'])
        self.assertEqual(tick(55150),({},[]))

    def test_ack_requires_bound_source_and_evidence(self):
        for mismatch in (dict(id='wrong'),dict(source_ms=55000),dict(op='clear'),dict(evidence={})):
            r,tick,_=self.ticket(3733)
            ack=dict(id=r.sent['request']['id'],op='request',source_ms=55050,
                     status='rejected',reason='unreachable:B',evidence=dict(route=1))
            ack.update(mismatch)
            with self.assertRaises(ValueError):
                tick(55050,ack=ack)
            self.assertIn(r.sent['request']['id'],r.summary()['unconfirmed'])

    def test_unbound_ticket_cannot_start_physical_clear(self):
        r,tick,_=self.ticket(3796)
        self.assertEqual(r.physical(55050),[])
        self.assertIn('late_authorization_request',r.summary()['missing'])
        self.assertEqual(tick(55050),({},[]))

    def clear_start(self):
        r,tick=self.start(3796)
        request=r.case['display_id']+'/request'
        ticket=dict(context=dict(map=11,stage=2,scene=9),request=request+'/1',
                    from_route=1,digest='a'*32,expires_ns=65000000000)
        ack=dict(id=request,op='request',source_ms=55000,status='applied',
                 reason='awaiting_user_approval',evidence=dict(route=1))
        cmd,events=tick(55000,pending=deepcopy(ticket),ack=ack,route=1,status='awaiting_approval')
        self.assertEqual((cmd['id'],events),(request,[]))
        actions=r.physical(55050)
        self.assertEqual({a['event'] for a in actions},{'q26_clear','q26_flank_clear'})
        replies=[dict(event=a['event'],effective_ms=55050,error='',scene_epoch=a['scene_epoch'],
                      command=deepcopy(a['command'])) for a in actions]
        return r,tick,ticket,replies

    def test_partial_or_misbound_physical_clear_cannot_authorize(self):
        r,tick,_,replies=self.clear_start()
        r.world(55050,dict(results=replies[:1],entities=[]))
        self.assertIn('q26_partial_clear',r.summary()['missing'])
        self.assertEqual(tick(55050),({},[]))
        self.assertIsNone(r.removed)
        for mismatch in (dict(scene_epoch=8),dict(command=dict(op='remove',id=29))):
            r,tick,_,replies=self.clear_start()
            replies[1].update(mismatch)
            with self.assertRaises(ValueError):
                r.world(55050,dict(results=replies,entities=[]))
            self.assertIsNone(r.removed)

    def test_late_requires_clear_ack_sensor_and_matching_route_state(self):
        for fault in ('missing','rejected','sensor','locked','active','pending','other_route','no_state','ok'):
            with self.subTest(fault=fault):
                r,tick,ticket,replies=self.clear_start()
                r.world(55050,dict(results=replies,entities=[]))
                state=dict(active=[],pending=None,route=1,locked=False)
                if fault!='missing':
                    state['ack']=dict(id=r.case['display_id']+'/clear',op='clear',source_ms=55050,
                                      status='rejected' if fault=='rejected' else 'applied',
                                      reason='cleared_by_operator_recheck_path',evidence=dict(active=[]))
                clear,events=tick(55050,objects=None if fault=='sensor' else [],**state)
                self.assertEqual((clear['op'],events),('clear',[]))
                if fault in ('missing','rejected','sensor'):
                    self.assertEqual(tick(55100,objects=[],**{**state,'ack':None}),({},[]))
                    if fault=='sensor':
                        self.assertEqual(r.disappeared,55100)
                    else:
                        self.assertIn('late_authorization_clear_ack',r.summary()['missing'])
                    continue
                self.assertEqual(r.summary()['operator_clear_ms'],55050)
                if fault=='ok':
                    late,events=tick(55100,objects=[])
                    self.assertEqual((late['op'],late['ticket']),('authorize',ticket))
                    self.assertEqual(events,[])
                    self.assertIn(late['id'],r.summary()['unconfirmed'])
                    continue
                # A successful clear receipt is insufficient if the next NAV view is missing or invalid.
                r.out.pop('ack')
                if fault=='locked': r.out['locked']=True
                if fault=='active': r.out['active']=[dict(id=r.selected)]
                if fault=='pending': r.out['pending']=ticket
                if fault=='other_route': r.out['route']=2
                if fault=='no_state': r.out={}
                self.assertIn('late_authorization_route',r.summary()['missing'])
                self.assertEqual(tick(55100,objects=[]),({},[]))
