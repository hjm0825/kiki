"""Offline analytical T100 envelopes. No World, simulation or planner."""
import json
import math
import unittest
from functools import lru_cache

from adapter.adapter_core import Pose2D, convex_polygons_distance
from adapter.editable_world import box, ego_box
from first_trace import hull, sweep
from .drive_clearance import audit
from .scenarios import SPEC


V = SPEC['envelope_m']
D = SPEC['dimensions']
RADIUS = math.hypot(V['front'], V['left'])
INITIAL = 160.+V['front']+5.+D['length_m']/2
LEAD_Y = 400.+(V['left']-V['right'])/2
TESTS = {
    2266: ('e0c98210dd725ba3', 'a1c58e8628ba057bf377604ad9e2f67e9783da4521ae04b72a45b6c31b313c71', '空闲'),
    2269: ('28c69bb71568ee0d', '176741ff68be4a96f4b3e039ca0971b98acd2ecd9448fcacced9419a2e4d7d57', '空闲'),
    2272: ('20fd0b2dc4d1b2d1', '242146b6db0662b1079e59fc74bb3d58f3ed8f4a163a80b2cda65ac98ea5b37e', '持续占用'),
    2275: ('1ad0f94e45d70b19', '735074416c72d630421410123edf874759c879334442880e94329e40473ec119', '占用后恢复空闲')
}


def case(group, rep=1):
    name, cid, state = TESTS[group]
    return dict(slot=group+rep-1, rep=rep, timeout_ms=90000, step_ms=50, clause='Q22.14',
                supported=True, layer='核心', category='S04', case_id='S04-'+name, cid=cid,
                condition=dict(params=dict(adjacent=state, borrow=group != 2269,
                                           preserve_vehicle_id=True, world_failure=True)),
                positions=dict(start=dict(pose=[160., 400., 0.])),
                layout=dict(origin=[150., 400.], roads=['pilot_follow'], station=[10., 190.], lateral=[-1.5, 4.5]))


def actor(num, t, x, y, speed):
    return dict(id=3221225472+num, script_id=num, source='S', source_ms=t, created_ms=0,
                kind='vehicle', x=x, y=y, yaw=0., speed=speed,
                length=D['length_m'], width=D['width_m'], height=D['height_m'])


def obstacles(group, ms):
    n = max(0, min(40, (ms-20000)//50))
    x = INITIAL+min(ms, 20000)/1000.+n*(81-n)/1600.
    result = [actor(22, ms, x, LEAD_Y, (40-n)/40)]
    if group in (2272, 2275):
        moving = group == 2275 and ms >= 27000
        x = INITIAL+21.025+((ms-27000)/1000. if moving else 0.)
        result.append(actor(24, ms, x, 402.5, 1. if moving else 0.))
    return result


def lane_arc(s):
    """Opposing 5 m arcs, each turning 0.6 rad, with tangent endpoints."""
    radius = 5./.6
    angle = min(s, 10.-s)/radius
    x, y = radius*math.sin(angle), radius*(1.-math.cos(angle))
    if s > 5.:
        x, y = 2*radius*math.sin(.6)-x, 2*radius*(1.-math.cos(.6))-y
    return x, y, angle


def profile(ms, resume, straight):
    """Analytic test poses, independent of any vehicle command or drive code."""
    t = ms/1000.
    if t <= 1:
        return Pose2D(160.+t*t/2, 400., 0.), t
    if t <= 14:
        return Pose2D(159.5+t, 400., 0.), 1.
    if t < 15:
        return Pose2D(174.-(15.-t)**2/2, 400., 0.), 15.-t
    if resume is None or t <= resume:
        return Pose2D(174., 400., 0.), 0.
    a = t-resume
    if a < 1:
        return Pose2D(174.+a*a/2, 400., 0.), a
    u = a-1.5
    if u <= 0:
        return Pose2D(175.+u, 400., 0.), 1.
    x, y, angle = lane_arc(min(u, 10.))
    if u <= 10:
        return Pose2D(175.+x, 400.+y, angle), 1.
    if u <= 10+straight:
        return Pose2D(175.+x+u-10, 400.+y, 0.), 1.
    v = u-10-straight
    dx, dy, yaw = lane_arc(min(v, 10.))
    return Pose2D(175.+x+straight+dx+max(0., v-10.), 400.+y-dy, -yaw), 1.


def road(points):
    return min(min(x-150., 350.-x, y-398.5, 404.5-y) for x, y in points)


@lru_cache(maxsize=8)
def frames(group, resume=None, straight=12.):
    out = []
    old = body = previous = None
    for t in range(0, 90001, 50):
        pose, speed = profile(t, resume, straight)
        past = body
        body = ego_box(pose, V)
        actors = obstacles(group, t)
        shell, sag = body, 0.
        if old:
            shell = hull(body+past)
            _, sag = sweep(old, pose, RADIUS)
            delta = math.hypot(old.x-pose.x, old.y-pose.y)+RADIUS*abs(pose.yaw-old.yaw)
        gaps = [convex_polygons_distance(body, box(o)) for o in actors]
        swept = []
        for i, o in enumerate(actors):
            if not old:
                swept.append(gaps[i])
            elif o['speed'] == previous[i]['speed'] == 0:
                swept.append(convex_polygons_distance(shell, box(o))-sag)
            else:
                span = max(abs(o['x']-previous[i]['x']), .05*max(o['speed'], previous[i]['speed']))
                swept.append(gaps[i]-delta-span)
        out.append(dict(sim_ms=t, sdk_ms=t+500, task_start_ms=0, x=pose.x, y=pose.y, yaw=pose.yaw,
                        speed=speed, objects=actors, collision=min(gaps) <= 0., road_contact=None,
                        sweep_unknown=False, road_margin=road(body), swept_road_lower_m=road(shell)-sag,
                        clearance=min(gaps), swept_clearance_lower_m=min(swept)))
        previous, old = actors, pose
    return out


def sample(result, ms):
    return dict(zip(result['names'], result['samples'][ms//50], strict=True))


def changed(rows, ms, **changes):
    copied = rows.copy()
    copied[ms//50] = dict(rows[ms//50], **changes)
    return copied


class DriveClearanceTests(unittest.TestCase):
    def test_waiting_does_not_prove_a_path(self):
        for group in TESTS:
            with self.subTest(group=group):
                result = audit(case(group), frames(group), include_samples=True)
                self.assertTrue(result['complete'], result['missing'])
                self.assertFalse(result['violations'])
                self.assertFalse(result['bypass_observed'])
                self.assertIsNone(result['bypass_geometry_clear'])
                self.assertIsNone(result['departure_ms'])
                self.assertIsNone(result['return_ms'])
                self.assertEqual((result['stop_ms'], result['zero_since_ms']), (22000, 15000))
                self.assertEqual(result['section_blocked_at_stop'], group in (2272, 2275))
                self.assertEqual(len(result['samples']), 1801)
                self.assertEqual(len(result['names']), len(sample(result, 0)))
                self.assertTrue(sample(result, 90000)['original_lane'])
                if group < 2272:
                    self.assertIsNone(sample(result, 23000)['side_gap_m'])
                if group != 2275:
                    self.assertIsNone(result['side_start_ms'])
                    self.assertIsNone(result['side_slot_ms'])
                json.dumps(result, allow_nan=False)

    def test_side_start_displacement_disjoint_section_and_axial_slot_are_different(self):
        result = audit(case(2275, 3), frames(2275), include_samples=True)
        keys = ['side_start_ms', 'side_displaced_ms', 'side_rear_past_lead_front_ms',
                'side_section_clear_ms', 'side_slot_ms', 'side_slot_swept_ms']
        self.assertEqual([result[k] for k in keys], [27000, 27050, 29600, 29650, 32400, 32450])
        t = sample(result, 27000)
        self.assertEqual(t['side_x_m'], sample(result, 26950)['side_x_m'])
        self.assertEqual(t['side_mps'], 1.)
        self.assertTrue(t['section_blocked'])
        self.assertLess(t['section_max_width_m'], D['width_m'])
        self.assertAlmostEqual(t['side_sweep_m'], t['side_gap_m']-.05)
        self.assertAlmostEqual(t['side_interval_m'], t['side_gap_m'])
        self.assertFalse(sample(result, 29600)['section_blocked'])
        self.assertLess(sample(result, 29600)['longitudinal_slot_excess_m'], 0)
        self.assertIsNone(result['bypass_geometry_clear'])

    def test_real_contours_pass_and_stay_back_in_lane(self):
        result = audit(case(2275), frames(2275, 36.), include_samples=True)
        self.assertTrue(result['complete'], result['missing'])
        self.assertFalse(result['violations'])
        self.assertTrue(result['bypass_observed'])
        self.assertTrue(result['bypass_geometry_clear'])
        self.assertEqual(len(result['excursions']), 1)
        keys = ['departure_ms', 'fully_out_ms', 'parallel_ms', 'front_past_ms', 'rear_past_ms',
                'return_gap_ms', 'reentry_ms', 'return_ms']
        times = [result[k] for k in keys]
        self.assertEqual(times, sorted(set(times)))
        self.assertEqual(result['stable_return_ms'], result['return_ms'])
        self.assertLess(sample(result, times[0])['ego_y_m'], 401.5)
        self.assertLess(sample(result, times[0])['original_margin_m'], 0)
        self.assertLess(sample(result, times[3])['ego_rear_minus_lead_front_m'], 0)
        self.assertGreater(sample(result, times[4])['ego_rear_minus_lead_front_m'], 0)
        self.assertGreaterEqual(result['minima']['side_interval']['m'], .1)
        self.assertEqual(sample(result, 0)['lead_mps'], 1.)

    def test_contact_is_not_papered_over_by_a_good_last_frame(self):
        result = audit(case(2272), frames(2272, 36.))
        self.assertTrue(result['bypass_observed'])
        self.assertIs(result['bypass_geometry_clear'], False)
        self.assertIsNotNone(result['stable_return_ms'])
        self.assertIn('side_clearance', [v['code'] for v in result['violations']])
        self.assertIn('reported_collision', [v['code'] for v in result['violations']])

    def test_missing_evidence_is_different_from_measured_contact(self):
        rows = frames(2275, 36.)
        modified = changed(rows, 27000, swept_clearance_lower_m=rows[540]['clearance']+.01)
        modified = changed(modified, 50000, sweep_unknown=True)
        modified = changed(modified, 50050, swept_road_lower_m=float('nan'))
        result = audit(case(2275), modified, include_samples=True)
        self.assertFalse(result['complete'])
        self.assertFalse(result['violations'])
        self.assertTrue(result['bypass_observed'])
        self.assertIsNone(result['bypass_geometry_clear'])
        self.assertEqual([m['ms'] for m in result['missing']], [27000, 50000, 50050])
        self.assertIsNone(sample(result, 50050)['swept_road_lower_m'])
        json.dumps(result, allow_nan=False)

    def test_one_last_frame_cannot_supply_return_evidence(self):
        rows = frames(2266)
        late = changed(rows, 90000, x=210., y=400., speed=1.)
        result = audit(case(2266), late)
        self.assertFalse(result['complete'])
        self.assertEqual(result['missing'][0]['ms'], 90000)
        self.assertIsNone(result['return_ms'])
        self.assertIsNone(result['bypass_geometry_clear'])
        self.assertEqual(audit(case(2266), rows[:-1])['checked_frames'], 0)

    def test_identity_and_time_rejections(self):
        rows = frames(2272)
        a, b = rows[1]['objects']
        damaged = [dict(objects=[a]), dict(objects=[a, dict(b, id=a['id'])]),
                   dict(objects=[a, dict(b, width=.8)]), dict(objects=[a, dict(b, source_ms=0)]),
                   dict(objects=[a, dict(b, kind='static')]), dict(objects=[a, dict(b, x=b['x']+1.)]),
                   dict(sdk_ms=1050), dict(sim_ms=0), dict(yaw=.02), dict(x=True)]
        for mutation in damaged:
            result = audit(case(2272), changed(rows, 50, **mutation))
            self.assertFalse(result['complete'])
            self.assertEqual(result['missing'][0]['ms'], 50)
            self.assertIsNone(result['bypass_geometry_clear'])
        for c in (dict(case(2272), rep=True), dict(case(2272), cid='X'), dict(case(2266), slot=2272)):
            with self.assertRaises(ValueError):
                audit(c, rows)

    def test_early_reentry_is_visible_even_without_contact(self):
        result = audit(case(2266), frames(2266, 36., straight=4.3))
        self.assertTrue(result['complete'], result['missing'])
        self.assertTrue(result['bypass_observed'])
        self.assertIs(result['bypass_geometry_clear'], False)
        self.assertGreater(result['minima']['swept_clearance_lower_m']['m'], 1.)
        self.assertLess(result['reentry_ms'], result['rear_past_ms'])
        self.assertEqual([v['code'] for v in result['violations']], ['reentry_before_clear'])

    def test_unresolved_reentry_interval_is_not_a_measured_violation(self):
        result = audit(case(2266), frames(2266, 36., straight=4.95))
        self.assertFalse(result['complete'])
        self.assertFalse(result['violations'])
        self.assertEqual(result['missing'][0]['code'], 'reentry_gap_unconfirmed')
        self.assertIsNone(result['bypass_geometry_clear'])
        attempt = result['excursions'][0]
        self.assertGreaterEqual(attempt['reentry_gap_m'], .1)
        self.assertLess(attempt['reentry_lower_m'], .1)

    def test_return_only_at_endpoint_has_no_observed_tail(self):
        result = audit(case(2266), frames(2266, 59.5))
        self.assertEqual(result['return_ms'], 90000)
        self.assertIsNone(result['stable_return_ms'])
        self.assertIsNone(result['bypass_geometry_clear'])
        self.assertEqual(result['missing'][0]['code'], 'return_tail_unconfirmed')

    def test_missing_interval_cannot_hide_recorded_contact_or_reverse_it(self):
        rows = changed(frames(2269), 100, collision=True, speed=1.6, y=396.)
        result = audit(case(2269), rows, include_samples=True)
        self.assertEqual(result['missing'][0]['ms'], 100)
        self.assertEqual([v['code'] for v in result['violations']],
                         ['reported_collision', 'outside_road', 'speed_outside_range'])
        self.assertEqual(len(result['samples']), result['checked_frames'])
        self.assertIsNone(result['bypass_geometry_clear'])
