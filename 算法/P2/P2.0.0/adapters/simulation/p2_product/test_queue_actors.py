"""Offline Q22.12–14 script/visibility checks, without a planner or controller."""
import json
import unittest
from copy import deepcopy

from .cases import compile_case
from .plant import World
from .queue_actors import audit, endpoint
from .scenarios import STEP, context


def _samples(slot):
    """Only measured S actors and visibility. Ego motion is a synthetic input."""
    case = compile_case(slot)
    ctx = context('c'*32, case, 'a'*64)
    world = World(case, case['positions']['start']['pose'], ctx['task'], ctx['epoch'])
    release = {2224:42000, 2251:72000}.get(slot)
    at = 40000 if slot == 2251 else 20000
    frames = []
    for ms in range(0, case['timeout_ms']+1, STEP):
        goal = 1. if ms <= at or (release and ms > release) else 0.
        delta = max(-.5, min(.5, (goal-world.state.speed)/.05))
        steer = .03 if 500 < ms <= 1000 else -.03 if 1000 < ms <= 1500 else 0.
        cmd = dict(brake=max(0., -delta/3.), throttle=max(0., delta/3.), steer=steer)
        f, sample = world.step(ms, cmd, [], dispatch_ms=0, publish=lambda _:None)
        f.update(sim_ms=ms, sdk_ms=ms+100, task_start_ms=0,
                 sensor_input=world.observe(ctx, sample, ms))
        frames.append(f)
    return case, frames, ctx, world.trigger.report()


def _edit(row, field, value):
    for key in field.split('.')[:-1]:
        row = row[int(key)] if isinstance(row, list) else row[key]
    row[field.split('.')[-1]] = value


class QueueActorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release = _samples(2224)
        cls.side = _samples(2275)

    def test_original_programs(self):
        for slot in (2224, 2251, 2266, 2269, 2272, 2275):
            with self.subTest(slot=slot):
                data = {2224:self.release, 2275:self.side}.get(slot) or _samples(slot)
                case, frames, ctx, trigger = data
                starts = trigger['events_first_ms']
                end = 120000 if slot == 2251 else 90000
                self.assertTrue(endpoint(case, end, frames[-1], ctx, starts))
                self.assertFalse(endpoint(case, end-STEP, frames[-2], ctx, starts))
                proof = audit(*data)
                json.dumps(proof, allow_nan=False)
                first = 40000 if slot == 2251 else 20000
                go = {2224:37000, 2251:72000}.get(slot)
                self.assertEqual(proof['leader'], '3221225494')
                self.assertEqual(proof['frames'], end//STEP+1)
                self.assertEqual(proof['distance_trigger_ms'], first)
                self.assertEqual(proof['brake_ms'], first+50)
                self.assertEqual(proof['stop_ms'], first+2000)
                self.assertEqual(proof['restart_ms'], go)
                self.assertEqual(proof['lead_displaced_ms'], go+50 if go else None)
                self.assertEqual(proof['side_start_ms'], 27000 if slot == 2275 else None)
                self.assertEqual(proof['side_displaced_ms'], 27050 if slot == 2275 else None)
                self.assertEqual(proof['side_rear_past_lead_front_ms'], 29600 if slot == 2275 else None)
                self.assertAlmostEqual(proof['min_clearance_m'], min(r['clearance'] for r in frames))
                self.assertAlmostEqual(proof['min_swept_clearance_m'],
                                       min(r['swept_clearance_lower_m'] for r in frames))
                if slot in (2272, 2275):
                    self.assertEqual(proof['side'], '3221225496')
                    self.assertEqual(len(proof['section_gaps_at_stop_m']), 3)
                    self.assertLess(max(proof['section_gaps_at_stop_m']), frames[0]['objects'][0]['width'])
                    self.assertGreater(proof['visible_intervals_ms'][proof['side']][0][0], 0)
                    self.assertTrue(proof['partial_intervals_ms'][proof['side']])
                else:
                    self.assertIsNone(proof['side'])
                for rep in (2, 3):
                    other = compile_case(slot+rep-1)
                    task = context(ctx['task'], other, 'a'*64)
                    last = deepcopy(frames[-1])
                    last['sensor_input']['header']['context'] = task
                    self.assertTrue(endpoint(other, end, last, task, starts))

    def test_endpoint(self):
        case, frames, ctx, trigger = self.side
        starts = trigger['events_first_ms']
        end, last = case['timeout_ms'], frames[-1]
        self.assertFalse(endpoint(case, end, last, ctx, dict(starts, resume_24=27050)))
        self.assertFalse(endpoint(case, end, last, dict(ctx, task='d'*32), starts))
        self.assertFalse(endpoint(dict(case, slot=2269), end, last, ctx, starts))
        for field, value in [('objects.1.source_ms', 0), ('objects.1.speed', 0.), ('objects.1.kind', 'static'),
                             ('world.events', [{}]), ('sensor_input.complete', False), ('sweep_unknown', True),
                             ('observation.sample_ms', True), ('swept_clearance_lower_m', float('nan'))]:
            with self.subTest(field=field):
                row = deepcopy(last)
                _edit(row, field, value)
                self.assertFalse(endpoint(case, end, row, ctx, starts))

    def _reject(self, data, edits):
        case, frames, ctx, trigger = data
        for ms, field, value in edits:
            with self.subTest(ms=ms, field=field):
                rows = list(frames)
                i = ms//STEP
                rows[i] = deepcopy(frames[i])
                _edit(rows[i], field, value)
                with self.assertRaisesRegex(ValueError, f' {ms} ms'):
                    audit(case, rows, ctx, trigger)

    def test_script_action_and_evidence(self):
        self._reject(self.release, [
            (0, 'world.results.0.scene_epoch', True),
            (0, 'world.events.0.xy', [0., 0.]),
            (0, 'world.results.0.target_created_ms', 0),
            (50, 'world.manual_triggers', ['add_22']),
            (20000, 'world.events.0.actions.v1.status', 'done'),
            (20050, 'world.results.0.effective_ms', 20100),
            (20400, 'world.events.1.trigger_ms', 20450),
            (22000, 'world.results.0.command.speed', .001),
            (37000, 'objects.0.speed', 0.),
            (37050, 'objects.0.x', 189.08671962114653),
            (42000, 'world.events.0.actions.send.send_count', 2),
            (42000, 'world.events.0.actions.send.effective_ms', 42000),
            (42000, 'world.events.0.actions.send.command.metadata.visit', 2),
            (42000, 'world.events.0.actions.send.completed_ms', None)])

    def test_mixed_actor_and_visibility(self):
        self._reject(self.side, [
            (0, 'objects.1.id', 3221225494), (0, 'objects.1.script_id', 22),
            (0, 'objects.1.speed', False), (0, 'objects.0.route', []),
            (0, 'objects.0.failure', True), (0, 'objects.0.width', 2.),
            (0, 'observation.capture.ids', [3221225494, 3221225496]),
            (0, 'sensor_input.objects.0.dynamic', False), (0, 'sensor_input.objects.0.kind', 'static'),
            (0, 'sensor_input.objects.0.halt', 'disabled'), (0, 'observation.sample_event', 'overridden'),
            (0, 'sensor_input.header.sequence', True), (0, 'sensor_input.objects.0.vx', .99),
            (5000, 'sensor_input.objects.1.width', 2.),
            (5000, 'observation.objects.1.length', 2.58743936364802),
            (22000, 'objects.1.y', 402.6), (27000, 'objects.1.speed', 0.),
            (27050, 'objects.1.x', 189.08671962114653)])
        case, frames, ctx, trigger = self.side
        rows = list(frames)
        rows[0] = deepcopy(rows[0])
        rows[0]['objects'].reverse()
        with self.assertRaises(ValueError):
            audit(case, rows, ctx, trigger)

    def test_geometry_and_completeness(self):
        self._reject(self.side, [
            (0, 'clearance', 5.5), (0, 'road_contact', 0), (0, 'collision', True),
            (0, 'road_margin', .75), (0, 'swept_road_lower_m', .6),
            (0, 'swept_clearance_lower_m', .09999), (50, 'swept_clearance_lower_m', 3.),
            (50, 'world.script_contacts', [{}]), (50, 'sdk_ms', 100), (50, 'sim_ms', 0),
            (50, 'speed', float('inf')), (50, 'observation.pose.x', float('nan'))])
        case, frames, ctx, trigger = self.release
        with self.assertRaises(ValueError):
            audit(case, frames[:-1], ctx, trigger)
        with self.assertRaises(ValueError):
            audit(case, frames, ctx, dict(trigger, actions=dict(event=43)))
        with self.assertRaises(ValueError):
            audit(case, frames, ctx, dict(trigger, untriggered=['permission']))
        edited = deepcopy(case)
        edited['program']['events']['permission']['condition']['hold_ms'] = 19950
        with self.assertRaises(ValueError):
            audit(edited, frames, ctx, trigger)
