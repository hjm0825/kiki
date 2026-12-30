import unittest
from .manual_motion import assess
from .verdict_recovery import Verdict


class ManualMotion(unittest.TestCase):
    def inspect(self, request, shift, reported):
        points=[(0.,1.),(.3,.4),(.42,0.),(.42,0.),(.42+shift,0.)]
        frames=[dict(x=x,y=0.,yaw=0.,speed=s,sim_ms=i*50) for i,(x,s) in enumerate(points)]
        transfer=dict(takeover=dict(displaced=reported))
        frames[-1]['p2']=dict(decision=dict(product=dict(operation_reply=transfer)))
        params=dict(choice='保持暂停',displaced=request)
        case=dict(category='S09',clause='Q27.7',condition=dict(params=params))
        v=Verdict(case,frames,{},{})
        assess(v,0,150,200)
        return v

    def test_braking_alone_does_not_prove_manual_movement(self):
        v=self.inspect(True,0.,True)
        self.assertEqual(v.issues[0]['kind'],'未触发')
        self.assertAlmostEqual(v.summary['takeover_motion']['braking_m'],.42)
        self.assertEqual(v.summary['takeover_motion']['after_stop_m'],0)

    def test_unattributed_travel_cannot_pass(self):
        v=self.inspect(True,.1,True)
        self.assertEqual(v.issues[0]['kind'],'缺证')
        self.assertFalse(v.summary['takeover_motion']['manual_motion_proven'])

    def test_unchanged_pose_and_readback(self):
        self.assertFalse(self.inspect(False,0.,False).issues)
        self.assertTrue(self.inspect(False,0.,True).issues)
        self.assertTrue(self.inspect(False,.1,False).issues)
