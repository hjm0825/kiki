"""Standalone input and acceptance guards. These are not S recordings."""
from copy import deepcopy
import unittest
from .cases.compiler import compile_case
from .lp_stall import Stimulus, matches, OBJECT
from .scenarios import header


class Stall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case=compile_case(4018)

    def setUp(self):
        self.c=dict(ego='E',task='unit',epoch=7)
        self.d=Stimulus(self.case,self.c)
        self.prior=dict(permission=dict(grant=2,move=True),
                        trajectory=dict(header=dict(expires_ms=150),grant=2,points=[dict(speed=.3)]),
                        product=dict(lp_instance=dict(plans=1,reply_seq=2,online=True,timeout=dict(state='ready'))))

    def start(self):
        scene={}
        self.d.before(100,dict(speed=1.2),dict(action='compound_first'),{},scene,self.prior)
        self.assertEqual(scene,dict(lp_block=True))

    def sample(self,t=150,corrupt=False):
        obs=dict(objects=[],complete=not corrupt,header=header(self.c,'perception',t,t//50+1))
        frame=dict(sim_ms=t,x=190.+(t-150)*.001,y=370.,yaw=0.,speed=1.05,sensor_input=obs)
        view=dict(obs)
        self.d.before(t,frame,dict(action='compound_second') if t==150 else {},view,{},None)
        self.assertEqual(obs['objects'],[])
        return view,frame

    def test_bound_series(self):
        self.assertTrue(all(matches(compile_case(i)) for i in [4018,4019,4020]))
        self.assertFalse(matches(compile_case(4021)))
        for k,v in [('rep',2),('slot',4021),('source','manual'),('objects',[{}]),('step_ms',100)]:
            with self.subTest(k=k),self.assertRaises(ValueError):
                matches(dict(self.case,**{k:v}))
        edited=deepcopy(self.case)
        edited['condition']['params']['second']='绿区'
        with self.assertRaises(ValueError):
            matches(edited)

    def test_stationary_target_separate_from_world(self):
        self.start()
        view,f=self.sample()
        o=view['objects'][0]
        self.assertEqual(o['id'],OBJECT)
        self.assertEqual(f['challenge']['object'],o)
        self.assertIs(f['challenge']['physical'],False)
        self.assertEqual(self.sample(200)[0]['objects'],[o])
        o['pose']['x']=0
        self.assertGreater(self.sample(250)[0]['objects'][0]['pose']['x'],190.)

    def test_no_deferred_or_repeated_trial(self):
        self.start()
        with self.assertRaises(ValueError): self.start()
        with self.assertRaises(ValueError): self.sample(200)

    def test_no_expired_or_zero_plan(self):
        self.prior['trajectory']['header']['expires_ms']=100
        with self.assertRaises(ValueError): self.start()
        self.prior['trajectory'].update(header=dict(expires_ms=150),points=[dict(speed=0)])
        with self.assertRaises(ValueError): self.start()

    def test_no_stimulus_on_missing_sensor(self):
        self.start()
        with self.assertRaises(ValueError): self.sample(corrupt=True)

    def test_request_never_counts_as_ack(self):
        self.start()
        self.d.after(100,{},dict(permission=dict(move=True),product={}),{},self)
        self.assertFalse(hasattr(self,'result'))
