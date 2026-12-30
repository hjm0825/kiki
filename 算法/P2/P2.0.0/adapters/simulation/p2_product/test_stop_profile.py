"""Offline input-only tests. Synthetic ego and C1 values, no SDK or controller."""
import json
import unittest
from copy import deepcopy
from types import SimpleNamespace

from adapter.observation import Sensor

from .cases import compile_case
from .cases.trigger import Trigger
from .scenarios import SPEC, STEP, context, digest, header, pose
from .stop_profile import audit_profile, endpoint

# Independent observations expected from the four frozen scripts.
EXPECTED = {
    2092: (81, [(40100, 44050, None, None)]),
    2119: (11, [(40050, 40500, None, None)]),
    2149: (241, [(40050, 42000, 52050, 62000)]),
    2194: (721, [(40050, 42000, 52050, 62000),
                  (67050, 69000, 79050, 89000), (94050, 96000, 106050, 116000)]),
}


def _ego(at, slot, mode):
    speed = .8 if slot == 2092 else 1.
    if at < 40000:
        return min(speed, at/4000.)
    if mode == 'carried' and 65000 <= at < 79550:
        return max(0., (66750-at)/1750.)
    for n, (brake, stop, go, restored) in enumerate(EXPECTED[slot][1]):
        if at < brake+500:
            return speed
        if at < stop+500:
            value = speed*(stop+500-at)/(stop-brake+STEP)
            if mode == 'skipped' and n == 1:
                return min(value, (at-brake-450)/2000.)
            return value
        if go is None:
            return 0.
        if at < go+500:
            if mode == 'creep' and (45000 <= at < 46000 or 48000 <= at < 49000):
                return .003
            if mode == 'decelerating':
                return .08+(go+500-at)*.000005
            if mode == 'threshold':
                return .05
            if mode == 'borderline':
                return .005
            return 0.
        if mode == 'skipped' and not n:
            if at < EXPECTED[slot][1][1][0]+500:
                return 0.
        if at < restored+500:
            return (at-go-500+STEP)/(restored-go+STEP)
    return speed


def samples(slot, mode='normal'):
    """Feed deterministic actor/measurement fixtures to the Python event reader."""
    case = compile_case(slot)
    ctx = context('b'*32, case, 'a'*64)
    trigger = Trigger(case, ctx['task'], ctx['epoch'], SPEC['envelope_m'])
    sensor = Sensor(case['sensor'])
    rows = []
    x, v, accel = 160., 0., 0.
    low = None
    for ms in range(0, case['timeout_ms']+1, STEP):
        old, old_a = v, accel
        v = _ego(ms, slot, mode)
        x += .025*(old+v)
        accel = (v-old)/.05
        ego = SimpleNamespace(x=x, y=400., yaw=0., speed=v)
        w = trigger.step(ms, ego, dispatch_ms=0)
        actor, = w['entities']
        sample, log = sensor.step(ms, ego, w['entities'])
        seen, = sample.objects
        seq = ms//STEP+1
        gap = actor['x']-actor['length']/2-x-SPEC['envelope_m']['front']
        obj = dict(id=str(seen['id']), kind=seen['kind'], dynamic=True, width=seen['width'],
                   length=seen['length'], pose=pose(seen['x'], seen['y'], seen['yaw']),
                   vx=seen['speed'], vy=0.)
        obs = dict(header=header(ctx, 'perception', ms, seq), objects=[obj], complete=True)
        if v > .005:
            low = None
        elif low is None:
            low = ms
        dur = ms-low if low is not None else 0
        ctl = dict(receipt=dict(header=header(ctx, 'c1', ms, seq), accepted=True, stopped=dur >= 1000),
                   diagnostics=dict(stationary_ms=dur, speed_mps=v, measurement_stamp_ms=ms,
                                    measurement_sequence=seq))
        data = dict(context=ctx, case_id=case['case_id'], control=ctl,
                    input=dict(now_ms=ms, observations=deepcopy(obs)))
        rows.append(dict(sim_ms=ms, sdk_ms=1000+ms, task_start_ms=0, x=x, y=400., yaw=0., speed=v,
                         acceleration=accel, jerk=(accel-old_a)/.05 if ms else None, world=w,
                         objects=deepcopy(w['entities']), observation=log, sensor_input=obs, p2=data,
                         road_margin=.7, swept_road_lower_m=.6, swept_clearance_lower_m=gap-.15,
                         collision=False, sweep_unknown=False, road_contact=None, clearance=gap))
    return case, rows, ctx, trigger.report()


def _end(row, case, ctx, starts):
    frame = {k: v for k, v in row.items() if k != 'p2'}
    return endpoint(case, frame['sim_ms'], frame, ctx, starts)


def _change(obj, path, value):
    keys = path.split('.')
    for k in keys[:-1]:
        obj = obj[int(k)] if isinstance(obj, list) else obj[k]
    obj[keys[-1]] = value


class StopProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run3 = samples(2194)

    def test_original_programs_and_all_repeats(self):
        for slot, (count, times) in EXPECTED.items():
            with self.subTest(slot=slot):
                case, rows, ctx, report = self.run3 if slot == 2194 else samples(slot)
                self.assertTrue(_end(rows[-1], case, ctx, report['events_first_ms']))
                self.assertFalse(_end(rows[-2], case, ctx, report['events_first_ms']))
                proof = audit_profile(case, rows, ctx, report)
                json.dumps(proof, allow_nan=False)
                self.assertEqual(proof['distance_trigger_ms'], times[0][0]-50)
                self.assertEqual(report['actions']['event'], count)
                self.assertEqual([(c['brake_ms'], c['stop_ms'], c['restart_ms'], c['restored_ms'])
                                  for c in proof['cycles']], times)
                for i, cycle in enumerate(proof['cycles']):
                    stop, go = times[i][1:3]
                    self.assertEqual(cycle['ego_zero_ms'], stop+500)
                    self.assertEqual(cycle['post_zero_travel_m'], 0.)
                    self.assertEqual(cycle['early_motion_ms'], [])
                    self.assertEqual(cycle['c1_stop_ms'], stop+1500)
                    self.assertEqual(cycle['restart_delay_ms'], 500 if go else None)
                    self.assertEqual(cycle['resume_05_delay_ms'], 1000 if go else None)
                    self.assertEqual(cycle['ego_at_restart_stopped'], True if go else None)
                    self.assertEqual(cycle['c1_at_restart_stopped'], True if go else None)
                    self.assertEqual(cycle['until_exclusive_ms'],
                                     times[i+1][0] if i+1 < len(times) else case['timeout_ms']+STEP)
                for rep in (2, 3):
                    other = compile_case(slot+rep-1)
                    task = context(ctx['task'], other, 'a'*64)
                    last = deepcopy(rows[-1])
                    last['sensor_input']['header']['context'] = task
                    self.assertTrue(_end(last, other, task, report['events_first_ms']))
                    self.assertFalse(_end(last, other, ctx, report['events_first_ms']))

    def test_wrong_repeat_case_hash_and_event_clocks(self):
        case, rows, ctx, report = self.run3
        starts = report['events_first_ms']
        for path, value in [('rep', True), ('slot', 2197), ('display_id', 'P2195'),
                            ('program.formal_s04.first', 2149),
                            ('program.events.q22_segment_001.actions.v1.command.speed', .99),
                            ('condition.params.hold_s', 5), ('timeout_ms', 90000)]:
            forged = deepcopy(case)
            _change(forged, path, value)
            forged['case_sha256'] = digest({k: v for k, v in forged.items() if k != 'case_sha256'})
            other = context(ctx['task'], forged, 'a'*64)
            with self.subTest(path=path):
                self.assertFalse(_end(rows[-1], forged, other, starts))
                with self.assertRaises(ValueError):
                    audit_profile(forged, rows, other, report)
        for bad in (None, {}, dict(starts, q22_follow=False), dict(starts, extra=1),
                    dict(starts, q22_segment_001=40000.), dict(starts, q22_segment_090=116050),
                    {k: v+50 if v else 0 for k, v in starts.items()}):
            self.assertFalse(_end(rows[-1], case, ctx, bad))

    def test_endpoint_only_checks_current_sample(self):
        case, rows, ctx, report = self.run3
        starts = report['events_first_ms']
        for path, value in [('world.token', 'c'*32), ('world.permits.replies', ['external']),
                            ('world.events', [None]), ('world.s04', {}), ('world.results', [{}]),
                            ('world.entities.0.id', 22), ('objects.0.x', 290.),
                            ('observation.capture.ms', 179950), ('observation.objects.0.speed', .999999999),
                            ('sensor_input.header.sequence', 1), ('sensor_input.objects.0.id', '22'),
                            ('clearance', .09), ('collision', True), ('speed', 1.500001)]:
            row = deepcopy(rows[-1])
            _change(row, path, value)
            with self.subTest(path=path):
                self.assertFalse(_end(row, case, ctx, starts))
        for other in (dict(ctx, task=ctx['task']+'x'), dict(ctx, composition=-1)):
            self.assertFalse(_end(rows[-1], case, other, starts))
        with self.assertRaises(ValueError):
            audit_profile(case, rows[1:], ctx, report)
        with self.assertRaises(ValueError):
            audit_profile(case, rows[:-1]+[rows[-2]], ctx, report)
        self.assertEqual(audit_profile(case, rows, ctx)['frames'], 3601)

    def test_report_binds_all_events(self):
        case, rows, ctx, report = self.run3
        for path, value in [('slot', 2195), ('dispatch_ms', False), ('trigger_ms', 40000),
                            ('verified_frames', 3600), ('actions.event', 720), ('actors_first_ms', {'22': 0}),
                            ('events_first_ms.q22_segment_090', 116000), ('traffic.projection', {'s04': 0}),
                            ('interruption', {}), ('unconfirmed', ['missing']), ('incomplete_actions', {'x': 1}),
                            ('errors', ['late']), ('permit_sends', 1), ('program_sha256', '0'*64)]:
            bad = deepcopy(report)
            _change(bad, path, value)
            with self.subTest(path=path), self.assertRaises(ValueError):
                audit_profile(case, rows, ctx, bad)

    def test_missing_and_forged_samples(self):
        case, rows, ctx, report = self.run3
        for ms, path, value in [
                (0, 'world.results.0.trigger_ms', False), (0, 'objects.0.created_ms', 1),
                (50, 'sdk_ms', 1051), (50, 'sim_ms', 51), (50, 'world.manual_triggers', ['a']),
                (50, 'sensor_input.objects.0.dynamic', False), (50, 'p2.input.observations.complete', False),
                (50, 'p2.control.receipt.accepted', False), (50, 'observation.capture.missed', [3221225494]),
                (50, 'p2.control.diagnostics.measurement_sequence', 1), (50, 'road_contact', 'edge'),
                (50, 'swept_clearance_lower_m', .099), (50, 'jerk', float('nan')),
                (40000, 'world.events.0.xy', [160., 400.]), (40050, 'world.events.0.actions.v1.status', 'waiting'),
                (40400, 'world.events', []), (42000, 'world.results.0.command.speed', .1),
                (42000, 'world.entities.0.script_id', 23), (42000, 'observation.sample_event', 'injected'),
                (42000, 'sensor_input.objects.0.vx', .00000001), (42050, 'world.ego_contacts', ['collision']),
                (43000, 'p2.control.receipt.stopped', True), (43500, 'p2.control.receipt.stopped', False),
                (43500, 'p2.control.diagnostics.stationary_ms', 999), (52000, 'world.events.0.trigger_ms', 52050),
                (52050, 'objects.0.speed', 0), (69000, 'p2.input.observations.objects.0.id', '22'),
                (106050, 'world.results.0.effective_ms', 106000), (116000, 'world.results', [])]:
            changed = rows.copy()
            i = ms//STEP
            changed[i] = deepcopy(rows[i])
            _change(changed[i], path, value)
            with self.subTest(ms=ms, path=path), self.assertRaises(ValueError):
                audit_profile(case, changed, ctx, report)

    def test_moving_at_restart_is_not_a_zero_delay(self):
        for mode in ('decelerating', 'threshold', 'borderline'):
            with self.subTest(mode=mode):
                c = audit_profile(*samples(2149, mode))['cycles'][0]
                self.assertIsNone(c['ego_zero_ms'])
                self.assertIsNone(c['ego_restart_ms'])
                self.assertIsNone(c['restart_delay_ms'])
                self.assertEqual(c['ego_at_restart_stopped'], mode != 'decelerating')
                self.assertEqual(c['c1_at_restart_stopped'], mode == 'borderline')
                if mode == 'decelerating':
                    self.assertLess(c['ego_at_restart_accel_mps2'], 0)
                    self.assertIsNone(c['resume_05_delay_ms'])
                else:
                    self.assertEqual(c['resume_05_delay_ms'], 1000)
                    self.assertGreater(c['post_stop_travel_m'], 0.)

    def test_creep_below_both_thresholds_is_preserved(self):
        c = audit_profile(*samples(2149, 'creep'))['cycles'][0]
        self.assertEqual(c['early_motion_ms'], [45000, 48000])
        self.assertEqual(c['ego_zero_events_ms'], [42500, 46000, 49000])
        self.assertAlmostEqual(c['post_zero_travel_m'], .006)
        self.assertAlmostEqual(c['post_stop_travel_m'], .006)
        self.assertTrue(c['c1_at_restart_stopped'])
        self.assertEqual(c['restart_delay_ms'], 500)

    def test_next_brake_does_not_repair_missing_restart(self):
        a, b, c = audit_profile(*samples(2194, 'skipped'))['cycles']
        self.assertIsNone(a['restart_delay_ms'])
        self.assertIsNone(a['resume_05_delay_ms'])
        self.assertEqual(a['until_exclusive_ms'], b['brake_ms'])
        self.assertEqual(b['restart_delay_ms'], 500)
        self.assertEqual(c['restart_delay_ms'], 500)

    def test_stationary_pose_cannot_advance(self):
        case, rows, ctx, report = self.run3
        changed = rows.copy()
        i = 45000//STEP
        row = changed[i] = deepcopy(rows[i])
        row['x'] += .01
        row['observation']['pose']['x'] = row['x']
        row['clearance'] -= .01
        with self.assertRaisesRegex(ValueError, '45000 ms'):
            audit_profile(case, changed, ctx, report)

    def test_confirmation_of_an_earlier_stop_is_not_another_stop(self):
        _, b, _ = audit_profile(*samples(2194, 'carried'))['cycles']
        self.assertTrue(b['ego_at_restart_stopped'])
        self.assertTrue(b['c1_at_restart_stopped'])
        self.assertEqual(b['ego_stop_events_ms'], [67700])
        self.assertEqual(b['c1_stop_events_ms'], [67750])
        self.assertIsNone(b['ego_stop_ms'])
        self.assertIsNone(b['c1_stop_ms'])
        self.assertIsNone(b['ego_zero_ms'])
        self.assertIsNone(b['restart_delay_ms'])
        self.assertIsNone(b['resume_05_delay_ms'])
