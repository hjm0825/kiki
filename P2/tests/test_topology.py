"""在仓库根目录运行 S/venv/bin/python -B P2/tests/test_topology.py。只在内存核对地图。"""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'S/maps')]

from business_map import parse
from pilot_yard import generate
from site_map import files
from P2.adapters.simulation.topology import disconnected


class FullTopologyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        model = generate()
        manifest, content = files(model)
        cls.site = SimpleNamespace(bundle=SimpleNamespace(identity=manifest['bundle_id']),
                                   source=model, manifest=manifest, audit=parse(content['audit.json']))

    def test_isolated_inbound_road(self):
        proof = disconnected(self.site, 'static', 'ordinary_in')
        self.assertEqual(json.loads(json.dumps(proof, allow_nan=False)), proof)
        self.assertFalse(proof['reachable'])
        self.assertEqual((proof['node_count'], proof['edge_count'], proof['reachable_count']),
                         (118, 128, 104))
        self.assertEqual(proof['goal_predecessors'], [])
        self.assertNotIn(proof['goal_entry'], proof['reachable_nodes'])
        self.assertIn(self.site.source.references['pilot_straight']['start'], proof['reachable_nodes'])
        self.assertEqual(self.site.source.references['ordinary_in']['points'],
                         [[345.,20.,0.], [345.,70.,0.]])

    def test_connected_roads_cannot_be_declared_unreachable(self):
        for goal in ('north', 'pilot_straight', 'east_in'):
            with self.subTest(goal=goal), self.assertRaisesRegex(ValueError, '存在有向通路'):
                disconnected(self.site, 'static', goal)

    def test_identity_missing_road_and_same_edge(self):
        for source, goal in [('static', 'static'), ('unknown', 'ordinary_in'), ('static', 'unknown')]:
            with self.subTest(source=source, goal=goal), self.assertRaises(ValueError):
                disconnected(self.site, source, goal)
        with self.assertRaises(ValueError):
            disconnected(None, 'static', 'ordinary_in')

    def test_cropped_or_changed_map_fails_closed(self):
        for damage in (lambda s: s.source.references.pop('pilot_leave'),
                       lambda s: s.source.references['ordinary_in'].update(direction=115),
                       lambda s: s.audit['mapping'].pop('static'),
                       lambda s: s.manifest.update(source_id='wrong')):
            site = deepcopy(self.site)
            damage(site)
            with self.assertRaises(ValueError):
                disconnected(site, 'static', 'ordinary_in')


if __name__ == '__main__':
    unittest.main()
