"""Use real S bundles in preflight and SDK reset. The old selection stays immutable."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import formal_scene
from site_map import SiteMap
from . import compile_case, materialize, reset_geometry


class ResetGeometry(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.state=Path(work.name)

    def site(self,case):
        initial=materialize(case,self.state)
        return SiteMap.load(self.state,case['bundle_id'],initial.bundle.xodr_path)

    def test_p2_own_control_and_blockage(self):
        for index in (3871,3733,3796,3958):
            case=compile_case(index)
            site=self.site(case)
            with self.subTest(index=index):
                with self.assertRaises(ValueError):
                    formal_scene.geometry(site,case['condition'])
                result=reset_geometry(site,case)
                self.assertIs(result,site)
                xy=case['positions']['goal']['pose'][:2]
                self.assertEqual(list(result.road_pose(*xy)[:2]),xy)

    def test_selected_case_uses_existing_validator(self):
        case=compile_case(3823)
        site=self.site(case)
        with patch.object(formal_scene,'geometry',side_effect=ValueError('selected mismatch')) as prior:
            with self.assertRaisesRegex(ValueError,'selected mismatch'):
                reset_geometry(site,case)
            prior.assert_called_once_with(site,case['condition'])

    def test_home_lane_projection_preserves_s_audit(self):
        for index in (4,247,2248,2734):
            case=compile_case(index)
            site=self.site(case)
            before=deepcopy(site.audit)
            with self.subTest(index=index):
                geom=reset_geometry(site,case)
                x,y,_=case['positions']['goal']['pose']
                self.assertEqual(geom.road_pose(x,y),(x,y,0.))
                with self.assertRaises(ValueError):
                    geom.road_pose(x,y+1.51)
                with self.assertRaises(ValueError):
                    site.road_pose(x,y)
                self.assertEqual(site.audit,before)
                key=case['positions']['goal']['road']
                with patch.dict(site.audit['issues'],{key:before['issues'][key]+['other']}):
                    with self.assertRaises(ValueError):
                        reset_geometry(site,case)

    def test_mutations_are_not_p2_extensions(self):
        case=compile_case(3871)
        site=self.site(case)
        for change in ({'slot':3823},{'source':'S-Q28-R1'},{'supported':False}):
            with self.assertRaises(ValueError):
                reset_geometry(site,dict(case,**change))
        for name in ('map_sha256','xodr_sha256','config_sha256','bundle_id'):
            with patch.dict(site.manifest,{name:'0'*64}):
                with self.assertRaises(ValueError):
                    reset_geometry(site,case)
        with patch.dict(site.audit['issues'],{case['positions']['goal']['road']:['bad road']}):
            with self.assertRaises(ValueError):
                reset_geometry(site,case)
        damaged=deepcopy(case)
        damaged['positions']['goal']['pose'][0]+=0.1
        with self.assertRaises(ValueError):
            reset_geometry(site,damaged)

    def test_native_map_file_mismatch(self):
        case=compile_case(3871)
        self.site(case)
        bad=self.state/'alternate.xodr'
        bad.write_bytes(b'<OpenDRIVE/>')
        with self.assertRaisesRegex(ValueError,'原生场景引用的地图'):
            SiteMap.load(self.state,case['bundle_id'],bad)
