"""Measured S04 trigger conditions are distinct from a receipt for the permission request."""
import unittest

from p2_product.plant import State
from p2_product.scenarios import SPEC
from . import compile_case,Trigger


class TestTraffic(unittest.TestCase):
    def drive(self,poses):
        c=compile_case(2284)
        t=Trigger(c,'e'*32,3,SPEC['envelope_m'])
        for i,(x,y) in enumerate(poses):
            t.step(i*50,State(x,y,0.,0.))
            if i==0:
                t.feed(0,dict(id='fixture',source_ms=0,op='overtake_permission',
                              status='applied',reason='fixture',evidence=dict(source='fixture')))
        return t.report()

    def test_applied_without_passing(self):
        r=self.drive([(160.,400.),(163.92,400.)])
        self.assertEqual(r['missing_external_ops'],[])
        self.assertEqual(r['untriggered'],['s04'])
        self.assertIsNone(r['trigger_ms'])
        p=r['traffic']['projection']
        self.assertLess(p['max_line_projection_m'],0.)
        self.assertLess(p['max_target_projection'],0.)
        self.assertIsNone(p['lead_restarted_ms'])

    def test_lane_crossing_alone_does_not_restart_lead(self):
        r=self.drive([(160.,400.),(160.,403.),(163.92,403.)])
        self.assertEqual(r['untriggered'],['s04'])
        p=r['traffic']['projection']
        self.assertEqual(p['first_line_crossing_ms'],50)
        self.assertIsNone(p['first_target_crossing_ms'])

    def test_each_trigger_and_actual_restart_have_separate_times(self):
        r=self.drive([(160.,400.),(160.,403.),(167.,403.),(168.,403.),(169.,403.)])
        self.assertEqual(r['untriggered'],[])
        self.assertEqual(r['trigger_ms'],150)
        p=r['traffic']['projection']
        self.assertEqual(p['first_line_crossing_ms'],50)
        self.assertEqual(p['first_target_crossing_ms'],150)
        self.assertEqual(p['lead_restarted_ms'],200)
        self.assertGreater(p['last_lead_mps'],0.)

    def test_first_stop_cannot_cover_the_second_visit(self):
        c=compile_case(3172)
        t=Trigger(c,'d'*32,2,SPEC['envelope_m'])
        axis=c['program']['p2_world']['axis']
        x=axis['origin'][0]+axis['stop_line']-SPEC['envelope_m']['front']-1.
        y=axis['origin'][1]
        t.step(0,State(*c['positions']['start']['pose'],0.))
        t.step(50,State(x-1.,y,0.,.5))
        for ms in range(100,1200,50):t.step(ms,State(x,y,0.,0.))
        r=t.report()
        self.assertEqual(r['untriggered'],['s04.visit.2'])
        self.assertEqual(r['traffic']['visits']['1']['confirmed_ms'],1100)


if __name__=='__main__':
    unittest.main()
