"""Offline S Python actor and sensor units. No simulator, planner or UI."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from adapter import editable_world as world
from adapter.observation import Sensor
from adapter.sensor_config import factory

from .actor_drive import DriveOwnerMixin, DriveSource

TOKEN = 'offline-drive-counterexample'
EPOCH = 7
SHAPE = dict(front=2., rear=1., left=1., right=1.)
EGO = SimpleNamespace(x=0., y=0., yaw=0., speed=0.)
LEAD = (3 << 30) + 22
SIDE = (3 << 30) + 24
BINDING = dict(token=TOKEN, epoch=EPOCH, actor_id=LEAD, created_ms=0)


class Owner08(DriveOwnerMixin, world.Owner):
    pass


def command(op, ident=22, **values):
    return dict(op=op, kind='vehicle', id=ident, **values)


def car(ident=22, x=12., y=0., speed=1., target=22.):
    return command('add', ident, x=x, y=y, yaw=0., length=4., width=2.,
                   height=1.5, speed=speed, route=[[target, y]])


BRAKE = command('script', speed=0.)
TRACTION = command('script', speed=1.)


class Rig:
    def __init__(self, base=False):
        self.owner = (world.Owner if base else Owner08)(TOKEN, EPOCH, SHAPE, [], [])
        self.receiver = world.Receiver(TOKEN, EPOCH, shape=SHAPE)
        self.sensor = Sensor(factory())
        self.source = None
        if not base:
            self.owner.bind_drive(LEAD)
            self.source = DriveSource(self.owner, self.receiver)

    def step(self, ms, *commands, cut=None, state=EGO, target=0):
        manual = [dict(event=f'offline_{ms}_{i}', at_ms=ms, command=deepcopy(c),
                       scene_epoch=EPOCH, target_created_ms=None if c['op'] == 'add' else target)
                  for i, c in enumerate(commands)]
        expected = [('manual', r['event'], ms, r['command']) for r in manual]
        packet = self.owner.step(ms, state, [], manual, dispatch_ms=0)
        actors = self.receiver.accept(ms, packet, [], expected, state, manual, dispatch_ms=0)
        receipt = None if cut is None else self.owner.open_drive(ms, self.receiver, **cut)
        raw = self.source.sample(ms) if self.source else None
        _, log = self.sensor.step(ms, state, actors)
        projected = self.source.project(ms, log) if self.source else None
        return dict(packet=packet, receipt=receipt, raw=raw, log=log, projected=projected)


def stopped(cut=BINDING, *extra):
    r = Rig()
    r.step(0, car(), *extra)
    stop = r.step(50, BRAKE, cut=cut)
    return r, stop


def traction_pair():
    """An added traction command exists ONLY in this separate engineering unit."""
    out = {}
    for name, cut in [('healthy', None), ('opened', BINDING)]:
        r, edge = stopped(cut)
        probe = r.step(100, TRACTION)
        moved = r.step(150)
        out[name] = dict(receipt=edge['receipt'], edge=edge['raw'], request=probe['packet']['results'][0],
                         before=probe['raw'], after=moved['raw'], status=moved['projected'])
    return out


class DriveTest(unittest.TestCase):
    def test_same_traction_command_changes_motion(self):
        pair = traction_pair()
        a, b = pair['healthy'], pair['opened']
        for k in ('event', 'origin', 'command', 'trigger_ms', 'scene_epoch', 'target_created_ms', 'dispatch_ms'):
            self.assertEqual(a['request'][k], b['request'][k])
        self.assertEqual(a['request']['command'], TRACTION)
        self.assertEqual(a['request']['effective_ms'], 100)
        self.assertEqual(b['request']['error'], 'drive_circuit_open')
        self.assertIsNone(b['request']['effective_ms'])
        self.assertEqual(a['before']['x'], b['before']['x'])
        self.assertAlmostEqual(a['after']['x'] - a['before']['x'], .05)
        self.assertEqual(b['after']['x'], b['before']['x'])
        self.assertTrue(a['status']['connected'])
        self.assertFalse(b['status']['connected'])
        self.assertEqual(b['status']['speed_mps'], 0.)
        self.assertEqual(b['status']['displacement_m'], 0.)

    def test_edge_is_not_a_valid_open_sample(self):
        r, stop = stopped()
        self.assertEqual(stop['receipt']['effective_ms'], 50)
        self.assertFalse(stop['raw']['connected'])
        self.assertIsNone(stop['projected'])
        f = r.step(100)
        self.assertEqual(f['projected'], dict(**BINDING, source_ms=100, expires_ms=150, sequence=3,
                                              connected=False, speed_mps=0., displacement_m=0.))
        self.assertEqual(f['packet']['results'], [])
        self.assertNotIn('connected', f['packet']['entities'][0])
        self.assertNotIn('connected', f['log']['objects'][0])
        self.assertIsNone(r.source.project(150, f['log']))
        r.step(150)
        self.assertIsNone(r.source.project(100, f['log']))
        self.assertIsNone(r.source.project(150, f['log']))

    def test_healthy_stationary_and_forged_receipt(self):
        r, stop = stopped(None)
        stop['raw']['connected'] = False
        f = r.step(100)
        f['raw'].update(x=500., connected=False)
        self.assertTrue(r.source.project(100, f['log'])['connected'])
        self.assertNotIn('x', f['projected'])
        self.assertEqual(r.owner.open_drive(100, r.receiver, **BINDING)['error'], 'drive_unconfirmed_tick')

    def test_contact_fails_to_open_despite_ack(self):
        r = Rig()
        r.step(0, car())
        with patch.object(r.owner._drive_contact, 'open', return_value=True):
            stop = r.step(50, BRAKE, cut=BINDING)
        self.assertEqual(stop['receipt']['error'], 'drive_contact_not_open')
        self.assertIsNone(stop['receipt']['effective_ms'])
        stop['receipt'].update(effective_ms=50, error='')
        self.assertTrue(r.step(100, TRACTION)['projected']['connected'])
        self.assertAlmostEqual(r.step(150)['raw']['x'], 12.1)

    def test_wrong_generation_or_identifier(self):
        for change in [dict(epoch=8), dict(epoch=7.), dict(actor_id=SIDE),
                       dict(created_ms=50), dict(created_ms=False), dict(token='old')]:
            with self.subTest(change=change):
                r, stop = stopped({**BINDING, **change})
                self.assertEqual(stop['receipt']['error'], 'drive_instance_mismatch')
                self.assertTrue(r.step(100)['projected']['connected'])
        r, _ = stopped()
        r.receiver.epoch += 1
        self.assertIsNone(r.source.project(50, {}))
        self.assertIsNone(r.source._read(50))

    def test_no_stop_edge_or_natural_termination(self):
        for c in (car(speed=0.), car(), car(target=12.05)):
            r = Rig()
            r.step(0, c)
            end = r.step(50, cut=BINDING)
            self.assertEqual(end['receipt']['error'], 'drive_no_stop_edge')
            self.assertTrue(end['raw']['connected'])

    def test_duplicate_attempt_and_clock_gap(self):
        r, _ = stopped()
        f = r.step(100, cut=BINDING)
        self.assertEqual(f['receipt']['error'], 'drive_duplicate')
        with self.assertRaises(ValueError):
            r.source.sample(200)
        self.assertIsNone(r.source.project(100, f['log']))

    def test_binding_cannot_change_or_share_a_reader(self):
        r = Rig()
        with self.assertRaises(ValueError):
            r.owner.bind_drive(SIDE)
        with self.assertRaises(ValueError):
            DriveSource(r.owner, r.receiver)
        for key in (True, 22, 3 << 30, (7 << 29) + 1):
            o = Owner08(TOKEN, EPOCH, SHAPE, [], [])
            with self.assertRaises(ValueError):
                o.bind_drive(key)

    def test_actual_occlusion_clipping_dropout_recovery(self):
        for vehicle in (car(x=12.), car(x=24., target=30.)):
            r = Rig()
            obstacle = [car(24, x=5., speed=0.)] if vehicle['x'] == 12. else []
            r.step(0, vehicle, *obstacle)
            r.step(50, BRAKE, cut=BINDING)
            f = r.step(100)
            self.assertIsNone(f['projected'])
            if obstacle:
                self.assertNotIn(LEAD, f['log']['capture']['ids'])
                back = r.step(150, command('remove', 24))
                self.assertFalse(back['projected']['connected'])
            else:
                self.assertLess(f['log']['objects'][0]['length'], vehicle['length'])
        r, _ = stopped()
        r.sensor.apply(100, 'offline_drop', dict(op='perception', ego='Ego_001', action='interrupt'))
        self.assertIsNone(r.step(100)['projected'])
        r.sensor.apply(150, 'offline_back', dict(op='perception', ego='Ego_001', action='recover'))
        self.assertIsNone(r.step(150)['projected'])
        self.assertFalse(r.step(200)['projected']['connected'])

    def test_bad_sensor_readback(self):
        r, _ = stopped()
        f = r.step(100)
        cases = [lambda log: log.update(sample_ms=50), lambda log: log.update(expires_ms=100),
                 lambda log: log.update(delivered_ms=100.0), lambda log: log.update(mode='truth'),
                 lambda log: log['pose'].update(x=9.),
                 lambda log: log['capture'].update(ids=[SIDE]), lambda log: log['capture'].update(missed=[LEAD]),
                 lambda log: log['capture'].update(false_ids=[LEAD]),
                 lambda log: log['objects'][0].update(id=SIDE),
                 lambda log: log['objects'][0].update(speed=False),
                 lambda log: log['objects'][0].update(x=float('nan')),
                 lambda log: log['objects'][0].update(width=.9),
                 lambda log: log['objects'][0].update(kind='pedestrian'),
                 lambda log: (log['objects'].append(log['objects'][0]), log['capture']['ids'].append(LEAD))]
        for change in cases:
            bad = deepcopy(f['log'])
            change(bad)
            self.assertIsNone(r.source.project(100, bad))
        self.assertEqual(r.source.project(100, f['log']), f['projected'])

    def test_loss_replacement_motion_and_other_vehicle(self):
        r, _ = stopped()
        lost = r.step(100, command('remove'))
        self.assertIsNone(lost['raw'])
        fresh = r.step(150, car(speed=0.))
        self.assertIsNone(fresh['projected'])
        self.assertEqual(fresh['packet']['entities'][0]['created_ms'], 150)
        self.assertEqual(r.step(200, TRACTION, target=150)['packet']['results'][0]['error'], '')
        self.assertAlmostEqual(r.step(250)['packet']['entities'][0]['x'], 12.05)
        r, _ = stopped()
        moved = r.step(100, command('move', x=13., y=0., yaw=0.))
        self.assertEqual(moved['raw']['x'], 13.)
        self.assertIsNone(moved['projected'])
        self.assertIsNone(r.step(150)['projected'])
        r, _ = stopped(BINDING, car(24, y=5., speed=0.))
        r.step(100, command('script', 24, speed=1.))
        side = r.step(150)
        self.assertAlmostEqual(side['packet']['entities'][1]['x'], 12.05)
        self.assertFalse(side['projected']['connected'])

    def test_generation_and_contact_change_after_read_invalidates_projection(self):
        for corrupt in [lambda r: r.receiver.live[LEAD].update(source_ms=50),
                        lambda r: r.receiver.live[LEAD].update(speed=1.),
                        lambda r: r.owner.live[LEAD].update(created_ms=50),
                        lambda r: setattr(r.owner, 'epoch', 8),
                        lambda r: setattr(r.owner._drive_contact, 'closed', True)]:
            r, _ = stopped()
            f = r.step(100)
            self.assertIsNotNone(f['projected'])
            corrupt(r)
            self.assertIsNone(r.source.project(100, f['log']))

    def test_no_cut_before_receiver_and_no_backdated_cut(self):
        r = Rig()
        r.step(0, car())
        m = [dict(event='stop', at_ms=50, command=BRAKE, scene_epoch=EPOCH, target_created_ms=0)]
        packet = r.owner.step(50, EGO, [], m, dispatch_ms=0)
        self.assertEqual(r.owner.open_drive(50, r.receiver, **BINDING)['error'], 'drive_unconfirmed_tick')
        r.receiver.accept(50, packet, [], [('manual', 'stop', 50, BRAKE)], EGO, m, dispatch_ms=0)
        for invalid in (0, 100, 50., False):
            self.assertEqual(r.owner.open_drive(invalid, r.receiver, **BINDING)['error'],
                             'drive_unconfirmed_tick')
        self.assertTrue(r.source.sample(50)['connected'])
        self.assertEqual(r.step(100, cut=BINDING)['receipt']['error'], 'drive_no_stop_edge')

    def test_script_vehicle_contact_preserved(self):
        a, b = Rig(base=True), Rig()
        for ms in range(0, 301, 50):
            commands = {0: [car(), car(24, x=7., speed=4.)], 50: [BRAKE]}.get(ms, [])
            plain = a.step(ms, *commands)
            gated = b.step(ms, *commands, cut=BINDING if ms == 50 else None)
            self.assertEqual(plain['packet'], gated['packet'])
        self.assertTrue(plain['packet']['script_contacts'])
        self.assertFalse(gated['raw']['connected'])

    def test_unmodified_physics_and_collision_packet(self):
        a, b = Rig(base=True), Rig()
        for ms, commands in [(0, [car()]), (50, [BRAKE]), (100, [])]:
            state = EGO if ms < 100 else SimpleNamespace(x=12.05, y=0., yaw=0., speed=0.)
            plain = a.step(ms, *commands, state=state)
            gated = b.step(ms, *commands, cut=BINDING if ms == 50 else None, state=state)
            self.assertEqual(plain['packet'], gated['packet'])
            self.assertEqual(plain['log'], gated['log'])
        self.assertTrue(plain['packet']['ego_contacts'])


if __name__ == '__main__':
    print(json.dumps(traction_pair(), indent=2, allow_nan=False, sort_keys=True))
