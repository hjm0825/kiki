"""无录制依赖的合成边界测试。只涉及几何与回读，不模拟算法。"""
import math
import unittest

import merge_interval as m

SHAPE=dict(front=2.,rear=.5,left=1.,right=.5)
DIMS=dict(length_m=2.5,width_m=1.5)


def frame(t,*,dx=0.,yaw=0.,lead_y=3.,angle=0.,event=None,rejected=False):
    center=28.25+t*.8/1000
    ego_x=160+dx
    speed=0. if t<100 else 1.
    # 从单角的极值投影构造独立的参考值。
    front=ego_x-150+max(2*math.cos(yaw),-.5*math.cos(yaw))+max(-math.sin(yaw),.5*math.sin(yaw))
    rear=center-1.25*abs(math.cos(angle))-.75*abs(math.sin(angle))
    z=dict(cid='cid',gap_m=rear-front,trigger_ms=event,trigger_gap_m=2. if event is not None else None)
    o=dict(id=m.ACTOR,source='S',kind='vehicle',width=1.5,length=2.5,script_id=1,created_ms=0,
           source_ms=t,x=150+center,y=400+lead_y,yaw=angle,speed=.8)
    w=dict(ms=t,token='token',epoch=7,observed_ms=t,s04=z,entities=[o])
    return dict(sim_ms=t,sdk_ms=t,task_start_ms=None if t<50 else 50,world=w,objects=[o],
                x=ego_x,y=400.,yaw=yaw,speed=speed,control=dict(accepted=not rejected,brake=int(rejected),throttle=0))


def measure(rows,threshold=2,**kwargs):
    return m.scan(rows,SHAPE,DIMS,'token','cid',threshold,count=len(rows),**kwargs)


def simple():
    return [frame(0),frame(50),frame(100,dx=.03),frame(150,dx=.05,rejected=True)]


class MergeInterval(unittest.TestCase):
    def test_intervals_and_rejection_are_separate(self):
        x=measure(simple(),5)
        self.assertEqual(x['issues'],{})
        self.assertEqual(x['all_min']['ms'],0)
        self.assertEqual(x['after_min']['ms'],50)
        self.assertAlmostEqual(x['after_min']['gap'],15.04)
        self.assertIsNone(x['hit'])
        self.assertEqual(x['rejected_ms'],[150])
        self.assertEqual(x['entered_ms'],None)

    def test_equal_threshold_then_rotated_rear_and_late_shift(self):
        rows=[frame(t) for t in range(0,1200,50)]
        rows += [frame(1200,dx=13.8),frame(1250,dx=14.,event=1250),
                 frame(1300,dx=13.9,event=1250,lead_y=2.98,angle=-.2)]
        x=measure(rows)
        self.assertEqual(x['hit']['ms'],1250)
        self.assertEqual(x['hit']['gap'],2.)
        self.assertEqual(x['prior']['ms'],1200)
        self.assertEqual(x['shift_ms'],1300)
        self.assertEqual(x['reported_ms'],1250)
        self.assertLess(x['last']['near'],x['last']['lead_x']-DIMS['length_m']/2)
        self.assertNotIn('外廓净距与脚本回读不符',x['issues'])
        self.assertNotIn('首次触发时刻或锁存纵距与回读不同',x['issues'])
        self.assertIn('达到触发阈值',x['issues'])

    def test_midpoint_violation_not_hidden_by_end(self):
        rows=[frame(0),frame(50),frame(100,dx=14.),frame(150)]
        x=measure(rows)
        self.assertEqual(x['hit']['ms'],100)
        self.assertGreater(x['last']['gap'],2)
        self.assertIsNone(x['reported_ms'])
        self.assertIn('首次触发时刻或锁存纵距与回读不同',x['issues'])

    def test_asymmetric_ego_and_non_axial_adjacent(self):
        p=frame(50,yaw=math.pi/2,angle=math.pi/2)
        q=m.geometry(p,p['objects'][0],SHAPE)
        self.assertAlmostEqual(q['head'],10.5)
        self.assertAlmostEqual(q['near'],28.29-.75)
        p['yaw']=-math.pi/2
        self.assertAlmostEqual(m.geometry(p,p['objects'][0],SHAPE)['head'],11.)
        geo=dict(dimensions=dict(length=2.5,width=1.5),boundingBoxCenter=dict(x=.75,y=.25))
        self.assertEqual(m.shape_of(geo,dict(envelope_m=SHAPE)),SHAPE)
        geo['boundingBoxCenter']['y']=0.
        with self.assertRaises(ValueError):
            m.shape_of(geo,dict(envelope_m=SHAPE))

    def test_cannot_accept_missing_clock_identity_or_boolean(self):
        for change in ('time','epoch','object','missing','boolean','nan'):
            rows=simple()
            if change=='time':
                rows[2]['sdk_ms']=50
            if change=='epoch':
                rows[2]['world']['epoch']=8
            if change=='object':
                rows[2]['objects'][0]['created_ms']=50
            if change=='missing':
                rows.pop(2)
            if change=='boolean':
                rows[2]['control']['accepted']=1
            if change=='nan':
                rows[2]['yaw']=float('nan')
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure(rows)
        with self.assertRaises(ValueError):
            measure(simple(),samples={'1000':{}})
        with self.assertRaises(ValueError):
            m.scan(simple(),SHAPE,DIMS,'token','cid',5,count=5)

    def test_early_command_and_early_shift_are_visible(self):
        rows=simple()
        rows[1]['world']['s04']['trigger_ms']=50
        rows[2]=frame(100,lead_y=2.8)
        x=measure(rows)
        self.assertEqual(x['reported_ms'],50)
        self.assertIsNone(x['hit'])
        self.assertEqual(x['shift_ms'],100)
        self.assertIn('首次触发时刻或锁存纵距与回读不同',x['issues'])
        self.assertIn('触发前或触发当帧出现偏移、转向或变速',x['issues'])

    def test_formal_interaction_must_match_after_dispatch(self):
        rows=simple()
        rows[3]=frame(150,dx=.05)
        x=measure(rows)
        st=dict(minimum=15.04,min_ms=50,maximum=15.07,max_ms=150,n=3)
        inter=dict(stats=dict(gap=st),first_ms=50,samples=4,leader=str(m.ACTOR),first_shift=None,
                   first_overlap=None,entered_lane=False,final_y=3.)
        d=dict(dispatch_ms=50,observed_frames=4,started_ms=100,interaction=inter,trigger_ms=None)
        value=dict(triggered=False,review=dict(triggered=False,configuration=dict(epoch=7),details=d))
        m.cross(x,value)
        self.assertEqual(x['issues'],{})
        st.update(minimum=15.,min_ms=0)
        m.cross(x,value)
        self.assertIn('原判对照不符，最小纵向净距',x['issues'])

    def test_render_keeps_evidence_insufficient(self):
        x=measure(simple())
        x.update(formal_comparison=None,kind='original',slot=2740,first_slot=2740,
                 platform='证据不足',algorithm='证据不足')
        report=m.render(dict(source='example',runs=[x],conflicts=[]))
        self.assertIn('证据不足 / 证据不足',report)
        self.assertIn('未到达阈值',report)


if __name__=='__main__':
    unittest.main()
