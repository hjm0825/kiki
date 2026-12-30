"""Check the editor fixture and identity guards without starting an S process."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree as ET

import yaml

from P2.adapters.simulation.scenarios import S
from product import viewer
from product.dual_scene import build, NAME, ROUTES, SECOND
from product.editor_egos import groups, require_saved
from product.inspect_dual_modules import BASE, CTRL, changed
from product.service import Product


EXAMPLES = S/'tools/tad_sim/desktop/scenes'


class DualEditorTests(TestCase):
    def setUp(self):
        files = build(EXAMPLES,yaml.safe_load((S/'vehicle/t100.yaml').read_text()))
        self.doc = ET.fromstring(files[NAME+'.sim'])
        self.traffic = ET.fromstring(files[self.doc.findtext('traffic')])

    def test_distinct_t100s(self):
        self.assertEqual(groups(self.doc),ROUTES)
        anchors = set()
        for item in self.doc.findall('planner/egolist/egoinfo'):
            route = item.find('route')
            self.assertEqual(route.attrib,self.traffic.find(f"routes/route[@id='{route.get('id')}']").attrib)
            self.assertEqual(item.find('InputPath').get('points'),route.get('start')+';'+route.get('end'))
            self.assertEqual(item.findtext('start_v'),'0')
            self.assertGreater(float(item.find('dimensions').get('length')),2.)
            anchors.add(route.get('start'))
        self.assertEqual(len(anchors),2)
        self.assertFalse(self.traffic.findall('vehicles/vehicle'))
        self.assertFalse(self.traffic.findall('scene_event/event'))

    def test_ambiguous_or_wrong_group(self):
        for alter in (lambda info:info.find('ego').set('group','Ego_001'),
                      lambda info:info.find('ego').set('name','other'),
                      lambda info:info.find('ego').set('group','Ego_02'),
                      lambda info:info.remove(info.find('route')),
                      lambda info:info.append(deepcopy(info.find('ego')))):
            copy = deepcopy(self.doc)
            alter(copy.findall('planner/egolist/egoinfo')[1])
            with self.assertRaises(ValueError):
                groups(copy)

    def test_missing_secondary_cannot_be_created_by_request(self):
        def lookup(i):
            self.assertEqual(i,41)
            return '横车穿行',EXAMPLES/'横车穿行.sim',EXAMPLES
        require_saved(lookup,41,'Ego_001')
        service = Product.__new__(Product)
        service.egos = SimpleNamespace(lookup=lookup)
        for action in ('read','create','copy','save','preview','restore','migrate'):
            with self.assertRaisesRegex(ValueError,'未登记'):
                service.scene_config(dict(scene_id=41,ego=SECOND,action=action))

    def test_no_archive_no_interactive_no_slot(self):
        argv = ['product.viewer','--inside','unused','--verify','dual-modules','--xvfb','unused']
        with patch.object(viewer,'open_window') as start:
            for bad in (['archive'],['--interactive'],['--index-slot','1'],['--exercise-slot','1']):
                with patch('sys.argv',argv+bad), self.assertRaises(ValueError):
                    viewer.main()
            start.assert_not_called()

    def test_oversized_change_is_rejected(self):
        before = dict(revision=1,config=dict(versions={CTRL:dict(values={BASE:.5})},selected={}))
        after = deepcopy(before)
        after['revision'] = 2
        after['config']['versions'][CTRL]['values'][BASE] = .6
        changed(before,after,.6)
        for patch in (dict(revision=1),dict(revision=3),dict(other=True)):
            with self.assertRaises(ValueError):
                changed(before,dict(after,**patch),.6)
        after['config']['selected']['control'] = CTRL
        with self.assertRaises(ValueError):
            changed(before,after,.6)
