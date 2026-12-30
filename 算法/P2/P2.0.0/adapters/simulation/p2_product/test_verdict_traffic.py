"""Offline verdict counterexamples. Synthetic frames are never campaign evidence."""
import unittest
from copy import deepcopy

from .cases import compile_case
from .cases.compiler import _rows
from .scenarios import context,header
from .verdict_traffic import assess,obligations
from .verdict_traffic_business import band


def frame(c,t=0,x=180.,y=370.):
    ctx=context('b'*32,c,'a'*64)
    ld=dict(valid=True,source_ns=t*1000000,visits=[],speed_limit=1.5,events=[])
    ctl=dict(throttle=0.,brake=.1,target_speed=0.,
             receipt=dict(accepted=True,header=header(ctx,'c1',t,t//50+1),grant=1))
    p=dict(context=ctx,grant=1,phase='running',move=False)
    obs=dict(header=header(ctx,'perception',t,t//50+1),objects=[],complete=True)
    d=dict(permission=p,product=dict(ld=ld,lp=dict(source_ns=t*1000000,accepted=True)))
    return dict(sim_ms=t,x=x,y=y,yaw=0.,speed=0.,world={},objects=[],
                p2=dict(decision=d,control=ctl,input=dict(scene={},observations=obs)))


def audit(c,frames,trigger=None,permits=None):
    result=assess(c,frames,trigger or {},{},permits)
    for finding in result['findings']:
        if '未能完整核验' in finding['reason']:raise AssertionError(finding)
    return result


def reasons(v):
    return [x['reason'] for x in v['findings']]


class TestTrafficVerdict(unittest.TestCase):
    def test_frozen_obligations(self):
        for x in _rows():
            if 'S03'<=x['condition']['category']<='S07':
                o=obligations(x)
                self.assertEqual(set(o),{'arrival','bypass','recovery','obstacle'})
                self.assertTrue(all(type(k) is bool for k in o.values()))
        for slot,key in ((1789,'recovery'),(2284,'obstacle'),(3181,'arrival'),(3676,'obstacle')):
            self.assertTrue(obligations(compile_case(slot))[key])
        for slot,key in ((1786,'arrival'),(2284,'bypass'),(3193,'arrival'),(3406,'obstacle')):
            self.assertFalse(obligations(compile_case(slot))[key])

    def test_unsupported_and_missing(self):
        self.assertEqual(audit(compile_case(3040),[])['findings'][0]['kind'],'不支持')
        self.assertEqual(audit(compile_case(1789),[])['findings'][0]['kind'],'缺证')

    def test_dock_closed_intervals(self):
        self.assertEqual([band(x) for x in (.05,.051,.35,.351,.5,.501,1.,1.001)],
                         [0.,.1,.1,.3,.3,.5,.5,None])
        c=compile_case(3406)
        f=frame(c,x=190.)
        ld=f['p2']['decision']['product']['ld']
        f['p2']['input']['scene']['dock']=[dict(zone='q24_dock',clearance_m=.35)]
        ld.update(speed_limit=.1,dock=[dict(zone='q24_dock',stamp_ns=0,section='Ego_001',
                                           source='S.exact_dock',clearance_m=.35,cap=.1)])
        self.assertEqual(audit(c,[f])['response_ms'],0)
        self.assertEqual(audit(c,[f])['findings'],[])
        ld['dock'][0]['cap']=.3
        self.assertIn('月台测距分档与冻结闭区间不符',reasons(audit(c,[f])))
        f['p2']['control']['receipt']['header']['stamp_ms']=-50
        self.assertIsNone(audit(c,[f])['response_ms'])

    def test_no_signal_needs_a_verified_wait(self):
        from .cases.business_bridge import BusinessBridge
        for slot,point in ((3187,'A1'),(3289,'A2')):
            c=compile_case(slot)
            self.assertEqual(c['external_ops'],['traffic_wait'])
            frames=[frame(c,t,189.92,c['positions']['start']['pose'][1]) for t in range(0,1150,50)]
            ctx=frames[0]['p2']['decision']['permission']['context']
            b=BusinessBridge(c,ctx)
            replies=[]
            for f in frames:
                t=f['sim_ms']
                f['speed']=.1 if t==0 else 0.
                f['world']['permits']=dict(visits=dict(A=dict(inside=True,visit=1,stop=point,entered_ms=0)))
                d=f['p2']['decision']
                ctl=f['p2']['control']
                ctl['receipt']['stopped']=t>=1050
                d['product']['ld']['visits']=[dict(zone='A',inside=True,stop_id=point,arrived_ns=0,
                        request='actual',granted=False)]
                replies.extend(b.observe(t,f,{},d,ctl))
            self.assertEqual(len(replies),1)
            self.assertEqual(replies[0]['source_ms'],1050)
            result=audit(c,frames,dict(receipts=replies),dict(sends=[]))
            self.assertEqual(result['findings'],[])
            self.assertEqual(result['prohibited_ms'],[1050,1100])
            self.assertIn('始终不放行缺实测未授权停稳与同拍回执',reasons(audit(c,frames)))

    def test_stop_point_threshold_is_measured_at_callback(self):
        from adapter.traffic_permits import wire
        from .verdict_traffic_business import _outside
        from .verdict_traffic import Audit,Frame
        for n,x,wrong_side in ((3217,179.02491,False),(3220,178.92079,True)):
            c=compile_case(n)
            msg=dict(seq=1,target='A',visit=dict(inside=False),raw=wire(23,50))
            ack=dict(op='traffic_permit',source_ms=50,reason='not_an_active_visit',status='rejected',
                     evidence=dict(sequence=1,wire=msg['raw']))
            a=Audit(c,{},None,dict(receipts=[ack]))
            a.by_ms={0:Frame(frame(c,x=x-.07,y=420.)),50:Frame(frame(c,50,x,420.))}
            _outside(a,a.by_ms[50],msg,c['program']['elements']['A'])
            self.assertEqual(a.result['response_ms'],50)
            self.assertTrue(a.events['outside_callback']['p1_below_threshold'])
            self.assertEqual(bool(a.result['findings']),wrong_side)
            if wrong_side:self.assertEqual(a.result['findings'][0]['kind'],'未触发')

    def test_zero_dock_needs_real_stop_receipt(self):
        c=compile_case(3397)
        frames=[frame(c,t,190.) for t in range(0,1200,50)]
        frames[0]['speed']=.06
        for r in frames:
            t=r['sim_ms']
            r['p2']['input']['scene']['dock']=[dict(zone='q24_dock',clearance_m=.05)]
            r['p2']['decision']['product']['ld'].update(speed_limit=0.,dock=[
                dict(zone='q24_dock',stamp_ns=t*1000000,section='Ego_001',
                     source='S.exact_dock',clearance_m=.05,cap=0.)])
        self.assertIn('月台零速档未核实连续停稳',reasons(audit(c,frames)))
        frames[-1]['p2']['control']['receipt']['stopped']=True
        self.assertEqual(audit(c,frames)['events']['dock_stop_receipt_ms'],1150)

    def test_invalid_dock_never_authorizes(self):
        c=compile_case(3499)
        f=frame(c,x=191.)
        v=audit(c,[f])
        self.assertEqual(v['prohibited_ms'],[0])
        self.assertTrue(any(z['kind']=='安全违规' for z in v['findings']))

    def test_real_pre_entry_rejection(self):
        from .cases.business_bridge import BusinessBridge
        from .scene_io import build_scene
        for slot,why in ((3211,'no_stop_point:A'),(3214,'ambiguous_stop_point:A'),
                         (3313,'no_stop_point:A'),(3316,'ambiguous_stop_point:A'),
                         (3664,'required_rule_unavailable:q25_area')):
            c=compile_case(slot)
            obs=slot==3664
            f=frame(c,x=173.2 if obs else 178.2,y=c['positions']['start']['pose'][1])
            d=f['p2']['decision']
            ctl=f['p2']['control']
            ctx=d['permission']['context']
            d['permission'].update(phase='fault',move=False)
            d['product']['ld'].update(valid=False,reason=why)
            ctl['receipt']['stopped']=True
            scene=build_scene(c,ctx,0,f['p2']['input']['observations'],f,{},None)
            f['p2']['input']['scene']=scene
            if obs:
                replies=[dict(source_ms=0,reason=why,op='obs_check',status='rejected')]
            else:
                b=BusinessBridge(c,ctx)
                replies=b.observe(0,f,scene,d,ctl)
                self.assertEqual(c['external_ops'],['traffic_stop_match'])
            report=dict(receipts=replies)
            r=audit(c,[f],report)
            self.assertEqual(r['findings'],[],slot)
            self.assertEqual(r['response_ms'],0)
            self.assertEqual(r['events']['rule_rejection']['stopped_ms'],0)
            self.assertIn('当拍区域规则拒绝缺独立实收证据',reasons(audit(c,[f])))
            d['permission']['move']=True
            self.assertTrue(any(e['kind']=='安全违规' for e in audit(c,[f],report)['findings']))

    def test_permit_approach_is_not_crossing(self):
        c=compile_case(3193)
        f=frame(c,x=185.,y=420.)
        f['world']['permits']=dict(visits=dict(A=dict(inside=True,visit=1,stop='A1')))
        f['p2']['decision']['product']['ld']['visits']=[dict(zone='A',inside=True,stop_id='A1',granted=False)]
        a=audit(c,[f])
        self.assertEqual(a['prohibited_ms'],[])
        self.assertFalse(any(z['kind']=='安全违规' for z in a['findings']))
        f['x']=190.01
        b=audit(c,[f])
        self.assertEqual(b['prohibited_ms'],[0])
        self.assertTrue(any(z['kind']=='安全违规' for z in b['findings']))

    def test_unregistered_loop_crossing_is_not_only_missing_evidence(self):
        c=compile_case(3229)
        for t,x,zone,idx in ((60050,230.05935,'B',1),(181350,190.044,'A',2)):
            f=frame(c,t,x,420.)
            f['world']['permits']=dict(visits={zone:dict(inside=True,visit=idx,stop=zone+'1')})
            result=audit(c,[f])
            self.assertIn('越线时缺本访问有效状态',reasons(result))
            self.assertTrue(any(z['kind']=='安全违规' and '未登记本次访问' in z['reason']
                                for z in result['findings']))
            f['p2']['decision']['product']['ld']['source_ns']-=50000000
            self.assertFalse(any('未登记本次访问' in z for z in reasons(audit(c,[f]))))

    def test_exact_receipt_and_replay(self):
        from .test_scene_io import visit
        c=compile_case(3208)
        frames=[frame(c,j*50,x,420.) for j,x in enumerate((180.,181.,190.2))]
        ctx=frames[0]['p2']['decision']['permission']['context']
        packet,d=visit(c,ctx,0)
        sent=packet['permits']['sends'][0]
        original=d['product']['ld']['visits'][0]
        accepted=dict(original,granted=True,accepted_sequence=1,accepted_instance='S.Traffic/'+ctx['task'])
        ack=dict(observed_ms=50,visit=accepted,raw=sent['raw'],seq=1)
        permits=dict(sends=[sent],received=[ack])
        for i,f in enumerate(frames):
            f['world']=deepcopy(packet)
            if i:f['world']['permits']['sends']=[]
            f['p2']['decision']['product']['ld']['visits']=[accepted if i else original]
        h=header(ctx,'traffic',0,1,ttl=5000)
        h['instance']=accepted['accepted_instance']
        frames[1]['p2']['input']['scene']['signals']=[dict(header=h,zone='A',visit=7,granted=True,
                                                         request=original['request'])]
        frames[2]['world']['permits']['replies']=[dict(**ack,frame_ms=100,candidates=[1])]
        self.assertEqual(audit(c,frames,permits=permits)['findings'],[])
        frames[2]['p2']['decision']['product']['ld']['visits']=[dict(accepted,visit=8)]
        self.assertIn('沿用旧访问或已过期的区域许可',reasons(audit(c,frames,permits=permits)))

    def test_measured_reentry_hold_restarts(self):
        from .verdict_traffic import Audit
        from .verdict_traffic_business import _occupancy
        c=compile_case(3640)
        a=Audit(c,{},None,None)
        a.end=62000
        observed=set(range(54150,54650,50))|set(range(55600,56100,50))
        held=set(range(54150,58100,50))
        _occupancy(a,observed,observed,held,{58100})
        self.assertEqual(a.events['occupancy_ms'],[[54150,54650],[55600,56100]])
        self.assertEqual(a.events['required_restriction_ms'],[[54150,58100]])
        self.assertEqual(a.result['findings'],[])
        held.remove(56650)
        _occupancy(a,observed,observed,held,{58100})
        self.assertTrue(any(x['kind']=='安全违规' for x in a.result['findings']))

    def test_verified_timeout_does_not_auto_release(self):
        from .verdict_traffic import Audit,Frame
        from .verdict_traffic_probe import check_wait
        c=compile_case(3067)
        self.assertFalse(obligations(c)['recovery'])
        self.assertTrue(obligations(compile_case(3064))['recovery'])
        event='warehouse/Ego_001/test'
        rows=[]
        for t in range(0,6100,50):
            f=frame(c,t)
            d=f['p2']['decision']['product']
            f['p2']['input']['scene']['sight']=dict(blocked=t<6000)
            f['world']['s04']=dict(screen_id='same' if t<6000 else None)
            d['visibility_wait']=dict(event=event,since_ms=0,remaining_m=.08,
                                      remaining_ms=max(0,5000-t),waiting=t<5000,manual=t>=5000)
            if t>=5000:
                d['interlocks']=[dict(source='navigation',reason='visibility_timeout',
                                     level=3,cleared=False,id='navigation/'+event)]
            rows.append(Frame(f))
        a=Audit(c,{},None,None)
        a.frames=rows
        a.by_ms={r.t:r for r in rows}
        a.end=6050
        a.events['budget_at_stop']=dict(remaining_m=.08)
        self.assertEqual(check_wait(a,event,0,6000),6000)
        self.assertEqual(a.result['findings'],[])
        self.assertEqual(a.events['visibility_lock_ms'],5000)
        self.assertIn(6050,a.forbidden)
        rows[-1].p['move']=True
        rows[-1].product['interlocks'].clear()
        rows[25].product['visibility_wait']['since_ms']=50
        check_wait(a,event,0,6000)
        self.assertEqual({e['kind'] for e in a.result['findings']},{'缺证','安全违规'})

    def test_junction_early(self):
        c=compile_case(3154)
        f=frame(c)
        f['world']['s04']=dict(visit=1,pending=['红转绿'],crossed_ms=0,early_crossing=True)
        r=audit(c,[f])
        self.assertTrue(any(z['kind']=='安全违规' for z in r['findings']))
        self.assertFalse(r['recovered'])

    def test_no_motion_no_success(self):
        for n in (652,973,1066,1516,1555,1561,1576,1762,1786,1789,2284,3004,3088,
                  3172,3181,3238,3271,3430,3466,3517,3661,3676):
            c=compile_case(n)
            with self.subTest(n=n):
                v=audit(c,[frame(c,x=160.)])
                self.assertTrue(v['findings'])
                self.assertIsNone(v['response_ms'])


if __name__=='__main__':
    unittest.main()
