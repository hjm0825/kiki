"""合成反例。无实机、数据库或锁定录制访问。"""
import unittest
from pathlib import Path
from unittest.mock import patch

import s03_context as s


def frame(t,seq):
    c=dict(sequence=seq,accepted=True,frame=1+t//50,throttle=.1,brake=0.,steer=0.,sdk_source_ms=0)
    return dict(ms=t,receipt=dict(ms=t,wire=t+10),control=c,
                x=1.,speed=.06,target_speed=0.,plan_ms=t,tracker='trajectory_stop')


def cmd():
    return dict(command=dict(stamp_ms=0,ms=50,wire=2,throttle=.1,brake=0.,steer=0.),
                tracker=dict(reason='tracking',target_speed=.2,ms=100))


class ContextTest(unittest.TestCase):
    def test_late_status_distinct_from_summary_and_command_reuse(self):
        data=dict(frames=[frame(50,7),frame(100,7)],requests={'7':cmd()})
        rows=s.match_commands(data,50,100)
        self.assertEqual(len(rows),2)
        self.assertEqual([r['status'] for r in rows],['tracking']*2)
        self.assertEqual(rows[0]['frame_status'],'trajectory_stop')
        self.assertEqual(rows[0]['status_ms'],100)
        self.assertEqual(rows[1]['status_target'],.2)
        self.assertEqual(rows[1]['target_speed'],0.)

    def test_do_not_assume_missing_status(self):
        data=dict(frames=[frame(50,7),frame(100,8)],requests={'7':cmd()})
        with self.assertRaisesRegex(ValueError,'回执缺失'):
            s.match_commands(data,50,100)
        data['frames'].pop()
        with self.assertRaisesRegex(ValueError,'缺帧'):
            s.match_commands(data,50,100)

    def test_wrong_applied_or_source(self):
        data=dict(frames=[frame(50,7)],requests={'7':cmd()})
        data['requests']['7']['command']['brake']=1.
        with self.assertRaisesRegex(ValueError,'执行量'):
            s.match_commands(data,50,50)
        data['requests']['7']=cmd()
        data['requests']['7']['command']['stamp_ms']=50
        with self.assertRaisesRegex(ValueError,'执行量'):
            s.match_commands(data,50,50)

    def test_refusal_does_not_inherit_previous_request(self):
        f=frame(50,0)
        f['control'].update(accepted=False,brake=1.,throttle=0.)
        row=s.match_commands(dict(frames=[f],requests={'7':cmd()}),50,50)[0]
        self.assertIsNone(row['status'])
        f['control']['brake']=0
        with self.assertRaisesRegex(ValueError,'保护'):
            s.match_commands(dict(frames=[f],requests={}),50,50)

    def test_hold_and_resume_not_confused(self):
        stops=[dict(low=500,confirmed=1500,resume=2000),dict(low=2050,confirmed=3050)]
        events=s.stop_evidence(stops,None,4000)
        self.assertEqual(events[-1]['low'],2050)
        with self.assertRaisesRegex(ValueError,'最终停车'):
            s.stop_evidence(stops[:1],None,4000)
        stops[1]['confirmed']=3000
        with self.assertRaisesRegex(ValueError,'时序'):
            s.stop_evidence(stops,None,4000)

    def test_unsafe_interval_and_missing_geometry(self):
        bounds={'boundary':{'lower_m':2.},'object_1':{'lower_m':7.}}
        scan=dict(minimum=bounds,violations={},unresolved=[],frames=3,intervals=2)
        self.assertFalse(s.sweep_check(scan,3)['alerts'])
        scan['unresolved']=[{'ms':50}]
        self.assertTrue(s.sweep_check(scan,3)['alerts'])
        scan['unresolved']=[]
        del bounds['object_1']
        self.assertTrue(s.sweep_check(scan,3)['alerts'])
        with self.assertRaisesRegex(ValueError,'全部帧'):
            s.sweep_check(scan,4)

    def test_reject_preliminary_snapshot_for_final_review(self):
        source='s-q11-abcdefgh'
        files={f'checkpoint-R1-{source}.json':dict(source=source,records=[],batch='q',
                                                   sha256={'S/runs/tad-sim/batches.sqlite':'ok'}),
               'narrow-review.json':dict(source='old',ledger='ok',snapshot='snapshot-R1-X'),
               f'lease-{source}.json':dict(source=source,records=s.digest([])),
               'selection.json':dict(batch='q')}
        with patch.object(s, 'read',side_effect=lambda f:files[f.name]):
            with self.assertRaisesRegex(ValueError,'同一关闭点'):
                s.collect(Path('representative'),source)
            files['narrow-review.json']['source']=source
            files['verification.json']=dict(source=source,ledger='stale',batch='q')
            with self.assertRaisesRegex(ValueError,'同版关闭凭证'):
                s.collect(Path('representative'),source)


if __name__=='__main__':
    unittest.main()
