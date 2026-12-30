"""Independent simulation-only V3 service calls and closed-domain counterexamples."""
import os
import time
import unittest

from rclpy.serialization import deserialize_message, serialize_message

from ..control.corridor import BrakeMonitor, Corridor, in_domain
from ..control.frozen import t100
from ..control.test_vectors import context, pose, tick
from . import codec
from .channel import ControllerClient, ControllerServer


def inputs():
    graph = dict(edges=[dict(id='static', center=[pose(140.,330.),pose(220.,330.)], speed_limit=1.5,
                             closed=False, left=4.5, right=1.5)])
    sensor = dict(mode='ideal', front_m=25., rear_m=5., left_m=10., right_m=10., fov_deg=360.,
                  blind_m=0., x_m=0., y_m=0., yaw_deg=0., hz=20, delay_ms=0, noise_m=0.,
                  false_rate=0., miss_rate=0., ttl_ms=500)
    return graph, sensor, t100()


def observed(i, domain, speed=1.26, x=144.):
    f = tick(i, x=x, speed=speed, phase='stopping' if i else 'running', grant=2 if i else 1)
    f['ego']['pose']['y']=330.
    if not i:
        for point in f['trajectory']['points']:
            point['pose']['y']=330.
        return f
    f['permission']['reason']='stopping_for_pause'
    now=f['now_ms']
    f['stop_view']=dict(header=dict(f['ego']['header'],source='stop_monitor'),grant=2,
                        pose=f['ego']['pose'].copy(),sample_expires_ms=now+500,profile_sha256=domain.signature)
    return f


class StopChannel(unittest.TestCase):
    def setUp(self):
        self.domain=Corridor.bind(*inputs())
        self.assertIsNotNone(self.domain)

    def test_domain_and_counterexamples(self):
        self.assertTrue(in_domain([]))
        for changes in (dict(speed=3.01),dict(op='move'),dict(length=3.),dict(y=324.6)):
            item=dict(op='add',speed=1.,length=.6,width=.6,y=324.)
            self.assertTrue(in_domain([dict(at_ms=12000,command=item)]))
            item.update(changes)
            self.assertFalse(in_domain([dict(at_ms=12000,command=item)]))
        for changes in (dict(miss_rate=.01),dict(delay_ms=1),dict(mode='real'),dict(blind_m=.01)):
            graph,sensor,vehicle=inputs()
            sensor.update(changes)
            self.assertIsNone(Corridor.bind(graph,sensor,vehicle))
        for field,value in [('closed',True),('speed_limit',1.6),('center',[pose(10.),pose(15.)])]:
            graph,sensor,vehicle=inputs()
            graph['edges'][0][field]=value
            self.assertIsNone(Corridor.bind(graph,sensor,vehicle))

    def test_blank_is_not_missing_and_never_authorizes_drive(self):
        f=observed(1,self.domain)
        sensor=dict(header=dict(f['ego']['header'],source='perception'),objects=[],complete=True)
        cap=dict(ms=50,due_ms=50,expires_ms=550,missed=[],ids=[],false_ids=[],offsets_m={})
        log=dict(capture=cap,source='S',mode='ideal',state='empty',sample_ms=50,delivered_ms=50,
                 expires_ms=550,pose=f['ego']['pose'],objects=[],override=None,discarded=[])
        raw=dict(sim_ms=50,observation=log,**f['ego']['pose'])
        view=self.domain.view
        self.assertEqual(f['stop_view'],view(raw,sensor,f['permission']))
        for patch in (dict(source='other'),dict(objects=[1]),dict(capture=dict(cap,missed=[3])),
                      dict(sample_ms=0),dict(override=True),dict(delivered_ms=0),dict(state='missing')):
            self.assertIsNone(view(dict(raw,observation=dict(log,**patch)),sensor,f['permission']))
        self.assertIsNone(view(raw,dict(sensor,complete=False),f['permission']))
        with self.assertRaises(ValueError):
            codec.encode(dict(observed(0,self.domain),stop_view=f['stop_view']),'test',1,1)

    def test_verified_typed_wire(self):
        f=observed(1,self.domain)
        msg=codec.encode(f,'test',2,time.monotonic_ns()+200_000_000)
        self.assertEqual(codec.decode(deserialize_message(serialize_message(msg),type(msg))),f)
        msg.has_stop_view=False
        with self.assertRaisesRegex(ValueError,'hidden_stop_view'):
            codec.decode(msg)

    def test_cannot_replace_local_recalculation(self):
        f0=observed(0,self.domain)
        f=observed(1,self.domain)
        for change in (dict(grant=1),dict(profile_sha256='f'*64),dict(sample_expires_ms=549),
                       dict(pose=pose(144.1,330.)),dict(header=dict(f['stop_view']['header'],stamp_ms=0))):
            m=BrakeMonitor(self.domain)
            m.step(f0)
            proof=m.step(dict(f,stop_view=dict(f['stop_view'],**change)))
            self.assertEqual((proof['brake'],proof['mode']),(1.,'hard'))
            self.assertEqual(m.step(observed(2,self.domain))['mode'],'hard')
        for x in (140.1,217.95):
            m=BrakeMonitor(self.domain)
            m.step(f0)
            self.assertEqual(m.step(observed(1,self.domain,x=x))['mode'],'hard')

    def test_v3_actual_receipts_and_loss_latch(self):
        self.assertEqual(os.environ['ROS_DOMAIN_ID'],'155')
        for lost in (False,True):
            server=ControllerServer(context(),t100(),pose(220.,330.),corridor=self.domain)
            server.start()
            try:
                client=ControllerClient(context(),corridor=self.domain)
                try:
                    self.assertTrue(client.wait_ready(5.))
                    speed=1.26
                    out=client.step(observed(0,self.domain,speed))
                    self.assertTrue(out['receipt']['accepted'])
                    for i in range(1,19):
                        tick_input=observed(i,self.domain,speed)
                        if lost and i==3:
                            tick_input.pop('stop_view')
                        out=client.step(tick_input)
                        self.assertTrue(out['receipt']['accepted'],out)
                        self.assertEqual((out['throttle'],out['target_speed'],out['steer']),(0.,0.,0.))
                        proof=out['diagnostics']['stop']
                        if lost and i>=3:
                            self.assertEqual((out['brake'],proof['mode']),(1.,'hard'))
                        elif speed:
                            self.assertEqual(proof['mode'],'controlled')
                            self.assertTrue(0 < out['brake'] <= 1.)
                        else:
                            self.assertEqual((out['brake'],proof['mode']),(1.,'held'))
                        speed=max(0.,speed-3.*out['brake']*.05)
                    self.assertEqual(speed,0.)
                finally:
                    client.close()
            finally:
                server.close()
