"""Q17 offline counterexamples. No imported executable or alteration of the module store."""
from copy import deepcopy
from pathlib import Path
import json
import os
import threading
from types import SimpleNamespace
from unittest import TestCase, skipUnless

from product.module_evidence import _bind, _witness, candidate, loaded
from product.service import Product
from release_store import FROZEN

S = Path(__file__).resolve().parents[4]
KEY = 'a'*32


class Package(TestCase):
    def test_scan_identity_and_replacement(self):
        saved = FROZEN['C1_Control']
        path = S/'packages/module-bundles/C1_Control.tadmod'
        if not path.exists():
            self.skipTest('本机未提供 C1 原包')
        reg = SimpleNamespace(lock=threading.Lock(), candidates={KEY:(path,saved['archive'],saved['registration'])})
        api = Product.__new__(Product)
        api.modules = reg
        api.historical = False
        def get():
            return api.get('/api/p2/module-candidate',{'token':[KEY]})
        self.assertEqual(get()['identity']['version'],'C1.0.0')
        reg.candidates[KEY] = (path,'0'*64,saved['registration'])
        with self.assertRaises(ValueError):
            get()
        reg.candidates[KEY] = (path,saved['archive'],FROZEN['P1_Planning']['registration'])
        with self.assertRaises(ValueError):
            get()
        reg.candidates.clear()
        with self.assertRaises(ValueError):
            get()

    def test_invalid_request_and_historical(self):
        api = Product.__new__(Product)
        api.historical = False
        for query in ({},{'run_id':[KEY,KEY]},{'run_id':['../x']},{'run_id':[KEY],'x':[]}):
            with self.assertRaises(ValueError):
                api.get('/api/p2/module-evidence',query)
        api.historical = True
        with self.assertRaises(ValueError):
            api.get('/api/p2/module-evidence',{'run_id':[KEY]})


@skipUnless(os.getenv('P2_MODULE_FIXTURE'), '需要显式指定一份已封存实录')
class Loading(TestCase):
    @classmethod
    def setUpClass(cls):
        from product.service import catalog_for
        cls.base,_ = catalog_for(Path(os.environ['P2_MODULE_FIXTURE']))
        cls.ident = next(iter(cls.base.dispatched().values()))
        cls.run_record = cls.base.get(cls.ident)
        cls.result = loaded(cls.base, cls.ident)
        folder = cls.base.state/'sessions'/cls.ident
        source, = (folder/'data/scenario/scene').glob('*.t100.json')
        cls.inputs = json.loads(source.read_bytes())
        cls.members = cls.result['members']
        cls.resets = {k:json.loads((folder/(k+'-reset.json')).read_bytes()) for k in cls.members}

    def test_reset_substitution(self):
        originals = (self.run_record.manifest,self.base.freeze['versions'],self.inputs,self.members,self.resets)
        self.assertEqual(_bind(*originals),self.result['proof']['input_digest'])
        for index,role,field,value in ((3,'planning','token',KEY),(4,'control','pid',0),
                                       (4,'planning','registration','P1_Planning'),(4,'control','manifest_digest','')):
            bad = deepcopy(originals)
            bad[index][role][field] = value
            with self.assertRaises(ValueError):
                _bind(*bad)
        bad = deepcopy(originals)
        bad[2]['binding']['ego'] = 'Ego_002'
        with self.assertRaises(ValueError):
            _bind(*bad)

    def test_frame_substitution(self):
        frame = self.run_record.at(0)['frame']
        args = (0,self.ident,self.members,self.result['proof']['service'])
        self.assertEqual(_witness(frame,*args),self.result['witnesses'][0])
        for field,value in [('controller_pid',0),('request_seq',20),('service','/'),('tracker_executed',1)]:
            altered = deepcopy(frame)
            altered['p2']['control']['diagnostics'][field] = value
            with self.assertRaises(ValueError):
                _witness(altered,*args)
        altered = deepcopy(frame)
        altered['p2']['control']['diagnostics']['controller']['effective_parameters']['lookahead_base'] = .6
        with self.assertRaises(ValueError):
            _witness(altered,*args)
