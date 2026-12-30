import unittest
from .observation import complete_hold, observed_refusal


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.c=dict(clause='Q22.24',condition=dict(params={'comparison':{'wait_s':5}}),timeout_ms=20000)
        self.f=dict(sim_ms=20000,speed=0.,collision=False)
        self.p=dict(grant=3,move=False,context={'task':1},phase='held')
        self.r=dict(header=dict(context=self.p['context'],stamp_ms=20000),accepted=True,stopped=True,grant=3)
        self.u=dict(brake=1.,throttle=0.,receipt=self.r)
        self.pd=dict(visibility_wait=dict(event='a',waiting=True,manual=True,since_ms=10000),
                     interlocks=[dict(level=3,id='a',reason='visibility_timeout',cleared=False)])
        self.d=dict(permission=self.p,product=self.pd)

    def test_stationary_window(self):
        def ok(t=20000):return complete_hold(self.c,t,self.f,self.d,self.u)
        self.assertTrue(ok())
        self.assertFalse(ok(19950))
        self.assertFalse(ok(20050))
        for obj,k,v in ((self.r,'accepted',False),(self.r,'stopped',False),(self.p,'move',True),
                        (self.pd['interlocks'][0],'cleared',True),(self.f,'collision',True),
                        (self.f,'speed',.001),(self.pd['visibility_wait'],'since_ms',16000),
                        (self.pd,'interlocks',[])):
            old=obj[k]
            obj[k]=v
            with self.subTest(k=k):self.assertFalse(ok())
            obj[k]=old
        self.c['condition']['params']['clear_delay_s']=3
        self.assertFalse(ok())

    def test_business_rejection_is_bound(self):
        self.c.update(clause='Q23.4',condition=dict(params=dict(stop_match='无匹配点')))
        self.p.update(phase='fault',reason='no_stop_point:A')
        self.f['business_response']=dict(op='traffic_stop_match',status='rejected',
                                         reason=self.p['reason'],source_ms=20000)
        self.pd['ld']=dict(valid=False,reason=self.p['reason'],source_ns=20000000000)
        def observe():return observed_refusal(self.c,self.f,self.d,self.u)
        self.assertEqual(observe()['source_ms'],20000)
        self.f['business_response']['source_ms']=0
        self.assertIsNone(observe())
        self.f['business_response']['source_ms']=20000
        self.r['accepted']=False
        self.assertIsNone(observe())
        self.r['accepted']=True
        self.pd['ld']['reason']='perception_invalid'
        self.assertIsNone(observe())
