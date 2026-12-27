"""合成定位切换反例。无需实际台账、录制、网络或用户目录。"""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import critical_review as c


def example(first=3850, *, sent=False, entered=True):
    code = c.LOCATE[first][2]
    marks = {'locate.enter':100} if entered else {}
    if sent:
        marks.update({'locate.request':150,'locate.request_seen':200,'locate.low':200,'locate.input':1200})
    lp = dict(need_locate_stop=False,point_check_dis=1.)
    raw = dict(readback=lp,requests=int(sent),zone_frames=24 if entered else 0,quality_samples=2 if sent else 0)
    if sent:
        raw.update(first_request=dict(seen_ms=150,source=9,code='g2l'),channels=dict(request_gid='a'*32))
    evidence = dict(configured_x_dev=code,need_locate_stop=False,sent_x_dev=code if sent else None,
                    sent_locate_type=0 if sent else None,first_signal=[[150,'g2l']] if sent else [],
                    request_count=raw['requests'],zone_frames=raw['zone_frames'],changed_frames=raw['quality_samples'])
    stops = [dict(low=200,confirmed=1200)] if sent else []
    result = dict(review=dict(details=dict(switch=raw,stops=stops),frames=marks.copy()),frame_count=26,last_ms=1250,
                  triggered=entered and sent)
    samples = {k:dict(ms=t,x=180.25 if entered else 179.75,y=370.,speed=0. if t>=200 else 1.,
                      code=0 if t==1200 else 2,dev=code if t==1200 else 0,
                      signals=[[150,'g2l']] if t==200 else []) for k,t in marks.items()}
    record = dict(slot=first,token='synthetic',source='closed',result_digest='receipt')
    run = dict(first=first,slot=first,source=record['source'],token=record['token'],result=record['result_digest'],
               frames=26,evidence=evidence,marks=marks,samples=samples,platform='通过',triggered=result['triggered'],
               stops=[dict(low_ms=200,confirmed_ms=1200)] if sent else [])
    return result,record,run


class LocalizationReviewTests(TestCase):
    def test_groups_are_explicit_and_not_loaded_in_advance(self):
        self.assertEqual(set(c.LOCATE),{3823,3850})
        self.assertTrue(c.LOCATE.keys()<=c.QUESTIONS.keys())
        with patch.object(c,'read',side_effect=AssertionError):
            self.assertEqual(c.locate_rows(Path(),{},{}),{})
            self.assertEqual(c.locate_rows(Path(),{},{99999:{}}),{})
        self.assertNotIn(99999,c.QUESTIONS)

    def test_condition_and_retry(self):
        first = 3823
        clause,_,code = c.LOCATE[first]
        condition = dict(category='S09',clause=clause)
        cid = c.digest(condition)
        base = list(range(first,first+3))
        # 合成附加位置仅用于制造有效链及错位反例。
        retry = max(base)+10000
        runs = [dict(slot=n,rep=i,kind='original' if n in base else 'retest',executed=True,
                     token=str(n),platform='通过',algorithm='未触发',triggered=False,origin='fixture',
                     parent=None if n in base else first,halt=None) for i,n in enumerate([*base,retry],1)]
        group = dict(first=first,cid=cid,condition=condition,selection=base,runs=runs,chains=[dict(slots=[first,retry])])
        report = dict(source='fixture',ledger='closed')
        data = dict(report,runs=[dict(r,first=first,source=r['origin']) for r in runs])

        def load(g=group,d=data):
            with patch.object(c,'read',return_value=d):
                return c.locate_rows(Path(),report,{first:g})

        with self.assertRaises(ValueError):
            load()  # 只匹配题号、未匹配冻结摘要。
        with patch.dict(c.LOCATE,{first:(clause,cid,code)}):
            self.assertEqual(set(load()),{*base,retry})
            for key,bad in [('source','other'),('ledger','old'),('runs',data['runs'][:-1])]:
                with self.subTest(key), self.assertRaises(ValueError):
                    load(d=dict(data,**{key:bad}))
            for key,bad in [('first',3850),('token','neighbor'),('source','other')]:
                broken = deepcopy(data)
                broken['runs'][-1][key] = bad
                with self.subTest(key), self.assertRaises(ValueError):
                    load(d=broken)
            for parent in (first+1,3850):
                broken = deepcopy(group)
                broken['runs'][-1]['parent'] = parent
                broken['chains'][0]['slots'][0] = parent
                with self.subTest(parent), self.assertRaises(ValueError):
                    load(g=broken)

    def test_not_triggered_is_not_injection_or_unsupported(self):
        for first in c.LOCATE:
            result,rec,run = example(first)
            point = c.locate_observation(first,first,result,rec,run)
            self.assertIsNone(point['sent_x_dev'])
            self.assertEqual(point['entered_ms'],100)
            words = c.facts(first,[dict(observation=point)])
            self.assertIn('未见切换输入实发',words)
            self.assertNotIn('不支持',words)
            run['evidence']['sent_x_dev'] = c.LOCATE[first][2]
            with self.assertRaises(ValueError):
                c.locate_observation(first,first,result,rec,run)

    def test_configuration_identity_and_entry(self):
        result,rec,run = example()
        lp = result['review']['details']['switch']['readback']
        for obj,key,bad in [(lp,'need_locate_stop',True),(lp,'point_check_dis',2.),
                            (run,'result','wrong'),(run,'token','other'),(run,'source','old'),
                            (run['evidence'],'configured_x_dev',0),(run['evidence'],'zone_frames',0),
                            (run['samples']['locate.enter'],'x',210.),(run['marks'],'locate.enter',150)]:
            with self.subTest(key), patch.dict(obj,{key:bad}), self.assertRaises(ValueError):
                c.locate_observation(3850,3850,result,rec,run)

    def test_sent_and_not_entered_are_independent(self):
        for first in c.LOCATE:
            for entered in (False,True):
                result,rec,run = example(first,sent=True,entered=entered)
                point = c.locate_observation(first,first,result,rec,run)
                self.assertEqual(point['changed_ms'],1200)
                self.assertEqual(point['entered_ms'] is not None,entered)
                self.assertEqual(point['lp_examples']['quality'],0)
                self.assertIn('不能据此确认',c.facts(first,[dict(observation=point)]))
                for obj,key,bad in [(run['evidence'],'first_signal',[[150,'l2g']]),
                                    (run['samples']['locate.input'],'speed',.051),
                                    (run['evidence'],'sent_locate_type',2),
                                    (run['evidence'],'changed_frames',1)]:
                    with self.subTest(key), patch.dict(obj,{key:bad}), self.assertRaises(ValueError):
                        c.locate_observation(first,first,result,rec,run)

    def test_switch_request_and_motion_must_be_observed(self):
        result,rec,run = example(sent=True)
        raw = result['review']['details']['switch']
        raw['readback']['quality'] = [dict(file='glog/test/local_path_planner/local_path_planner_2',
                                           line=3,text='ERRORCODE011 [定位异常]')]
        for marks in (result['review']['frames'],run['marks']):
            marks['locate.restart'] = 1250
        run['samples']['locate.restart'] = dict(ms=1250,speed=.2)
        result['review']['details']['stops'][0]['resume'] = 1250
        run['stops'][0]['resume_ms'] = 1250
        point = c.locate_observation(3850,3850,result,rec,run)
        self.assertEqual(point['lp_examples']['quality'],1)
        self.assertEqual(point['restart_ms'],1250)
        for obj,key,bad in [(run['samples']['locate.restart'],'speed',0.),(run['stops'][0],'resume_ms',1200),
                            (raw['readback']['quality'][0],'text','[INPUT /locate_type]'),
                            (raw['channels'],'request_gid','0'*32)]:
            with self.subTest(key), patch.dict(obj,{key:bad}), self.assertRaises(ValueError):
                c.locate_observation(3850,3850,result,rec,run)
        raw['first_request']['code'] = 'l2g'
        run['samples']['locate.request_seen']['signals'] = [[150,'l2g']]
        run['evidence']['first_signal'] = [[150,'l2g']]
        with self.assertRaises(ValueError):
            c.locate_observation(3850,3850,result,rec,run)
