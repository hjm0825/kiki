"""Negative validator cases only. No package, clock, DDS or process is started."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from module_binding import digest
from product import frozen_receipt
from product.frozen_load import claim, load, validate
from product.frozen_receipt import NAMES, VERSIONS, compare, exclusive, private
from release_store import FROZEN, identity


class FrozenLoad(TestCase):
    def test_request_never_accepts_launch_or_unsaved_arguments(self):
        body = dict(request_id='a'*32,scene_id=7,ego='Ego_001',revision=2)
        validate(body)
        for bad in (dict(revision=True),dict(revision=0),dict(revision='2'),dict(ego='Ego_002'),
                    dict(scene_id=True),dict(scene_id=-7),dict(request_id='../bad'),dict(argv=[]),
                    dict(map_file='/tmp/other'),dict(parameters={}),dict(token='b'*32)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate(dict(body,**bad))

    def test_duplicate_or_passive_request_rejected(self):
        requests = set()
        claim(requests,'a'*32)
        with self.assertRaisesRegex(ValueError,'重复'):
            claim(requests,'a'*32)
        with self.assertRaisesRegex(ValueError,'未开放'):
            load(object(),dict(request_id='a'*32,scene_id=7,ego='Ego_001',revision=2))

    def test_wrong_profile_or_busy_window_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with self.assertRaises(ValueError):
                private(root)
            marker, other = root/'lock', root/'other'
            with patch.object(frozen_receipt,'LOCK',marker), marker.open('xb') as owner, \
                    marker.open('rb') as second, other.open('xb') as wrong:
                exclusive(owner.fileno())
                exclusive(owner.fileno())
                with self.assertRaises(ValueError):
                    exclusive(wrong.fileno())
                with self.assertRaisesRegex(ValueError,'单实例'):
                    exclusive(second.fileno())

    def test_readback_accepts_no_substitution(self):
        # Deliberately incomplete counterexamples. They cannot certify an installation.
        ref = dict(scene_id=7,ego='Ego_001',revision=2)
        binding = dict(ref)
        cfg = dict(selected=dict(VERSIONS),versions={})
        for role,name in NAMES.items():
            values = ({'route_planner_node/route_planner.d_line':1.25} if role=='planning' else
                      {'c1_control/lookahead_base':.6})
            entry = dict(identity=identity(FROZEN[name]['registration']),values=values)
            binding[role] = entry
            cfg['versions'][VERSIONS[role]] = deepcopy(entry)
        ref['config_sha256'] = digest(cfg)
        request = dict(reference=ref,config=cfg,binding=binding,token='1'*32,epoch=12,
                       map_file='map',log_root='log')
        report = dict(token=request['token'],epoch=12,sdk_ms=None,differences={},parameters={})
        for key,value in [('token','2'*32),('epoch',13),('epoch',12.),('sdk_ms',0),('differences',{'a':{}})]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError,'时钟'):
                compare(request,dict(report,**{key:value}))
        for key,value in [('revision',1),('scene_id',8),('ego','Ego_002')]:
            altered = deepcopy(request)
            altered['binding'][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError,'原场景'):
                compare(altered,report)
        for role in NAMES:
            changed = deepcopy(request)
            changed['binding'][role]['identity']['build_sha256'] = '0'*64
            with self.subTest(role=role), self.assertRaisesRegex(ValueError,'原包身份'):
                compare(changed,report)
        changed = deepcopy(request)
        changed['binding']['control']['values']['c1_control/lookahead_base'] = .5
        with self.assertRaisesRegex(ValueError,'保存值'):
            compare(changed,report)
        with self.assertRaisesRegex(ValueError,'六节点'):
            compare(request,report)

    def test_no_unmeasured_files_in_frozen_prefix(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            prefix = root/'install'
            prefix.mkdir()
            for name in ('import.json','package.json'):
                (root/name).touch()
            (prefix/'tracker.py').touch()
            frozen_receipt.check_payload(root)
            for name in ('preloaded.pyc','preloaded.pyo','__pycache__','link'):
                item = prefix/name
                if name=='__pycache__':
                    item.mkdir()
                elif name=='link':
                    item.symlink_to(prefix/'tracker.py')
                else:
                    item.touch()
                with self.subTest(name=name), self.assertRaisesRegex(ValueError,'载荷'):
                    frozen_receipt.check_payload(root)
                item.rmdir() if item.is_dir() else item.unlink()

    def test_process_requires_actual_entry_and_exact_message_libraries(self):
        with TemporaryDirectory() as tmp:
            prefix=Path(tmp).resolve()
            plan=str(prefix/'lib'/frozen_receipt.ENTRIES['planning'][0])
            check=frozen_receipt.check_process
            check('planning',prefix,dict(entry=plan,executable=plan,argv=[plan]))
            with self.assertRaisesRegex(ValueError,'规划程序'):
                check('planning',prefix,dict(entry=plan,executable=plan,argv=['elsewhere',plan]))
            tracker=prefix/'lib/c1_control/tracker'
            tracker.parent.mkdir(parents=True)
            tracker.write_text('#!/usr/bin/python3\nfrom c1_control.tracker_node import main\n')
            python='/usr/bin/python3'
            libs=[str(prefix/'lib'/('lib'+n+'__rosidl_typesupport_c.so')) for n in
                  ('carla_sim_msgs','ld_control_feedback_msgs','module_diagnostics')]
            row=dict(entry=str(tracker),argv=[python,str(tracker)],executable=str(Path(python).resolve()),
                     libraries=libs)
            check('control',prefix,row)
            for bad in (dict(argv=[python,'another.py',str(tracker)]),dict(executable='python'),
                        dict(libraries=libs[:1]),dict(libraries=libs+['/elsewhere/'+Path(libs[0]).name])):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    check('control',prefix,dict(row,**bad))
