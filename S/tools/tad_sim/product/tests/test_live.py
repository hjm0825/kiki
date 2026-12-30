"""Negative controls for the engineering desk. Never start a simulation here."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
from unittest import TestCase
from unittest.mock import Mock

from product.live import (Build, LiveCatalog, check_parameters, matching, started_state)
from product.service import Product
from product.channels import operator_mark


def operation(action, req='c', run='a', ms=850):
    return dict(action=action, request_id=req*32, run_id=run*32, ego='Ego_001', at_ms=ms, payload={})


def initial(action='check', req='d', **extra):
    body = operation(action, req, ms=0)
    body.update(run_id=None, payload=dict(slot=1, rep=1, record=True, config=dict(
        vehicle='T100', planning='P2.0.0', controller='C1.0.0', recording='locked')))
    body['payload'].update(extra)
    return body


def desk():
    result = LiveCatalog.__new__(LiveCatalog)
    result.lock = threading.Lock()
    result.activity = threading.Condition()
    result.runtime = Mock()
    result.bindings = {}
    result.pending = {}
    result.issued = set()
    result.actions = ('check', 'start', 'pause', 'resume', 'cancel')
    result.closed = False
    result.monitor = result.checked = result.current_id = None
    return result


class Engineering(TestCase):
    def test_command_has_only_one_slot_and_no_external_source(self):
        with TemporaryDirectory() as folder:
            obj = Build.resolve(Path(folder), Path(folder))
            args = obj.command(1)
            self.assertIn('p2_product.runner', args)
            self.assertIn('--interactive', args)
            self.assertNotIn('--acceptance', args)
            self.assertEqual(args[-2:], ['--slots','1'])
            for value in (0, 4027, 1.5, True, '1 --acceptance'):
                with self.assertRaises(ValueError):
                    obj.command(value)
            with self.assertRaises(ValueError):
                Build.resolve(Path('.'), obj.folder)

    def test_untrusted_state(self):
        for x in ('', 'STATE /tmp', 'STATE ../probe', 'STATE /', 'STATE /missing/p2-product-probe-local'):
            with self.assertRaises(ValueError):
                started_state(x)

    def test_manual_goal_or_unsupported_version_rejected(self):
        self.assertEqual(check_parameters(initial())['slot']['slot'], 1)
        for changes in ({'planning':'P1'}, {'controller':'other'}, {'vehicle':'V1'},
                        {'recording':'auto'}, {'config_file':'./fake'}):
            body = initial()
            body['payload']['config'].update(changes)
            with self.assertRaises(ValueError):
                check_parameters(body)
        for body in (dict(initial(),ego='Ego_002'),initial(goal=dict(x=1,y=2,yaw=0)),
                     initial(record=False),initial(rep=3)):
            with self.assertRaises(ValueError):
                check_parameters(body)

    def test_module_selection_is_a_saved_revision_not_inline_values(self):
        ref=dict(scene_id=21,revision=2,config_sha256='f'*64)
        body=initial()
        body['payload']['config']['module_profile']=ref
        self.assertEqual(check_parameters(body)['editor_ref'],ref)
        for bad in (None,{},dict(ref,revision=True),dict(ref,scene_id=0),dict(ref,config_sha256='g'*64),
                    dict(ref,parameters={'lookahead_base':.6})):
            body=initial()
            body['payload']['config']['module_profile']=bad
            with self.assertRaises(ValueError):
                check_parameters(body)
        for payload in ({'slot':2,'rep':2},{'goal':dict(x=1.,y=2.,yaw=0.)}):
            body=initial(**payload)
            body['payload']['config']['module_profile']=ref
            with self.assertRaises(ValueError):
                check_parameters(body)

    def test_start_requires_same_proof_only_once(self):
        owner = desk()
        owner._start = Mock()
        owner._verify = Mock(side_effect=[{'build':'A'},{'build':'B'},{'build':'A'}])
        self.assertTrue(owner.command(initial())['ready'])
        self.assertEqual(owner.command(initial('start','e'))['status'], 'rejected')
        self.assertEqual(owner.command(initial('start','f'))['status'], 'rejected')
        with self.assertRaises(ValueError):
            owner.command(initial('start','f'))
        owner._start.assert_not_called()

    def test_preflight_and_unresolved_start_do_not_trigger_another_launch(self):
        owner = desk()
        owner.preflight = True
        with self.assertRaises(ValueError):
            owner._start(initial('start'), {})
        owner.monitor = SimpleNamespace(is_alive=lambda: True)
        self.assertEqual(owner.command(initial('start'))['status'], 'rejected')
        owner.actions = ('check',)
        with self.assertRaises(ValueError):
            owner.command(initial('start','e'))

    def test_reject_unbound_drive(self):
        owner = desk()
        for cmd in (operation('pause'), operation('resume','d'), operation('cancel','f'), operation('step')):
            with self.assertRaises(ValueError):
                owner.command(cmd)
        owner.runtime.submit.assert_not_called()

    def test_reply_channel_only_reads_this_run_and_request(self):
        owner = desk()
        body = operation('pause')
        rid, key = body['run_id'], body['request_id']
        owner.bindings[rid] = SimpleNamespace(state='state')
        owner.pending[key] = ('state', body)
        for ids in (('b'*32,key), (rid,'a'*32), (rid,'../../'), (None,key)):
            with self.assertRaises(ValueError):
                owner.receipt(*ids)
        owner.runtime.receipt.assert_not_called()
        owner.runtime.receipt.return_value = None
        self.assertIsNone(owner.receipt(rid, key))
        owner.runtime.receipt.assert_called_once_with('state',key)
        owner.runtime.submit.assert_not_called()

    def test_receipt_clock_and_identity(self):
        body = operation('pause')
        answer = dict(request_id=body['request_id'], run_id=body['run_id'], action='pause',
                      status='accepted', reason='waiting', source_ms=900)
        self.assertEqual(matching(body, answer),answer)
        for changed in ({'source_ms':901}, {'source_ms':800}, {'status':'true'},
                        {'action':'resume'}, {'run_id':'b'*32}, {'request_id':'d'*32}):
            with self.assertRaises(ValueError):
                matching(body, dict(answer,**changed))

    def test_operator_events_require_bound_run_time_and_request(self):
        receipt = dict(request_id='3'*32, run_id='a'*32, action='pause', status='accepted',
                       source_ms=350, reason='waiting')
        event = dict(action='operator_reply',sim_ms=350,params=receipt)
        mark = operator_mark(event,'a'*32)
        self.assertIn('暂停导航 · 已受理', mark['action'])
        self.assertEqual(event['action'],'operator_reply')
        for changed in ({'request_id':None}, {'run_id':'b'*32}, {'status':'ok'}, {'source_ms':400},
                        {'status':None}, {'action':'freeze'}, {'reason':''}):
            result = operator_mark(dict(event,params=dict(receipt,**changed)), 'a'*32)
            self.assertIn('待核', result['action'])

    def test_live_action_source_validates_latest_record_without_rendering_a_map(self):
        with TemporaryDirectory() as base:
            fs = Product.__new__(Product)
            fs.catalog = desk()
            fs.catalog.state = Path(base)
            fs.historical = False
            ident = 'a'*32
            active = fs.catalog.state/'active.json'
            active.write_text('{"token":"'+ident+'"}')
            run = Mock(status='recording', run_id=ident,
                       manifest=dict(snapshot=dict(p2_product=dict(case_id='x',ego='Ego_001'))))
            fs.recorded_run = Mock(return_value=run)
            fs.packet = Mock(side_effect=AssertionError('不得在调度时复绘地图'))
            context = dict(ego='Ego_001',task=ident)
            frame = dict(sim_ms=100, p2=dict(case_id='x',context=context))
            run.at.return_value = dict(sample_ms=100.0,frame=frame)
            view = fs.live_product(for_action=True)
            self.assertEqual(view['run']['run_id'],ident)
            self.assertIs(type(view['packet']['sample_ms']), int)
            run.at.assert_called_once_with(None)
            for changed in ({'ego':'Ego_002'}, {'task':'b'*32}):
                frame['p2']['context'] = dict(context,**changed)
                with self.assertRaises(ValueError):
                    fs.live_product(for_action=True)
            frame['p2']['context'] = context
            run.at.return_value['sample_ms'] = 50
            with self.assertRaises(ValueError):
                fs.live_product(for_action=True)
            def switched(_):
                active.write_text('{}')
                return dict(sample_ms=100,frame=frame)
            run.at.side_effect = switched
            self.assertIsNone(fs.live_product(for_action=True)['run'])

    def test_readonly_receipt_endpoint(self):
        fs = Product.__new__(Product)
        fs.catalog = desk()
        fs.actions = SimpleNamespace(supported=[])
        fs.historical = False
        query = dict(request_id=['a'*32], run_id=['b'*32])
        with self.assertRaises(ValueError):
            fs.get('/api/p2/receipt',query)
        fs.historical = True
        fs.actions.supported = ['start']
        with self.assertRaises(ValueError):
            fs.get('/api/p2/receipt',query)
        fs.catalog.runtime.receipt.assert_not_called()
