"""Negative controls for the registered speed profiles. No SDK, C1 or drive."""
from copy import deepcopy
import hashlib
import json
import unittest

from . import deployment as d
from . import speed_exercise as s
from .scenarios import CONTROLLER, PLANNER, digest, header


class EngineeringSpeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from .cases import compile_case
        cls.source=compile_case(1)
        cls.cases={mode:compile_case(1,supplement=name) for name,mode in s.PROFILES.items()}

    def setUp(self):
        self.planner=dict(registration=PLANNER,role='planning',version='P2.0.0',
                          interface='p2-simulation-v3',frozen=False,build_sha256='a'*64)
        self.control=dict(registration='C1_Control',role='control',version='C1.0.0',
                          frozen=True,build_sha256='b'*64,parameter_sha256='c'*64)

    def test_fixed_world_separate_from_source_and_acceptance(self):
        from .cases import compile_case, verify
        original=self.source
        self.assertTrue(original['objects'])
        signatures={original['case_sha256']}
        for case in self.cases.values():
            verify(case)
            self.assertEqual(case['speed_source_sha256'],original['case_sha256'])
            self.assertEqual(case['graph'],original['graph'])
            self.assertEqual(case['sensor'],original['sensor'])
            self.assertEqual(case['positions'],original['positions'])
            self.assertEqual(case['inputs']['barriers'],[])
            self.assertEqual(case['objects'],[])
            self.assertEqual(case['layer'],'新增')
            self.assertTrue(s.enabled(case,False,False,1))
            signatures.add(case['case_sha256'])
            for formal,manual,n in ((True,False,1),(False,True,1),(False,False,2)):
                with self.assertRaises(ValueError):s.enabled(case,formal,manual,n)
        self.assertEqual(len(signatures),5)
        self.assertEqual(compile_case(1),original)
        for slot,profile in ((2,'P2-speed-switch-v1'),(1,'P2-speed-legacy-v1')):
            with self.assertRaises(ValueError):
                compile_case(slot,supplement=profile)

    def test_untrusted_variants_and_mixed_candidate(self):
        from .cases import verify
        case=self.cases['reject']
        cfg=case['speed_exercise']
        request=d.selection(self.planner,self.control,cfg)
        self.assertEqual(request['resume_minimum_m'],80.)
        self.assertEqual(request['speed'],d.DEFAULT_SPEED)
        with self.assertRaises(ValueError):
            d.selection(dict(self.planner,frozen=True),self.control,cfg)
        for role,key,value in (('planner','registration','P2_Planning'),
                ('planner','version','P2.0.0-test'),('control','version','C2.0.0'),
                ('control','registration','C2_Control')):
            plan,ctl=map(deepcopy,(self.planner,self.control))
            (plan if role=='planner' else ctl)[key]=value
            with self.assertRaises(ValueError):
                d.selection(plan,ctl,cfg)
        mixed=deepcopy(case)
        mixed['speed_exercise']['resume_minimum_m']=0.
        mixed['case_sha256']=digest({k:v for k,v in mixed.items() if k!='case_sha256'})
        with self.assertRaises(ValueError):d.selection(self.planner,self.control,mixed['speed_exercise'])
        with self.assertRaises(ValueError):verify(mixed)
        self.assertEqual(len({d.selection(self.planner,self.control,c['speed_exercise'])
                              ['planner']['parameters_sha256'] for c in self.cases.values()}),4)

    @staticmethod
    def plugin(role,name,**extra):
        text=json.dumps(dict(step_m=.2,**extra),sort_keys=True,separators=(',',':'))
        return dict(api=d.PLUGINS[role][0],id=name,version='1',build_sha256='a'*64,
                    parameters=text,parameters_sha256=hashlib.sha256(text.encode()).hexdigest())

    def fixture(self,mode):
        config=self.cases[mode]['speed_exercise']
        req=d.selection(self.planner,self.control,config)
        initial={k:self.plugin(k,v) for k,(_,v) in d.PLUGINS.items()}
        limited=self.plugin('speed',d.CAPPED_SPEED,domain='clear_straight',cap_mps=.6,
                            **(dict(min_activation_remaining_m=80.) if mode=='reject' else {}))
        if mode=='capped':initial['speed']=limited
        actual=dict(req,planner_instance='task/22/123',control_adapter=CONTROLLER,plugins=initial)
        if mode in ('reject','switch'):actual['resume_speed']=limited
        d.check_setup(req,actual,'task/22/123')
        return req,actual

    def test_provenance_and_exact_activated_calibration(self):
        for mode in self.cases:
            req,actual=self.fixture(mode)
            projected=d.installed_identity(actual)
            self.assertEqual(projected['plugins']['speed']['id'],req['speed'])
            self.assertEqual('resume_speed' in projected,mode in ('switch','reject'))
            if 'resume_speed' in projected:
                self.assertEqual(projected['resume_speed']['parameters_sha256'],
                                 actual['resume_speed']['parameters_sha256'])
                wrong=deepcopy(actual)
                wrong['resume_speed']=self.plugin('speed',d.CAPPED_SPEED,domain='clear_straight',cap_mps=.7)
                with self.assertRaises(ValueError):d.check_setup(req,wrong,'task/22/123')
                wrong=deepcopy(actual)
                wrong['plugins']['speed']=wrong['resume_speed']
                with self.assertRaises(ValueError):d.check_setup(req,wrong,'task/22/123')
        req,good=self.fixture('switch')
        req2,reject=self.fixture('reject')
        self.assertNotEqual(req,req2)
        good['resume_speed']=reject['resume_speed']
        with self.assertRaises(ValueError):d.check_setup(req,good,'task/22/123')

    def test_pause_resume_requires_fresh_stop_and_does_not_repeat(self):
        driver=s.Driver()
        running=dict(permission=dict(phase='running'))
        self.assertFalse(driver.events(s.PAUSE-50,running,{},None,1.2))
        self.assertEqual(driver.events(s.PAUSE,running,{},None,1.2)[0]['command'],'pause')
        self.assertFalse(driver.events(s.PAUSE,running,{},None,1.2))
        ctx=dict(task='drive')
        held=dict(permission=dict(phase='held',reason='pause_confirmed',grant=3,context=ctx,move=False),
                  trajectory=None,pauses=['supervisor:'+s.CAUSE])
        msg=dict(grant=3,header=header(ctx,'c1',6950,140),accepted=True,stopped=True,at_goal=False)
        for r,duration,speed in ((msg,999,0.),(msg,1000,.1),(dict(msg,stopped=False),1000,0.),
                (dict(msg,accepted=False),1000,0.),(dict(msg,grant=2),1000,0.),
                (dict(msg,header=header(ctx,'c1',6900,139)),1000,0.)):
            self.assertFalse(driver.events(7000,held,r,duration,speed))
        self.assertEqual(driver.events(7000,held,msg,1000,0.)[0]['command'],'resume')
        self.assertFalse(driver.events(7000,held,msg,1000,0.))

    def test_unconfirmed_worker_stop_and_forged_preview(self):
        req,actual=self.fixture('reject')
        worker=dict(pid=23,parent=22,task='task',start_ticks=124,worker_instance='task/23/124',
                    generation=1,online=True,protocol='local-lp-v1',planner_sha256='a'*64,
                    plans=0,reply_seq=0,last_active_instance=0,last_trial_seq=0,
                    last_trial_instance=0,last_trial_speed='',last_trial_peak_mps=0.,
                    last_trial_activation_failure='',speed=req['speed'],commit=1,route=1,stage=1,
                    speed_parameters_sha256=actual['plugins']['speed']['parameters_sha256'])
        for key,value in [('parent',23),('pid',22),('start_ticks',0),('speed',d.CAPPED_SPEED),
                          ('generation',2),('plans',1),('last_active_instance',1),('online',False)]:
            with self.assertRaises(ValueError):
                s.Proof(self.cases['reject'],actual,dict(worker,**{key:value}))
        proof=s.Proof(self.cases['reject'],actual,worker)
        ctx=dict(task='task',stage=1,route=1)
        packet=dict(now_ms=0,ego=dict(speed=0.),events=[],scene={},
                    observations=dict(objects=[],complete=True,header=dict(stamp_ms=0)))
        decision=dict(permission=dict(context=ctx,move=False,phase='preparing',grant=1),
                      trajectory=None,event_results=[],
                      product=dict(commit=1,lp_instance=dict(worker,slot_clock_ms=0),
                                   lp_process_observed=proof.witness,
                                   composition=dict(trial=None,attempt=None)))
        for key,value in [('last_trial_seq',1),('slot_clock_ms',50),('speed',d.CAPPED_SPEED),
                          ('last_trial_activation_failure',s.INIT_FAILURE)]:
            wrong=deepcopy(decision)
            wrong['product']['lp_instance'][key]=value
            with self.assertRaises(ValueError):proof.step(packet,wrong)
        self.assertEqual(proof.step(packet,decision)['id'],d.DEFAULT_SPEED)
        with self.assertRaises(ValueError):proof.step(packet,decision)
