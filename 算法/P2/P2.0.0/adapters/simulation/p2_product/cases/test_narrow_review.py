"""Synthetic pose and LD fixtures exercise the archived evidence boundary, never issue S runs."""
from base64 import b64decode,b64encode
from copy import deepcopy
import json
import unittest
import zlib

from formal import digest
from formal_narrow import ORIGIN
from p2_product.plant import State,World
from p2_product.runtime import brake
from p2_product.scenarios import context
from p2_product.scene_io import ObservationMapper
from p2_product.test_verdict_traffic import frame,audit,reasons
from . import Trigger,compile_case
from .traffic import Traffic

X,Y=ORIGIN


def sequence(slot,poses,*,plant=False):
    """Persist JSON as S does, detaching every source and receiver copy for tamper tests."""
    c=compile_case(slot)
    ctx=context('b'*32,c,'a'*64)
    w=World(c,c['positions']['start']['pose'],ctx['task'],ctx['epoch'])
    mapper=ObservationMapper()
    frames=[]
    for index,(station,speed) in enumerate(poses):
        ms=index*50
        state=State(X+station,Y,0.,speed)
        kwargs=dict(dispatch_ms=0,channels={'perception':w.sensor.apply})
        f=frame(c,ms,state.x,state.y)
        if plant:
            w.state=state
            measured,sample=w.step(ms,brake('fixture'),[],**kwargs)
            f.update(measured)
        else:
            packet=w.trigger.step(ms,state,**kwargs)
            sample,log=w.sensor.step(ms,state,packet['entities'])
            f.update(world=packet,objects=packet['entities'],observation=log,speed=speed)
        raw=w.observe(ctx,sample,ms)
        mapped=mapper.map(c,ms,raw,f,f['world'],sample=sample)
        f.update(task_start_ms=0,traffic_changes=[],sensor_input=raw)
        f['p2'].update(context=ctx,case_id=c['case_id'])
        f['p2']['input'].update(observations=mapped)
        f['p2']['decision']['permission']['move']=speed>.05
        frames.append(json.loads(json.dumps(f)))
    return c,frames,w.trigger.report()


def wall(slot):
    n=compile_case(slot)['condition']['params']['drop_frames']
    return sequence(slot,[(10.,0.),(49.99,0.)]+[(50.,0.)]*(n+2),plant=True)


class ReadbackTest(unittest.TestCase):
    def test_wall_sample_window_and_unverified_prediction(self):
        for slot,frames in ((1750,1),(1777,20)):
            with self.subTest(slot=slot):
                c,rows,report=wall(slot)
                self.assertEqual([len(x['observation'].get('s03_samples',[])) for x in rows],
                                 [0,0,2]+[1]*frames+[0])
                result=audit(c,rows,report)
                proof=result['events']['s03_readback']
                self.assertEqual(proof['verified_frames'],len(rows),reasons(result))
                self.assertEqual(proof['wall_samples'],frames+2)
                self.assertEqual(result['events']['reacquired_ms'],100+50*frames)
                self.assertIn('单侧墙体漏检未取得规划端预测序列的独立实收证据',reasons(result))
                self.assertFalse(any('复核失败' in s for s in reasons(result)))
        c,rows,report=wall(1762)
        self.assertFalse(any('s03_samples' in f['observation'] for f in rows))
        self.assertNotIn('s03_readback',audit(c,rows,report)['events'])

    def test_truncated_appended_or_forged_archives_are_not_usable(self):
        c,original,report=wall(1750)
        changes=[
            lambda r:r.update(source='other'),lambda r:r.update(valid=False),
            lambda r:r.update(sample_ms=50),lambda r:r.update(epoch=2),
            lambda r:r.update(target_id=0),lambda r:r.update(raw_sha256='0'*64),
            lambda r:r.update(payload='invalid!'),
            lambda r:r.update(payload=b64encode(b64decode(r['payload'])[:-1]).decode()),
            lambda r:r.update(payload=b64encode(b64decode(r['payload'])+b'garbage').decode()),
            lambda r:r.update(payload=b64encode(zlib.compress(b'x'*400000)).decode()),
        ]
        for i,change in enumerate(changes):
            with self.subTest(change=i):
                rows=deepcopy(original)
                change(rows[2]['observation']['s03_samples'][1])
                result=audit(c,rows,report)
                self.assertTrue(any(f['kind']=='缺证' and '原件复核失败' in f['reason']
                                    for f in result['findings']),reasons(result))
        for change in (lambda f:f['observation'].pop('s03_samples'),
                       lambda f:f['observation']['capture'].update(missed=[]),
                       lambda f:f['world']['results'].clear(),
                       lambda f:f['sensor_input']['objects'][0].update(width=1.),
                       lambda f:f['p2']['input']['observations']['objects'].clear()):
            rows=deepcopy(original)
            change(rows[2])
            result=audit(c,rows,report)
            self.assertTrue(any('原件复核失败' in s for s in reasons(result)))

    def test_clearance_requires_uninterrupted_confirmation_and_wait(self):
        poses=[(10.,0.),(49.99,.2)]+[(50.,.05)]*120+[(50.,-.050001)]+[(50.,-.05)]*121+[(50.01,.1)]
        c,rows,report=sequence(1783,poses)
        result=audit(c,rows,report)
        proof=result['events']['s03_readback']
        self.assertEqual(proof['verified_frames'],len(rows),reasons(result))
        self.assertEqual([s['excess_ms'] for s in proof['discarded_holds']],[6100])
        self.assertEqual((proof['confirmed_ms'],proof['clear_ms']),(7150,12150))
        self.assertTrue(result['recovered'],reasons(result))
        self.assertNotIn('实测停稳后清障时间不符',reasons(result))
        broken=rows[:100]+rows[101:]
        self.assertIn('时序或实测速度不能复核',reasons(audit(c,broken,report)))
        # A release at the previous deadline must not be validated by the old stop.
        rows[122]['objects'].pop()
        result=audit(c,rows,report)
        self.assertIn('实测停稳后清障时间不符',reasons(result))
        self.assertTrue(any('原件复核失败' in s for s in reasons(result)))

    def test_creeping_before_placement_gives_no_credit_towards_confirmation(self):
        poses=[(10.,0.),(49.94,.3)]+[(49.95+i*.0025,.05) for i in range(20)]
        poses+=[(50.,.05)]*121+[(50.01,.1)]
        c,rows,report=sequence(1783,poses)
        result=audit(c,rows,report)
        events=result['events']
        self.assertEqual(events['stops'][0]['low'],100)
        self.assertEqual(events['block_placed_ms'],1100)
        self.assertEqual(events['block_stops'][0]['confirmed'],2100)
        self.assertEqual(events['clear_ms'],7100)
        self.assertTrue(result['recovered'],reasons(result))
        self.assertNotIn('实测停稳后清障时间不符',reasons(result))

    def test_oncoming_and_pedestrian_require_recorded_actor_transitions(self):
        for slot,approach in ((1507,57.),(1606,39.)):
            with self.subTest(slot=slot):
                c,rows,report=sequence(slot,[(10.,0.),(approach,.3),(approach,.2)])
                proof=audit(c,rows,report)['events']['s03_readback']
                self.assertEqual(proof['first_motion_ms'],100)
                rows[2]['world']['entities'][-1]['x']+=.02
                rows[2]['objects']=deepcopy(rows[2]['world']['entities'])
                self.assertTrue(any('原件复核失败' in s for s in reasons(audit(c,rows,report))))

    def test_no_forklift_surrogate_including_direct_actor_constructor(self):
        from p2_product.scenarios import SPEC
        slots=[*range(2917,2977,3),3037,3040,3043,3052,3061,3118,3124,3130]
        for slot in slots:
            with self.subTest(slot=slot):
                c=compile_case(slot)
                self.assertFalse(c['supported'])
                self.assertEqual(c['layer'],'核心' if slot in (3040,3052,3118) else '扩展')
                self.assertIn('叉车',c['reasons'][0])
                with self.assertRaisesRegex(ValueError,'叉车'):Trigger(c,'c'*32,1,SPEC['envelope_m'])
                if c['program'].get('p2_world'):
                    self.assertEqual(c['cid'],digest(c['condition']))
                    with self.assertRaisesRegex(ValueError,'叉车'):Traffic(c)


if __name__=='__main__':
    unittest.main()
