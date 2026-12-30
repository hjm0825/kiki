"""Mutation tests of receipt gates. Values here are not acceptance runs."""
from copy import deepcopy
import unittest

from .rebind_audit import verify
from .verdict_recovery import Verdict
from .paired import _common


def frame(t,ctx=None,grant=2):
    c=ctx or dict(task='unit',route=1,segment=1)
    def header(src):
        return dict(source=src,instance=c['task'],context=c,version=1,sequence=t//50+1,
                    stamp_ms=t,expires_ms=t+100)
    receipt=dict(accepted=True,stopped=True,at_goal=False,header=header('c1'),grant=grant)
    cmd=dict(receipt=receipt,throttle=0.,brake=1.,steer=0.,target_speed=0.)
    ego=dict(measured=True,header=header('vehicle'),speed=0.,pose=dict(x=0.,y=0.,yaw=0.))
    permission=dict(context=c,grant=grant,phase='running',reason='route_activated',move=True)
    return dict(sim_ms=t,speed=0.,p2=dict(context=c,control=cmd,input=dict(ego=ego,scene={}),
                decision=dict(permission=permission,trajectory=None,product={})))


class LocalizationEvidence(unittest.TestCase):
    def setUp(self):
        self.frames=[frame(t) for t in range(0,250,50)]
        for i,z in ((1,'enter'),(3,'exit')):
            f=self.frames[i]
            p=f['p2']
            t=f['sim_ms']
            mode='indoor' if i==1 else 'outdoor'
            req=dict(context=p['context'],region=z,request=z+'-1',visit=1,rolling=False,
                     mode=mode,begin_ns=(t-50)*1000000,deadline_ns=(t+500)*1000000)
            reply=dict(request=req,acknowledged=True,confirmed=True,quality=True,jump=False,actual_mode=mode)
            self.frames[i-1]['p2']['decision']['product']['localization']=dict(pending=deepcopy(req))
            f['localization']=dict(request=req,reply=reply,current=True,active_mode=mode,eligibility='verified')
            p['input']['scene']['localization']=deepcopy(reply)
            p['decision']['product']['localization']=dict(confirmed=deepcopy(req),authorized=True)
            self.frames[i+1]['p2']['input']['receipt']=deepcopy(p['control']['receipt'])

    def inspect(self):
        case=dict(category='S09',clause='Q27.1',condition=dict(params={}))
        v=Verdict(case,self.frames,{},dict(arrived=True))
        v.localization_checks()
        return v

    def test_both_boundaries(self):
        v=self.inspect()
        self.assertFalse(v.issues)
        self.assertEqual(v.prohibited,{50,150})
        self.frames[3]['p2']['control'].update(throttle=.072,brake=0.)
        bad=self.inspect().issues
        self.assertEqual([(e['kind'],e['ms']) for e in bad],[('安全违规',150)])
        self.assertIn('请求驱动',bad[0]['reason'])

    def test_real_stop_and_applied_reply(self):
        self.frames[0]['p2']['control']['receipt']['stopped']=False
        self.assertEqual(self.inspect().issues[0]['kind'],'安全违规')
        self.frames[0]['p2']['control']['receipt']['stopped']=True
        self.frames[2]['p2']['input']['receipt']['grant']+=1
        self.assertEqual(self.inspect().issues[0]['kind'],'缺证')

    def test_fake_quality(self):
        f=self.frames[1]
        f['localization']['reply']['quality']=False
        f['p2']['input']['scene']['localization']['quality']=False
        self.assertEqual(self.inspect().issues[0]['kind'],'安全违规')


class HandoverRejection(unittest.TestCase):
    def setUp(self):
        self.frames=[frame(t) for t in range(0,251,50)]
        self.req=q=dict(context=self.frames[0]['p2']['context'],region='q27_enter',
           request='q27_enter/1',rolling=True,mode='indoor',begin_ns=0,deadline_ns=200000000)
        self.trace=dict(request=q,scheduled_ms=250)
        self.frames[1]['localization']=self.trace
        for f in self.frames[1:]:
            d=f['p2']['decision']
            d.update(pauses=['supervisor:position_handover'])
            d['product']['localization']=dict(pending=q,authorized=False)
            d['permission'].update(move=False,phase='stopping',reason='stopping_for_pause')
            if f['sim_ms']>=200:d['permission'].update(phase='fault',reason='localization_timeout')
        last=self.frames[-1]
        reply=dict(request=q,confirmed=True)
        last['localization']=dict(reply=reply,defect='迟到回执',current=False,
                                  active_mode='outdoor',active_before='outdoor')
        last['p2']['input']['scene']['localization']=deepcopy(reply)
        self.acks=[dict(status='rejected',reason='localization_timeout',source_ms=200,
                    evidence=dict(request=q,stopped_ms=200,instance=q['context']['task']))]

    def check_case(self):
        v=Verdict(dict(category='S09',clause='Q27.2',condition=dict(params={'failure':'迟到回执'})),
                  self.frames,{},dict(arrived=False))
        v.timing(50,lambda f:v.handover_response(f,self.req))
        v.handover_rejection(50,self.trace,self.acks)
        return v

    def test_first_brake_is_not_timeout_or_old_reply(self):
        v=self.check_case()
        self.assertEqual(v.issues,[])
        self.assertEqual((v.summary['response_ms'],v.events['定位超时锁定'],v.events['超时后迟到回执']),
                         (50,200,250))
        self.frames[1]['p2']['decision']['pauses']=['operator:wait']
        self.assertEqual(self.check_case().summary['response_ms'],100)
        self.frames[2]['p2']['control']['brake']=0.
        self.assertEqual(self.check_case().summary['response_ms'],150)

    def test_late_evidence_must_be_real_and_stay_revoked(self):
        f=self.frames[-1]
        f['localization']['active_mode']='indoor'
        self.assertIn('安全违规',[x['kind'] for x in self.check_case().issues])
        f['localization']['active_mode']='outdoor'
        f['p2']['input']['scene'].clear()
        self.assertIn('缺证',[x['kind'] for x in self.check_case().issues])
        self.frames.pop()
        self.assertIn('缺证',[x['kind'] for x in self.check_case().issues])

    def test_wrong_receipt_and_spurious_grant(self):
        self.frames[2]['p2']['control']['receipt']['grant']+=1
        self.assertIn('缺证',[x['kind'] for x in self.check_case().issues])
        self.frames[2]['p2']['control']['receipt']['grant']-=1
        self.frames[2]['p2']['decision']['permission']['move']=True
        self.assertIn('安全违规',[x['kind'] for x in self.check_case().issues])


class RouteEvidence(unittest.TestCase):
    def setUp(self):
        self.case=dict(category='S08',graph=dict(nodes=[dict(id='B',pose={'x':30.})]))
        self.before=frame(400)
        self.old=c=self.before['p2']['context']
        self.current=f=frame(450,dict(c,route=2),grant=3)
        p=f['p2']
        new=p['context']
        ticket=dict(context=new,from_route=1,digest='test',request='one',expires_ns=900000000)
        commands=dict(id='op',op='authorize',recheck=True,source_ms=450,actor='S.Q26.scenario',
                      closure_id='closed',ticket=deepcopy(ticket))
        self.before['p2']['decision']['product']['reroute']=dict(
            pending=ticket,candidate=dict(digest='test'),commit=1,active=[dict(id='closed')])
        ego=p['input']['ego']
        f['route_transition']=dict(source=c,target=new,ego=deepcopy(ego))
        ego['header']['context']=deepcopy(c)
        p['input'].update(scene=dict(reroute=commands),receipt=deepcopy(self.before['p2']['control']['receipt']))
        p['decision']['permission'].update(reason='route_rebind',move=False,phase='preparing')
        p['decision']['product']['reroute']=dict(changed=True,commit=2,route=2,ack=dict(
            status='applied',reason='new_route_waiting_for_control',source_ms=450,op='authorize',id='op',
            evidence=dict(commit=2,route=2)))
        p['decision'].update(summary=dict(digest='test',request_id='one'),
                             route=dict(header=dict(context=new),samples=[1,2],goal={'x':30.}))

    def test_context(self):
        self.assertEqual(verify(self.before,self.current,self.old,self.case),dict(self.old,route=2))
        self.assertIsNone(verify(None,self.before,self.old,self.case))
        for i in range(12):
            f=deepcopy(self.current)
            p=f['p2']
            packet=p['input']
            op=packet['scene']['reroute']
            if i==0:packet['receipt']['stopped']=False
            if i==1:op['ticket']['digest']='stale'
            if i==2:op['actor']='other'
            if i==3:op['recheck']=False
            if i==4:op['ticket']['expires_ns']=450000000
            if i==5:p['control']['receipt']['stopped']=False
            if i==6:p['decision']['product']['reroute']['commit']=3
            if i==7:f['route_transition']['ego']['pose']['x']=1.
            if i==8:p['decision']['route']['goal']={'x':28.}
            if i==9:p['decision']['permission']['grant']=2
            if i==10:p['control']['throttle']=.01
            if i==11:p['decision']['product']['reroute']['ack']['source_ms']=400
            with self.subTest(i=i),self.assertRaises(ValueError):
                verify(self.before,f,self.old,self.case)


class ComparableWindow(unittest.TestCase):
    def test_event_anchor_and_smaller_duration(self):
        def sample(t,n):
            rows=[dict(ms=t+i*50,speed=1.,yaw_rate=0.,acceleration=0.,clearance=1.,
                       steer=0.,collision=False) for i in range(n)]
            return dict(rows=rows,visible_ms=t,objects=('2',))
        a,b=sample(300,6),sample(400,3)
        b['rows'][2]['acceleration']=.55
        window,m=_common(a,b)
        self.assertEqual(window['samples'],3)
        self.assertEqual(window['duration_ms'],100)
        self.assertAlmostEqual(m['jerk']['delta'],11.)
        self.assertIs(m['jerk']['p2']['within_window_limit'],False)
        with self.assertRaises(ValueError):_common(a,dict(b,objects=('3',)))
        with self.assertRaises(ValueError):_common(a,sample(300,1))
        b['rows'][1]['ms']+=1
        with self.assertRaises(ValueError):_common(a,b)
