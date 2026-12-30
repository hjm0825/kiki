"""运行 S/venv/bin/python -B -m unittest P2.tests.assessment.test_comparison。只读，只用内存反例和封存索引。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from P2.tests.assessment import comparison as cp

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/'S'), str(ROOT/'S/maps'), str(ROOT/'S/tools/tad_sim')]


def trace(ms, values):
    rows = [dict(ms=ms+i*50, acceleration=v, speed=1., yaw_rate=.2, steer=1., clearance=10.-i,
                 collision=False) for i,v in enumerate(values)]
    return dict(visible_ms=ms, rows=rows, stopped_05_ms=None)


class ComparisonTest(unittest.TestCase):
    def test_only_original_repetitions(self):
        base, other = cp._inventory(ROOT)
        self.assertEqual([base[k,i][0]['slot'] for k in ('M04','M05') for i in (1,2,3)],
                         [1,2,3,250,251,252])
        self.assertEqual([item['slot'] for item in other],
                         [16,17,18,103,104,105,*range(4027,4036)])
        self.assertEqual(base['M04',3][0]['platform'], '证据不足')
        self.assertEqual(base['M04',1][0]['algorithm'], '失败')
        self.assertEqual(base['M04',1][0]['run_id'], '924adeea053a48efb679539e257553fe')
        self.assertTrue(base['M05',3][0]['triggered'])

    def test_missing_repeat_and_duplicate_do_not_carry_a_result(self):
        row = dict(case_id='M04',repeat=1,run_id='x',complete=True,
                   functional=dict(triggered=True,verdict='失败',reason='未到达'))
        result = cp.compare(ROOT,[row,dict(row),dict(row,repeat=3),dict(row,case_id='M06')])
        self.assertEqual(result['summary']['eligible'],0)
        self.assertEqual(result['summary']['p1_matched'],21)
        self.assertEqual(result['pairs'][0]['reason'],'P2 重复行')
        self.assertEqual(result['pairs'][1]['status'],'未执行')
        self.assertIn('禁止',result['pairs'][2]['reason'])
        self.assertEqual(result['pairs'][2]['p2']['verdict'],'失败')
        self.assertEqual(result['unmatched_cases'],['M06'])
        self.assertEqual(json.loads(json.dumps(result,allow_nan=False)),result)

    def test_modified_inventory_fails_closed(self):
        with patch.object(Path,'read_bytes',return_value=b'{}'):
            result = cp.compare(ROOT,[])
        self.assertEqual(result['status'],'缺证')
        self.assertEqual(result['pairs'],[])
        self.assertIn('摘要',result['reason'])

    def test_same_length_after_different_real_receipt_times(self):
        a = trace(19000,[0.,1.,2.,99.])
        b = trace(12000,[0.,.5,1.])
        a['rows'][-1].update(collision=True,clearance=0.)
        w,m = cp._common(a,b,'M04',True)
        self.assertEqual((w['duration_ms'],w['samples']), (100,3))
        self.assertEqual(m['accel']['p1']['ms'],19100)
        self.assertEqual(m['accel']['p2']['ms'],12100)
        self.assertEqual(m['accel']['delta'],-1.)
        self.assertEqual(m['jerk']['delta'],-10.)
        self.assertEqual(m['jerk']['unit'],'m/s³')
        self.assertEqual(m['collision']['p1']['value'],0)
        self.assertEqual(m['clearance']['p1']['value'],8.)
        self.assertNotIn('visible_to_stopped_05',m)
        self.assertFalse({'planning.max','duration','completion','detour','response'}.intersection(m))

    def test_missing_weather_withholds_deltas_but_keeps_raw_values(self):
        a,b = trace(0,[1.,1.]),trace(50,[2.,.5])
        a['stopped_05_ms'] = 6050
        b['stopped_05_ms'] = 3050
        _,metrics = cp._common(a,b,'M05',False)
        self.assertTrue(all(item['delta'] is None for item in metrics.values()))
        self.assertEqual(metrics['accel']['p2']['value'],2.)
        self.assertEqual(metrics['visible_to_stopped_05']['p1']['value'],6050)
        self.assertEqual(metrics['visible_to_stopped_05']['p2']['value'],3000)

    def test_parking_duration_requires_both_events_and_keeps_threshold(self):
        a,b = trace(19300,[1.,1.]),trace(12800,[2.,.5])
        a['stopped_05_ms'] = 25600
        _,missing = cp._common(a,b,'M05',True)
        self.assertIsNone(missing['visible_to_stopped_05']['delta'])
        b['stopped_05_ms'] = 15850
        _,metrics = cp._common(a,b,'M05',True)
        diff = metrics['visible_to_stopped_05']
        self.assertEqual((diff['p1']['value'],diff['p2']['value'],diff['delta']),(6300,3050,-3250))
        self.assertIsNone(diff['limit'])
        self.assertEqual(diff['unit'],'ms')
        self.assertEqual(metrics['clearance']['limit'],.1)

    def test_no_interpolated_derivative_or_bridge_over_stop(self):
        a,b = trace(0,[1.]),trace(200,[2.,1.])
        _,one = cp._common(a,b,'M04',True)
        self.assertIsNone(one['jerk']['delta'])
        a = trace(0,[1.,2.])
        a['rows'][1]['speed'] = .01
        _,two = cp._common(a,b,'M04',True)
        self.assertIsNone(two['curvature_change']['delta'])

    def test_window_threshold_is_not_relaxed_by_comparison_tolerance(self):
        a,b = trace(0,[3.0000000000000004,0.]),trace(50,[3.01,0.])
        _,metrics = cp._common(a,b,'M04',True)
        self.assertTrue(metrics['accel']['p1']['within_window_limit'])
        self.assertFalse(metrics['accel']['p2']['within_window_limit'])
        self.assertEqual(metrics['accel']['comparison'],'容差内')

    def test_sensor_delivery_requires_same_object_and_actual_receipt(self):
        target = dict(id=cp.OBJECT,x=179.03,y=330.)
        f = dict(sim_ms=50,observation=dict(mode='ideal',seed=1,override=None,sample_ms=50,delivered_ms=50,
                 source='S',state='observed',objects=[target]),
                 perception_rx=dict(sdk_ms=50,frame='map',objects=[target]))
        self.assertTrue(cp._seen(f,False))
        f['perception_rx']['sdk_ms']=0
        with self.assertRaises(ValueError):
            cp._seen(f,False)
        ctx = dict(task='one')
        obs = dict(complete=True,objects=[dict(id=str(cp.OBJECT),pose=dict(x=179.03,y=330.))],
                   header=dict(stamp_ms=50,expires_ms=150,source='perception',context=ctx,instance='one'))
        f['p2'] = dict(context=ctx,input=dict(observations=obs))
        self.assertTrue(cp._seen(f,True))
        for mutate in (lambda v:v.update(complete=False),lambda v:v['header'].update(expires_ms=50),
                       lambda v:v['header'].update(instance='two'),lambda v:v['objects'][0].update(id='2')):
            g = deepcopy(f)
            mutate(g['p2']['input']['observations'])
            with self.assertRaises(ValueError):
                cp._seen(g,True)

    def test_native_weather_checks_wire_not_just_configuration(self):
        from adapter.weather import Weather, factory, read_native
        f = dict(sdk_ms=0,native_messages=dict(ENVIRONMENTAL=''),
                 weather=Weather(factory()).step(0,read_native(0,b'')))
        self.assertTrue(cp._weather_ok(f))
        f['sdk_ms'] = 50
        f['weather'] = Weather(factory()).step(50,read_native(50,b''))
        self.assertFalse(cp._weather_ok(f))
        f['weather']['native']['quality']='valid'
        self.assertFalse(cp._weather_ok(f))


if __name__ == '__main__':
    unittest.main()
