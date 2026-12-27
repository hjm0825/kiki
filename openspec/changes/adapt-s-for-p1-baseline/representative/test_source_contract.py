"""静态契约、4265 专项报告和内存反例。无 ROS、数据库、实录、服务或写入。"""
import ast
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from unittest.mock import patch
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p/'S/tools/tad_sim').is_dir())
S = ROOT / 'S/tools/tad_sim'
R = ROOT / 'openspec/changes/adapt-s-for-p1-baseline/representative'
P1 = ROOT / '算法/P1/src/move_base'
E, W = '/nav_error_code', '/obstime_count'
ZONE = timezone(timedelta(hours=8))


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def extract(path, names, **scope):
    """只取明确列出的纯函数体。用假流替代日志，摘要不参与判定。"""
    body = []
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in names:
            body.append(node)
        if isinstance(node, ast.Assign) and any(getattr(x, 'id', None) in names for x in node.targets):
            body.append(node)
    env = dict(re=re, Counter=Counter, require=check, check=check, CODE=E, WAIT=W,
               datetime=datetime, timedelta=timedelta, ZONE=ZONE, digest=lambda x: 'stub')
    env.update(scope)
    exec(compile(ast.Module(body, []), str(path), 'exec'), env)
    return SimpleNamespace(**{k: env[k] for k in names})


s = extract(S / 'representative_wait_window.py',
            {'LINE', 'cycles', 'align', 'branch_rows', 'partition', 'check_offsets'})
r = extract(R / 'wait_pause_review.py', {'strict_order'})
f = extract(S / 'probes/formal_block_check.py', {'timing', 'counted'})
g = extract(S / 'probes/formal_wait_check.py', {'verify_order', 'wait_groups'},
            logs=lambda _p, _g: [Path('glog')], open_log=lambda _p, _: StringIO(STRING_LOG))
b = extract(S / 'representative_business_findings.py', {'WaitSequence'})
GOOD = 'compute_velocity_command:1 setlimitok:1\n'
FIRST = 'error_obstacle_stop\nsleep 0 of 5000 seconds, and replan globalpath\n'
STRING_LOG = ''


def group_rows(lines):
    global STRING_LOG
    STRING_LOG = lines
    return g.wait_groups(Path('.'))


def wait_item(k, seq, stamp=40950, xy=None, frame=41500):
    """k 从 1 计。实际提取的 counted 负责核验，不解码实录。"""
    x,y,z = (5000, k//10, 5000-k//10) if xy is None else xy
    sec, ms = divmod(stamp+1000, 1000)
    msg = SimpleNamespace(header=SimpleNamespace(frame_id='', stamp=SimpleNamespace(
        sec=sec, nanosec=ms*10**6)), point=SimpleNamespace(x=x, y=y, z=z))
    rec = dict(source='S.monitor', clock='raw_only', clock_origin_ms=1000,
               sdk_ms=None, ros_ns=None, observed_sdk_ms=41450,
               type='geometry_msgs/msg/PointStamped', sequence=seq,
               monotonic_ns=seq*1000, cdr_zlib='fixture')
    return f.counted(rec, frame, msg, k-1, 5000.)


def excerpt():
    """沿用 wait_order_trace_4265 的规范 JSON 摘要，避免依赖临时提取目录。"""
    data = json.loads((R/'wait-order-4265.json').read_bytes())
    raw = json.dumps(data,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':')).encode()
    check(sha256(raw).hexdigest()=='c1f06ebaafd2020a7ba10187124fb80b0429355c20286b44b18e40c6204ce9d3',
          '4265 独立报告摘要变化，须回原件复核')
    return data


def compare(report):
    """按两个通道各自的原序核对七个相关周期，另查六个交叉片段与分支日志。"""
    interval = report['interval']
    pairs = interval['cross_cycle_pairs']
    blocks = interval['cross_cycle_blocks']
    logs = interval['cross_cycle_logs']
    check(len(pairs)==7 and len(blocks)==6 and len(logs)==22, '局部投影缺项')
    check(all(a['glog_line']<b['glog_line'] and a['wall_ns']<=b['wall_ns']
              for a,b in zip(logs,logs[1:])), '分支日志时序错误')
    errors,waits,cross = [],[],[]
    for i,pair in enumerate(pairs):
        c = pair['cycle']
        e,w = pair['error'],pair['waiting']
        body = [r for r in logs if r['cycle']==c]
        check(c==409+i and e['code']==4 and w['branch_index']==30+i and w['point']==[5000,3,4997],
              '周期、错误码或等待值不符')
        check([r['line'] for r in body]==[3226,3227,3274]+([3299] if not i else [])
              and [r['text'] for r in body[:3]]==['compute_velocity_command:0 setlimitok:1',
              'error_code:4','error_obstacle_stop'],'分支与控制周期不符')
        check(e['sequence']<w['sequence'] and e['monotonic_ns']<w['monotonic_ns']
              and pair['error_to_wait_ns']==w['monotonic_ns']-e['monotonic_ns']
              and w['stamp_ms']<=w['observed_ms']<=w['frame_ms'], '同周期时序不符')
        for stream,q in ((errors,e),(waits,w)):
            check(not stream or (stream[-1]['sequence']<q['sequence']
                  and stream[-1]['monotonic_ns']<q['monotonic_ns']
                  and stream[-1]['frame_ms']<=q['frame_ms']),'单路实收时序不符')
            stream.append(q)
        if i:
            old = waits[i-1]
            block = blocks[i-1]
            check(block['cross'] and block['first_cycle']==c-1 and block['last_cycle']==c
                  and block['events']==[dict(e,topic=E,cycle=c),dict(old,topic=W,cycle=c-1)],
                  '两种顺位投影不一致')
            check(e['sequence']+1==old['sequence'] and e['monotonic_ns']<old['monotonic_ns']
                  and e['frame_ms']==old['frame_ms'] and e['observed_ms']==old['observed_ms'],
                  '相邻交叉的接收次序或归档帧不符')
            cross.append(old['monotonic_ns']-e['monotonic_ns'])
    return errors,waits,cross


class TestContract(unittest.TestCase):
    def test_p1_pinned_writers_and_counter(self):
        src = (P1 / 'src/move_base.cpp').read_bytes()
        header = (P1 / 'include/move_base/move_base.h').read_bytes()
        proof = json.loads((R.parent / 'evidence/formal/wait-branch-check-4092.json').read_bytes())
        self.assertEqual((proof['source_digest'],proof['header']), (
            '58b44bf746ae80d68890093ec27646a2fe2d9f0ffbb5c316ad53b10c66e0124c',
            'e16f4c165c3e757fe3a3b1f23e3e584b13ac4ac6da252405aa754c8ec87be610'))
        self.assertEqual(sha256(src).hexdigest(),proof['source_digest'])
        self.assertEqual(sha256(header).hexdigest(),proof['header'])
        lines = src.decode().splitlines()
        def matches(text):
            return [n for n,line in enumerate(lines, 1) if text in line]
        self.assertEqual(matches('error_code_pub_->publish('), [3223])
        self.assertEqual(matches('obstime_count_pub_->publish('), [833,3307])
        self.assertEqual(matches('wait_count_'), [453,823,826,2672,2720,3229,3281,3288,3818])
        self.assertEqual(matches('handle_control_error(ctx)'), [3492])

    def test_not_unique_frozen_stamp_and_counter(self):
        # 连续两次分支和“第二次复制两遍”的负载相同。相同字段无法标识来源。
        a = wait_item(11, 1)
        c = wait_item(12, 2, xy=a['point'])
        self.assertEqual(a['point'], c['point'])
        self.assertEqual(a['stamp_ms'], c['stamp_ms'])
        self.assertEqual(g.verify_order([a,c]), {0:1})
        c['monotonic_ns'] = a['monotonic_ns']
        with self.assertRaises(ValueError):
            g.verify_order([a,c])

    def test_reset_and_extra_writer(self):
        # 833 的设值回调 (5000, 0, 5000) 与第 1–9 次障碍等待计数可以完全相同。
        self.assertEqual(wait_item(1,1,xy=(5000,0,5000))['point'], wait_item(9,2)['point'])
        self.assertEqual(wait_item(10,3)['point'], [5000,1,4999])
        self.assertEqual([v['calls'] for v in group_rows(FIRST+GOOD+FIRST)], [1,1])
        with self.assertRaises(ValueError):
            group_rows(FIRST+FIRST)
        with self.assertRaises(ValueError):
            group_rows(FIRST+'obs wait over. start replan\n')
        with self.assertRaises(ValueError):
            group_rows(FIRST+'error_obstacle_stop\n'*10)

    def test_reset_not_implied_by_non_waiting_code(self):
        groups = group_rows(FIRST+'compute_velocity_command:0 setlimitok:1\nerror_code:3\nerror_obstacle_stop\n')
        self.assertEqual([(x['calls'],x['logged']) for x in groups], [(2,1)])
        with self.assertRaises(ValueError):
            wait_item(10,1,xy=(5000,0,5000))
        with self.assertRaises(ValueError):
            wait_item(1,1,stamp=41500)

    def test_equal_count_branch_not_proof_of_cross_order(self):
        test = object.__new__(b.WaitSequence)
        test.indices, test.groups = [0,1], ['group']
        test.items = [wait_item(1,3),wait_item(2,4)]
        def forbidden(*_):
            raise AssertionError('条数相等时不走 boundary')
        with patch.dict(sys.modules, {'probes.formal_wait_check':g,
                                       'representative_wait_window': SimpleNamespace(boundary=forbidden)}):
            self.assertEqual(test.finish(), ['group'])
        with self.assertRaisesRegex(ValueError, '导航错误码或等待到达顺序不符'):
            s.align([{'code':4,'wait':1}]*2, [(4,1,1000),(4,2,2000)], test.items)
        with self.assertRaisesRegex(ValueError, '跨话题'):
            r.strict_order([(4,0),(4,1)], [dict(code=4,sequence=k,monotonic_ns=k*1000,frame_ms=41500)
                                            for k in (1,2)], test.items)

    def test_wall_and_whole_line(self):
        stamp = int(datetime(2026,12,26,11,0,tzinfo=ZONE).timestamp())*10**9 + 10000
        def log(t,kind,msg):
            return f'I1226 11:00:00.{t:06d} 123 move_base.cpp:{kind}] {msg}\n'.encode()
        lines = [log(t,n,m) for t in (8,12) for n,m in ((3226,GOOD.strip()),(3227,'error_code:0'))]
        origin = b''.join(lines)
        native = [b'[move_base-1] '+l for l in lines]
        raw = b''.join(native)
        end = len(native[0])+len(native[1])
        pre,post = s.partition(raw,origin,end)
        self.assertEqual(s.check_offsets(stamp,[0,0],pre,post),[stamp,stamp])
        self.assertEqual([len(s.cycles(x)) for x in (pre,post)], [1,1])
        with self.assertRaises(ValueError):
            s.partition(raw,origin,end-1)
        with self.assertRaises(ValueError):
            s.partition(raw,origin.replace(b'error_code:0',b'error_code:1'),end)
        with self.assertRaises(ValueError):
            s.cycles(s.partition(raw,origin,len(native[0]))[0])
        for delta in (1000,2000,3000):
            with self.assertRaises(ValueError):
                s.check_offsets(stamp,[0,delta],pre,post)
            with self.assertRaises(ValueError):
                s.check_offsets(stamp,[-delta,0],pre,post)

class TestClosedReport(unittest.TestCase):
    def test_cross_and_original_rejection(self):
        a = excerpt()
        self.assertEqual((a['slot'],a['source'],a['token']),
                         (4265,'s-q11-9hra2esd','3acb9b3e17bf43c9964569bdad520238'))
        self.assertIs(a['admissible'],False)
        self.assertIs(a['signed_off'],False)
        self.assertEqual(a['failure'],dict(cycle=410,reason='导航错误码或等待到达顺序不符',
                                           previous_sequence=26239,incoming_sequence=26238))
        errors,waits,deltas = compare(a)
        self.assertEqual(deltas,[44639,43563,35083,42108,31868,28360])
        # 原通道次序先核实，再按真实接收序号归并，只用来说明发生了什么。
        from heapq import merge
        observed = list(merge(((r['sequence'],'E',r) for r in errors),
                              ((r['sequence'],'W',r) for r in waits), key=lambda x:x[0]))
        self.assertTrue(all(p[0]<q[0] and p[2]['monotonic_ns']<q[2]['monotonic_ns']
                            for p,q in zip(observed,observed[1:])))
        self.assertEqual(''.join(v[1] for v in observed),'EEWEWEWEWEWEWW')
        self.assertEqual([(n,r['frame_ms'],r['observed_ms']) for n,_,r in observed[:3]],
                         [(26237,41500,41450),(26238,41500,41450),(26239,41500,41450)])
        self.assertEqual([r['frame_ms']-r['observed_ms'] for r in waits],[50,0,50,0,50,0,50])
        self.assertEqual(errors[1]['monotonic_ns']-errors[0]['monotonic_ns'],905748)
        branches = [x for x in a['interval']['cross_cycle_logs'] if x['line']==3226]
        self.assertEqual(branches[1]['wall_ns']-branches[0]['wall_ns'],100474000)
        codes = [(q['code'],q['sequence'],q['monotonic_ns']) for q in errors]
        with self.assertRaisesRegex(ValueError,a['failure']['reason']):
            s.align([dict(code=4,wait=True)]*7,codes,waits)

    def test_claim_independent_of_source_stamps(self):
        a = excerpt()
        detail = a['clock_pause']
        c = detail['receipt']
        self.assertEqual((c['status'],c['request']['ms'],c['frozen']['ms']),('resumed',40900,40950))
        self.assertEqual(c['end_ns']-c['begin_ns'],2002160816)
        held = detail['at_hold']
        self.assertEqual([r['branch_index']+1 for r in held],list(range(10,32)))
        self.assertTrue(all(r['stamp_ms']==40950 for r in held))
        self.assertEqual([sum(r['monotonic_ns']<c['begin_ns'] for r in held),
                          sum(c['begin_ns']<=r['monotonic_ns']<c['end_ns'] for r in held),
                          sum(r['monotonic_ns']>=c['end_ns'] for r in held)], [1,0,21])
        self.assertEqual(held[-1],a['interval']['cross_cycle_pairs'][0]['waiting'])
        self.assertEqual(held[-1]['monotonic_ns']-c['end_ns'],529579579)
        self.assertEqual(len(a['interval']['logged']['wait_lines']),20)
        self.assertEqual(a['interval']['logged']['boundary_unknown'],[])
        self.assertEqual(a['interval']['logged']['wait_lines'][-1],7973)
        self.assertEqual([(r['cycle'],r['glog_line']) for r in a['interval']['cross_cycle_logs']
                          if r['line']==3274 and r['cycle']==409],[(409,7973)])
        controls = [[q['ms'],q['accepted'],q['sequence'],q['brake'],q['speed'],
                     q['age']['wall_only_expired'],q['age']['confirming_renewal']] for q in detail['controls']]
        self.assertEqual(controls[1:6],[
            [41000,False,0,1.,0.,True,False],[41050,False,0,1.,0.,True,False],
            [41100,False,0,1.,0.,False,True],[41150,False,0,1.,0.,False,True],
            [41200,True,855,1.,0.,False,False]])

    def test_suffix_independent_of_order(self):
        a = excerpt()
        w,q = a['waiting'],a['window']
        self.assertEqual((w['cycles'],w['errors'],w['calls'],w['logged']),(1821,1821,1443,1444))
        self.assertEqual(w['missing_callbacks'],dict(errors=0,waiting=0))
        self.assertEqual((q['read_rows'],q['unread_before_end'],q['after_end_rows']),(5230,0,3))
        self.assertEqual((q['after_end_errors'],q['after_end_waits']),(1,1))
        self.assertEqual(q['first_after_ns']-q['wall_bounds_ns'][1],9232061)
        self.assertEqual(q['first_after_ns'],w['after_end']['first_wall_ns'])
        self.assertTrue(q['last_before_ns']+1000<q['wall_bounds_ns'][0])
        self.assertFalse(w['order']['strict_order'])

    def test_reject_missing_reordered_or_wrong_frame(self):
        for op in ('missing','swap','frame','clock','source','log','block'):
            d = excerpt()
            rows = d['interval']['cross_cycle_pairs']
            if op=='missing':
                rows.pop(4)
            elif op=='swap':
                rows[4],rows[5]=rows[5],rows[4]
            elif op=='frame':
                rows[4]['error']['frame_ms']+=50
            elif op=='clock':
                rows[4]['error']['monotonic_ns']=rows[3]['error']['monotonic_ns']
            elif op=='source':
                rows[2]['waiting']['stamp_ms']=50000
            elif op=='log':
                d['interval']['cross_cycle_logs'][0]['line']=3227
            else:
                d['interval']['cross_cycle_blocks'][0]['events'].reverse()
            with self.assertRaises(ValueError,msg=op):
                compare(d)


if __name__=='__main__':
    unittest.main()
