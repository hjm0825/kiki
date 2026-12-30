"""Offline geometry regressions. No replay or acceptance result is produced."""
import unittest

from adapter.editable_world import ego_box
from formal_native_inputs import frozen_car
from p2_product.plant import State
from . import compile_case,boundary


SHAPE=frozen_car()['envelope_m']


def _body(case,pose):
    transform,margin,branch=boundary(case)
    v=transform(State(*pose,0.))
    if branch:
        return branch.road(v,v,0.)
    value=margin(ego_box(v,SHAPE))
    return value,0. if value<0. else None,False


class TestBounds(unittest.TestCase):
    def test_initial_issues_and_arms(self):
        for i in (2284,3154,3172,2590,3070,3100,3136,3169,2773,2950,3229,3532):
            with self.subTest(slot=i):
                c=compile_case(i)
                for loc in c['positions'].values():
                    gap,hit,unknown=_body(c,loc['pose'])
                    self.assertGreater(gap,0.)
                    self.assertIsNone(hit)
                    self.assertFalse(unknown)

    def test_lane_surface_is_not_authority(self):
        for n,left,right in ((2284,True,False),(2590,True,False),
                             (1837,False,False),(2773,False,True)):
            case=compile_case(n)
            self.assertEqual(_body(case,(180.,403.,0.))[0]>0.,left)
            self.assertEqual(_body(case,(180.,397.,0.))[0]>0.,right)
            self.assertLess(_body(case,(180.,405.,0.))[0],0.)
            # Never count the entire parallel test yard as one strip.
            self.assertLess(_body(case,(180.,420.,0.))[0],0.)

    def test_repeated_physical_course(self):
        for slot in (3172,3229,3532):
            case=compile_case(slot)
            transform,margin,branch=boundary(case)
            self.assertIsNotNone(branch)
            for edge in case['graph']['edges']:
                for q in edge['center'][::7]:
                    state=transform(State(**q,speed=0.))
                    a=ego_box(state,SHAPE)
                    self.assertGreater(margin(a),.2,(slot,edge['id'],q))
                    lo,hit,unknown=branch.road(state,state,0.)
                    self.assertTrue(lo>0. and hit is None and not unknown)
            start=case['positions']['start']['pose']
            back=case['positions']['via']['pose']
            x,y=back[0],(start[1]+back[1])/2.
            # Both lanes exist. The island and a hull spanning both lanes are unsafe.
            self.assertLess(_body(case,(x,y,0.))[0],0.)
            hull=[(x-1,y-6.),(x+1,y-6.),(x+1,y+6.),(x-1,y+6.)]
            self.assertLess(margin(hull),0.)

    def test_curve_width_and_direction(self):
        for n in (1996,2005,2020,2023,2032,2041,2050,2059):
            case=compile_case(n)
            transform,margin,branch=boundary(case)
            p=case['condition']['params']
            r=p['radius_m']
            sign=p['angle_deg']/90.
            self.assertGreater(margin([(r,sign*(r+60.))]),1.4)
            self.assertLess(margin([(0.,sign*r)]),0.)
            for edge in case['graph']['edges']:
                for q in edge['center'][::9]:
                    state=transform(State(**q,speed=0.))
                    self.assertGreater(margin(ego_box(state,SHAPE)),.2)
            # Vertices on either side of the quarter arc cannot prove edge clearance.
            if r>6:
                self.assertLess(margin([(0.,0.),(r,sign*r),(r+1.,sign*r),(0.,-sign)]),0.)

    def test_fork_does_not_build_geometry_in_the_first_turn(self):
        from representative_business_safety import routes
        routes.cache_clear()
        case=compile_case(3733,supplement='Q26-reachable-v2-tail')
        _,_,fork=boundary(case)
        prepared=routes.cache_info()
        self.assertEqual(prepared.currsize,1)
        pose=State(213.5,537.7217460130578,0.,0.)
        lower,hit,unknown=fork.road(pose,pose,0.)
        self.assertGreater(lower,0.)
        self.assertIsNone(hit)
        self.assertFalse(unknown)
        self.assertEqual(routes.cache_info().misses,prepared.misses)
        self.assertGreater(routes.cache_info().hits,prepared.hits)

    def test_branch_bounds_and_tamper(self):
        for n in (3703,3727):
            case=compile_case(n)
            self.assertGreater(_body(case,(150.,510.,0.))[0],0.)
            self.assertGreater(_body(case,(213.5,537.7217460130578,0.))[0],0.)
            self.assertGreater(_body(case,(213.5,462.2782539869422,0.))[0],0.)
            self.assertLess(_body(case,(213.5,525.,0.))[0],0.)
        c=compile_case(2284)
        c['layout']['lateral'][1]+=9.
        with self.assertRaises(ValueError):
            boundary(c)


if __name__=='__main__':
    unittest.main()
