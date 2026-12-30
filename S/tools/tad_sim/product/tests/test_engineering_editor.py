"""Editor invariants only. These tests never create or execute a P2 package."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from ego_config import EgoConfig, encode
from module_parameters import Parameters, number

from product.editor_binding import copy_request, copy_finish, reference, saved_scene, verified_profile
from product.engineering_release import CAPPED, DEFAULT, SPEED, VERSION
from product.engineering_store import EngineeringParameters
from product.service import Product


class EngineeringEditor(TestCase):
    def test_enum_and_read_only_values(self):
        # No binary, installation or attestation. Only the input validator is under test.
        entry = EngineeringParameters(dict(identity=dict(role='planning',version=VERSION),step_ms=50,
            vehicle=dict(wheelbase=1.0),plugins={'speed':{'id':DEFAULT},'path':{'id':'path'},
                                               'behavior':{'id':'behavior'}}))
        valid = dict(entry.values)
        valid[SPEED] = CAPPED
        self.assertEqual(entry.validate(valid)[SPEED], CAPPED)
        for patch in ({SPEED:'envelope.v2'},{SPEED:0},{'p2_product/step_ms':100},{'other/speed':DEFAULT}):
            with self.assertRaises(ValueError):
                entry.validate({**valid,**patch})

    def test_invalid_reference_and_legacy_alias_are_not_a_profile(self):
        for ref in ({},{'scene_id':True,'revision':1,'config_sha256':'a'*64},
                    {'scene_id':1,'revision':1,'config_sha256':'a'*64,'override':.6}):
            with self.assertRaises(ValueError):
                verified_profile(None, ref, {})
        with self.assertRaises(ValueError):
            verified_profile(None,dict(scene_id=1,revision=1,config_sha256='a'*64),dict(slot=2))
        with self.assertRaises(ValueError):
            reference(None,dict(scene_id=1,ego='Ego_002'))
        with self.assertRaisesRegex(ValueError,'独立 P2'):
            Product.__new__(Product).parameter_set(VERSION)

    def test_inheritance_semantics(self):
        # Pure contracts. A common name alone cannot establish equivalence.
        first = Parameters(dict(role='planning',version='old'))
        new = Parameters(dict(role='planning',version='next'))
        for model in (first,new):
            model.load('node',dict(distance=.5),'unit')
            model.rules['node/distance']=number('距离','m','前视',gt=0)
        settings={'node/distance':.6}
        self.assertEqual(new.inherit(first,settings,list(settings)), settings)
        for key,value in (('unit','km'),('meaning','后视'),('limits',{'ge':0})):
            old=new.rules['node/distance'][key]
            new.rules['node/distance'][key]=value
            with self.assertRaises(ValueError):
                new.inherit(first,settings,list(settings))
            new.rules['node/distance'][key]=old

    def test_variant_is_a_new_scene_and_checks_unchanged_sources(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in [1,2,3]:
                (root/f'{i}.sim').write_text('<simulation><mapfile>sample.xodr</mapfile><planner><egolist>'+
                    ''.join(f'<egoinfo><ego name="T100" group="Ego_00{k}"/><route id="{k}"/></egoinfo>'
                            for k in [1,2])+'</egolist></planner></simulation>')
            def lookup(scene):
                return str(scene),root/f'{scene}.sim',root
            def catalog(version):
                contract = Parameters(dict(version=version,role='control' if version.startswith('C') else 'planning',
                                       protocol_sha256='unit', interface='unit'))
                if version=='C1.0.0':
                    contract.load('c1_control',dict(lookahead_base=.5,lookahead_max=2.5),'unit')
                return contract
            db=EgoConfig(root/'private.sqlite',catalog,lookup,None)
            for k in (1,2):
                db.request(dict(action='create',scene_id=1,ego=f'Ego_00{k}',revision=0,defaults_revision=0,
                                request_id=f'create-{k}'))
            read=lambda scene,ego:db.request(dict(scene_id=scene,ego=f'Ego_00{ego}'))
            before=[read(1,i) for i in (1,2)]
            body=dict(scene_id=1,ego='Ego_001',revision=1,defaults_revision=0,
                      changes=dict(planning=dict(version='unit-change')))
            prepared=copy_request(db,body)
            with self.assertRaises(ValueError):
                copy_finish(db,prepared,1)
            copy_finish(db,prepared,2)
            self.assertEqual(encode([read(1,i) for i in (1,2)]),encode(before))
            self.assertEqual(read(2,1)['config']['selected']['planning'],'unit-change')
            self.assertEqual(read(2,2),before[1])
            with self.assertRaises(ValueError):
                copy_finish(db,prepared,2)
            db.request(dict(action='save',scene_id=1,ego='Ego_002',revision=1,defaults_revision=0,
                            changes={},request_id='other'))
            with self.assertRaises(ValueError):
                copy_finish(db,prepared,3)
            self.assertEqual([read(3,i)['revision'] for i in (1,2)],[0,0])
            self.assertEqual(len(saved_scene(db,1)['groups']),2)
