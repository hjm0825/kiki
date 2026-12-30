"""Fault stimulus boundary checks only. No SDK, physical run or acceptance result."""
from copy import deepcopy
import unittest

from adapter.editable_world import object_id
from .compiler import compile_case, verify
from .reroute import COMPACT, REACHABLE, Reroute


class TestCommitFixture(unittest.TestCase):
    def test_post_fork_commit_challenge_is_separate_from_the_original(self):
        reference=compile_case(3733,supplement=COMPACT)
        hashes=set()
        for slot in (3814,3815,3816):
            original=compile_case(slot)
            extra=compile_case(slot,supplement=COMPACT)
            verify(extra)
            self.assertEqual((original['layer'],extra['layer']),('扩展','新增'))
            self.assertEqual(extra['reroute_profile']['original_slot'],slot)
            self.assertEqual(extra['condition']['params']['fault'],'候选提交失败')
            self.assertEqual(extra['external_ops'],['replan_fault'])
            self.assertEqual(extra['rep'],slot-3813)
            self.assertEqual(extra['objects'],reference['objects'])
            self.assertEqual(extra['graph'],reference['graph'])
            self.assertEqual(extra['objects'][:1],original['objects'])
            for field in ('condition','inputs','slot','cid','graph','positions','seed','sensor_seed',
                          'timeout_ms','trigger','external_ops','program','step_ms'):
                self.assertEqual(extra[field],original[field],field)
            hashes.update((original['case_sha256'],extra['case_sha256']))
            self.assertEqual(compile_case(slot),original)
            with self.assertRaises(ValueError):
                compile_case(slot,supplement=REACHABLE)
        self.assertEqual(len(hashes),6)
        for slot in (3811,3817,3820):
            with self.assertRaises(ValueError):
                compile_case(slot,supplement=COMPACT)


class TestBlockageReports(unittest.TestCase):
    """NAV fixture entries are injected only at the unit-test readback boundary."""
    def start(self,slot,version=None):
        r=Reroute(compile_case(slot,supplement=version),7)
        target=dict(id='A',edge=r.edge,begin=.1,end=.2,map=1,detected_ns=10000000000,
                    evidence=str(object_id(r.primary)),reason='confirmed_local_blockage')
        other=dict(target,id='B',edge='pilot_b0',evidence='independent',detected_ns=5000000000)
        def step(ms,active,reply=None):
            ctx=dict(map=1)
            frame=dict(x=191.87 if version else 201.15,y=510.,yaw=0.,speed=0.)
            cmd=r.next(ms,ctx,{},frame)
            state=dict(active=deepcopy(active))
            if reply:
                status,reason,attempts=reply
                state['ack']=dict(id=cmd['id'],op=cmd['op'],source_ms=ms,status=status,reason=reason,
                                  evidence=dict(active=deepcopy(active),attempts=attempts))
            observations=dict(product=dict(reroute=state,blocked_since_ns=0))
            events=r.observe(ms,ctx,{},frame,observations)
            return cmd,events
        return r,target,other,step

    def test_the_only_real_closure_cannot_be_cleared_as_one_of_two(self):
        for invalid in (None,dict(id='A'),dict(map=2),dict(evidence=''),dict(detected_ns=10000000001),
                        dict(begin=.5),dict(end=None),dict(edge='pilot_a',evidence='1073741850')):
            r,target,other,step=self.start(3793)
            active=[target] if invalid is None else [target,dict(other,**invalid)]
            self.assertEqual(step(10000,active),({},[]))
            self.assertEqual(r.physical(10050),[])
            self.assertEqual(step(10050,active),({},[]))
            self.assertIn('other_active_closure',r.summary()['missing'])
            self.assertIsNone(r.removed)
            self.assertIsNone(r.operator_clear_ms)

    def test_displaced_secondary_must_not_be_recreated_or_relabelled(self):
        for mode in ('same','missing','modified','no_receipt'):
            r,target,other,step=self.start(3793)
            step(10000,[other,target])
            self.assertEqual(r.selected,target['id'])
            actions=r.physical(10050)
            self.assertEqual(len(actions),1)
            r.world(10050,dict(results=[dict(event=actions[0]['event'],command=actions[0]['command'],
                                             scene_epoch=7,effective_ms=10050,error='')],entities=[]))
            reply=None if mode=='no_receipt' else ('applied','cleared_by_operator_recheck_path',[])
            cmd,_=step(10050,[other],reply)
            self.assertEqual((cmd['op'],cmd['closure_id']),('clear',target['id']))
            current={'missing':[], 'modified':[dict(other,end=.4)]}.get(mode,[other])
            step(10100,current)
            step(10150,[other])
            self.assertEqual('other_active_closure' in r.summary()['missing'],mode!='same')

    def test_duplicate_call_cannot_claim_two_module_sources(self):
        r,target,_,step=self.start(3817)
        step(10000,[target])
        attempt=r.case['display_id']+'/fault/1/already_confirmed'
        cmd,events=step(10050,[target],('applied','duplicate_merged',[attempt]))
        self.assertEqual(cmd['value'],'多模块重复上报')
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]['evidence']['response']['evidence']['attempts'],[attempt])
        self.assertIn('independent_blockage_reporters',r.summary()['missing'])
        self.assertEqual(step(10100,[target]),({},[]))

    def test_commit_needs_an_actual_candidate_even_on_the_new_geometry(self):
        for version in (None,COMPACT):
            r,target,_,step=self.start(3814,version)
            self.assertEqual(step(10000,[target]),({},[]))
            attempt=r.case['display_id']+'/fault/1/unreachable:B'
            cmd,events=step(10050,[target],('rejected','no_candidate_for_commit',[attempt]))
            self.assertEqual(cmd['value'],'候选提交失败')
            self.assertEqual(cmd['op'],'fault')
            self.assertNotIn('ticket',cmd)
            self.assertEqual(events[0]['status'],'rejected')
            self.assertIn('candidate_for_commit',r.summary()['missing'])
