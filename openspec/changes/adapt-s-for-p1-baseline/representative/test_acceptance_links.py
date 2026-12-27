"""交接页快捷入口的纯内存正反例，不调用 collect、回放或数据库。"""
from collections import Counter
import re
import unittest

import acceptance_review as a


def fixture():
    v=dict(source='src',batch='batch',coverage=dict(original=dict(algorithm={}),
           diagnostic=dict(executed=1),retest=dict(executed=1)),records={},
           diagnostic_groups=1,stopped_safety=[],representative=dict(investigations=0))
    rows=[dict(slot=4256,status='失败',kind='补测',platform='通过',triggered=True,token='retry',
               flags=dict(cpu_pct=dict(ms=1550),jerk=dict(ms=41700))),
          dict(slot=4252,status='证据不足',kind='诊断',platform='证据不足',token='halt'),
          dict(slot=256,status='未触发',kind='原始',triggered=False,token='base'),
          dict(slot=4,status='不支持',kind='原始'),dict(slot=2251,status='待接入',kind='原始'),
          dict(slot=107,status='延期',kind='原始')]
    index=dict(source='src',batch='batch',snapshot='closed',counts=v['coverage'],rows=rows)
    recordings=dict(retry=dict(slot=4256,decision_ms=1550,key_frames=dict(dispatch=2250),
                               failed_metrics=['cpu_pct','jerk']),
                    halt=dict(slot=4252,decision_ms=None,last_ms=182250),base=dict(slot=256))
    v['records']={k:dict(position=r['slot']) for k,r in recordings.items()}
    return index,v,'closed',recordings


class TestAcceptanceLinks(unittest.TestCase):
    def test_same_line_dynamic_originals_and_handoff(self):
        index,v,snap,rec=fixture()
        index['rows'].reverse()
        index['rows']+= [dict(slot=108,status='延期',kind='原始'),
                         dict(slot=8,status='未触发',kind='原始',triggered=None)]
        line=a.quick_links(index,v,snap,rec)
        self.assertEqual(line.splitlines(),[line])
        self.assertEqual(re.findall(r'\[([^ ]+) ([0-9]+)\]\(review.html#slot=\2\)',line),
                         [('补测失败','4256'),('未触发','256'),('诊断证据不足','4252'),
                          ('不支持','4'),('待接入','2251'),('延期','107')])
        items=[Counter(category=k,counts=Counter()) for k in a.CATEGORIES]
        links=dict.fromkeys(a.REPORTS+['关闭断点','复算凭证'],'sample.json')
        page=a.render(v,dict(budget=dict(used_ns=0)),Counter(),items,[],Counter(),links,
                      dict(groups=[],counts={},supplementary=0),snap,Counter(),Counter(),line)
        self.assertEqual(page.splitlines().count(line),1)
        for text in ['待用户实机确认','单 T100','节点 6.3','七项平台检查','查看原始录制',
                     '运行分析','上一帧','182,250 ms','182,200 ms','1550 ms','41700 ms','--check',
                     *('desktop.html#'+k for k in a.CATEGORIES)]:
            self.assertIn(text,page)

    def test_no_stale_missing_or_mislabelled_slot(self):
        for i in range(6):
            with self.subTest(missing=i),self.assertRaises(ValueError):
                args=fixture()
                args[0]['rows'].pop(i)
                a.quick_links(*args)
        for mutate in (lambda d,v,r:d.update(snapshot='other'),
                       lambda d,v,r:d.update(source='other'),
                       lambda d,v,r:d.update(batch='other'),
                       lambda d,v,r:d.update(counts={}),
                       lambda d,v,r:d['rows'].append(d['rows'][0]),
                       lambda d,v,r:d['rows'][1].update(kind='补测'),
                       lambda d,v,r:d['rows'][2].update(triggered=True),
                       lambda d,v,r:d['rows'][4].update(token='base'),
                       lambda d,v,r:v['records']['base'].update(position=257),
                       lambda d,v,r:r['retry'].update(slot=4255),
                       lambda d,v,r:r['halt'].update(decision_ms=0),
                       lambda d,v,r:r['halt'].update(last_ms=182200),
                       lambda d,v,r:r['retry'].update(failed_metrics=['cpu_pct']),
                       lambda d,v,r:r['retry'].update(key_frames={'dispatch':2300}),
                       lambda d,v,r:d['rows'][0]['flags']['jerk'].update(ms=41750),
                       lambda d,v,r:d['rows'][0]['flags']['cpu_pct'].update(ms=1600)):
            with self.subTest(line=mutate.__code__.co_firstlineno),self.assertRaises(ValueError):
                index,v,snap,rec=fixture()
                mutate(index,v,rec)
                a.quick_links(index,v,snap,rec)


if __name__=='__main__':
    unittest.main()
