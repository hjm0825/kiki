"""Synthetic authority failures. Actual SDK Reset and C1 are checked separately."""
from copy import deepcopy
import hashlib
import os
import unittest

from . import deployment as d
from .scenarios import CONTROLLER, PLANNER, digest


class Installed(unittest.TestCase):
    def setUp(self):
        self.versions=dict(
            planning=dict(registration=PLANNER, role='planning', version='P2.0.0',
                          interface='p2-simulation-v3', build_sha256='a'*64),
            control=dict(registration='C1_Control',role='control',version='C1.0.0',
                         frozen=True,build_sha256='b'*64,parameter_sha256='c'*64))
        self.deployment=d.selection(self.versions['planning'],self.versions['control'])
        self.versions['deployment']=self.deployment
        self.token='e'*32
        self.ctx=dict(task=self.token, composition=int(digest(self.deployment)[:13],16),route=1)
        self.m=dict(deployment=self.deployment,p2_context=self.ctx)
        self.members={role:dict(pid=i,token=self.token,runtime_instance=f'{self.token}/{i}/321')
                      for i,role in enumerate(('control','planning'),22)}
        self.ctrl=self.members['control']['runtime_instance']
        params='{"cruise":1.2}'
        plugins={k:dict(id=name,api=api,version='1',build_sha256='a'*64,parameters=params,
                   parameters_sha256=hashlib.sha256(params.encode()).hexdigest())
                 for k,(api,name) in d.PLUGINS.items()}
        self.setup=dict(self.deployment,planner_instance=self.token+'/27/333',
                        control_adapter=CONTROLLER,plugins=plugins)
        self.route=dict(request=dict(deployment=deepcopy(self.deployment)),reply=dict(deployment=self.setup))
        self.req=dict(now_ms=50,receipt=dict(grant=1,accepted=True,header=dict(
                      context=self.ctx,source='c1',instance=self.token,stamp_ms=0,expires_ms=100,sequence=1)),controller_instance=self.ctrl)
        status=dict(ok=True,reason='')
        trace=dict(state='activated',trial=False,cycle=2,stamp_ns=50_000_000,
                   grant=2,vehicle='T100',context=self.ctx,status=status,
                   **{k:name for k,(_,name) in d.PLUGINS.items()})
        comp=dict(planner_instance=self.setup['planner_instance'],controller_instance=self.ctrl,
                  active=trace,attempt=deepcopy(trace),published=True,trial=None)
        tracks=[dict(source=s,track=k,usable=True,instance=self.token,reference='1',
                    source_ns=50_000_000 if s in ('ld','lp') else 0,deadline_ns=100_000_000,
                    sequence=2 if s in ('ld','lp') else 1)
                for s,k in sorted(d.TRACKS)]
        fb=dict(context=self.ctx,evaluated=True,grant=1,business=status,evidence=status,health=status,tracks=tracks)
        self.reply=dict(permission=dict(context=self.ctx,move=True,grant=2),
                        product=dict(composition=comp,feedback=fb,
                                     ld=dict(source_ns=50_000_000,deadline_ns=100_000_000),
                                     lp=dict(source_ns=50_000_000,expires_ns=100_000_000)),
                        trajectory=dict(points=[{}]),validation=status)

    def test_process_identity_uses_the_current_pid_namespace(self):
        if os.getpid()==1 or not os.path.exists('/proc/self/stat'):
            self.skipTest('requires an SDK-like Linux process')
        s=d.instance(self.token,os.getpid())
        self.assertTrue(s.startswith(f'{self.token}/{os.getpid()}/'))
        for bad in (True,1,0,-1,'23'):
            with self.assertRaises(ValueError):
                d.instance(self.token,bad)

    def test_archive_separates_adapter_and_package(self):
        self.assertEqual(d.read_archive(self.m,self.versions,self.members,self.route),(self.setup,self.ctrl))
        for key,wrong in [('planner_instance',self.ctrl),('control_adapter','C1_Control')]:
            route=deepcopy(self.route)
            route['reply']['deployment'][key]=wrong
            with self.assertRaises(ValueError):
                d.read_archive(self.m,self.versions,self.members,route)
        for key in ('version','build_sha256','parameters','parameters_sha256','api','id'):
            route=deepcopy(self.route)
            route['reply']['deployment']['plugins']['path'][key]+=' '
            with self.assertRaises(ValueError):
                d.read_archive(self.m,self.versions,self.members,route)
        self.versions['control']['frozen']=False
        with self.assertRaises(ValueError):
            d.read_archive(self.m,self.versions,self.members,self.route)

    def test_prior_c1_receipt_and_present_grant_have_distinct_roles(self):
        d.verify_step(self.req,self.reply,self.setup,self.ctrl)
        for part,key,value in [('feedback','grant',2),('feedback','evaluated',False),
                               ('composition','controller_instance',self.ctrl+'0'),
                               ('composition','published',False),('composition','active',None)]:
            row=deepcopy(self.reply)
            row['product'][part][key]=value
            with self.assertRaises(ValueError):
                d.verify_step(self.req,row,self.setup,self.ctrl)

    def test_no_trial_or_expired_feedback_can_publish(self):
        for source,track in d.TRACKS:
            row=deepcopy(self.reply)
            item=next(x for x in row['product']['feedback']['tracks'] if (x['source'],x['track'])==(source,track))
            item['deadline_ns']=50_000_000
            with self.assertRaises(ValueError):
                d.verify_step(self.req,row,self.setup,self.ctrl)

    def test_terminal_revocation_preserves_only_the_attempt(self):
        dct=self.reply
        comp=dct['product']['composition']
        dct['permission'].update(move=False,grant=3,phase='arrived')
        dct['trajectory']=None
        comp['published']=False
        with self.assertRaises(ValueError):
            d.verify_step(self.req,dct,self.setup,self.ctrl)
        comp['active']=None
        d.verify_step(self.req,dct,self.setup,self.ctrl)
        self.assertEqual(comp['attempt']['grant'],2)

    def test_trial_or_wrong_algorithm_is_not_active(self):
        for key,bad in [('state','prepared'),('trial',True),('stamp_ns',0),('speed','envelope.capped.v1')]:
            row=deepcopy(self.reply)
            for kind in ('active','attempt'):
                row['product']['composition'][kind][key]=bad
            with self.assertRaises(ValueError):
                d.verify_step(self.req,row,self.setup,self.ctrl)

    def test_slots_cannot_relabel_receipts_or_mix_current_and_previous_clocks(self):
        for source,key,bad in [('c1','sequence',99),('c1','reference','2'),('c1','source_ns',1),
                               ('lp','sequence',1),('ld','deadline_ns',100_000_001)]:
            row=deepcopy(self.reply)
            item=next(e for e in row['product']['feedback']['tracks'] if e['source']==source)
            item[key]=bad
            with self.assertRaises(ValueError):
                d.verify_step(self.req,row,self.setup,self.ctrl)
        self.req['receipt']['accepted']=False
        with self.assertRaises(ValueError):
            d.verify_step(self.req,self.reply,self.setup,self.ctrl)
