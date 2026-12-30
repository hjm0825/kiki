"""Q22.15 endpoint and ledger tests. Synthetic samples never attest a drive."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from . import dispatch_guard, observation, restart_window, traffic_window
from .assessment import evaluate_function
from .cases import compile_case
from .restart_bound import bound
from .scenarios import header, context, digest

_LEAD = (3 << 30)+1
_T = 90000


def sample(n):
    case = compile_case(n)
    ctx = context('d'*32, case, '1'*64)
    overtake = case['condition']['params']['overtake']
    obj = dict(id=_LEAD, kind='vehicle', source_ms=_T, speed=0., x=168., y=400., yaw=0.,
               length=2.58, width=1.43)
    world = dict(token=ctx['task'],epoch=ctx['epoch'],ms=_T,events=[],results=[],script_contacts=[],
                 ego_contacts=[],entities=[obj],s04=dict(cid=case['cid'],trigger_ms=None,rejected=None))
    f = dict(sim_ms=_T, sdk_ms=_T+500, task_start_ms=0, x=164., y=400., yaw=0., speed=0.,
             clearance=1.1, swept_clearance_lower_m=1., swept_road_lower_m=.7, road_contact=None,
             collision=False, sweep_unknown=False, objects=[obj], world=world)
    reason = f'follow:{_LEAD}'
    ld = dict(left=True,right=False,reverse=False,valid=True,overtake=overtake,speed_limit=1.5,
              source_ns=_T*1000000,deadline_ns=(_T+100)*1000000)
    lp = dict(source_ns=ld['source_ns'],expires_ns=ld['deadline_ns'],observation_sequence=1801,
              accepted=True,request_stop=False,target=str(_LEAD),reason=reason,
              diagnostics=[f'wait_reason_unverified:{_LEAD}'])
    d = dict(now_ms=_T,validation={'ok':True},settled=False,
             permission=dict(context=ctx,grant=2,phase='running',move=True),
             trajectory=dict(header=header(ctx,'lp',_T,1801),behavior='stop',points=[{}],
                             reason=reason,grant=2),
             product=dict(ld=ld,lp=lp,guard=dict(valid=True,stop=False,emergency=False)))
    u = dict(target_speed=0.,throttle=0.,brake=1.,diagnostics=dict(stationary_ms=1000),
             receipt=dict(header=header(ctx,'c1',_T,1801),grant=2,stopped=True,accepted=True,at_goal=False))
    return case,f,d,u


class RestartWindow(unittest.TestCase):
    def test_endpoint_requires_independent_interval(self):
        for n in range(2278,2302):
            case,f,d,u = sample(n)
            with self.subTest(slot=n):
                self.assertTrue(observation.complete_hold(case,_T,f,d,u,event_starts={}))
                self.assertFalse(observation.complete_hold(case,_T-50,f,d,u,event_starts={}))
                self.assertFalse(traffic_window.complete_follow(case,_T,f,d,u,event_starts={}))
                self.assertFalse(observation.complete_hold(case,_T,f,d,u,event_starts={'s04':0}))
                with self.assertRaises(ValueError):
                    traffic_window.verify_follow(case,[f],dict(status='observed_stop'))
                altered = deepcopy(case)
                altered['condition']['params']['overtake'] = not d['product']['ld']['overtake']
                altered.pop('case_sha256')
                altered['case_sha256'] = digest(altered)
                with self.assertRaises(ValueError):
                    bound(altered)
                self.assertFalse(observation.complete_hold(altered,_T,f,d,u,event_starts={}))

    def test_wrong_ledger_or_control_cannot_close_window(self):
        for n in (2284,2290):
            case,f,d,u = sample(n)
            for parent, key, value in (
                    (f,'speed',.01),(f,'collision',True),(f,'sweep_unknown',True),
                    (f,'road_contact','edge'),(f,'swept_road_lower_m',0.),(f,'clearance',.09),
                    (f,'swept_clearance_lower_m',.09),(u,'throttle',.1),(u,'brake',0.),
                    (u['diagnostics'],'stationary_ms',999),(u['receipt'],'grant',3),
                    (u['receipt'],'accepted',False),(u['receipt'],'stopped',False),
                    (u['receipt']['header'],'stamp_ms',_T-50),(f['world'],'epoch',-1),
                    (d['product']['ld'],'overtake',not d['product']['ld']['overtake']),
                    (d['product']['ld'],'left',False),(d['product']['guard'],'emergency',True),
                    (d['product']['lp'],'diagnostics',[]),(d['trajectory'],'points',[])):
                with self.subTest(slot=n,key=key):
                    old = parent[key]
                    parent[key] = value
                    self.assertFalse(restart_window.endpoint(case,_T,f,d,u,{},stationary=True))
                    parent[key] = old

    def test_single_road_operation_is_not_the_requirements_list(self):
        for n, op in ((2278,'overtake_permission'),(2299,'borrowing_permission')):
            c = compile_case(n)
            actual = dict(left=True,right=False,overtake=c['condition']['params']['overtake'],avoid=True)
            req = dict(case_sha256=c['case_sha256'])
            first = dict(op=op,source_ms=50,source_ns=50000000,requested=req,actual=actual)
            item = dict(op=op,id=op+'/road/50',source_ms=50,reason='ld_rule_accepted',
                        status='applied',evidence=dict(source_ns=50000000,requested=req,actual=actual))
            t = dict(receipts=[item],required_external_evidence=c['requirements'],unconfirmed=[],
                     missing_external_ops=[],rejected=[])
            p = dict(receipts=[item],sends=[],received=[],pending=[],replies_pending=0,publications_pending=0)
            self.assertEqual(restart_window._ledger(c,first,t,p)['verified_receipt_ids'],[item['id']])
            for bad in ([],[item,item],[dict(item,status='requested')],[dict(item,source_ms=50.)]):
                with self.assertRaises(ValueError):
                    restart_window._ledger(c,first,t,dict(p,receipts=bad))
                with self.assertRaises(ValueError):
                    restart_window._ledger(c,first,dict(t,receipts=bad),p)

    def test_guard_requires_both_ledgers_even_when_stopped(self):
        for status in ('observed_stop','failed','arrived','observed_follow'):
            m = dict(condition=compile_case(2290))
            run = SimpleNamespace(manifest=m,outcome=dict(status=status))
            with patch('p2_product.route_chain.trace'), patch.object(dispatch_guard.receipt_audit,
                    'verify_continuation') as later:
                for t,p in (({},None),({'verified_frames':1801},None),({}, {'receipts':[]})):
                    with self.assertRaises(ValueError):
                        dispatch_guard._receipt_gate(run,[],t,p)
                later.assert_not_called()

    def test_early_danger_survives_missing_tail_and_permissions(self):
        c,f,d,u = sample(2290)
        f.update(sim_ms=0, collision=True, p2=dict(decision=d,control=u))
        result = evaluate_function(c,[f],{},dict(status='failed'),{})
        self.assertIn('安全违规',[x['kind'] for x in result['findings']])
        self.assertNotIn('timed_follow',result['events'])
        with self.assertRaises(ValueError):
            evaluate_function(c,[f],{},dict(status='failed'),{},strict=True)
