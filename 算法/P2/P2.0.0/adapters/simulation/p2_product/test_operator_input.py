"""The desktop's choices must be backed by the current task, not a menu label."""
from copy import deepcopy
import unittest
from types import SimpleNamespace
from .operator_input import (PROFILE, Operator, check_action, eligibility,
                             response, outage_key, _route)
from . import cases
from .scenarios import header


class OperatorTest(unittest.TestCase):
    def setUp(self):
        self.context=dict(task='a'*32,ego='Ego_001',epoch=1,map=1,scene=1,route=1,segment=1)
        self.ms=8200
        self.h=header(self.context,'c1',self.ms,self.ms//50+1)
        self.ctrl=dict(receipt=dict(header=self.h,accepted=True,stopped=True,grant=3),
                       throttle=0.,brake=.2)
        self.reading=dict(channel='perception',since_ms=2200,restored_ms=7200,locked=True,released=False)
        self.dec=dict(permission=dict(context=self.context,grant=3,move=False,phase='held'),
                      product=dict(guard=dict(valid=True,stop=False),ld=dict(valid=True,stop=False),
                                   outage=self.reading),pauses=['supervisor:input_loss'])

    def test_separate_nonacceptance_conditions(self):
        for slot,actions in [(3733,['reroute_accept','reroute_reject']),(3919,['confirm']),
                             (3925,['confirm']),(3976,['reset'])]:
            case=cases.compile_case(slot,supplement=PROFILE)
            original=cases.compile_case(slot)
            cases.verify(case)
            self.assertEqual((case['layer'],case['operator_actions']),('新增',actions))
            self.assertNotEqual(original['case_sha256'],case['case_sha256'])
            self.assertNotIn('operator_actions',original)
            case['operator_actions'].append('forged')
            with self.assertRaises(ValueError):
                cases.verify(case)
        for slot in (1,3703,3814,4003):
            with self.assertRaises(ValueError):
                cases.compile_case(slot,supplement=PROFILE)

    def test_route_action_fields(self):
        p=dict(candidate_id='f'*32,revision=2)
        self.assertTrue(check_action('reroute_reject',p))
        for bad in (dict(p,candidate_id='bad'),dict(p,revision=True),dict(p,revision=0),dict(p,extra=1)):
            self.assertFalse(check_action('reroute_accept',bad))
        self.assertFalse(check_action('reset',{'fault_id':None}))
        self.assertFalse(check_action('confirm',dict(fault_id='bad id')))
        self.assertFalse(check_action('pause',dict(fault_id='other')))

    def test_fault_source_must_be_current_and_stationary(self):
        def current():
            return eligibility(self.ms,self.context,self.dec,self.ctrl,0.)
        fault=current()
        self.assertEqual(fault['id'],outage_key(self.context['task'],self.reading))
        self.assertTrue(fault['clearable'])
        for data,field,value in [(self.h,'instance','stale'),(self.h,'stamp_ms',8150),
                (self.h,'expires_ms',8200),(self.ctrl,'throttle',.01),(self.ctrl,'brake',0),
                (self.ctrl['receipt'],'stopped',False),(self.ctrl['receipt'],'grant',2),
                (self.dec,'pauses',['supervisor:input_loss','operator:other']),
                (self.dec['product']['guard'],'stop',True),
                (self.dec['product']['ld'],'valid',False),(self.reading,'restored_ms',7750)]:
            old=data[field]
            data[field]=value
            self.assertFalse(current()['clearable'],field)
            data[field]=old
        self.assertFalse(eligibility(self.ms,self.context,self.dec,self.ctrl,.05)['clearable'])

    def test_no_confirmation_instead_of_emergency_reset(self):
        raw=self.dec['product']
        lock=dict(id='button',level=4,cleared=True,source='execution_monitor',section='Ego_001')
        raw['interlocks']=[lock]
        self.dec['pauses']=['execution_monitor:emergency']
        get=lambda:eligibility(self.ms,self.context,self.dec,self.ctrl,0.)
        self.assertEqual(get()['level'],4)
        self.assertFalse(get()['clearable'])
        del raw['outage']
        self.assertTrue(get()['clearable'])
        lock['cleared']=False
        self.assertFalse(get()['clearable'])
        lock['cleared']=True
        raw['interlocks'].append(dict(lock,id='other'))
        self.assertFalse(get()['clearable'])

    def test_route_must_be_exact_current_and_unexpired(self):
        target=dict(self.context,route=2)
        ticket=dict(digest='f'*32,context=target,from_route=1,expires_ns=(self.ms+500)*1000000)
        prior=dict(active=[dict(id='blocked')],pending=ticket,candidate=dict(digest=ticket['digest']),
                   status='awaiting_approval',locked=False)
        sent=[]
        def issue(t,ident,op,**kw):
            sent.append((t,ident,op,kw))
            return dict(op=op,id=ident,ticket=kw['ticket'])
        stage=SimpleNamespace(out=prior,first_ticket=deepcopy(ticket),last=self.ms-50,
                              source=self.ms,selected='blocked',_event=issue)
        req=dict(action='reroute_accept',request_id='key',
                 payload=dict(candidate_id=ticket['digest'],revision=2))
        for data,field,value in [(prior,'active',[]),(prior,'locked',True),
                (req['payload'],'revision',1),(req['payload'],'candidate_id','e'*32),
                (prior,'status','withdrawn'),(ticket,'expires_ns',self.ms*1000000)]:
            old=data[field]
            data[field]=value
            self.assertTrue(_route(req,self.ms,self.context,stage,{}),field)
            data[field]=old
        self.assertEqual(sent,[])
        for action,op in [('reroute_reject','reject'),('reroute_accept','authorize')]:
            scene={}
            self.assertEqual(_route(dict(req,action=action),self.ms,self.context,stage,scene),'')
            self.assertEqual(sent[-1],(self.ms,'operator/key',op,dict(ticket=ticket,actor='S.operator')))
            self.assertEqual(scene['reroute']['ticket'],ticket)
            self.assertTrue(_route(req,self.ms,self.context,stage,scene))

    def test_response_needs_corresponding_validated_motion(self):
        ctx=self.context
        body=dict(run_id=ctx['task'],ego=ctx['ego'],action='confirm',request_id='key',
                  payload=dict(fault_id=outage_key(ctx['task'],self.reading)))
        r=dict(id='key',session=body['payload']['fault_id'],action='confirm',source_ms=self.ms,
               accepted=True,relocalized=True)
        self.dec['permission'].update(phase='running',move=True,grant=4)
        self.ctrl['receipt']['grant']=4
        self.dec.update(pauses=[],trajectory=dict(grant=4,header=header(ctx,'lp',self.ms,165),points=[1]),
                        validation=dict(ok=True),product=dict(operation_reply=r))
        def status(confirmed=True):
            return response(body,self.ms,self.dec,self.ctrl,confirmed)[0]
        self.assertEqual(status(),'applied')
        self.assertEqual(status(False),'rejected')
        for data,field,value in [(self.ctrl['receipt'],'accepted',False),(self.ctrl['receipt'],'grant',3),
                (r,'id','bad'),(r,'session','bad'),(r,'source_ms',self.ms-50),(r,'relocalized',False),
                (self.dec,'pauses',['independent']),(self.dec['trajectory'],'points',[]),
                (self.dec['trajectory']['header'],'stamp_ms',self.ms-50),
                (self.dec['validation'],'ok',False),(self.h,'source','another')]:
            old=data[field]
            data[field]=value
            self.assertEqual(status(),'rejected',field)
            data[field]=old

    def test_click_requires_original_eligibility_without_gaps(self):
        op=Operator(dict(supplement=PROFILE,operator_actions=['confirm']),self.context['task'])
        req=dict(action='confirm',at_ms=32150,payload=dict(fault_id='f3'))
        now=4_000_000_000
        def remember(t,clear):
            op.last_fault=dict(id='f3',source_ms=t,clearable=clear,level=3)
            op.remember(dict(sim_ms=t,resources=dict(wall_ns=now-(32350-t)*1_000_000),
                             p2=dict(context=self.context,product=dict(fault=op.last_fault))))
        remember(32150,False)
        remember(32200,True)
        self.assertFalse(op._eligible_view(req,32250,self.context,now))
        req['at_ms']=32200
        self.assertTrue(op._eligible_view(req,32250,self.context,now))
        req['request_id']='r'
        arrival=dict(request_id='r',submitted_ns=now-90_000_000,received_ns=now-5_000_000)
        self.assertTrue(op._arrived(req,arrival,now))
        for wrong in (dict(request_id='x'),dict(submitted_ns=now-150_000_001),
                      dict(received_ns=now+1),dict(received_ns=now-90_000_001),
                      dict(submitted_ns=True)):
            self.assertFalse(op._arrived(req,dict(arrival,**wrong),now))
        self.assertFalse(op._eligible_view(req,32250,dict(self.context,route=2),now))
        self.assertFalse(op._eligible_view(req,32250,self.context,now+350_000_001))
        self.assertFalse(op._eligible_view(req,32250,self.context,now-150_000_001))
        remember(32250,False)
        remember(32300,True)
        self.assertFalse(op._eligible_view(req,32350,self.context,now))
        self.assertFalse(op._eligible_view(dict(req,at_ms=32300),32400,self.context,now))

    def test_before_candidate_or_changed_candidate_is_refused(self):
        op=Operator(dict(supplement=PROFILE,operator_actions=['reroute_accept','reroute_reject']),self.context['task'])
        ticket=dict(digest='f'*32,context=dict(self.context,route=2,segment=1),expires_ns=10_000_000_000)
        for t in [8150,8200]:
            r=dict(pending=ticket,source_ms=t,state='pending',candidate_id=ticket['digest'],revision=2)
            op.remember(dict(sim_ms=t,resources=dict(wall_ns=t*1_000_000),
                             p2=dict(context=self.context,product=dict(reroute=r if t==8200 else {}))))
        for action in op.actions:
            req=dict(action=action,at_ms=8200,payload=dict(candidate_id=ticket['digest'],revision=2))
            def eligible(data):
                return op._eligible_view(data,8250,self.context,8_251_000_000)
            self.assertTrue(eligible(req))
            self.assertFalse(eligible(dict(req,at_ms=8150)))
            self.assertFalse(eligible(dict(req,payload=dict(req['payload'],revision=3))))

    def test_foreign_action_rejected_before_injection(self):
        for case in (cases.compile_case(3976),cases.compile_case(3919,supplement=PROFILE)):
            op=Operator(case,self.context['task'])
            denied=[]
            command=SimpleNamespace(current=dict(action='reset'),answer=lambda *args:denied.append(args))
            scene={}
            op.stage(command,self.ms,self.context,{},None,scene,10000)
            self.assertEqual(scene,{})
            self.assertIsNone(command.current)
            self.assertEqual(denied[0][2],'rejected')
