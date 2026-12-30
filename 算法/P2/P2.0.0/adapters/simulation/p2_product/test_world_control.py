"""Negative controls and deterministic native/recording doubles. No drive or HTTP."""
import io
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .interactive import Commands, receipt, submit
from .world_channel import WorldDesk, operation, receive, send
from .world_control import WorldControl

TOKEN = '1'*32
CTX = dict(task=TOKEN, ego='Ego_001', epoch=123)
FIRST = dict(run_id=TOKEN, revision=1, frozen=False, epoch=123, source_ms=0)


def request(action='freeze', rev=1, at=0, **options):
    return dict(action=action, run_id=TOKEN, request_id=f'{rev:032x}', ego='Ego_001', at_ms=at,
                payload=dict(revision=rev, **options))


class Fixture:
    """Time only advances on a fixture callback, with separate receipt and record inputs."""
    run_id = TOKEN
    status = 'recording'

    def __init__(self):
        self.lock = threading.Lock()
        self.proof = dict(steps=[])
        self.process = SimpleNamespace(poll=lambda: None)
        self.journal = io.StringIO()
        self.error = ''
        self.peer, desk = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.desk = WorldDesk(desk)
        self.calls = []
        self.complete = threading.Event()
        self.fault = None
        self.epoch = 123
        self.accepted = True
        self.extra = False
        self.driver = WorldControl(self.peer, CTX, self, self.journal, self.play, lambda: self,
                                   lambda cmd, *args: '' if cmd['receipt']['accepted'] else 'watchdog', 5)

    def advance(self):
        with self.lock:
            i = len(self.proof['steps'])
            self.proof['steps'].append(dict(seq=i+1, sdk_ms=i*50, received_ns=time.monotonic_ns(),
                                            packet_sha256=f'{i:064x}'))

    def at(self, ms):
        if ms is None:
            ms = (len(self.proof['steps'])-1)*50
        permit = dict(context=CTX, phase='held', move=False, grant=11)
        p = dict(context=CTX, decision=dict(permission=permit, pauses=['operator:ui']),
                 control=dict(receipt=dict(accepted=self.accepted, stopped=True)))
        frame = dict(sim_ms=ms, sdk_ms=ms, speed=0, p2=p, world=dict(token=TOKEN, epoch=self.epoch, ms=ms))
        return dict(status='ok', sample_ms=ms, gaps={}, frame=frame, actual_path=[None]*(1+ms//50))

    def play(self, name, timeout):
        self.calls.append(name)
        if name == 'resume':
            self.complete.clear()
            self.advance()
            if not self.complete.wait(5):
                raise TimeoutError('test resume')
        elif name == 'pause':
            self.complete.set()
        elif name == 'step':
            self.advance()
            if self.extra:
                self.advance()
        else:
            raise AssertionError(name)

    def worker(self):
        try:
            self.driver.run()
        except BaseException as exc:
            self.fault = exc
        finally:
            self.peer.close()

    def wait(self, read):
        until = time.monotonic()+2
        while time.monotonic() < until:
            if value := read():
                return value
            time.sleep(.003)
        raise AssertionError(self.fault or 'test deadline')

    def __enter__(self):
        self.thread = threading.Thread(target=self.worker)
        self.thread.start()
        self.wait(lambda: self.desk.snapshot(TOKEN))
        return self

    def __exit__(self, *_):
        self.complete.set()
        self.desk.close()
        self.thread.join(3)
        if self.thread.is_alive():
            raise AssertionError('worker did not finish')

    def issue(self, body):
        if self.desk.submit(TOKEN, body)['status'] != 'pending':
            raise AssertionError('missing pending')
        return self.wait(lambda: self.desk.receipt(TOKEN, body))


class Native(unittest.TestCase):
    def test_freeze_steps_resume_preserve_navigation(self):
        with Fixture() as f:
            self.assertEqual(f.issue(request())['source_ms'], 0)
            observed = f.issue(request('step', 2, 0, steps=1))
            self.assertEqual(observed['samples_ms'], [50])
            multiple = f.issue(request('step', 3, 50, duration_ms=500))
            self.assertEqual(multiple['samples_ms'], list(range(100, 551, 50)))
            self.assertTrue(f.desk.snapshot(TOKEN)['frozen'])
            resumed = f.issue(request('unfreeze', 4, 550))
            self.assertEqual(resumed['source_ms'], 600)
            self.assertFalse(f.desk.snapshot(TOKEN)['frozen'])
            self.assertEqual(resumed['observation']['pauses'], ['operator:ui'])
            self.assertTrue(resumed['observation']['stopped'])
            self.assertEqual(f.calls, ['resume','pause']+['step']*11+['resume'])
        self.assertIsNone(f.fault)
        rows = list(map(json.loads, f.journal.getvalue().splitlines()))
        self.assertEqual([r['stamp']['ms'] for r in rows if r['event']=='sample'], list(range(0,601,50)))
        self.assertEqual(sum(r['event']=='frozen' for r in rows), 3)

    def test_pending_request_exclusive_and_disconnect_does_not_resume(self):
        with Fixture() as f:
            body = request()
            f.desk.submit(TOKEN, body)
            with self.assertRaises(ValueError):
                f.desk.submit(TOKEN, dict(body, request_id='8'*32))
            f.wait(lambda: f.desk.receipt(TOKEN, body))
            with self.assertRaises(ValueError):
                f.desk.submit(TOKEN, body)
            self.assertTrue(f.desk.snapshot(TOKEN)['frozen'])
        self.assertIsInstance(f.fault, ValueError)
        self.assertIn('断开', str(f.fault))
        self.assertEqual(f.calls, ['resume','pause'])

    def test_stale_submission_never_reaches_native(self):
        with Fixture() as f:
            with patch('time.monotonic_ns', return_value=1):
                # Publish only the stale envelope here. The actual age check
                # below is performed synchronously to avoid a patched thread.
                stale = dict(request=request(), submitted_ns=time.monotonic_ns())
            f.driver.execute(stale)
            self.assertEqual(receive(f.desk.peer)['reply']['status'], 'rejected')
            f.driver.execute(dict(stale, submitted_ns=time.monotonic_ns()))
            self.assertIn('重复', receive(f.desk.peer)['reply']['reason'])
            self.assertEqual(f.calls, ['resume'])

    def test_watchdog_refusal_is_preserved(self):
        with Fixture() as f:
            f.issue(request())
            f.accepted = False
            resumed = f.issue(request('unfreeze', 2))
            self.assertFalse(resumed['observation']['c1_accepted'])
            self.assertIsNone(resumed['observation']['stopped'])
            self.assertIn('watchdog', resumed['reason'])
        self.assertIsNone(f.fault)

    def test_partial_and_wrong_scene_are_never_acknowledged(self):
        for change in ('epoch', 'extra'):
            with self.subTest(change=change), Fixture() as f:
                f.issue(request())
                setattr(f, change, 456 if change=='epoch' else True)
                with self.assertRaises(ValueError):
                    f.issue(request('step', 2, steps=3))
                self.assertIsInstance(f.fault, ValueError)
                self.assertEqual(f.calls.count('step'), 1)
                self.assertIn('interrupted', f.journal.getvalue())

    def test_frozen_drift_interrupts_without_sending_a_command(self):
        with Fixture() as f:
            f.issue(request())
            f.advance()
            f.wait(lambda: f.fault)
            self.assertIn('意外推进', str(f.fault))
            self.assertFalse(f.desk.snapshot(TOKEN))
            self.assertEqual(f.calls, ['resume','pause'])


class Safeguards(unittest.TestCase):
    def test_reject_wrong_scene_epoch_time_and_bad_duration(self):
        state = dict(FIRST, frozen=True, revision=2, source_ms=100)
        body = request('step', 2, 100, duration_ms=100)
        self.assertEqual(operation(body, TOKEN, state), 2)
        for change in (dict(run_id='2'*32), dict(ego='Ego_002'), dict(at_ms=50), dict(at_ms=150),
                       dict(action='pause'), dict(request_id='bad'), dict(at_ms=False)):
            with self.assertRaises(ValueError):
                operation(dict(body, **change), TOKEN, state)
        for value in ({'revision':1,'steps':1}, {'steps':True}, {'steps':0}, {'steps':101},
                      {'duration_ms':11}, {'duration_ms':0}, {'duration_ms':5001},
                      {'duration_ms':100,'steps':2}, {'steps':2,'extra':False}):
            with self.assertRaises(ValueError):
                operation(dict(body, payload={'revision':2, **value}), TOKEN, state)

    def test_forged_receipt_never_confirms(self):
        for mutation in ({'run_id':'2'*32}, {'request_id':'a'*32}, {'action':'resume'},
                         {'samples_ms':[50]}, {'source_ms':100}, {'status':'accepted'}):
            server, client = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            with server, client:
                desk = WorldDesk(client)
                send(server, dict(state=FIRST, reply=None))
                body = request()
                desk.submit(TOKEN, body)
                receive(server)
                reply = {**body, 'status':'applied', 'samples_ms':[], 'source_ms':0,
                         'reason':'test', **mutation}
                send(server, dict(state=dict(FIRST, revision=2, frozen=True), reply=reply))
                with self.assertRaises(ValueError):
                    desk.receipt(TOKEN, body)

    def test_world_operation_not_in_sdk_inbox_and_stale_navigation_expires(self):
        with TemporaryDirectory(prefix='p2-product-probe-') as folder:
            state = Path(folder)
            for d in ('in','out'):
                (state/'interactive'/d).mkdir(parents=True)
            (state/'freeze.json').write_text(json.dumps(dict(acceptance=False, interactive=True,
                versions=dict(planning=dict(frozen=False)), cases=[{}])))
            (state/'active.json').write_text(json.dumps(dict(token=TOKEN)))
            q = Commands(state,TOKEN)
            with self.assertRaises(ValueError):
                submit(state, request())
            nav = dict(request(), action='resume', payload={})
            with patch('time.monotonic_ns',return_value=10):
                submit(state, nav)
            self.assertEqual(q.take(50), [])
            self.assertEqual(receipt(state, nav['request_id'])['status'], 'rejected')
