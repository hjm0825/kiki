"""Ordinary native Save As. Use private XML and SQLite, with no runnable modules."""
from contextlib import closing
from pathlib import Path
import sqlite3
from xml.etree import ElementTree as ET
import yaml
from ego_geometry import expected
from product.editor_geometry import verify_geometry, mirror, finish_single_mirror
from product.editor_egos import groups
from tempfile import TemporaryDirectory
from threading import RLock
from unittest import TestCase

from P2.adapters.simulation.scenarios import S
from editor_scenes import EditorScenes
from ego_config import EgoConfig, encode, scene_key
from product.engineering_release import digest
from product.service import Product

A, B = 'Ego_001', 'Ego_002'


class OrdinaryCopy(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.index = self.root/'sys/scenario/simu_scene.sqlite'
        self.index.parent.mkdir(parents=True)
        self.folder = self.root/'data/scenario/scene'
        self.folder.mkdir(parents=True)
        with closing(sqlite3.connect(self.index)) as db, db:
            db.execute('CREATE TABLE scenes(id INTEGER PRIMARY KEY,name TEXT,path TEXT,type TEXT)')
        self.service = s = Product.__new__(Product)
        s.vehicle = S/'vehicle/t100.yaml'
        s.lock, s.geometry_saves, s.module_copies = RLock(), {}, {}
        s.historical = False
        s.scenes = EditorScenes(self.root, self.root/'archive')
        s.egos = EgoConfig(self.root/'parameters.sqlite',None,s.scenes._row,None)
        self.target = expected(yaml.safe_load(s.vehicle.read_text()))
        self.catalog = self.folder.parent/'Catalogs/Vehicles/default.xosc'
        self.catalog.parent.mkdir(parents=True)
        root = ET.fromstring('<root><Vehicle name="T100"><BoundingBox/></Vehicle></root>')
        for tag, k in [('Center','boundingBoxCenter'),('Dimensions','dimensions')]:
            ET.SubElement(root.find('Vehicle/BoundingBox'),tag,
                          {key:str(val) for key,val in self.target[k].items()})
        ET.ElementTree(root).write(self.catalog)
        self.source = self.scene(1,'source')
        # Opaque saved rows exercise preservation of exact float types without loading plugins.
        self.original = {A:dict(lookahead=.6,selected={},versions={}),
                         B:dict(lookahead=.7,selected={},versions={},observation=dict(front_m=25.0))}
        self.put(1,A,4,self.original[A])
        self.put(1,B,7,self.original[B])

    def scene(self, num, name, groups=(A,B), road='road.xodr'):
        path = self.folder/(name+'.sim')
        path.write_text('<simulation><mapfile>'+road+'</mapfile><planner><egolist>'+''.join(
            f'<egoinfo><ego name="T100" group="{group}"/><route id="{group[-1]}"/></egoinfo>'
            for group in groups)+'</egolist></planner></simulation>')
        with closing(sqlite3.connect(self.index)) as db, db:
            db.execute('INSERT INTO scenes VALUES (?,?,?,?)',(num,name,str(path),'sim'))
        return path

    def put(self, scene, ego, revision, config):
        with self.service.egos.transaction() as db:
            db.execute('INSERT INTO configs VALUES (?,?,?)',(scene_key(scene,ego),revision,encode(config)))

    def rows(self):
        with self.service.egos.transaction() as db:
            return db.execute('SELECT k,rev,value FROM configs ORDER BY k').fetchall()

    def request(self, **kwargs):
        return self.service.browse('/api/scenes/geometry',kwargs)

    def begin(self):
        reply = self.request(action='begin',id=-1,name='copy',copy_from=1)
        self.assertEqual(reply['copy_groups'],[A,B])
        return reply['ticket']


    def native_copy(self):
        path = self.scene(2,'copy')
        doc = ET.parse(path)
        planner = doc.find('planner')
        ET.SubElement(planner,'ego',name='T100')
        ET.SubElement(planner,'route',id='1')
        center = {k:str(v) for k,v in self.target['boundingBoxCenter'].items()}
        for info in planner.findall('egolist/egoinfo'):
            ET.SubElement(info,'boundingBoxCenter',center)
            ET.SubElement(info,'dimensions',height=center['x'],length=center['y'],width=center['z'])
        doc.write(path)
        return path

    def test_native_alias_and_both_center_as_size_repaired_only_on_fresh_copy(self):
        source = self.source.read_bytes()
        ticket = self.begin()
        path = self.native_copy()
        before = path.read_bytes()
        reply = self.request(action='finish',id=2,ticket=ticket)
        self.assertEqual(reply['corrected_groups'],[A,B])
        self.assertNotEqual(path.read_bytes(),before)
        self.assertEqual(verify_geometry(ET.parse(path),self.target),[])
        self.assertEqual(self.source.read_bytes(),source)
        self.assertEqual(self.request(action='begin',id=-1,name='third',copy_from=2)['copy_groups'],[A,B])

    def test_ambiguous_or_wrong_alias_rejected(self):
        path = self.native_copy()
        for bad in (b'<route id="2" start="9" />', b'<route id="3" />', b'<route id="1" /><route id="1" />',b''):
            raw = path.read_bytes().replace(b'</egolist><ego name="T100" /><route id="1" />',
                                           b'</egolist><ego name="T100" />'+bad)
            self.assertNotEqual(raw,path.read_bytes())
            doc = ET.fromstring(raw)
            with self.assertRaises(ValueError):
                mirror(doc,groups(doc))
        doc = ET.parse(path)
        doc.find('planner/ego').set('group',B)
        with self.assertRaises(ValueError):
            mirror(doc,groups(doc))
        doc = ET.parse(path)
        doc.find('planner/egolist/egoinfo[2]/route').set('id','1')
        with self.assertRaises(ValueError):
            mirror(doc,groups(doc))
        doc = ET.parse(path)
        doc.find('planner/egolist').remove(doc.find('planner/egolist/egoinfo[2]'))
        with self.assertRaises(ValueError):
            mirror(doc,groups(doc))

    def test_unrecognized_second_geometry_cannot_alter_first_or_config(self):
        before, ticket = self.rows(), self.begin()
        path = self.native_copy()
        doc = ET.parse(path)
        doc.find('planner/egolist/egoinfo[2]/dimensions').set('width','1.9')
        doc.write(path)
        raw = path.read_bytes()
        with self.assertRaisesRegex(ValueError,'车型不一致'):
            self.request(action='finish',id=2,ticket=ticket)
        self.assertEqual(self.rows(),before)
        self.assertEqual(path.read_bytes(),raw)

    def test_wrong_catalog_refused(self):
        before, ticket = self.rows(), self.begin()
        path = self.native_copy()
        raw = path.read_bytes()
        catalog = ET.parse(self.catalog)
        catalog.find('Vehicle/BoundingBox/Dimensions').set('length','4')
        catalog.write(self.catalog)
        with self.assertRaisesRegex(ValueError,'车型目录'):
            self.request(action='finish',id=2,ticket=ticket)
        self.assertEqual(self.rows(),before)
        self.assertEqual(path.read_bytes(),raw)

    def test_other_geometry_keeps_all_groups_even_if_reordered(self):
        source, rows = self.source.read_bytes(), self.rows()
        ticket = self.begin()
        self.scene(2,'copy',(B,A))
        reply = self.request(action='finish',id=2,ticket=ticket)
        self.assertEqual(reply['status'],'other')
        self.assertNotIn('version_copy',reply)
        self.assertEqual(reply['group_copy'],dict(scene_id=2,source_id=1,ego=None,
                         configurations={k:digest(v) for k,v in self.original.items()}))
        expected = rows+[(scene_key(2,k),1,encode(v)) for k,v in self.original.items()]
        self.assertEqual(self.rows(),expected)
        self.assertEqual(self.source.read_bytes(),source)
        with self.assertRaises(ValueError):
            self.request(action='finish',id=2,ticket=ticket)
        self.assertEqual(self.rows(),expected)

    def test_no_source_migration_or_implicit_defaults(self):
        self.scene(3,'partial')
        self.put(3,B,5,self.original[B])
        before = self.rows()
        reply = self.request(action='begin',id=-1,name='copy',copy_from=3)
        self.assertEqual(reply['copy_groups'],[B])
        self.scene(4,'copy')
        self.request(action='finish',id=4,ticket=reply['ticket'])
        self.assertEqual(self.rows(),before+[(scene_key(4,B),1,encode(self.original[B]))])

    def test_changed_secondary_rolls_back_first(self):
        ticket = self.begin()
        self.scene(2,'copy')
        with self.service.egos.transaction() as db:
            db.execute('UPDATE configs SET rev=rev+1 WHERE k=?',(scene_key(1,B),))
        before = self.rows()
        with self.assertRaisesRegex(ValueError,'来源配置'):
            self.request(action='finish',id=2,ticket=ticket)
        self.assertEqual(self.rows(),before)

    def test_existing_secondary_is_never_overwritten(self):
        ticket = self.begin()
        self.scene(2,'copy')
        self.put(2,B,1,dict(lookahead=.9))
        before = self.rows()
        with self.assertRaisesRegex(ValueError,'已有配置'):
            self.request(action='finish',id=2,ticket=ticket)
        self.assertEqual(self.rows(),before)

    def test_foreign_source_or_different_groups(self):
        before = self.rows()
        for data in [dict(id=1,name='source',copy_from=1),dict(id=-1,name='source',copy_from=1),
                     dict(id=-1,name='copy',copy_from=True),dict(id=-1,name='copy',copy_from=1,module_copy={})]:
            with self.assertRaises(ValueError):
                self.request(action='begin',**data)
        ticket = self.begin()
        self.scene(2,'copy',(A,'Ego_003'))
        with self.assertRaisesRegex(ValueError,'主车编号'):
            self.request(action='finish',id=2,ticket=ticket)
        self.assertEqual(self.rows(),before)

    def test_source_bytes_changed_at_finish(self):
        ticket = self.begin()
        self.scene(2,'copy')
        self.source.write_bytes(self.source.read_bytes()+b'\n')
        before = self.rows()
        with self.assertRaisesRegex(ValueError,'原场景已变化'):
            self.request(action='finish',id=2,ticket=ticket)
        self.assertEqual(self.rows(),before)

    def test_original_single_vehicle_stays_on_native_path(self):
        self.scene(3,'single',(A,))
        self.put(3,A,2,self.original[A])
        before = self.rows()
        for data in [dict(id=-1,name='single-copy',copy_from=3),dict(id=1,name='source'),
                     dict(id=-1,name='blank')]:
            self.assertEqual(set(self.request(action='begin',**data)),{'ticket'})
        self.assertEqual(self.rows(),before)

    def test_initial_save_validation_is_local_and_submission_stays_enforced(self):
        from product.launch import replace
        from product.module_overlay import save_as_patches
        ((target, patch),) = save_as_patches()
        submit = 'try{await this.$refs.form.validate()}catch{return}await this.saveAs(this.form)'
        actual = replace(target+submit,target,patch)
        self.assertIn('Array.isArray(err?.name)',actual)
        self.assertTrue(actual.endswith(submit))
        for data in (submit,target+target):
            with self.assertRaises(RuntimeError):
                replace(data,target,patch)

    def single_copy(self, *, bad=False):
        from hashlib import sha256
        ticket = self.request(action='begin',name='single',id=-1)['ticket']
        path = self.scene(3,'single',(A,))
        tree = ET.parse(path)
        info = tree.find('planner/egolist/egoinfo')
        info.find('ego').set('type','car')
        for tag, attrs in self.target.items():
            ET.SubElement(info,tag,{key:str(val) for key,val in attrs.items()})
        planner = tree.find('planner')
        ET.SubElement(planner,'ego',name='T100',type='car')
        ET.SubElement(planner,'route',id='2' if bad else '1')
        tree.write(path)
        return path, ticket, sha256(path.read_bytes()).hexdigest()

    def test_single_native_copy_requires_full_route_before_mirroring(self):
        from hashlib import sha256
        path, ticket, original = self.single_copy()
        self.assertEqual(self.request(id=3)['revision'],original)
        self.assertIsNone(ET.parse(path).find('planner/ego').get('group'))
        with self.assertRaises(ValueError):
            finish_single_mirror(self.service.scenes,3,'0'*64)
        after = self.request(action='finish',id=3,ticket=ticket)
        self.assertEqual(after['revision'],sha256(path.read_bytes()).hexdigest())
        self.assertNotEqual(after['revision'],original)
        self.assertEqual(ET.parse(path).find('planner/ego').get('group'),A)
        self.assertEqual(groups(ET.parse(path)),{A:'1'})
        with self.assertRaises(ValueError):
            self.request(action='finish',id=3,ticket=ticket)

    def test_single_copy_never_fills_conflicting_route(self):
        from hashlib import sha256
        path, ticket, original = self.single_copy(bad=True)
        with self.assertRaisesRegex(ValueError,'路线'):
            self.request(action='finish',id=3,ticket=ticket)
        self.assertEqual(sha256(path.read_bytes()).hexdigest(),original)

    def test_single_existing_scene_is_not_rewritten_to_match(self):
        from hashlib import sha256
        path, _, original = self.single_copy()
        ticket = self.request(action='begin',id=3,name='single')['ticket']
        after = self.request(action='finish',id=3,ticket=ticket)
        self.assertEqual(after['revision'],original)
        self.assertEqual(sha256(path.read_bytes()).hexdigest(),original)
