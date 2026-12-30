"""Negative tests use the real isolated S actuator and no vehicle runtime."""
import unittest
from copy import deepcopy
from unittest.mock import patch

from .delivery import Delivery
from .delivery_audit import DeliveryAudit, loss_case
from .cases import compile_case


class DeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = compile_case(4021)
        cls.context = {'task':'task', 'epoch':3}

    def samples(self, late=False):
        link = Delivery(self.case, self.context)
        last = None
        rows = []
        for ms in range(0,1150,50):
            scene = {}
            cmd = dict(throttle=.45 if 250<=ms<800 else 0.,brake=0. if 250<=ms<800 else 1.,steer=0.,
                       receipt=dict(accepted=True,header=dict(context=self.context,source='c1',
                           sequence=ms//50+1,stamp_ms=ms)))
            f = dict(sim_ms=ms, speed=0., acceleration=0., jerk=None if ms==0 else 0.,control=last,
                     p2=dict(control=cmd,input=dict(scene=scene),
                             decision=dict(permission=dict(phase='preparing' if ms<250 else
                                                          'running' if ms<800 else 'stopping'))))
            link.input(ms,f,scene)
            with patch('time.monotonic', return_value=1.+ms/1000.+(.3 if late and ms>300 else 0.)):
                out,stamp = link.deliver(ms,f,cmd)
            last = dict(source_ms=stamp,accepted=out.pop('receipt')['accepted'],**out)
            rows.append(f)
        return rows

    def examine(self,rows):
        a = DeliveryAudit(self.context)
        for f in rows:
            a.verify(f)
        self.assertEqual(a.next_ms,1150)

    def test_normal_and_wall_timeout(self):
        self.assertTrue(loss_case(self.case))
        self.assertFalse(loss_case(compile_case(1)))
        self.examine(self.samples())
        self.examine(self.samples(True))
        fake = deepcopy(self.case)
        fake['slot'] = 1
        with self.assertRaises(ValueError):
            loss_case(fake)

    def test_publication_mismatch_precedes_actuator_timeout(self):
        rows=self.samples()
        for i,f in enumerate(rows):
            request=f['p2']['input']['scene'].get('operation_request') or {}
            if i==6:
                self.assertFalse(f['actuator_feedback']['matched'])
                self.assertEqual(request['choice'],'actuator_receipt_missing')
                self.assertTrue(f['control']['accepted'])
            elif i==16:
                self.assertEqual(request['choice'],'actuator_timeout')
            elif i==17:
                self.assertEqual(request['action'],'emergency')
            else:self.assertFalse(request)

    def test_all_post_reset_samples_require_feedback(self):
        frames=self.samples()
        for i in range(1,len(frames)):
            trial=deepcopy(frames)
            trial[i].pop('actuator_feedback')
            with self.subTest(missing=i), self.assertRaisesRegex(ValueError,'非首帧缺执行回读'):
                self.examine(trial)
        for i in (1,6,16):
            trial=deepcopy(frames)
            del trial[i]
            with self.subTest(skipped=i), self.assertRaises(ValueError):
                self.examine(trial)

    def test_tamper(self):
        rows = self.samples()
        for i,key,field,value in (
                (5,'actuator_delivery','forwarded',True),
                (8,'actuator_delivery','monotonic',1.0),
                (6,'actuator_feedback','matched',True),
                (4,'actuator_delivery','accepted',1),
                (5,'execution_link','anchor',None),
                (7,'control','source_ms',300),
                (16,'control','accepted',True),
                (17,'execution_link','timeout_ms',None),
                (19,'execution_link','emergency_ms',None)):
            trial = deepcopy(rows)
            trial[i][key][field] = value
            with self.subTest(i=i,field=field), self.assertRaises(ValueError):
                self.examine(trial)
        for i in (1,6,17):
            trial = deepcopy(rows)
            trial[i]['speed'] = .001
            with self.subTest(speed=i), self.assertRaises(ValueError):
                self.examine(trial)
