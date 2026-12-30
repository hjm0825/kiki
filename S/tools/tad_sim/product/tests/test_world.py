"""Product-side contract and stale frame checks, without a drive or desktop."""
from types import SimpleNamespace
from threading import Condition
from unittest import TestCase

from product.contract import Actions, WORLD, current, request
from product.live import LiveCatalog

IDENT = '4'*32
STATE = dict(run_id=IDENT, epoch=41, source_ms=1000, frozen=True, revision=3)


def command(action='step', **payload):
    return dict(action=action, request_id='a'*32, run_id=IDENT, ego='Ego_001', at_ms=1000,
                payload=dict(revision=3, **payload))


def packet():
    p = dict(context=dict(task=IDENT, epoch=41, ego='Ego_001'), product={})
    return dict(status='ok', gaps={}, sample_ms=1000,
                frame=dict(sim_ms=1000, sdk_ms=1000, p2=p, world=dict(ms=1000, token=IDENT, epoch=41)))


class ProductWorld(TestCase):
    def setUp(self):
        self.desk = LiveCatalog.__new__(LiveCatalog)
        self.desk.current_id = IDENT
        self.desk.activity = Condition()
        self.desk.actions = sorted(WORLD)
        self.state = STATE
        self.desk.worlds = {IDENT: SimpleNamespace(snapshot=lambda _: self.state)}
        self.packet = packet()

    def view(self):
        return self.desk.attach_world(IDENT, self.packet)

    def live(self):
        return dict(run=dict(status='recording', run_id=IDENT), packet=self.view())

    def test_payload(self):
        for key in ('freeze', 'unfreeze'):
            self.assertEqual(request(command(key)),key)
            with self.assertRaises(ValueError):
                request(command(key,steps=1))
        for data in ({'steps':1}, {'steps':100}, {'duration_ms':100}, {'duration_ms':5000}):
            self.assertEqual(request(command(**data)),'step')
        for data in ({}, {'steps':0}, {'steps':101}, {'steps':True}, {'steps':1.0},
                     {'duration_ms':20}, {'duration_ms':5001}, {'steps':1,'duration_ms':50}):
            with self.assertRaises(ValueError):
                request(command(**data))
        for rev in (None,0,False,'3'):
            with self.assertRaises(ValueError):
                request(dict(command(),payload=dict(steps=1, revision=rev)))

    def test_view_does_not_rewrite_recordings(self):
        self.assertEqual(self.view()['frame']['p2']['product']['freeze'],STATE)
        self.assertNotIn('freeze',self.packet['frame']['p2']['product'])
        self.assertIs(self.desk.attach_world('b'*32,self.packet),self.packet)
        self.desk.actions = []
        self.assertIs(self.view(),self.packet)

    def test_missing_and_stale_state_cannot_unfreeze(self):
        for state in (None, dict(STATE,epoch=77), dict(STATE,source_ms=950),
                      dict(STATE,revision=4), dict(STATE,frozen=None)):
            self.state = state
            with self.assertRaises(ValueError):
                current(command('unfreeze'),self.live())
        self.state = STATE
        for change in ({'token':'2'*32}, {'epoch':10}, {'ms':950}):
            self.packet = packet()
            self.packet['frame']['world'].update(change)
            with self.assertRaises(ValueError):
                current(command(steps=1),self.live())

    def test_navigation_blocked_while_frozen_and_only_current_step_allowed(self):
        for action in ('pause','resume','cancel'):
            with self.assertRaises(ValueError):
                current(dict(command(action),payload={}), self.live())
        with self.assertRaises(ValueError):
            current(dict(command('unfreeze'),at_ms=950), self.live())
        current(command(steps=1),self.live())
        self.state = dict(STATE,frozen=False)
        current(command('freeze'),self.live())
        with self.assertRaises(ValueError):
            current(command(steps=1),self.live())

    def test_world_request_is_one_shot_even_when_transport_is_lost(self):
        issued = []
        def lost(body):
            issued.append(body)
            raise OSError('lost')
        ctl = Actions(SimpleNamespace(actions=WORLD, command=lost), True, self.live)
        body = command(steps=1)
        with self.assertRaises(OSError):
            ctl.call(body)
        with self.assertRaises(ValueError):
            ctl.call(body)
        self.assertEqual(issued,[body])
        self.assertFalse(Actions(self.desk,False,self.live).supported)
