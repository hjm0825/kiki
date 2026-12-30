"""Feed measured-pose fixtures through S, without starting the SDK or a controller."""
from copy import deepcopy
import unittest

from p2_product.plant import World,State
from p2_product.runtime import brake
from p2_product.scenarios import context
from .compiler import compile_case,verify
from .protection import PHYSICAL


def run_world(supplement=None,*,end=1750,miss=None,slot=3892):
    case=compile_case(slot,supplement=supplement)
    ctx=context('6'*32,case,'a'*64)
    w=World(case,case['positions']['start']['pose'],ctx['task'],ctx['epoch'])
    frames=[]
    for ms in range(0,end,50):
        if ms==50:w.state=State(190.1,370.,0.,0.)
        f,s=w.step(ms,brake('fixture'),[],dispatch_ms=0)
        raw=w.observe(ctx,None if ms==miss else s,ms)
        original=deepcopy(raw)
        f.update(sim_ms=ms,sensor_input=raw)
        observed=w.trigger.incident_view(ms,ctx,raw,f)
        command=w.trigger.incident(ms,ctx,observed,f)
        w.trigger.observe_incident(ms,ctx,observed,f,{}, {})
        frames.append((f,original,observed,command))
    return w.trigger.report(),frames


class TestProtection(unittest.TestCase):
    def test_independent_identity_no_inferred_pass(self):
        for slot in (3892,3893,3894):
            c=compile_case(slot)
            e=compile_case(slot,supplement=PHYSICAL)
            for key in ('condition','cid','inputs','objects','positions','bundle_id','rep','sensor'):
                self.assertEqual(c[key],e[key])
            for key in ('display_id','label','case_sha256','layer','source','program'):
                self.assertNotEqual(c[key],e[key])
            self.assertEqual(e['layer'],'新增')
            self.assertNotIn('p2_world',c['program'])
            verify(c);verify(e)
            e['challenge_profile']['path'][3][0]=.3
            with self.assertRaises(ValueError):verify(e)
        for bad in (2284,3880,3901):
            with self.assertRaises(ValueError):compile_case(bad,supplement=PHYSICAL)
        with self.assertRaises(ValueError):compile_case(3892,supplement='other')

    def test_same_clock_independent_sources(self):
        proof,frames=run_world()
        physical,other=run_world(PHYSICAL)
        for report in (proof,physical):
            self.assertEqual(report['missing_external_ops'],['protection_transition'])
            self.assertEqual(report['untriggered'],[])
            self.assertTrue(report['incident']['unconfirmed'])
            sample=report['incident']['challenge']['samples']
            self.assertEqual([e['index'] for e in sample],list(range(11)))
            self.assertEqual(len({e['object']['id'] for e in sample}),1)
            self.assertEqual(sample[-1]['source_ms']-sample[1]['source_ms'],450)
        self.assertFalse(proof['incident']['challenge']['physical'])
        self.assertTrue(physical['incident']['challenge']['physical'])
        self.assertNotEqual(proof['case_sha256'],physical['case_sha256'])
        for (a,raw,o,cmd),(b,sensor,o2,cmd2) in zip(frames,other):
            self.assertEqual(a['sensor_input'],raw)
            self.assertEqual(b['sensor_input'],sensor)
            self.assertEqual(sensor,o2)
            self.assertNotEqual(o['header']['context']['scene'],o2['header']['context']['scene'])
            self.assertEqual(len(o['objects']),len(o2['objects']))
            for x,y in zip(o['objects'],o2['objects']):
                for key in ('id','kind','dynamic','pose','vx','vy'):
                    self.assertEqual(x[key],y[key])
                # S fits the rectangle from polygon coordinates.
                for key in ('length','width'):
                    self.assertAlmostEqual(x[key],y[key],delta=1.e-12)
            self.assertEqual(o['complete'],o2['complete'])
            self.assertEqual(len(a['objects']),0)
            self.assertIsNone(a['clearance'])
            self.assertEqual(bool(cmd),a['sim_ms']==50)
            self.assertEqual(bool(cmd2),b['sim_ms']==50)
            if b['sim_ms']:
                self.assertEqual(len(b['objects']),1)
                self.assertFalse(b['collision'] or b['sweep_unknown'] or b['road_contact'])
                self.assertGreaterEqual(b['swept_clearance_lower_m'],.10)
                self.assertGreaterEqual(b['clearance'],.10)
                self.assertEqual(str(b['objects'][0]['id']),a['challenge']['object']['id'])
        self.assertAlmostEqual(other[1][0]['clearance'],.176)
        self.assertAlmostEqual(other[26][0]['clearance'],.50)
        self.assertAlmostEqual(other[-1][0]['clearance'],.176)

    def test_mid_transition_or_missing_observation(self):
        for supplement in (None,PHYSICAL):
            proof,_=run_world(supplement,end=1500)
            self.assertIn('protection_transition',proof['untriggered'])
            proof,frames=run_world(supplement,miss=1300)
            self.assertIn('protection_samples',proof['untriggered'])
            f,raw,o,cmd=frames[26]
            self.assertEqual(raw,o)
            self.assertFalse(o['complete'])
            self.assertEqual(proof['incident']['challenge']['missing_ms'],[1300])
            self.assertFalse(cmd)
        proof,frames=run_world(miss=50)
        self.assertEqual(proof['incident']['trigger_ms'],100)
        self.assertFalse(frames[1][3])

    def test_nonphysical_red_never_becomes_a_body(self):
        for slot in (3877,3880,3883,3886,3889):
            proof,frames=run_world(slot=slot)
            self.assertTrue(all(not f['objects'] and f['clearance'] is None for f,_,_,_ in frames))
            if slot==3889: # a parked ego cannot satisfy 'before stopping'
                self.assertIn('protection_transition',proof['untriggered'])
            else:
                self.assertEqual(proof['untriggered'],[])
            self.assertEqual(proof['missing_external_ops'],['protection_transition'])


if __name__=='__main__':
    unittest.main()
