"""基于同一关闭点小型位置凭证构造反例，不改原件。"""
from pathlib import Path
import unittest
import trigger_context as a

R=Path('openspec/changes/adapt-s-for-p1-baseline/representative').resolve()
E=R.parent/'evidence/formal'
CLOSE='s-q11-ja4qo03i'


def pair(n):
    return (a.read(E/f'position-{n}.json'),
            a.read(R.parents[3]/'S/runs'/CLOSE/'verified'/f'replay-{n}.json'))


class Boundaries(unittest.TestCase):
    def test_static_extent_and_tracker(self):
        for group,key,limit in ((256,'max_left_m',1.51),(625,'max_x_m',170.01)):
            doc,replay=pair(group)
            s=next(v for g in a.read(R/'s01-s02-rechecks.json')['groups'] for v in g['positions']
                   if v['slot']==group)
            r=doc['result']
            self.assertGreater(a.static(group,r,s,replay)['remaining_m'],0)
            with self.assertRaisesRegex(ValueError,'触发截面'):
                a.static(group,r,dict(s,**{key:limit}),replay)
            r['review']['samples'][str(r['review']['frames']['planner_stop'])]['accepted']=False
            with self.assertRaisesRegex(ValueError,'停车状态'):
                a.static(group,r,s,replay)

    def test_initial_distance_cannot_replace_dispatch_gap(self):
        doc,v=pair(2833)
        r=doc['result']
        self.assertGreater(a.traffic(2833,r,v,{})['minimum_gap_m'],15)
        r['review']['details']['interaction']['stats']['gap']['minimum']=15.
        with self.assertRaisesRegex(ValueError,'交互统计'):
            a.traffic(2833,r,v,{})

    def test_shift_without_trigger_rejected(self):
        doc,v=pair(2742)
        r=doc['result']
        r['review']['details']['interaction']['first_shift']=4050
        with self.assertRaisesRegex(ValueError,'横移'):
            a.traffic(2740,r,v,{})

    def test_no_false_stop_requires_actual_stop_segments(self):
        doc,v=pair(2833)
        r=doc['result']
        r['review']['checks']['no_false_stop']=True
        with self.assertRaisesRegex(ValueError,'停车检查'):
            a.traffic(2833,r,v,{})

    def test_rejected_sweep_never_substitutes_for_longitudinal_evidence(self):
        doc,v=pair(2740)
        s=a.read(E/'safety-2740.json')
        x=a.stopped(doc,s,v)
        self.assertGreater(x['object_sweep_lower_m'],15)
        self.assertIsNone(x['minimum_gap_m'])
        self.assertIsNone(x['trigger'])
        s['rejected_in_motion_ms'].pop()
        with self.assertRaisesRegex(ValueError,'运动中拒控'):
            a.stopped(doc,s,v)

    def test_bad_retest_origin(self):
        doc,v=pair(4210)
        r=doc['result']
        r['review']['details']['ancestry'][0]['slot']=4193
        with self.assertRaisesRegex(ValueError,'复测来源'):
            a.traffic(2833,r,v,{})


if __name__=='__main__':
    unittest.main()
