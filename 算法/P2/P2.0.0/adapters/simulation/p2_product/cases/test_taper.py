"""No S dispatch. Validate the forty-eight extra profiles and reject modified observations."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from formal_native_inputs import frozen_car
from . import compile_case, Trigger
from .taper import Receiver,program


class Taper(unittest.TestCase):
    def setUp(self):
        self.shape=frozen_car()['envelope_m']
        self.state=SimpleNamespace(x=160.,y=370.,yaw=0.,speed=0.)

    def test_actual_closed_parameter_grid(self):
        owners={}
        for n in range(1354,1502,3):
            case=compile_case(n)
            row=case['condition']
            with self.subTest(n=n):
                self.assertTrue(case['supported'])
                owners[case['source']]=owners.get(case['source'],0)+1
                if case['source']=='P2-Q28-R1':
                    self.assertEqual(case['program'],program(row))
                packet=Trigger(case,'geometry-only',4,self.shape).step(0,self.state,dispatch_ms=0)
                actors=packet['entities']
                self.assertEqual(len(actors),6 if row['params']['transition_m'] else 4)
                self.assertEqual(len(packet['wall_clearance_m']),len(actors))
                self.assertTrue(all(v>20 for v in packet['wall_clearance_m']))
                self.assertFalse(packet['ego_contacts'])
        self.assertEqual(owners,{'S-Q28-R1':2,'P2-Q28-R1':48})

    def test_packet_mutations(self):
        case=compile_case(1354)
        original=Trigger(case,'geometry-only',4,self.shape).step(0,self.state,dispatch_ms=0)
        for edit in [lambda v:v['entities'].pop(),lambda v:v['wall_clearance_m'].reverse(),
                     lambda v:v['entities'][0]['analytic_wall']['points'][0].append(0.),
                     lambda v:v['ego_contacts'].append(v['entities'][0])]:
            packet=deepcopy(original)
            edit(packet)
            with self.assertRaises(ValueError):
                Receiver(case,'geometry-only',4,self.shape).accept(0,packet,[],state=self.state,dispatch_ms=0)
        modified=deepcopy(case)
        modified['program']['formal_walls']['profile'][0][2]+=.1
        with self.assertRaises(ValueError):
            Receiver(modified,'geometry-only',4,self.shape)
