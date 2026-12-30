"""Offline S-origin protocol tests. Use socketpairs only, no SDK, ROS, or drives."""
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
import socket
import unittest

from adapters.control.frozen import CORE_SHA, T100_SHA, YAML_SHA
from release_store import FROZEN, identity
from . import deployment, edited, editor_channel as wire, editor_origin as proof
from .scenarios import vehicle

BATCH = 'p2-product-probe-unit'
REQUEST = '1'*32


def fixture():
    sim = (b'<simulation><planner><egolist><egoinfo><ego group="Ego_001" name="T100"/>'
           b'<route id="7"/></egoinfo></egolist></planner></simulation>')
    frozen = identity(FROZEN['C1_Control']['registration'])
    params = dict(lookahead_base=.6, lookahead_time=.8, lookahead_max=2.5,
                  speed_kp=.55, speed_ki=.25, throttle_limit=.15, steer_rate=1.)
    sources, interfaces = {'unit.cpp':'a'*64}, {'unit.msg':'b'*64}
    planner = dict(candidate=True, role='planning', registration='P2Product_Planning',
                   interface='p2-simulation-v3', version='P2.0.0', frozen=False,
                   build_sha256='c'*64, source_sha256=edited.digest(sources))
    selected = deployment.selection(planner,frozen)
    installed = dict(planner,legacy=False,engineering=True,launch_package='adapters/simulation/p2_product',
                     launch_file='run_sdk.sh',parameter_sha256=selected['planner']['parameters_sha256'],
                     protocol_sha256=edited.digest(interfaces))
    plugins = {k:dict(api=v[0],id=v[1]) for k,v in deployment.PLUGINS.items()}
    meta = dict(schema=1,kind='p2-simulation-engineering',identity=installed,control=frozen,
                adapter='C1Product_Control',sources=sources,interfaces=interfaces,plugins=plugins,
                commands=[['cmake','-S','unit'],['cmake','--build','unit']],
                logs={'configure.log':'d'*64,'compile.log':'e'*64},step_ms=50,vehicle=vehicle())
    pv = {'p2_product/'+k:v['id'] for k,v in plugins.items()}
    pv.update({'p2_product/vehicle.'+k:v for k,v in vehicle().items()})
    pv['p2_product/step_ms'] = 50
    cv = {'c1_control/'+k:v for k,v in dict(params,use_sim_time=True).items()}
    config = dict(selected=dict(planning='P2.0.0',control='C1.0.0'),
                  versions={'P2.0.0':dict(identity=installed,values=pv),
                            'C1.0.0':dict(identity=frozen,values=cv)})
    ref = dict(scene_id=7,revision=3,config_sha256=edited.digest(config))
    original = dict(record=dict(metadata=meta,package_sha256='d'*64),
                    ref=ref,config=config,scene_b64=b64encode(sim).decode('ascii'))
    profile = dict(schema=1,slot=1,ego='Ego_001',speed='envelope.v1',parameters=params,
                   source_scene_sha256=hashlib.sha256(sim).hexdigest(),bundle_id='e'*64,
                   planner_sha256=planner['build_sha256'],sources_sha256=planner['source_sha256'],
                   interfaces_sha256=installed['protocol_sha256'],control_sha256=frozen['build_sha256'],
                   parameter_sha256=frozen['parameter_sha256'],case_sha256='f'*64,**ref)
    case = dict(layer='新增',rep=1,slot=1,bundle_id=profile['bundle_id'],module_profile=profile,
                supplement=edited.shape(profile))
    case.update(case_sha256=edited.digest(case))
    control = dict(frozen,tracker_core_sha256=CORE_SHA,control_yaml_sha256=YAML_SHA,
                   vehicle_yaml_sha256=T100_SHA,effective_parameters=params,
                   engineering_edit=dict(profile_sha256=edited.digest(profile),
                                         parameters_sha256=edited.digest(params)))
    versions = dict(planning=planner,control=control,sources=sources,
                    deployment=deployment.selection(planner,control),
                    interfaces_sha256=edited.digest(interfaces))
    # Mirror serialization: separate received bytes from trusted caller objects.
    return json.loads(proof.encoded([case,versions,original]))


class EditorOrigin(unittest.TestCase):
    def setUp(self):
        self.case, self.versions, self.source = fixture()
        self.ask = proof.challenge(BATCH,'2'*32,self.case['module_profile'],self.case['case_sha256'])
        self.original = dict(self.source, challenge=self.ask, request_id=REQUEST)

    def test_handoff_and_world_socket_reuse(self):
        # Multi-packet transfer, then restore the existing world connection state.
        self.source['record']['metadata']['commands'][0].append('a'*50000)
        desk,runner = socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
        with desk,runner,ThreadPoolExecutor(max_workers=1) as pool:
            desk.setblocking(False)
            pending = pool.submit(wire.grant,desk,BATCH,self.case,REQUEST,self.source,timeout=2.)
            origin,receipt = wire.acquire(runner,BATCH,self.case,self.versions,timeout=2.)
            self.assertEqual(pending.result(timeout=2.),receipt)
            self.assertEqual(receipt['origin_sha256'],edited.digest(origin))
            self.assertFalse(desk.getblocking())
            self.assertTrue(runner.getblocking())
            desk.send(b'world')
            self.assertEqual(runner.recv(100),b'world')
            with self.assertRaises(ValueError):
                wire.acquire(runner,BATCH,self.case,self.versions,timeout=.02)

    def test_archive_rejects_unbound_legacy_missing_or_cross_run(self):
        result = proof.validate(self.original,self.ask,self.case,self.versions)
        freeze = dict(acceptance=False,interactive=True,cases=[self.case],versions=self.versions,
                      supplement=self.case['supplement'],module_origin=self.original)
        manifest = dict(request_id='2'*32,condition=self.case,module_receipt=result,
                        deployment=self.versions['deployment'])
        read = lambda f=freeze,name=BATCH,token='2'*32,m=manifest: proof.verify(f,name,token,m)
        self.assertEqual(read(),result)
        for patch in [dict(acceptance=True),dict(interactive=False),dict(cases=[self.case,self.case])]:
            with self.assertRaises(ValueError):
                read(dict(freeze,**patch))
        with self.assertRaisesRegex(ValueError,'仅可回放'):
            read({k:v for k,v in freeze.items() if k!='module_origin'})
        with self.assertRaises(ValueError):
            read(name=BATCH+'x')
        with self.assertRaises(ValueError):
            read(token='4'*32,m=dict(manifest,request_id='4'*32))
        with self.assertRaises(ValueError):
            read(m=dict(manifest,module_receipt=dict(result,request_id='3'*32)))

    def test_sdk_reset_cannot_omit_a_grant_added_to_the_archive(self):
        receipt = proof.validate(self.original,self.ask,self.case,self.versions)
        ident = self.ask['run_id']
        inputs = dict(request_id=ident, step_ms=50, scheme_id=1, record=True, recording='locked',
                      binding=dict(ego='Ego_001'), p2_context=dict(task=ident), snapshot={},
                      version=self.versions['planning'], control=self.versions['control'],
                      deployment=self.versions['deployment'], loaded_inputs={'roads.xodr':'c'*64},
                      condition=self.case, module_receipt=receipt)
        manifest = dict(deepcopy(inputs), run_id=ident, status='complete')
        proof.verify_reset(manifest, inputs)
        for key in ('module_receipt','deployment','condition','request_id','binding','version',
                    'scheme_id','loaded_inputs','p2_context','record','recording','control','snapshot','step_ms'):
            with self.subTest(omitted=key), self.assertRaisesRegex(ValueError,'Reset'):
                proof.verify_reset(manifest,{k:v for k,v in inputs.items() if k != key})
        for patch in (dict(module_receipt=dict(receipt,request_id='a'*32)),
                      dict(module_receipt=dict(receipt,run_id='b'*32)),
                      dict(deployment=dict(inputs['deployment'],speed='envelope.capped.v1')),
                      dict(condition=dict(self.case,slot=True)), dict(record=1), dict(step_ms=50.0)):
            with self.subTest(changed=next(iter(patch))), self.assertRaisesRegex(ValueError,'Reset'):
                proof.verify_reset(manifest,dict(inputs,**patch))
        with self.assertRaisesRegex(ValueError,'Reset'):
            proof.verify_reset(dict(manifest,run_id='f'*32),inputs)

    def test_originals_not_self_reported(self):
        for change in (
            lambda o:o.update(scene_b64=b64encode(b'<simulation/>').decode('ascii')),
            lambda o:o['ref'].update(revision=4),
            lambda o:o['config']['versions']['C1.0.0']['values'].update({'c1_control/lookahead_base':.5}),
            lambda o:o['record']['metadata']['identity'].update(registration='P2_Planning'),
            lambda o:o['record']['metadata']['sources'].update({'unit.cpp':'f'*64}),
            lambda o:o['record']['metadata']['interfaces'].clear(),
            lambda o:o['challenge'].update(run_id='4'*32),
        ):
            bad = deepcopy(self.original)
            change(bad)
            with self.assertRaises(ValueError):
                proof.validate(bad,self.ask,self.case,self.versions)
        mixed = deepcopy(self.versions)
        mixed['deployment']['speed']='envelope.capped.v1'
        with self.assertRaises(ValueError):
            proof.validate(self.original,self.ask,self.case,mixed)

    def test_oversized_closed_or_repeated_reply_cannot_commit(self):
        for mode in ('oversize','close','double','wrong'):
            with self.subTest(mode=mode):
                desk,runner = socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
                with desk,runner,ThreadPoolExecutor(max_workers=1) as pool:
                    pending = pool.submit(wire.acquire,runner,BATCH,self.case,self.versions,timeout=1.)
                    desk.settimeout(1.)
                    ask = json.loads(desk.recv(4096))
                    origin = dict(self.original,challenge=ask)
                    if mode == 'close':
                        desk.close()
                    elif mode == 'oversize':
                        desk.send(proof.encoded(dict(length=proof.MAX_SOURCE+1,sha256='a'*64)))
                    else:
                        data = proof.encoded(origin)
                        head = proof.encoded(dict(length=len(data),sha256=edited.digest(origin)))
                        desk.send(head)
                        desk.send(data)
                        if mode == 'double':
                            desk.send(head)
                        else:
                            self.assertIn('checked',json.loads(desk.recv(4096)))
                            desk.send(proof.encoded(dict(commit='a'*64)))
                    with self.assertRaises(ValueError):
                        pending.result(timeout=2.)
