"""仅生成内存 glog、控制周期、CDR、实收和取时样本，不打开归档。"""
import base64
from copy import deepcopy
import struct
import unittest
import zlib

from audit_4259 import DAY,E,W,TYPES,brackets,decode,match,observe,pair_logs


MS=1000000
END=DAY+3*10**9


def packet(name,number,ms):
    if name==E:
        raw=struct.pack('<hxx',number)
    else:
        sec,rem=divmod(1000+ms,1000)
        raw=struct.pack('<iII4xddd',sec,rem*MS,1,5000.,float(number),5000.-number)
    return base64.b64encode(zlib.compress(b'\0\1\0\0'+raw)).decode()


def fabricated(codes=(0,4,4,4,0,4,4)):
    glog=[]
    events=[]
    counter=0
    frames=[dict(mono=(1000+50*i)*MS) for i in range(len(codes)+1)]
    for cycle,code in enumerate(codes,1):
        base=cycle*50000
        def line(lag,no,body):
            seconds,micro=divmod(base+lag,10**6)
            glog.append(f'I1226 00:00:{seconds:02}.{micro:06} 12 move_base.cpp:{no}] {body}\n'.encode())
        line(0,3204,'move_base:published DeciderOutput')
        line(50,3226,f'compute_velocity_command:{int(code==0)} setlimitok:1')
        line(51,3227,f'error_code:{code}')
        if not code:
            counter=0
        if code==4:
            line(52,3274,'error_obstacle_stop')
            if counter%10==0:
                line(53,3299,f'sleep {counter//10} of 5000 seconds, and replan globalpath')
            counter+=1
        for n,name in enumerate((E,W) if code==4 else (E,)):
            t=50*cycle
            start=(999+t)*MS
            stamp=DAY+(base+30+40*n)*1000
            take=start+100000+200000*n
            q=dict(source_timestamp_ns=stamp,received_timestamp_ns=stamp+100,
                   publication_sequence_number=None,take_mono_ns=take,take_wall_ns=DAY+take+20,
                   round=cycle,round_started_ns=start,round_wall_ns=DAY+start+50,
                   round_clock_end_ns=start+100,timeout_ns=0,phase='post',sim_ms=t,
                   publishers_at_callback=[['/','move_base',TYPES[name],('ab' if name==E else 'cd')*24]])
            payload=packet(name,code if name==E else counter//10,0)
            events.append(dict(topic=name,q=q,value=decode(name,payload),seq=10+len(events),obs=t,
                               frame=t,mono=take+1000,at=frames[cycle]['mono'],previous=frames[cycle-1]['mono']))
    raw=b''.join(b'[move_base-3] '+line for line in glog)
    return raw,b''.join(glog),events,frames


def clocks():
    return dict(shell=[DAY+1000*MS,DAY+1000*MS+200],
                sampled={s:dict(max_upper=DAY+200) for s in ('pressure','native-waits')})


class CrossCheck(unittest.TestCase):
    def setUp(self):
        self.native,self.glog,self.data,self.frames=fabricated()
        self.bins=brackets(pair_logs(self.native,self.glog))

    def test_no_gap_and_identical_W_cdr(self):
        # 冻结仿真时间和相同载荷仍须凭源时间、同线程日志逐项分开。
        self.assertEqual(self.data[2]['value'],self.data[4]['value'])
        r=match(self.bins,self.data,END)
        self.assertEqual(r['empty_intervals'],[])
        self.assertEqual(r['same_round'],5)
        self.assertEqual(observe(self.data,self.frames,clocks())['rounds'],7)

    def test_middle_gap_not_moved_to_tail(self):
        r=match(self.bins,self.data[:3]+self.data[5:],END)
        self.assertEqual([(v['cycle'],v['topic']) for v in r['empty_intervals']],[(3,E),(3,W)])
        self.assertEqual(r['last'][-1]['cycle'],7)

    def test_independent_missing_sides(self):
        for remove in ([1],[2],[1,4],[0,8,9]):
            r=match(self.bins,[v for k,v in enumerate(self.data) if k not in remove],END)
            self.assertEqual(r['empty_intervals'],[self.bins[k] for k in remove])

    def test_tail_has_no_invented_upper_limit(self):
        r=match(self.bins,self.data[:-2],END)
        self.assertEqual([v['cycle'] for v in r['empty_intervals']],[7,7])
        self.assertIsNone(r['empty_intervals'][1]['high'])
        self.assertEqual(r['last'][-1]['cycle'],6)

    def test_replacement_with_same_cdr_rejected(self):
        self.data[4]['q']['source_timestamp_ns']=self.data[2]['q']['source_timestamp_ns']
        with self.assertRaisesRegex(ValueError,'重复顶替'):
            match(self.bins,self.data,END)
        with self.assertRaisesRegex(ValueError,'源时钟'):
            observe(self.data,self.frames,clocks())

    def test_different_time_same_interval_rejected(self):
        self.data[4]['q']['source_timestamp_ns']=self.data[2]['q']['source_timestamp_ns']+10
        with self.assertRaisesRegex(ValueError,'重复顶替'):
            match(self.bins,self.data,END)

    def test_crossing_does_not_get_resorted(self):
        # 原实收 E2,E3,W2,W3；两路内部原序不变，且全部可单独定位。
        data=deepcopy(self.data)
        data[2],data[3]=data[3],data[2]
        for index in (2,3):
            for field in ('seq','mono','frame'):
                data[index][field]=self.data[index][field]
        with self.assertRaisesRegex(ValueError,'交错'):
            match(self.bins,data,END)

    def test_same_cycle_reversed_rejected(self):
        data=self.data[:1]+self.data[2:0:-1]+self.data[3:]
        with self.assertRaisesRegex(ValueError,'交错'):
            match(self.bins,data,END)

    def test_quantization_or_frame_edge_is_unresolved(self):
        for k,source in [(0,self.bins[0]['low']),(0,self.bins[0]['high']),
                         (2,self.bins[2]['low']-100),(2,self.bins[2]['high']),(11,END)]:
            data=deepcopy(self.data)
            data[k]['q']['source_timestamp_ns']=source
            with self.assertRaises(ValueError):
                match(self.bins,data,END)

    def test_glog_missing_divergent_or_cross_thread(self):
        with self.assertRaises(ValueError):
            pair_logs(self.native,self.glog.replace(b'error_code:4',b'error_code:5',1))
        for old,new in ((b' 12 move_base.cpp:3226',b' 13 move_base.cpp:3226'),
                        (b'setlimitok:1',b'setlimitok:0'),(b':3204]',b':3203]'),
                        (b'sleep 0 of',b'sleep 2 of')):
            with self.assertRaises(ValueError):
                brackets(pair_logs(self.native.replace(old,new,1),self.glog.replace(old,new,1)))

    def test_counter_transition_reset_and_wrong_cdr(self):
        native,glog,data,_=fabricated((4,)*11+(0,4))
        spans=brackets(pair_logs(native,glog))
        self.assertEqual(match(spans,data,END)['complete_pairs'],12)
        self.assertEqual(spans[-1]['index'],0)
        data[19]['value']=decode(W,packet(W,0,0))
        with self.assertRaisesRegex(ValueError,'等待 CDR'):
            match(spans,data,END)
        with self.assertRaisesRegex(ValueError,'E 字节'):
            decode(E,packet(W,0,0))

    def test_bad_clock_gid_source_and_same_subscription(self):
        for field,value in [('take_wall_ns',DAY+1000),('source_timestamp_ns',None),
                            ('publishers_at_callback',[['/','move_base',TYPES[E],'00'*24]]),
                            ('round_clock_end_ns',10**18),('round',1)]:
            data=deepcopy(self.data)
            data[1]['q'][field]=value
            with self.assertRaises(ValueError):
                observe(data,self.frames,clocks())


if __name__=='__main__':
    unittest.main()
