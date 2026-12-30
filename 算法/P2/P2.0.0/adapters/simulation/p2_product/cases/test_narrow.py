"""Exercise P2 extra positions without dispatching S or modifying P1's selection."""
import unittest
from copy import deepcopy

import formal_s03
from . import compile_case, verify
from .narrow import scenario


class NarrowTest(unittest.TestCase):
    def test_declared_shapes_are_not_permission_or_narrow_mode(self):
        for slot in (634,673,793,847,955,1504,1684,1720):
            case=compile_case(slot)
            with self.subTest(slot=slot):
                self.assertTrue(case['supported'])
                self.assertEqual(case['source'],'P2-Q28-R1')
                self.assertEqual(case['layer'],'扩展')
                self.assertEqual(case['objects'],formal_s03.inputs(case['condition'])['barriers'])
                self.assertFalse(case['program']['events'])
                self.assertFalse(any(e['borrow_left'] or e['borrow_right'] for e in case['graph']['edges']))
                self.assertEqual(case['layout']['roads'],['pilot_straight'])
                self.assertTrue(case['objects'])
                changed=deepcopy(case)
                changed['objects'][0]['command']['x']+=.01
                with self.assertRaises(ValueError):
                    verify(changed)
                row=deepcopy(case['condition'])
                row['params']['preset_narrow']=True
                with self.assertRaises(ValueError):
                    scenario(row)

    def test_curves_and_measured_triggers_keep_distinct_world_geometry(self):
        bend=compile_case(994)
        self.assertTrue(bend['supported'])
        self.assertEqual(bend['layout']['roads'],['s03_in','s03_arc_0','s03_arc_1','s03_out'])
        self.assertEqual(len(bend['inputs']['s03_walls']),2)
        self.assertFalse(any(e['borrow_left'] or e['borrow_right'] for e in bend['graph']['edges']))
        for slot in (1507,1750):
            case=compile_case(slot)
            with self.subTest(slot=slot):
                self.assertTrue(case['supported'])
                self.assertEqual(case['layout']['roads'],['pilot_straight'])
                self.assertEqual(len(case['objects']),4 if slot==1507 else 2)
                self.assertIn('pose_trigger',case['requirements'])
                self.assertEqual(case['program']['formal_obstacle']['cid'],case['cid'])
