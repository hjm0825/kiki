from copy import deepcopy
import unittest

from .cases.compiler import compile_case
from .lp_red_audit import validate_target,stop_cause
from .lp_stall import Stimulus
from .scenarios import header


class RedObservation(unittest.TestCase):
    def setUp(self):
        self.ctx=c=dict(task='test',ego='E')
        sensor=dict(complete=True,header=header(c,'perception',150,4),objects=[])
        frame=dict(sim_ms=150,x=190.,y=370.,yaw=.25,speed=1.05,
                   objects=[],sensor_input=sensor)
        view=dict(sensor)
        self.d=Stimulus(compile_case(4018),c)
        self.d.begin=100
        self.d.before(150,frame,dict(action='compound_second'),view,{},None)
        frame['p2']=dict(context=c,input=dict(observations=view))
        self.f=frame

    def test_independent_source_and_real_band(self):
        validate_target(self.f,self.f,self.ctx)
        for i in range(8):
            f=deepcopy(self.f)
            if i==0:f['challenge']['physical']=True
            if i==1:f['objects']=[{}]
            if i==2:f['speed']=.1
            if i==3:f['x']+=.2
            if i==4:f['p2']['input']['observations']['objects'][0]['pose']['x']+=1.
            if i==5:f['sensor_input']['complete']=False
            if i==6:f['sensor_input']['header']['sequence']-=1
            if i==7:f['challenge']['object']['id']='other'
            with self.subTest(i=i),self.assertRaises(ValueError):
                validate_target(f,f,self.ctx)

    def test_wait_scope_and_independent_quarantine(self):
        frame=self.f
        p=frame['p2']
        p['control']=dict(brake=1.,throttle=0.,target_speed=0.,receipt=dict(accepted=True),
                          diagnostics=dict(authority_reason='red_intrusion'))
        lock=dict(id='test/timeout/1',level=2,since_ns=100000000,reason='lp_worker_timeout',
                  source='lp',section='E',cleared=False,impact='motion_inhibited',remedy='verify',
                  clear_when='after_rebuild')
        guard=dict(stop=True,valid=True,emergency=True,zone=3,reason='red_intrusion',wait_level=1,
                   events=[dict(object='Q27.10/red/1',zone=3,gap=.42,clearing=False)])
        p['decision']=d=dict(trajectory=None,permission=dict(move=False,reason='red_intrusion'),
                    pauses=['supervisor:lp_worker_timeout'],product=dict(interlocks=[lock],guard=guard))
        stop_cause(frame,100,300)
        with self.assertRaises(ValueError):stop_cause(frame,100,150)
        extra=dict(lock,id='test/quarantine/1',level=3,since_ns=300000000,reason='lp_generation_quarantined')
        d['product']['interlocks'].append(extra)
        with self.assertRaises(ValueError):stop_cause(frame,100,300)
        frame['sim_ms']=300
        stop_cause(frame,100,300)
        for i in range(7):
            f=deepcopy(frame)
            z=f['p2']['decision']['product']
            if i==0:z['interlocks'][1]['cleared']=True
            if i==1:z['interlocks'][0]['level']=4
            if i==2:z['guard']['wait_level']=4
            if i==3:z['guard']['events'][0]['clearing']=True
            if i==4:f['p2']['control']['brake']=.9
            if i==5:f['p2']['decision']['permission']['move']=True
            if i==6:f['p2']['decision']['trajectory']={}
            with self.subTest(i=i),self.assertRaises(ValueError):
                stop_cause(f,100,300)
