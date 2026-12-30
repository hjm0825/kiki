"""Exercise S package scan/import and two ego configurations only in an isolated test profile."""
from contextlib import closing
from pathlib import Path
from shutil import copyfile
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from ego_config import EgoConfig, encode
from module_registry import ModuleRegistry
from product.service import Product
from release_store import FROZEN, digest_file

S = Path(__file__).resolve().parents[4]
PACKAGES = S/'packages/module-bundles'
NAMES = ('P1_Planning','C1_Control')
BASE = 'c1_control/lookahead_base'


@skipUnless(all((PACKAGES/(name+'.tadmod')).is_file() for name in NAMES), '本机缺少冻结原包')
class PrivateEditor(TestCase):
    def test_restore_missing_package_preserves_both_egos(self):
        with TemporaryDirectory(prefix='p2-private-ego-test-') as folder:
            self.exercise(Path(folder))

    def exercise(self, private):
        service = Product.__new__(Product)
        service.vehicle = S/'vehicle/t100.yaml'
        service.modules = reg = ModuleRegistry(S,private)
        service.historical = False
        scene_path = private/'test.sim'
        scene_path.write_text('<simulation><planner><egolist>' + ''.join(
            f'<egoinfo><ego name="T100" group="{ego}"/><route id="{route}"/></egoinfo>'
            for route, ego in enumerate(('Ego_001','Ego_002'))) + '</egolist></planner></simulation>')
        def lookup(scene_id):
            self.assertEqual(scene_id,41)
            return 'test', scene_path, private
        service.egos = EgoConfig(private/'ego-config.sqlite',service.parameter_set,lookup,None)
        # S registration schema only. No desktop process, coordinator or dispatch endpoint.
        reg.database.parent.mkdir(parents=True)
        with closing(sqlite3.connect(reg.database)) as db, db:
            db.executescript("""
                CREATE TABLE module_scheme(id INTEGER PRIMARY KEY,name TEXT UNIQUE,modules TEXT,active INTEGER,category TEXT);
                CREATE TABLE module_config(name TEXT PRIMARY KEY,exec_period INTEGER,response_time INTEGER,init_args TEXT,
                    auto_launch INTEGER,dep_paths TEXT,so_path TEXT,bin_path TEXT,bin_args TEXT,cmd_timeout INTEGER,
                    step_timeout INTEGER,category INTEGER,shadow_id INTEGER);
                CREATE TABLE multiego_scheme(name TEXT PRIMARY KEY,scheme_id INTEGER,type INTEGER);
            """)
        imports = private/'packages'
        imports.mkdir()
        for name in NAMES:
            archive = PACKAGES/(name+'.tadmod')
            self.assertEqual(digest_file(archive),FROZEN[name]['archive'])
            copyfile(archive,imports/archive.name)

        def scan():
            data = service.browse('/api/modules/scan',dict(directory=str(imports)))
            return {entry['name']:entry['token'] for entry in data['packages']}

        def install(name,key):
            receipt = service.get('/api/p2/module-candidate',dict(token=[key]))
            self.assertEqual(receipt['identity']['version'],FROZEN[name]['display'])
            self.assertEqual(receipt['sha256'],FROZEN[name]['archive'])
            response = service.browse('/api/modules/import',dict(token=key))
            self.assertEqual(response['module'],FROZEN[name]['registration'])

        def scene(ego,**changes):
            return service.browse('/api/v2/scenes',dict(scene_id=41,ego=ego,**changes))

        keys = scan()
        self.assertEqual(set(keys),set(NAMES))
        for name in NAMES:
            install(name,keys[name])
        defaults = service.module_config(dict(action='list'))
        a,b = 'Ego_001','Ego_002'
        for ego in (a,b):
            scene(ego,action='create',revision=0,defaults_revision=0,request_id='add'+ego)
        with self.assertRaisesRegex(ValueError,'未登记'):
            scene('Ego_003',action='create',revision=0,defaults_revision=0,request_id='unknown')
        other = scene(b)
        first = scene(a)
        self.assertEqual(first,other)
        settings = lambda reply:reply['config']['versions']['C1.0.0']['values']
        self.assertEqual(settings(other)[BASE],.5)
        changed = scene(b,action='save',revision=1,defaults_revision=0,request_id='change',
                        changes=dict(control=dict(version='C1.0.0',values={BASE:.6})))
        self.assertEqual(settings(changed)[BASE],.6)
        self.assertEqual(changed['config']['versions']['P1.0.0'],first['config']['versions']['P1.0.0'])
        self.assertEqual(scene(a),first)
        with self.assertRaises(ValueError):
            scene(b,action='save',revision=1,defaults_revision=0,request_id='stale',changes={})
        with self.assertRaises(ValueError):
            scene(b,action='preview',revision=2,defaults_revision=0,
                  changes=dict(control=dict(version='P1.0.0')))
        # Move the *temporary installation* out of this isolated store. Never touch a source package.
        (reg.store/'C1_Control').rename(private/'offline-control')
        for ego, old in ((a,first),(b,changed)):
            missing = scene(ego)
            self.assertEqual(missing['config'],old['config'])
            self.assertEqual(set(missing['blockers']),{'control'})
        with self.assertRaises(ValueError):
            scene(a,action='batch',revision=1,defaults_revision=0,changes={})
        fresh = scan()
        with self.assertRaises(ValueError):
            service.get('/api/p2/module-candidate',dict(token=[keys['C1_Control']]))
        install('C1_Control',fresh['C1_Control'])
        self.assertEqual(scene(a),first)
        self.assertEqual(scene(b),changed)
        restore=dict(observation=dict(from_model_default=True),control=dict(version='C1.0.0',reset=True))
        draft=scene(b,action='preview',revision=2,defaults_revision=0,changes=restore)
        self.assertEqual(encode(draft['config']),encode(other['config']))
        self.assertEqual(encode(scene(b)),encode(changed))
        with self.assertRaisesRegex(ValueError,'默认配置已变化'):
            scene(b,action='preview',revision=2,defaults_revision=1,changes=restore)
        with self.assertRaisesRegex(ValueError,'同时修改'):
            scene(b,action='preview',revision=2,defaults_revision=0,
                  changes=dict(observation=dict(from_model_default=True,front_m=3)))
        restored=scene(b,action='save',revision=2,defaults_revision=0,request_id='restore',changes=restore)
        self.assertEqual(encode(restored['config']),encode(other['config']))
        self.assertEqual(encode(scene(b)),encode(restored))
        self.assertEqual(encode(scene(a)),encode(first))
        self.assertEqual(service.module_config(dict(action='list')),defaults)
        self.assertEqual(len(reg.list_schemes()),1)
        self.assertEqual(reg.selected(),{})
