"""The selected goal and the sealed reference condition must stay distinct."""
from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path
import math
import unittest

from .compiler import compile_case,materialize,reset_geometry,verify
from .destination import layout,target,custom


class DestinationTest(unittest.TestCase):
    def test_selected_goal_binds_same_road_and_new_gp(self):
        for slot in (1,4,271):
            original=compile_case(slot)
            road=layout(original)
            point=dict(x=157.125,y=road['origin'][1],yaw=0.)
            profile=target(road,point)
            self.assertTrue(custom(profile))
            manual=compile_case(slot,supplement=profile)
            verify(manual)
            self.assertEqual((manual['source'],manual['layer']),('P2-engineering','新增'))
            self.assertEqual(manual['destination']['source_sha256'],original['case_sha256'])
            self.assertEqual(manual['destination']['original'],original['positions']['goal'])
            self.assertEqual(manual['positions']['goal']['pose'],list(point.values()))
            self.assertNotEqual(manual['case_sha256'],original['case_sha256'])
            self.assertEqual(manual['graph']['nodes'][-1]['pose'],point)
            for key in ('bundle_id','map_sha256','xodr_sha256','sensor','layout','objects','program','condition'):
                self.assertEqual(original[key],manual[key],key)
            with TemporaryDirectory() as directory:
                site=materialize(manual,Path(directory))
                reset_geometry(site,manual).road_pose(*point.values())
            self.assertEqual(original,compile_case(slot))

    def test_stale_source_repeat_target_and_authorship(self):
        road=layout(compile_case(1))
        profile=target(road,dict(x=165.,y=330.,yaw=0.))
        for slot,tag in [(2,profile),(4,profile),(3850,profile),
                         (1,profile+'0'),(1,profile.replace('165000','180000')),
                         (1,profile[:-1]+('1' if profile[-1]=='0' else '0'))]:
            with self.assertRaises(ValueError):
                compile_case(slot,supplement=tag)
        manual=compile_case(1,supplement=profile)
        for field in ('graph','destination','objects'):
            with self.assertRaises(ValueError):
                verify(dict(manual,**{field:{}}))
        tampered=deepcopy(compile_case(1))
        tampered['objects'][0]['command']['x']+=1
        with self.assertRaises(ValueError):
            layout(tampered)

    def test_outside_wrong_direction_or_body_overlap(self):
        road=layout(compile_case(1))
        for x in (139.,140.,220.001,179.,180.,181.,150.1234,math.nan,math.inf,True):
            with self.assertRaises(ValueError):
                target(road,dict(x=x,y=330.,yaw=0.))
        for y,yaw in [(330.01,0.),(330.,.1),(330.,math.pi),(True,False)]:
            with self.assertRaises(ValueError):
                target(road,dict(x=160.,y=y,yaw=yaw))
        with self.assertRaises(ValueError):
            layout(compile_case(3850))
