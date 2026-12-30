"""Engineering-only C1 selection. Frozen reference values remain mandatory everywhere else."""
from copy import deepcopy
import unittest

from adapters.control.controller import Controller
from adapters.control.frozen import load
from adapters.control.test_vectors import context, pose, tick
from . import cases, deployment, edited
from .receipt_audit import C1_DIGEST
from .scenarios import digest, vehicle


class SavedModules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = cases.compile_case(1)
        cls.original = load(vehicle())[2]
        cls.sources = {'unit': 'f'*64}
        cls.planner = dict(candidate=True, role='planning', registration='P2Product_Planning',
                           interface='p2-simulation-v3', version='P2.0.0', frozen=False,
                           build_sha256='a'*64, source_sha256=digest(cls.sources))

    def setUp(self):
        self.profile = dict(schema=1, slot=1, scene_id=23, revision=3, ego='Ego_001', speed='envelope.v1',
                            config_sha256='b'*64, source_scene_sha256='c'*64, case_sha256=self.base['case_sha256'],
                            bundle_id=self.base['bundle_id'], planner_sha256=self.planner['build_sha256'],
                            sources_sha256=digest(self.sources), interfaces_sha256='d'*64,
                            control_sha256=self.original['build_sha256'], parameter_sha256=self.original['parameter_sha256'],
                            parameters=dict(self.original['effective_parameters'],lookahead_base=.6))

    def controller(self, profile):
        return Controller(context(),vehicle(),pose(10.),clock=lambda:0.,
                          edited=edited.tracker_config(profile))

    def freeze(self):
        supplement = edited.shape(self.profile)
        case = cases.compile_case(1,supplement=supplement,module_profile=self.profile)
        control = self.controller(self.profile).identity
        versions = dict(planning=self.planner, control=control, sources=self.sources, interfaces_sha256='d'*64,
                        deployment=deployment.selection(self.planner,control))
        return dict(acceptance=False,interactive=True,versions=versions,supplement=supplement,cases=[case])

    def test_selection_changes_real_tracker_steering_and_never_changes_install(self):
        ctrl = self.controller(self.profile)
        baseline = self.controller(None)
        self.assertEqual(digest(baseline.identity),C1_DIGEST)
        self.assertEqual(ctrl.identity['parameter_sha256'],baseline.identity['parameter_sha256'])
        self.assertNotEqual(edited.parameter_id(ctrl.identity),edited.parameter_id(baseline.identity))
        f = tick(0,count=7)
        f['ego']['pose']['y'] = .001
        a,b = ctrl.step(deepcopy(f)),baseline.step(deepcopy(f))
        for result in (a,b):
            self.assertTrue(result['receipt']['accepted'])
            self.assertTrue(result['diagnostics']['tracker_executed'])
        self.assertEqual(a['diagnostics']['tracker_parameters'],self.profile['parameters'])
        self.assertLess(abs(a['steer']),abs(b['steer']))
        self.assertNotEqual(0.,a['steer'])
        self.profile['parameters']['lookahead_base'] = .5
        self.assertEqual(ctrl.tracker.config.lookahead_base,.6)
        self.assertEqual(digest(load(vehicle())[2]),C1_DIGEST)

    def test_drift_rejected_before_use(self):
        ctrl = self.controller(self.profile)
        object.__setattr__(ctrl.tracker.config,'lookahead_base',.5)
        out = ctrl.step(tick(0))
        self.assertEqual(out['reason'],'tracker_configuration_changed')
        self.assertEqual((out['throttle'],out['brake']),(0.,1.))
        self.assertFalse(out['diagnostics']['tracker_executed'])

    def test_parameters_are_not_a_free_control_interface(self):
        for patch in ({'lookahead_base':.7},{'lookahead_base':True},{'steer_rate':1},
                      {'throttle_limit':.25},{'speed_ki':float('nan')},{'extra':1.}):
            profile=deepcopy(self.profile)
            profile['parameters'].update(patch)
            with self.assertRaises(ValueError):
                self.controller(profile)
        for key,value in [('ego','Ego_002'),('revision',True),('scene_id',0),('speed','envelope.capped.v1'),
                          ('planner_sha256','../p2_sim'),('extra',1),('slot',2)]:
            with self.assertRaises(ValueError):
                edited.shape(dict(self.profile,**{key:value}))

    def test_case_cannot_mix_revisions_slots_or_engineering_modes(self):
        freeze=self.freeze()
        case,=freeze['cases']
        edited.check_archive(case,freeze,C1_DIGEST)
        self.assertNotEqual(case['case_sha256'],self.base['case_sha256'])
        self.assertEqual(self.base['condition'],case['condition'])
        self.assertEqual(self.base['graph'],case['graph'])
        self.assertEqual(case['layer'],'新增')
        for patch in ({'acceptance':True},{'interactive':False},{'cases':[case,case]},{'supplement':None}):
            with self.assertRaises(ValueError):
                edited.check_archive(case,dict(freeze,**patch),C1_DIGEST)
        for patch in ({'revision':4},{'case_sha256':'a'*64},{'bundle_id':'b'*64}):
            with self.assertRaises(ValueError):
                cases.compile_case(1,supplement=freeze['supplement'],module_profile=dict(self.profile,**patch))
        for position,mark,source in [(2,freeze['supplement'],self.profile),(1,None,self.profile),
                                     (1,freeze['supplement'],None),(1,'S-goal-v1-bad',self.profile)]:
            with self.assertRaises(ValueError):
                cases.compile_case(position,supplement=mark,module_profile=source)

    def test_archive_rejects_unbound_or_changed_control(self):
        freeze=self.freeze()
        case,=freeze['cases']
        versions=freeze['versions']
        check=lambda c,v:edited.verified_control(c,v,v['control'],C1_DIGEST)
        self.assertTrue(check(case,versions))
        self.assertFalse(check(self.base,versions))
        self.assertFalse(check(case,dict(versions,control=self.original)))
        for k in ('build_sha256','parameter_sha256','tracker_core_sha256','vehicle_yaml_sha256','control_yaml_sha256'):
            bad=deepcopy(versions)
            bad['control'][k]='0'*64
            self.assertFalse(check(case,bad))
        for patch in ({'interfaces_sha256':'a'*64},{'planning':dict(self.planner,frozen=True)},
                      {'planning':dict(self.planner,registration='P2_Planning')},
                      {'deployment':deployment.selection(self.planner,self.original)}):
            self.assertFalse(check(case,dict(versions,**patch)))
        changed=deepcopy(versions)
        changed['control']['effective_parameters']['speed_kp']=.7
        self.assertFalse(check(case,changed))
        with self.assertRaises(ValueError):
            deployment.selection(self.planner,changed['control'])
