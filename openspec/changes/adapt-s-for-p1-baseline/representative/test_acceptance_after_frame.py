"""末帧后分支的独立内存反例。时钟与偏移为合成值，不读取运行目录。"""
import unittest
from unittest.mock import patch

from acceptance_review import digest, terminal_after_frame, terminal_car


def sample():
    # 两个墙钟估计区间不同，首条控制行与等待行也不同时。
    window=dict(after_end_waits=1,after_end_errors=1,after_end_rows=3,unread_before_end=0,
                offset=1000,bytes=1100,wall_bounds_ns=[100000,100250],
                last_before_ns=98000,first_after_ns=102701)
    facts=dict(window=window,waits=1422,errors=1800,end_ms=182300,clock_samples=20,
               drain=dict(frame_end_ns=30000))
    q=dict(observed=1422,cycles=1800,offset=1000,tail_bytes=100,tail_sha256='tail',
           errors_sha256='codes',end_ms=182300,stamp=30000,wall_bounds_ns=[101500,101600],
           after_calls=1,after_cycles=1,after_sleep=0,first_line=36094,last_line=36094)
    b=dict(proof=digest(q),cut=1000,observed=1422,error_codes=1800,calls=1,pairs=20,
           wall_bounds_ns=[100000,100250],first_after_ns=3750,last_after_ns=4000)
    return facts,dict(after_frame=q),dict(after_frame=b)


class TestAfterFrame(unittest.TestCase):
    def test_car_rejects_missing_block_proof_even_when_totals_match(self):
        from test_acceptance_wait_terminal import car_fixture
        args,docs=car_fixture()
        item,result,_,block,_=args
        f=item['facts']
        q=result['review']['details']['waiting']
        f['window'].update(unread_before_end=0,after_end_rows=3,after_end_waits=1)
        q['branch_logs'][0]['calls']=block['logs'][0]['calls']=f['waits']+1
        q['after_frame']=dict(after_calls=1)
        with patch('acceptance_review.read',side_effect=lambda path:docs[path.name]):
            with self.assertRaisesRegex(ValueError,'等待凭证缺失或多余'):
                terminal_car(*args)

    def test_two_clocks_and_single_or_multiple_calls(self):
        f,waiting,block=sample()
        terminal_after_frame(4257,f,waiting,block)
        q,b=waiting['after_frame'],block['after_frame']
        q.update(after_calls=2,after_cycles=3,after_sleep=1,last_line=36112)
        b.update(calls=2,proof=digest(q),last_after_ns=8600)
        f['window'].update(after_end_waits=2,after_end_errors=3,after_end_rows=9)
        terminal_after_frame(4257,f,waiting,block)

    def test_no_wait_does_not_require_or_allow_wait_proof(self):
        f,waiting,block=sample()
        # 仅有控制周期，不能由非等待日志推定另一次等待。
        f['window'].update(after_end_waits=0,after_end_rows=2)
        terminal_after_frame(4253,f,{},{})
        for inputs in ((waiting,{}),({},block),(waiting,block)):
            with self.assertRaises(ValueError):
                terminal_after_frame(4253,f,*inputs)
        f['window'].update(after_end_rows=0,after_end_errors=0,first_after_ns=None)
        terminal_after_frame(4253,f,{},{})

    def test_missing_or_changed_proof(self):
        f,waiting,block=sample()
        for inputs in ((waiting,{}),({},block),({},{}),(waiting,dict(after_frame=None))):
            with self.assertRaises(ValueError):
                terminal_after_frame(4257,f,*inputs)
        waiting['after_frame']['tail_sha256']='unrelated'
        with self.assertRaises(ValueError):
            terminal_after_frame(4257,f,waiting,block)

    def test_rehashed_but_inconsistent_summaries(self):
        for target,changes in [
            ('block',dict(cut=999,pairs=18,observed=1423,error_codes=1799,calls=True,
                          first_after_ns=3751,last_after_ns=3999,wall_bounds_ns=[101500,101600])),
            ('waiting',dict(stamp=30001,end_ms=182250,tail_bytes=101,offset=999,observed=1423,
                            cycles=1799,after_calls=2,after_cycles=2,after_sleep=1,
                            wall_bounds_ns=[101500,101701])),
            ('window',dict(after_end_errors=2,after_end_rows=4,unread_before_end=3,
                           after_end_waits=2,first_after_ns=101250))]:
            for key,value in changes.items():
                f,waiting,block=sample()
                q,b=waiting['after_frame'],block['after_frame']
                dict(window=f['window'],waiting=q,block=b)[target][key]=value
                b['proof']=digest(q)
                with self.subTest(target=target,key=key),self.assertRaises(ValueError):
                    terminal_after_frame(4257,f,waiting,block)


if __name__=='__main__':
    unittest.main()
