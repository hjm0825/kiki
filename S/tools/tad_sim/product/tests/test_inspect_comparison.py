"""Contract checks for the comparison inspector, independent of actual desktop evidence."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from product import inspect_comparison as view, viewer


def row(n=1):
    return dict(slot=n, run_id=f'{n:032x}', complete=True, engineering=False, layer='核心')


def frames():
    run = SimpleNamespace(status='complete', manifest=dict(step_ms=50), run_id='2'*32)
    source, samples = [], []
    for i in range(2):
        raw = dict(x=2+i, y=1., yaw=0., speed=.5, acceleration=i/10, clearance=8-i)
        t = 150+50*i
        p2 = dict(context=dict(task=run.run_id), product=dict(ld=dict(source_ms=t),lp=dict(state='KEEP')))
        points = [[1.,2.],[3.,4.],[5.,6.]]
        source.append(dict(raw, sim_ms=t, sdk_ms=t, p2=p2, plan_valid=True, plan_ms=t, trajectory=points))
        samples.append(dict(raw, ms=t, jerk=2. if i else None, ld=dict(source_ms=t),lp=dict(state='KEEP'),
                            plan=dict(ms=t, total=3, points=deepcopy(points))))
    run.frames = lambda _: iter(source)
    return run, source, dict(window=dict(samples=2, duration_ms=50, p2_start_ms=150),samples=dict(p2=samples))


class ComparisonVerifier(unittest.TestCase):
    def test_cli_selects_archived_positions_and_never_dispatches(self):
        with TemporaryDirectory(prefix='p2-product-batch-') as path:
            args=['product.viewer', path, '--verify','comparison','--xvfb','test-virtual-display',
                  '--inside',str(Path(path)/'work')]
            with patch.object(viewer,'open_window') as start:
                with patch('sys.argv',args+['--index-slot','271','--index-slot','652']):
                    viewer.main()
                parsed = start.call_args.args[0]
                self.assertEqual([271,652], parsed.index_slot)
                self.assertFalse(parsed.interactive or parsed.diagnose)
                for extra in ([],['--index-slot','0'],['--index-slot','4027'],['--index-slot','1','--interactive'],
                              ['--index-slot','1','--index-slot','1'],['--index-slot','1','--diagnose']):
                    with self.subTest(extra=extra),patch('sys.argv',args+extra),self.assertRaises(ValueError):
                        viewer.main()
                self.assertEqual(start.call_count,1)

    def test_cli_rejects_engineering_and_historical_directories(self):
        for prefix in ('p2-mvp-','p2-product-probe-'):
            with TemporaryDirectory(prefix=prefix) as path,patch.object(viewer,'open_window') as start:
                args=['product.viewer',path,'--verify','comparison','--index-slot','1',
                      '--xvfb','test-virtual-display','--inside',str(Path(path)/'work')]
                with patch('sys.argv',args),self.assertRaises(ValueError):
                    viewer.main()
                start.assert_not_called()

    def test_no_ambiguous_or_incomplete_input(self):
        self.assertEqual(view.slot_row([row()],1),row())
        for bad in ([],[row(),row()],[row(2)],[dict(row(),complete=False)],[dict(row(),scope_issue='missing')],
                    [dict(row(),receipt_issue='bad')],[dict(row(),engineering=True)],
                    [dict(row(),supplement='again')],[dict(row(),layer='新增')]):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                view.slot_row(bad,1)

    def test_missing_original_is_real_and_from_the_same_set(self):
        prior={1:[dict(platform='通过')],2:[dict(platform='缺证')],3:[dict(platform='缺证')]}
        rows=[row(1),row(2),dict(row(3),complete=False),row(4)]
        self.assertEqual(view.negative_slot(rows,prior,[1]),2)
        self.assertEqual(view.negative_slot(rows,prior,[1,2]),4)
        self.assertIsNone(view.negative_slot(rows,prior,[1,2,4]))
        self.assertIsNone(view.negative_slot(rows[:1],prior,[]))

    def test_all_samples_bound_to_raw_input(self):
        src, _, data = frames()
        stats = view.audit_stream(src,'p2',data)
        self.assertEqual((stats['frames'],stats['frames_with_plan'],stats['first_ms'],stats['last_ms']),
                         (2,2,150,200))
        for key,value in (('ms',150),('x',3.01),('yaw',0.1),('jerk',1.99),('ld',dict(source_ms=0)),
                          ('plan',None),('lp',dict(state='STOP')),('clearance',8)):
            with self.subTest(key=key),self.assertRaises(ValueError):
                src, _, data = frames()
                data['samples']['p2'][1][key]=value
                view.audit_stream(src,'p2',data)

    def test_no_implicit_repair_of_missing_frames_or_trajectory(self):
        for change in ('gap','truncated','first-jerk','plan','task','point'):
            with self.subTest(change=change),self.assertRaises(ValueError):
                src, f, data = frames()
                if change=='gap':
                    f[0]['sdk_ms']=200
                elif change=='truncated':
                    f.pop()
                elif change=='first-jerk':
                    data['samples']['p2'][0]['jerk']=0.
                elif change=='plan':
                    f[0]['plan_valid']=False
                elif change=='task':
                    f[0]['p2']['context']['task']='different'
                else:
                    f[0]['trajectory'][1][0]=100.
                view.audit_stream(src,'p2',data)

    def test_blank_or_misaligned_canvas_is_not_visual_evidence(self):
        checked=dict(stacked=False,maps=[dict(width=500,height=140,centers=[6,0]),
                                       dict(width=500,height=140,centers=[0,4])],
                     curve=dict(width=1000,height=120,H=120,cursor=92,colors=[10,12,92]))
        view.check_pixels(checked,False)
        with self.assertRaises(ValueError):
            view.check_pixels(checked,True)
        for key,v in (('cursor',0),('height',0),('colors',[10,0,92])):
            with self.subTest(key=key),self.assertRaises(ValueError):
                view.check_pixels(dict(checked,curve=dict(checked['curve'],**{key:v})),False)
        checked['maps'][1]['centers']=[5,0]
        with self.assertRaises(ValueError):
            view.check_pixels(checked,False)
        checked['maps']=[dict(width=960,height=220,centers=[8,6]),None]
        checked['stacked']=True
        view.check_pixels(checked,True)

    def test_signed_deltas_have_a_separate_clock_and_explicit_missing_jerk(self):
        self.assertEqual([view.signed(v) for v in (None,-0.0,1.25,-.1,1.e-9)],
                         ['缺测','0.000','+1.250','-0.100','+1.00e-9'])
        a=dict(ms=100, ld=dict(state=1), lp={}, jerk=None, plan=None)
        b=dict(ms=350, ld=dict(state='evaluated'), lp={}, jerk=None, plan=dict(ms=300))
        data=dict(samples=dict(p1=[a,dict(a,ms=150,jerk=-60.)],p2=[b,dict(b,ms=400,jerk=.01)]),
                  p1_id='1'*32,run_id='2'*32,metrics=dict(jerk=dict(delta=-55.)))
        def screen(i):
            raw=[dict(run_id=rid,ms=f['ms'],ld=f['ld'],lp=f['lp']) for rid,f in
                 [(data['p1_id'],data['samples']['p1'][i]),(data['run_id'],data['samples']['p2'][i])]]
            return dict(decisions=raw,decisionsOpen=True,layer='lp',gpBlocked=True,stacked=False,
                        maps=[dict(colors=[2,4]),dict(colors=[0,5])],legend=['solid','dashed'],
                        delta=dict(H=120,cursor=100,colors=[0,0,100,31]),
                        reading='同刻差 P2−P1　'+('缺测 · 首帧无窗内前值' if not i else '+60.010 m/s³'))
        def check(i, actual):
            view.check_aligned(actual,data,i,'jerk',layer='lp',delta=True,opened=True,follow=False)
        check(0,screen(0))
        check(1,screen(1))
        for i,change in [(0,dict(reading='同刻差 P2−P1　0.000 m/s³')),
                         (1,dict(reading='同刻差 P2−P1　-55.000 m/s³')),
                         (1,dict(legend=['solid','solid'])),(1,dict(decisions=screen(0)['decisions'])),
                         (1,dict(delta=None)),(1,dict(gpBlocked=False)),(1,dict(layer='actual')),
                         (1,dict(maps=[dict(colors=[2,4]),dict(colors=[2,5])]))]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                check(i,dict(screen(i),**change))

    def test_display_precision_and_clock(self):
        self.assertEqual(view.fixed(None),'缺测')
        self.assertEqual(view.fixed(-0.0),'0.000')
        self.assertEqual(view.fixed(-1.125,2),'-1.13')
        self.assertEqual(view.fixed(1.125,2),'1.13')
        self.assertEqual(view.stamp(9450),'9.450 s')
        for x in (float('nan'),-1,.1,None):
            with self.assertRaises(ValueError):
                view.stamp(x)

    def test_text_must_preserve_both_clocks_and_no_plan(self):
        a=dict(ms=150, speed=.5, ld=dict(source_ms=100,state=1,reason='first'),
               lp=dict(source_ms=100,state='valid'),plan=dict(ms=100,total=4,points=[[0,1],[1,2]]))
        b=dict(ms=50, speed=.6, ld=dict(source_ms=50,state='evaluated',reason='clear'), lp={}, plan=None)
        data=dict(window=dict(samples=2,p1_start_ms=150,p2_start_ms=50), samples=dict(p1=[a],p2=[b]),
                  slot=1,repeat=1,p1_result='失败',p2_result='符合')
        display=dict(index=0,max=1,field='speed',focus='+0.000 s',footer='位置 1 · 第 1 次 · C1.0.0　｜　P2 录制 0.050 s',
                     labels=['P1.0.0 · 0.150 s · 0.500 m/s　原判 失败','P2.0.0 · 0.050 s · 0.600 m/s　原判 符合'],
                     modules=[['LD　1 · first · 0.100 s','LP　valid · 0.100 s','规划 0.100 s · 已绘 2 / 4 点'],
                              ['LD　已评估 · clear · 0.050 s','LP　来源时间缺证','无可展示的有效规划轨迹']])
        view.check_text(display,data,0,'speed')
        for field in ('clock','speed','verdict','ld','lp','source','plan'):
            with self.subTest(field=field),self.assertRaises(ValueError):
                bad=deepcopy(display)
                if field=='clock':
                    bad['labels'][0]=bad['labels'][0].replace('0.150','0.050')
                elif field=='speed':
                    bad['labels'][0]=bad['labels'][0].replace('0.500','0.600')
                elif field=='verdict':
                    bad['labels'][0]=bad['labels'][0].replace('失败','符合')
                elif field=='ld':
                    bad['modules'][1][0]=bad['modules'][1][0].replace('已评估','失败')
                elif field=='lp':
                    bad['modules'][1][1]=bad['modules'][0][1]
                elif field=='source':
                    bad['modules'][0][0]=bad['modules'][0][0].replace('0.100','0.150')
                else:
                    bad['modules'][1][2]=bad['modules'][0][2]
                view.check_text(bad,data,0,'speed')

    def test_overlay_bounds_use_measured_coordinates(self):
        data=dict(samples=dict(p1=[dict(x=12,y=2),dict(x=13,y=1)],p2=[dict(x=1,y=0),dict(x=3,y=3)]),
                  obstacles=[dict(x=24,y=-1)])
        split=view.bounds_for(data,1,False,True)
        self.assertEqual([(i['x'],i['y']) for i in split],[(13,1),(3,3)])
        stacked,=view.bounds_for(data,1,True,True)
        self.assertEqual((stacked['x'],stacked['y'],stacked['spanX'],stacked['spanY']),(8,2,30,12))
        whole,=view.bounds_for(data,1,True,False)
        self.assertEqual((whole['x'],whole['y'],whole['spanX'],whole['spanY']),(12.5,1,31,12))
