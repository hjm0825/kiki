"""Counterexamples for the observed S→NAV boundary. No SDK or control process."""
import unittest

from p2_product.plant import World, State
from p2_product.scenarios import context,header,SPEC
from p2_product.runtime import brake
from .compiler import compile_case
from .localization import Localization
from .incident import Incident


def build(slot):
    c=compile_case(slot)
    ctx=context('8'*32,c,'a'*64)
    return c,ctx


def feedback(ctx,ms,grant=2):
    return dict(accepted=True,grant=grant,header=header(ctx,'c1',ms,ms//50+1),stopped=True)


def frame(ms,x,receipt=None):
    return dict(x=x,y=370.,yaw=0.,speed=0.,sim_ms=ms,world=dict(results=[]),
                execution_receipt=receipt)


def request(ctx,ms,*,rolling=False):
    return dict(context=ctx,region='q27_enter',request='visit_1',mode='indoor',
                visit=1,direction=1,rolling=rolling,begin_ns=ms*1000000,deadline_ns=(ms+200)*1000000)


def decision(req=None):
    return dict(permission=dict(move=False,grant=2),product=dict(localization=dict(pending=req)))


class TestSwitch(unittest.TestCase):
    def drive(self,slot,first=1050):
        c,ctx=build(slot)
        loc=Localization(c,ctx)
        replies=[]
        req=request(ctx,first-50)
        for ms in range(0,first+350,50):
            f=frame(ms,179.95,feedback(ctx,ms-50) if ms else None)
            prev=decision(req) if ms==first else decision()
            scene={}
            loc.add(ms,f,scene,prev)
            if ms<first: self.assertNotIn('localization',scene)
            if 'localization' in scene:
                self.assertEqual(scene['localization'],f['localization']['reply'])
                replies.append(f['localization'])
        return req,replies,loc.active

    def test_zones_and_physical_stillness(self):
        c,ctx=build(3823)
        loc=Localization(c,ctx)
        scene={}
        loc.add(0,frame(0,160.),scene,None)
        self.assertEqual([d['stops'][0]['s'] for d in scene['zones']],[20.,50.])
        self.assertLess(scene['zones'][0]['first_s'],20.)
        self.assertEqual(loc.active,'outdoor')
        req,items,active=self.drive(3823)
        result,=items
        self.assertEqual(result['request'],req)
        self.assertTrue(result['reply']['confirmed'])
        self.assertEqual(result['candidate']['map_pose'],[179.95,370.,0.])
        self.assertEqual(active,'indoor')
        _,items,active=self.drive(3823,first=1000)
        self.assertFalse(items[0]['reply']['confirmed'])
        self.assertEqual(active,'outdoor')

    def test_not_inferred_from_injection(self):
        for slot in (3841,3844,3847,3850,3853,3856):
            with self.subTest(slot=slot):
                req,items,active=self.drive(slot)
                self.assertEqual(active,'outdoor')
                if slot==3844:
                    self.assertFalse(items)
                    continue
                item,=items
                result=item['reply']
                if slot==3841:self.assertFalse(result['acknowledged'])
                if slot==3847:self.assertTrue(result['jump'])
                if slot==3850:self.assertFalse(result['quality'])
                if slot==3853:self.assertGreater(item['ms']*1000000,req['deadline_ns'])
                if slot==3856:self.assertNotEqual(result['request']['visit'],req['visit'])

    def test_initial_correct_mode_and_wrong_request(self):
        for slot,expected in [(3835,'indoor'),(3838,'outdoor')]:
            c,ctx=build(slot)
            loc=Localization(c,ctx)
            self.assertEqual(loc.active,expected)
            self.assertEqual(loc.zones[0]['id'],'q27_start' if slot==3838 else 'q27_exit')
        c,ctx=build(3823)
        loc=Localization(c,ctx)
        loc.add(0,frame(0,180.),{},None)
        bad=request(dict(ctx,task='other'),0)
        with self.assertRaises(ValueError):
            loc.add(50,frame(50,180.),{},decision(bad))


class TestIncidents(unittest.TestCase):
    def test_perception_hits_actual_s_sensor(self):
        c,ctx=build(3901)
        w=World(c,c['positions']['start']['pose'],ctx['task'],ctx['epoch'])
        commands=[]
        samples=[]
        for ms in range(0,1200,50):
            # Feed an observed rear-axle crossing to the real S owner and receiver.
            if ms==50:w.state=State(190.1,370.,0.,0.)
            f,s=w.step(ms,brake('idle'),[],dispatch_ms=0,channels={'perception':w.sensor.apply})
            o=w.observe(ctx,s,ms); f['sim_ms']=ms
            cmd=w.trigger.incident(ms,ctx,o,f)
            if cmd:commands.append(cmd)
            if not o['complete']:samples.append(ms)
            w.trigger.observe_incident(ms,ctx,o,f,{}, {})
        proof=w.trigger.report()
        self.assertEqual([(e['source_ms'],e['action']) for e in commands],[(50,'perception_gap')])
        self.assertEqual(samples,list(range(50,1050,50)))
        self.assertEqual(proof['incident']['first_recovery_ms'],1050)
        self.assertEqual(proof['missing_external_ops'],['perception'])
        self.assertEqual(proof['incident']['unconfirmed'],[commands[0]['id']])

    def test_real_observation_and_ack_are_separate(self):
        c,ctx=build(3919)
        runtime=Incident(c,ctx['task'],ctx['epoch'])
        sent=runtime.next(0,ctx,{},frame(0,190.))
        self.assertEqual(sent['action'],'lose_stream')
        self.assertEqual(sent['params']['duration_s'],5)
        self.assertEqual(runtime.observe(0,ctx,{},frame(0,190.),{},{}),[])
        self.assertEqual(runtime.next(50,ctx,{},frame(50,190.)),{})
        ack=dict(id=sent['id'],op=sent['op'],source_ms=50,status='rejected',
                 reason='test_rejection',evidence=dict(channel='test'))
        result=runtime.observe(50,ctx,{},frame(50,190.),dict(product=dict(incident=dict(ack=ack))),{})
        self.assertEqual(result[0]['status'],'rejected')
        runtime.next(100,ctx,{},frame(100,190.))
        with self.assertRaises(ValueError):
            runtime.observe(100,ctx,{},frame(100,190.),dict(product=dict(incident=dict(ack=ack))),{})

    def test_no_pause_before_activation_and_no_fake_second(self):
        c,ctx=build(3973)
        runtime=Incident(c,ctx['task'],ctx['epoch'])
        for ms in range(0,1300,50):
            cmd=runtime.next(ms,ctx,{},frame(ms,189. if ms==0 else 190.))
            self.assertEqual(cmd.get('action'),'emergency' if ms==50 else None)
            runtime.observe(ms,ctx,{},frame(ms,190.),{},dict(receipt=feedback(ctx,ms)))
        self.assertEqual(runtime.summary()['missing'],['recover'])


if __name__=='__main__':
    unittest.main()
