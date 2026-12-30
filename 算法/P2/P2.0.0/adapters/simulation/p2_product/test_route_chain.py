"""Change the source, actual hold and target independently of the final route."""
from copy import deepcopy
import unittest

from . import test_evidence_mutations as fixtures
from .route_chain import active, trace


class RouteHistory(unittest.TestCase):
    def setUp(self):
        handover = fixtures.RouteEvidence()
        handover.setUp()
        self.old = handover.old
        self.new = dict(self.old, route=2)
        self.frames = [fixtures.frame(t) for t in range(0,400,50)]
        self.frames += [handover.before, handover.current, fixtures.frame(500, self.new, 4)]
        for f in self.frames:
            f['p2']['case_id'] = 'one'
            if f['sim_ms'] >= 450:
                f['p2']['gp'] = dict(ok=True, edges=['road'], route_rev=2)
        self.manifest = dict(p2_context=self.old, condition=dict(handover.case, case_id='one'),
                             frame_count=len(self.frames), last_ms=500)
        goal = self.manifest['condition']['graph']['nodes'][0]['pose']
        goal.update(y=0., yaw=0.)
        p = handover.current['p2']
        h = dict(context=self.new,instance='unit',source='gp',stamp_ms=400,
                 expires_ms=1000,sequence=2,version=1)
        samples = [dict(edge='road',pose=dict(goal,x=x),s=x) for x in (0.,15.,30.)]
        self.route = dict(header=h,edges=['road'],goal=deepcopy(goal),samples=samples)
        p['decision']['route'] = self.route
        summary = dict(distance_m=30., duration_s=20.)
        p['decision']['summary'].update(summary)
        candidate = handover.before['p2']['decision']['product']['reroute']['candidate']
        candidate.update(summary, edges=['road'])

    def test_seek_switches_only_at_commit(self):
        c = trace(iter(self.frames), self.manifest)
        self.assertEqual(len(c),1)
        self.assertEqual(c[0]['ms'],450)
        self.assertEqual(active(c,self.new,450),self.route)
        self.assertIsNone(active(c,self.old,400))
        self.assertEqual(active(c,self.new,500),self.route)
        with self.assertRaises(ValueError):
            active(c,self.old,500)

    def test_reject_missing_or_spliced_frames(self):
        for i in range(len(self.frames)):
            with self.subTest(i=i), self.assertRaises(ValueError):
                trace(self.frames[:i]+self.frames[i+1:], self.manifest)
        for k,v in [('frame_count',12), ('last_ms',550)]:
            with self.assertRaises(ValueError):
                trace(self.frames, dict(self.manifest,**{k:v}))

    def test_unproved_changes_never_replay(self):
        for i in range(19):
            fs = deepcopy(self.frames)
            p = fs[9]['p2']
            r = p['decision']['route']
            if i == 0: fs[3]['p2']['case_id'] = 'other'
            if i == 1: fs[8]['speed'] = .01
            if i == 2: p['control']['brake'] = .1
            if i == 3: p['input']['receipt']['accepted'] = False
            if i == 4: p['input']['scene']['reroute']['ticket']['digest'] = 'other'
            if i == 5: p['decision']['summary']['distance_m'] -= 1.
            if i == 6: r['header']['stamp_ms'] = 450
            if i == 7: r['header']['expires_ms'] = 450
            if i == 8: r['header']['source'] = 'ld'
            if i == 9: r['header']['sequence'] = True
            if i == 10: r['samples'][1]['s'] = 30.
            if i == 11: r['samples'][1]['pose']['x'] = float('inf')
            if i == 12: r['samples'][1]['edge'] = 'other'
            if i == 13: r['samples'][-1]['pose']['x'] -= 1.
            if i == 14: fs[10]['p2']['gp']['route_rev'] = 1
            if i == 15: fs[10]['p2']['gp']['edges'] = ['other']
            if i == 16: fs[10]['p2']['decision']['permission']['context'] = self.old
            if i == 17: p['decision']['product']['reroute']['ack']['status'] = 'refused'
            if i == 18: fs[10]['p2']['gp']['route_rev'] = 2.
            with self.subTest(i=i), self.assertRaises(ValueError):
                trace(fs, self.manifest)
