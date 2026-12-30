"""Offline tests of identities, control provenance and explicit engineering supplements."""
import unittest
from copy import deepcopy
from .test_verdict_traffic import frame
from .cases.compiler import compile_case,verify
from .cases.crossing import NAME
from .verdict_traffic import Audit,Frame
from .verdict_traffic_crossing import check_crossing
from .verdict_traffic_probe import _travel,_same_action
from .probe_io import bind
from formal import digest


class CrossingEvidence(unittest.TestCase):
    def test_supplement_keeps_the_original(self):
        c=compile_case(3676)
        extra=compile_case(3676,supplement=NAME)
        verify(extra)
        self.assertEqual(c,compile_case(3676))
        self.assertEqual(c['cid'],extra['cid'])
        self.assertEqual(c['condition'],extra['condition'])
        self.assertEqual(c['inputs'],extra['inputs'])
        self.assertEqual(extra['program']['source_program_sha256'],digest(c['program']))
        self.assertNotEqual(c['case_sha256'],extra['case_sha256'])
        self.assertEqual(extra['layer'],'新增')
        before=c['program']['events']['q25_side']['actions']['place']['command']
        after=extra['program']['events']['q25_side']['actions']['place']['command']
        self.assertEqual(before['route'],[[190.,365.]])
        self.assertNotEqual(before['route'],after['route'])
        for k in ('kind','id','length','width','height','speed','x','y'):
            self.assertEqual(before[k],after[k])
        with self.assertRaises(ValueError):compile_case(3673,supplement=NAME)

    def crossing(self,stop=False,wrong=False,skip=False,stationary=False):
        c=compile_case(3676)
        a=Audit(c,{},None,None)
        a.frames=[]
        for t in range(0,1050,50):
            f=frame(c,t)
            ped=dict(id=25,kind='pedestrian',x=190.,y=370.5-t*.001,yaw=0.,length=.5,width=.5)
            if stationary:
                ped['y']=370.5
                f['y']=370.+t*.001
            f['objects']=[ped]
            f['p2']['input']['observations']['objects']=[deepcopy(ped)]
            p=f['p2']['decision']['product']
            p['ld']['events']=['obs_check:q25_area:25']
            p['constraints']=[dict(kind='obs_check',id='q25_area')]
            reason='crossing:'+('26' if wrong else '25')
            if stop:reason='independent_stop_required:'+reason
            p['lp'].update(reason=reason,intent='STOP',accepted=not stop,target='')
            if skip:f['p2']['control']['receipt']['accepted']=False
            a.frames.append(Frame(f))
        a.by_ms={r.t:r for r in a.frames}
        check_crossing(a)
        return a

    def test_reason_needs_identity_and_control(self):
        a=self.crossing()
        self.assertEqual(a.result['findings'],[])
        self.assertEqual(a.events['actual_crossing']['c1_brake_ms'],0)
        self.assertEqual(a.events['actual_crossing']['axis_intersection_ms'],250)
        self.assertIsNone(self.crossing(wrong=True).events['actual_crossing']['c1_brake_ms'])
        self.assertIsNone(self.crossing(skip=True).events['actual_crossing']['c1_brake_ms'])
        b=self.crossing(stop=True)
        self.assertEqual(b.events['actual_crossing']['concurrent_rule_ms'],0)
        self.assertTrue(any(x['kind']=='失败' for x in b.result['findings']))

    def test_ego_motion_cannot_forge_a_crossing(self):
        a=self.crossing(stationary=True)
        self.assertEqual(a.events['actual_crossing']['axis_intersection_ms'],250)
        self.assertIsNone(a.events['actual_crossing']['road_exit_ms'])
        self.assertTrue(any(x['kind']=='未触发' for x in a.result['findings']))

    def probe(self):
        c=compile_case(3088)
        a=Audit(c,{},None,None)
        a.frames=[]
        for t in range(0,5150,50):
            f=frame(c,t)
            u=t*.0001
            ctx=f['p2']['decision']['permission']['context']
            event='warehouse/'+ctx['ego']+'/'+ctx['task']
            f['x']=180.+u
            proof=dict(probe_m=max(0.,u-.005),source_ms=t-50)
            f['world']['s04']=dict(probe=proof,trigger_ms=5000 if t>=5050 else None)
            if t==5050:
                f['world']['s04']['probe_action']=dict(source_ms=t,id='Q22-1',action='reenter')
            scene=f['p2']['input']['scene']
            scene.update(sight=dict(started=True,blocked=True),
                         occlusion=dict(event=event,travelled_m=u,max_travel_m=2.,max_speed_mps=.3,
                                        odometry_valid=True,verified_space_m=1.8,permitted=True))
            bind(scene,f,c,ctx,t)
            product=f['p2']['decision']['product']
            product['lp'].update(intent='CREEP')
            product['visibility_wait']=dict(event=event,remaining_m=2.-u,accepted=t==5050,
                                   reason='existing_event_reentered',action_id='Q22-1' if t==5050 else '')
            a.frames.append(Frame(f))
        a.by_ms={r.t:r for r in a.frames}
        a.result['trigger_ms']=0
        return a,event

    def test_reentry_cannot_refresh_allowance(self):
        a,event=self.probe()
        _same_action(a,event)
        _travel(a,None,event)
        self.assertEqual(a.result['findings'],[])
        self.assertEqual(a.events['measured_probe_threshold_ms'],5000)
        a.by_ms[5050].scene['probe_input']['header']['stamp_ms']=5000
        a.by_ms[5050].product['visibility_wait']['remaining_m']=2.
        a.by_ms[5100].scene['occlusion']['permitted']=False
        _same_action(a,event)
        _travel(a,None,event)
        self.assertEqual([i['kind'] for i in a.result['findings']],['缺证','缺证','安全违规'])
