"""UI9 offline Python source units. The viewpoints are engineering fixtures.

No simulator process, input replay, planning, verdict, native dispatch or UI.
Case events, wrappers, Sensor parameters and measured actor positions are real.
Only the final dedicated traction counterexample adds a test-only command.
"""
from copy import deepcopy
import hashlib
import json
import math
from types import SimpleNamespace
import unittest

from adapter import editable_world as world
from adapter.adapter_core import convex_polygons_distance
from adapter.observation import Sensor
from adapter.sensor_config import factory
from first_cases import observation
from formal import digest
from formal_native_inputs import frozen_car
from p2_product.cases import compile_case, verify
from p2_product.cases.trigger import _engines
import representative_s04_world as s04

from .actor_drive import DriveOwnerMixin, DriveSource, _visible

HASH = {
    2266: '012da067723079130c5d3fb7ce6ff742d6108e3364f4e7264dc16b51e818b614',
    2269: '46a6bb9275c788c3c07d360508dcfdbd1335c254542892c5e74421834ff5af2a',
    2272: '4cf6af4e29c900128ac3fa578edab08e701b23bf362f94531ef1f99d963401cd',
    2275: 'ce3fe26df91e62f58fa57d0234cc6d4e73cae5da885690f8f4a5bf4b632c7959',
}
SENSOR_HASH = '370753cba1f0f9a20da333a3f9d57c04718cccc83f97cace46f014c5d0dacf93'
LEAD, SIDE = (3 << 30) + 22, (3 << 30) + 24
SHAPE = frozen_car()['envelope_m']
RESULTS = dict(scope='offline Python source and sensor units, prescribed viewpoints only',
               cases=HASH, sensor_sha256=SENSOR_HASH, views=[])


def cubic(t):
    return t*t*(3. - 2.*t)


def viewpoint(ms, mode):
    # Independent smooth analytical sensor rigs, not planned ego trajectories.
    # All start at the case pose. The home-lane fixture stops about 8 m behind
    # the actor. The side fixture is at y=403 with 1 m body clearance.
    if mode == 'range':
        t = min(1., max(0., (ms-22000)/6000.))
        return SimpleNamespace(x=160.+7.*cubic(t), y=400., yaw=0., speed=7.*t*(1.-t))
    dx, dy = (25., 3.) if mode == 'side' else (21., 0.)
    t = min(1., ms/22000.)
    f = cubic(t)
    slope = 6.*dy*f*(1.-f)
    return SimpleNamespace(x=160.+dx*f, y=400.+dy*cubic(f), yaw=math.atan2(slope, dx),
                           speed=math.hypot(dx, slope)*6.*t*(1.-t)/22.)


class Station:
    def __init__(self, test, slot, mode):
        case = compile_case(slot)
        verify(case)
        before = {k:v for k,v in case.items() if k!='case_sha256'}
        for key in ('external_ops','requirements'):
            test.assertEqual(before[key][-1],'actor_drive')
            before[key]=before[key][:-1]
        test.assertEqual(digest(before),HASH[slot])
        test.assertEqual(case['sensor'], observation())
        test.assertEqual(case['sensor'], factory())
        test.assertEqual(digest(case['sensor']), SENSOR_HASH)
        self.binding = dict(token=f'UI9-offline-{slot}-{mode}', epoch=1, actor_id=LEAD, created_ms=0)
        args = self.binding['token'], self.binding['epoch']
        self.owner, self.rx = _engines(case, *args, SHAPE)
        test.assertIsInstance(self.owner,DriveOwnerMixin)
        original = type(self.owner).__bases__[1]
        test.assertIs(original, s04.Owner if slot == 2269 else world.Owner)
        test.assertIs(type(self.rx), s04.Receiver if slot == 2269 else world.Receiver)

        program = deepcopy(case['program'])
        program.pop('source_program_sha256', None)
        self.baseline=original(*args,SHAPE,deepcopy(case['objects']),[],program=program)
        if slot == 2269:
            test.assertIsNone(self.owner.dynamic)
            test.assertIsNone(self.rx.dynamic)
        self.owner.bind_drive(LEAD)
        self.source = DriveSource(self.owner, self.rx)
        self.sensor = Sensor(case['sensor'])
        self.test, self.mode, self.before = test, mode, None
        self.cut = None
        self.actions = []
        self.sha = hashlib.sha256()
        self.min_gap = math.inf
        self.summary = dict(slot=slot, mode=mode, owner=original.__module__,
                            receiver=type(self.rx).__module__, samples=[], open_intervals=[])

    def step(self, ms, *, energize_gate=True, test_traction=False):
        test = self.test
        state = viewpoint(ms, self.mode)
        manual = []
        if test_traction:
            request = dict(op='script', kind='vehicle', id=22, speed=1.)
            manual = [dict(event='engineering_only', at_ms=ms, command=request,
                           scene_epoch=1, target_created_ms=0)]
        packet = self.owner.step(ms, state, [], manual, dispatch_ms=0)
        expected = [('manual', m['event'], ms, m['command']) for m in manual]
        actors = self.rx.accept(ms, packet, [], expected, state, manual, dispatch_ms=0)
        test.assertEqual(actors, packet['entities'])
        if not test_traction and self.baseline is not None:
            base = self.baseline.step(ms, state, [], [], dispatch_ms=0)
            test.assertEqual(base, packet)
            test.assertTrue(all(r['origin'] == 'event' and not r['error'] for r in packet['results']))
            self.sha.update(digest(packet).encode())
        elif test_traction:
            self.baseline = None  # Probe only; never compare to the original stream after it.
        self.actions.extend(packet['results'])
        test.assertFalse(packet['script_contacts'] or packet['ego_contacts'])
        ego = world.ego_box(state, SHAPE)
        self.min_gap = min(self.min_gap, *(convex_polygons_distance(ego, world.box(a)) for a in actors))
        lead, = (a for a in actors if a['id'] == LEAD)
        test.assertEqual((lead['created_ms'], lead['source_ms']), (0, ms))
        if energize_gate and self.before is not None and self.before > 0 and lead['speed'] == 0:
            test.assertIsNone(self.cut)
            self.cut = self.owner.open_drive(ms, self.rx, **self.binding)
            test.assertEqual(self.cut['effective_ms'], ms)
        self.before = lead['speed']
        raw = self.source.sample(ms)
        test.assertTrue(raw['continuous'])
        test.assertEqual(raw['connected'], self.cut is None)
        _, log = self.sensor.step(ms, state, actors)
        status = self.source.project(ms, log)
        if status:
            test.assertEqual(status['connected'], self.cut is None)
            test.assertEqual((status['actor_id'], status['created_ms']), (LEAD, 0))
            test.assertEqual((status['source_ms'], status['expires_ms']), (ms, ms+50))
            if not status['connected']:
                test.assertEqual((status['speed_mps'], status['displacement_m']), (0., 0.))
                intervals = self.summary['open_intervals']
                if intervals and intervals[-1][1] == ms:
                    intervals[-1][1] = ms+50
                else:
                    intervals.append([ms, ms+50])
        return packet, lead, log, raw, status

    def reject_forged_box(self, ms, lead, log):
        # The UI8 fitted-rectangle guard alone accepts this substitution. The
        # visibility candidate must reject it from actual scene geometry.
        fake = deepcopy(log)
        reported = next(o for o in fake['objects'] if o['id'] == LEAD)
        reported.update({k:lead[k] for k in ('x','y','yaw','length','width','height','speed')})
        self.test.assertTrue(_visible(fake, self.source._reading, LEAD, self.rx.last_pose))
        self.test.assertIsNone(self.source.project(ms, fake))

    def run(self, end):
        test = self.test
        clipped, missing, valid, checked_side = 0, 0, 0, False
        wrong_id, partial_rejected = 0, 0
        samples = self.summary['samples']
        for ms in range(0, end+1, 50):
            packet, lead, log, raw, status = self.step(ms)
            if ms < 22000:
                continue
            test.assertEqual(lead['speed'], 0.)
            seen = next((o for o in log.get('objects', []) if o['id'] == LEAD), None)
            side = next((a for a in packet['entities'] if a['id'] == SIDE), None)
            partial = seen and any(abs(seen[k] - lead[k]) > 1e-8 for k in ('length','width','x','y'))
            if not seen:
                missing += 1
                test.assertIsNone(status)
            elif partial:
                clipped += 1
                test.assertIsNone(status)
                self.reject_forged_box(ms, lead, log)
                partial_rejected += 1
            elif ms == 22000:
                test.assertIsNone(status)
            else:
                test.assertIsNotNone(status)
                valid += 1
                fake = deepcopy(log)
                observed = next(o for o in fake['objects'] if o['id'] == LEAD)
                observed['x'] += .25
                test.assertIsNone(self.source.project(ms, fake))
                wrong_id += 1
            if side and status and not checked_side:
                fake = deepcopy(log)
                observed = next(o for o in fake['objects'] if o['id'] == SIDE)
                observed['x'] += .5
                test.assertIsNone(self.source.project(ms, fake))
                saved = self.rx.live[SIDE]['created_ms']
                self.rx.live[SIDE]['created_ms'] = 50
                try:
                    test.assertIsNone(self.source.project(ms, log))
                finally:
                    self.rx.live[SIDE]['created_ms'] = saved
                test.assertEqual(self.source.project(ms, log), status)
                checked_side = True
            if ms in {22000, 22050, 25000, 27000, 27050, end} or (
                    status and valid == 1) or (partial and clipped == 1):
                samples.append(dict(ms=ms, ego=log['pose'], lead_x=lead['x'], side_x=side and side['x'],
                                    side_speed=side and side['speed'], reported=seen, status=status))
        test.assertEqual(self.cut['effective_ms'], 22000)
        test.assertGreater(self.min_gap, 0.)
        test.assertFalse(any(r['command'].get('id') == 22 and r['dispatch_ms'] > 22000
                             for r in self.actions))
        self.summary.update(first_ms=0, last_ms=end, n_packets=end//50+1,
                            original_world_sequence_sha256=self.sha.hexdigest(),
                            original_action_count=len(self.actions), measured_open_ms=self.cut['effective_ms'],
                            post_stop_omitted=missing, post_stop_partial=clipped, valid_open=valid,
                            rejected_forged_complete=partial_rejected, rejected_same_id_wrong_pose=wrong_id,
                            rejected_wrong_side_instance=checked_side, minimum_sampled_body_gap_m=self.min_gap)
        RESULTS['views'].append(self.summary)
        return self.summary


class VisibilityTest(unittest.TestCase):
    def test_home_lane_stop_and_formal_wrapper(self):
        for slot in HASH:
            with self.subTest(slot=slot):
                result = Station(self, slot, 'home').run(27100)
                self.assertEqual(result['open_intervals'], [[22050, 27150]])
                self.assertEqual(result['rejected_wrong_side_instance'], slot in (2272, 2275))

    def test_beyond_range_partial_and_visible_again(self):
        for slot in HASH:
            with self.subTest(slot=slot):
                result = Station(self, slot, 'range').run(28000)
                self.assertGreater(result['post_stop_omitted'], 0)
                self.assertGreater(result['post_stop_partial'], 0)
                self.assertEqual(result['post_stop_partial'], result['rejected_forged_complete'])
                self.assertEqual(len(result['open_intervals']), 1)
                self.assertGreater(result['open_intervals'][0][0], 22050)
                self.assertEqual(result['open_intervals'][0][1], 28050)

    def test_side_shadow_and_independent_reappearance(self):
        parked = Station(self, 2272, 'side').run(29000)
        moving = Station(self, 2275, 'side').run(29000)
        self.assertEqual(parked['open_intervals'], [])
        self.assertEqual(parked['post_stop_partial'], 141)
        self.assertGreater(moving['post_stop_partial'], 100)
        self.assertGreater(moving['open_intervals'][0][0], 27000)
        self.assertEqual(moving['open_intervals'][0][1], 29050)
        self.assertEqual(moving['samples'][-1]['side_speed'], 1.)

    def test_separate_same_request_traction_counterexample(self):
        # Fork only an offline station. Neither request is part of any original case.
        branch = Station(self, 2266, 'home')
        for ms in range(0, 22000, 50):
            branch.step(ms)
        pair = {}
        for label, cut in [('healthy', False), ('contact_open', True)]:
            station = deepcopy(branch, {id(self): self, id(branch.sha): branch.sha.copy()})
            _, _, _, raw, _ = station.step(22000, energize_gate=cut)
            packet, _, _, prior, _ = station.step(22050, test_traction=True)
            _, _, _, after, status = station.step(22100)
            pair[label] = dict(contact=raw['connected'], request=packet['results'][0], before_x=prior['x'],
                               after_x=after['x'], displacement_m=after['x']-prior['x'], status=status)
        a, b = pair['healthy'], pair['contact_open']
        for k in ('command','origin','event','trigger_ms','dispatch_ms','scene_epoch','target_created_ms'):
            self.assertEqual(a['request'][k], b['request'][k])
        self.assertEqual(a['request']['effective_ms'], 22050)
        self.assertEqual(b['request']['error'], 'drive_circuit_open')
        self.assertIsNone(b['request']['effective_ms'])
        self.assertAlmostEqual(a['displacement_m'], .05)
        self.assertEqual(b['displacement_m'], 0.)
        self.assertTrue(a['status']['connected'])
        self.assertFalse(b['status']['connected'])
        RESULTS['separate_engineering_only_counterexample'] = pair


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(VisibilityTest)
    outcome = unittest.TextTestRunner(verbosity=2).run(suite)
    RESULTS['successful'] = outcome.wasSuccessful()
    print(json.dumps(RESULTS, allow_nan=False, indent=2, sort_keys=True))
    raise SystemExit(not outcome.wasSuccessful())
