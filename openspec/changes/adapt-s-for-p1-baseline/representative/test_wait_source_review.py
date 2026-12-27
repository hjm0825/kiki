"""只生成内存中的 CDR、监视记录及双日志。不读实录、库或硬件。"""
import base64
from copy import deepcopy
from datetime import datetime
import json
import struct
import unittest
import zlib

from block_review import count_item
from wait_order_trace import decode, TYPES
from wait_pause_review import strict_order
from wait_source_review import Collector, CODE, WAIT, ZONE, publisher_snapshots
from wait_terminal_review import log_window, parse

MS = 10**6
BASE = int(datetime(2026,12,31,23,59,59,tzinfo=ZONE).timestamp())*10**9 + 800*MS
MONO = 10000*MS


def raw_msg(topic,code,at):
    if topic==CODE:
        payload = struct.pack('<hxx',code)
    else:
        sec,ms = divmod(1000+at,1000)
        payload = struct.pack('<iII4xddd',sec,ms*MS,1,5000.,0.,5000.)
    return base64.b64encode(zlib.compress(b'\x00\x01\x00\x00'+payload)).decode()


def log(ns,line,body):
    t = datetime.fromtimestamp(ns//10**9,ZONE)
    return f"I{t:%m%d %H:%M:%S}.{ns%10**9//1000:06d} 11 move_base.cpp:{line}] {body}\n".encode()


def frame_end(t):
    return MONO+(t+(2000 if t>100 else 0))*MS


class Case:
    def __init__(self,tail=True,writer_name='move_base'):
        self.rows = [dict(ms=t,stamp=frame_end(t)) for t in range(0,401,50)]
        self.claim = dict(status='resumed',begin_ns=MONO+101*MS,end_ns=MONO+2101*MS)
        self.data = Collector(writer_name=writer_name)
        self.errors,self.waits = [],[]
        # 日志毫秒、错误码、分段下标、归档帧、观察帧、收取毫秒、仿真源戳。
        plan = [(60,0,None,100,100,95,None), (150,4,0,150,100,2120,100),
                (200,4,1,150,100,2121,100), (2170,3,None,200,200,2180,None),
                (2210,4,2,250,200,2220,200), (2260,0,None,300,300,2270,None),
                (2310,4,0,350,300,2320,300)]
        if tail:
            plan.append((2450,4,1,None,None,None,None))
        glog = native = b''
        cut = seq = 0
        for cycle,(when,code,k,t,obs,take,at) in enumerate(plan,1):
            line_at = BASE+when*MS
            lines = [log(line_at,3226,f'compute_velocity_command:{int(not code)} setlimitok:1'),
                     log(line_at,3227,f'error_code:{code}')]
            if k is not None:
                lines.append(log(line_at+1000,3274,'error_obstacle_stop'))
                if k%10==0:
                    lines.append(log(line_at+2000,3299,'sleep 0 of 5000 seconds, and replan globalpath'))
            for line in lines:
                glog += line
                native += b'[move_base-1] '+line
            if t is None:
                continue
            cut = len(native)
            for name in ((CODE,) if k is None else (CODE,WAIT)):
                seq += 3
                src = line_at+(-10000 if name==CODE else 10000)
                taken = take*MS+(0 if name==CODE else 50000)
                meta = dict(source_timestamp_ns=src,received_timestamp_ns=src+1000,
                            publication_sequence_number=None,take_mono_ns=MONO+taken,
                            take_wall_ns=BASE+taken+10,round=10*cycle,phase='pre' if obs<t else 'post',
                            timeout_ns=500000 if cycle==2 else 0,
                            round_started_ns=MONO+take*MS-10000,round_wall_ns=BASE+take*MS-9950,
                            round_clock_end_ns=MONO+take*MS-9900,sim_ms=float(t))
                gid = ('ab' if name==CODE else 'cd')*16+'00'*8
                meta['publishers_at_callback'] = [['/',writer_name,TYPES[name],gid]]
                rec = dict(source='S.monitor',clock='raw_only',clock_origin_ms=1000,sdk_ms=None,ros_ns=None,
                           type=TYPES[name],observed_sdk_ms=float(obs),sequence=seq,monotonic_ns=MONO+taken+1000,
                           cdr_zlib=raw_msg(name,code,at),q26_observer=meta)
                self.data.record(name,rec,t,frame_end(t-50),frame_end(t))
                msg = decode(name,rec)
                if name==CODE:
                    self.errors.append(dict(code=msg,sequence=seq,monotonic_ns=rec['monotonic_ns'],
                                            observed_ms=obs,frame_ms=t))
                else:
                    self.waits.append(count_item(rec,msg,t,k))
        self.lines = parse(glog,False)
        self.glog,self.native,self.cut = glog,native,cut
        self.cycles,self.window = log_window(native,glog,cut,(BASE+2400*MS-1000,BASE+2400*MS+1000))

    def wire(self,name,index):
        return self.data.wire[name][index][0]

    def meta(self,name,index):
        return self.wire(name,index)['q26_observer']

    def attach_clocks(self,pressure=(200,800),native=(300,900)):
        # 先 mono、后 wall 的样本，其观测差大于本例真实偏移。
        o = BASE-MONO
        stamp = self.rows[-1]['stamp']
        self.window['wall_bounds_ns'] = [stamp+o+min(pressure[0],native[0]),
                                        stamp+o+max(pressure[1],native[1])]
        self.clock_limits = {
            name:dict(samples=2,first_mono_ns=MONO-1,last_mono_ns=stamp+1,
                      min_sample_upper_ns=o+a,max_sample_upper_ns=o+b)
            for name,(a,b) in [('pressure',pressure),('native-waits',native)]}

    def review(self):
        return self.data.review(self.cycles,self.lines,self.window,self.errors,self.waits,self.rows,self.claim,
                                clock_limits=getattr(self,'clock_limits',None))


class TestSource(unittest.TestCase):
    def fail_as(self,c,kind):
        result = c.review()
        self.assertFalse(result['ok'])
        self.assertIn(kind,{v['kind'] for v in result['conflicts']},result)
        json.dumps(result,allow_nan=False)
        return result

    def test_year_change_pause_success_reset_and_tail(self):
        for tail in (True,False):
            c = Case(tail)
            r = c.review()
            self.assertTrue(r['ok'],r)
            self.assertEqual((r['cycles'],r['waits'],r['observed_rounds']),(7,4,7))
            self.assertEqual((c.cycles[0],c.cycles[4],c.cycles[-1]),((0,None),(4,2),(4,0)))
            self.assertEqual(c.window['after_end_waits'],int(tail))
            self.assertEqual(r['pause'][WAIT]['source']['during'],2)
            self.assertEqual(r['pause'][WAIT]['wire']['during'],0)
            self.assertEqual(r['pause'][WAIT]['take']['after'],4)
            self.assertEqual(r['unavailable'][CODE]['publication_sequence_number'],7)
            self.assertEqual(r['minimum_margins']['E_to_upper']['ns'],10000)
            self.assertEqual(r['minimum_margins']['W_from_lower']['ns'],7000)
            self.assertEqual(r['received_reverse'],[])
            json.dumps(r,allow_nan=False)

    def test_frozen_same_payload_cannot_replace_next_by_repeating_first(self):
        c = Case()
        self.assertEqual(c.wire(WAIT,0)['cdr_zlib'],c.wire(WAIT,1)['cdr_zlib'])
        c.meta(WAIT,1)['source_timestamp_ns'] = c.meta(WAIT,0)['source_timestamp_ns']
        strict_order(c.cycles,c.errors,c.waits)
        r = self.fail_as(c,'duplicate_source')
        self.assertTrue(any(z['cycle']==3 and z['kind']=='publication_window' for z in r['conflicts']))

    def test_same_error_payload_outside_own_cycle(self):
        c = Case()
        c.meta(CODE,2)['source_timestamp_ns'] = c.meta(CODE,1)['source_timestamp_ns']
        self.fail_as(c,'duplicate_source')
        self.fail_as(c,'publication_window')

    def test_collision_in_control_log_microsecond_is_inconclusive(self):
        for name,index,when in ((CODE,1,150*MS),(WAIT,0,150*MS+2999),
                                (WAIT,0,150*MS+3000),(WAIT,1,200*MS+1000)):
            c = Case()
            c.meta(name,index)['source_timestamp_ns'] = BASE+when
            self.fail_as(c,'publication_window')

    def test_wait_later_than_next_error_before_next_control_line(self):
        c = Case()
        c.meta(WAIT,0).update(source_timestamp_ns=BASE+200*MS-5000,
                              received_timestamp_ns=BASE+200*MS-4000)
        self.fail_as(c,'publication_window')
        self.fail_as(c,'source_order')

    def test_missing_optional_evidence_is_never_manufactured(self):
        for missing in (None,0):
            c = Case()
            c.meta(CODE,0).update(received_timestamp_ns=missing,publication_sequence_number=missing)
            r = c.review()
            self.assertTrue(r['ok'],r)
            self.assertEqual(r['unavailable'][CODE]['received_timestamp_ns'],1)
            self.assertEqual(r['pause'][CODE]['received']['unknown'],1)
            self.assertEqual(r['first']['observer']['received_timestamp_ns'],missing)
            c.meta(CODE,0)['source_timestamp_ns'] = missing
            self.fail_as(c,'source_missing')

    def test_reverse_dds_is_distinct_from_raw_callbacks(self):
        c = Case()
        c.meta(CODE,1)['received_timestamp_ns'] = BASE+151*MS
        r = c.review()
        self.assertTrue(r['ok'],r)
        self.assertEqual(len(r['received_reverse']),1)
        c.meta(CODE,1)['received_timestamp_ns'] = BASE+149*MS
        self.fail_as(c,'received_clock')

    def test_old_uninstrumented_not_claimed_as_new(self):
        c = Case()
        del c.wire(CODE,0)['q26_observer']
        self.fail_as(c,'metadata_missing')
        c = Case()
        del c.meta(WAIT,2)['publication_sequence_number']
        self.fail_as(c,'metadata_missing')

    def test_invalid_values_and_frame_placement(self):
        cases = [('take_wall_ns',BASE,'take_clock'),('round_started_ns',MONO,'take_frame'),
                 ('timeout_ns',-1,'metadata_invalid'),('round',True,'metadata_invalid'),
                 ('sim_ms',100,'phase'),('phase','post','phase'),('timeout_ns',2,'round_order'),
                 ('take_mono_ns',MONO,'take_frame'),('received_timestamp_ns',BASE+5000*MS,'received_clock')]
        for key,value,kind in cases:
            with self.subTest(key=key):
                c = Case()
                c.meta(WAIT,0)[key] = value
                self.fail_as(c,kind)

    def test_wrong_observed_time_cannot_be_fixed_by_source(self):
        c = Case()
        c.waits[0]['observed_ms'] = 150
        self.fail_as(c,'input')
        c = Case()
        del c.data.wire[WAIT][1]
        self.fail_as(c,'count')

    def test_timeout_and_step_phase_limits(self):
        c = Case()
        c.meta(CODE,0)['timeout_ns'] = 2_000_001
        self.fail_as(c,'timeout')
        c = Case()
        c.meta(CODE,1)['timeout_ns'] = 5_000_001
        self.fail_as(c,'timeout')
        c = Case()
        for topic,k,projection in ((CODE,1,c.errors[1]),(WAIT,0,c.waits[0])):
            c.meta(topic,k)['phase'] = 'post'
            c.wire(topic,k)['observed_sdk_ms'] = projection['observed_ms'] = 150
        self.fail_as(c,'phase_order')

    def test_clock_cannot_move_before_sim_stamp_became_possible(self):
        c = Case()
        # 声称使用了 100 ms 的 /clock，却早于 50 ms 帧结束。
        c.meta(WAIT,0)['source_timestamp_ns'] = BASE+49*MS
        self.fail_as(c,'before_sim_clock')

    def test_channel_and_raw_evidence_never_reordered(self):
        c = Case()
        e = c.wire(CODE,2)
        w = c.wire(WAIT,0)
        w['sequence'],e['sequence'] = e['sequence'],w['sequence']
        c.errors[2]['sequence'] = e['sequence']
        c.waits[0]['sequence'] = w['sequence']
        with self.assertRaises(ValueError):
            strict_order(c.cycles,c.errors,c.waits)
        self.fail_as(c,'wire_order')
        c = Case()
        c.meta(CODE,1)['publication_sequence_number'] = 7
        c.meta(CODE,2)['publication_sequence_number'] = 7
        self.fail_as(c,'publisher_sequence')
        c.meta(CODE,2)['publication_sequence_number'] = 9
        self.fail_as(c,'publisher_sequence')
        c.meta(CODE,2)['publication_sequence_number'] = 8
        self.assertTrue(c.review()['ok'])

    def test_same_round_reuse_and_time_travel(self):
        c = Case()
        c.meta(CODE,2)['round'] = c.meta(CODE,1)['round']
        self.fail_as(c,'repeat_subscription')
        c = Case()
        c.meta(CODE,2)['round'] = 5
        self.fail_as(c,'round_order')
        c = Case()
        c.meta(CODE,2)['take_mono_ns'] = c.meta(WAIT,0)['take_mono_ns']
        self.fail_as(c,'take_order')

    def test_unread_control_and_missing_line_and_spurious_success(self):
        c = Case()
        c.window['unread_before_end'] = 1
        self.fail_as(c,'input')
        c = Case()
        c.lines.pop(2)
        self.fail_as(c,'input')
        c = Case()
        c.cycles[1] = (0,None)
        self.fail_as(c,'input')

    def test_monitor_minimum_is_not_a_lower_limit_for_take(self):
        c = Case()
        c.attach_clocks()
        q = c.meta(CODE,0)
        old_min = c.window['wall_bounds_ns'][0]-c.rows[-1]['stamp']
        self.assertLess(q['take_wall_ns']-q['take_mono_ns'],old_min)
        old_window = deepcopy(c.window)
        got = c.review()
        self.assertTrue(got['ok'],got)
        self.assertEqual(c.window,old_window)
        self.assertEqual(got['round_clock']['monitor_samples'],c.clock_limits)
        self.assertEqual(got['round_clock']['observed'],7)
        self.assertEqual(got['round_clock']['max_round_width_ns'],100)
        self.assertEqual(got['round_clock']['round_envelope_ns'],[BASE-MONO-50,BASE-MONO+50])
        self.assertEqual(got['source_offsets_ns'],[BASE-MONO-50,BASE-MONO+900])
        self.assertEqual(got['clock_offsets_ns'],[BASE-MONO+200,BASE-MONO+900])

    def test_clock_adjustment_between_rounds_is_not_a_shared_offset(self):
        c = Case()
        c.attach_clocks()
        for k,i in [(CODE,1),(WAIT,0)]:
            q = c.meta(k,i)
            q['round_wall_ns'] -= 5000
            q['take_wall_ns'] -= 5000
        result = c.review()
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['round_clock']['round_envelope_ns'],[BASE-MONO-5050,BASE-MONO+50])

    def test_same_round_both_takes_must_be_simultaneously_possible(self):
        c = Case()
        q = c.meta(WAIT,0)
        q['take_wall_ns']+=1000
        self.assertTrue(c.review()['ok'])  # 仍有唯一的共同偏移
        q['take_wall_ns']+=1
        failed = self.fail_as(c,'round_clock')
        self.assertEqual(failed['conflicts'][0]['cycle'],2)
        self.assertEqual(failed['conflicts'][0]['round'],20)

    def test_bad_local_bracket_even_when_monitor_accepts_it(self):
        c = Case()
        q = c.meta(CODE,0)
        q['take_wall_ns']-=100
        self.assertGreaterEqual(q['take_wall_ns'],q['take_mono_ns']+BASE-MONO-1000)
        self.fail_as(c,'take_clock')
        c = Case()
        c.meta(CODE,0)['round_clock_end_ns'] = c.meta(CODE,0)['round_started_ns']-1
        self.fail_as(c,'take_clock')
        c = Case()
        c.meta(CODE,0)['round_clock_end_ns'] = c.meta(CODE,0)['take_mono_ns']+1
        self.fail_as(c,'take_clock')

    def test_duplicate_round_anchors_cannot_differ(self):
        for field in ('round_wall_ns','round_started_ns','round_clock_end_ns'):
            c = Case()
            c.meta(WAIT,0)[field]+=1
            self.fail_as(c,'round_anchor')
            c = Case()
            del c.meta(WAIT,0)[field]
            self.fail_as(c,'metadata_missing')

    def test_channels_are_separate_and_require_consistent_coverage(self):
        c = Case()
        c.attach_clocks(pressure=(200,300),native=(300,900))
        q = c.meta(CODE,0)
        q['round_wall_ns']+=500
        q['take_wall_ns']+=500
        failed = self.fail_as(c,'monitor_ceiling')
        self.assertEqual([e['channel'] for e in failed['conflicts']],['pressure'])
        c = Case()
        c.attach_clocks()
        del c.clock_limits['native-waits']
        self.fail_as(c,'input')
        c = Case()
        c.attach_clocks()
        c.clock_limits['pressure']['last_mono_ns']=c.rows[-1]['stamp']
        self.fail_as(c,'input')
        c = Case()
        c.attach_clocks()
        c.clock_limits['native-waits']['max_sample_upper_ns']+=1
        self.fail_as(c,'input')

    def test_pause_wall_edge_unresolved_and_receipt_mono_unchanged(self):
        c = Case()
        c.attach_clocks()
        c.claim['begin_ns']=c.meta(CODE,1)['source_timestamp_ns']-(BASE-MONO)
        c.claim['end_ns']=c.claim['begin_ns']+2_000_000_000
        result=c.review()
        self.assertTrue(result['ok'])
        self.assertEqual(result['pause'][CODE]['source']['boundary_unknown'],1)
        self.assertEqual(result['pause'][CODE]['wire']['boundary_unknown'],0)

    def test_snapshots_separate_channel_endpoints_without_message_identity(self):
        c = Case()
        p = c.review()['publishers']
        self.assertTrue(p['ok'])
        self.assertFalse(p['message_gid_verified'])
        self.assertFalse(p['synthetic'])
        self.assertEqual((p['namespace'],p['writer_name']),('/','move_base'))
        for name,n in ((CODE,7),(WAIT,4)):
            t = p['topics'][name]
            self.assertEqual((t['callbacks'],t['verified'],t['type']),(n,n,TYPES[name]))
            self.assertEqual(t['endpoint_gid'],c.meta(name,0)['publishers_at_callback'][0][3])
        a = {topic:[r for r,*_ in channel] for topic,channel in c.data.wire.items()}
        self.assertTrue(publisher_snapshots(a)['ok'])
        a[WAIT]=[]
        self.assertEqual(publisher_snapshots(a)['conflicts'][0]['kind'],'publisher_unobserved')

    def test_missing_duplicate_or_malformed_graph(self):
        for graph,reason in ((None,'publisher_snapshot_missing'),([],'publisher_count'),
                             ([[],[]],'publisher_count'),([None],'publisher_entry'),
                             ([['/','move_base',TYPES[CODE]]],'publisher_entry')):
            c = Case()
            c.meta(CODE,4)['publishers_at_callback']=graph
            self.fail_as(c,reason)
        c = Case()
        del c.meta(WAIT,0)['publishers_at_callback']
        self.fail_as(c,'publisher_snapshot_missing')
        c = Case()
        graph = c.meta(WAIT,2)['publishers_at_callback']
        graph.append(graph[0])
        self.fail_as(c,'publisher_count')

    def test_namespace_name_discovery_and_type(self):
        for k,value,reason in ((0,'/other','publisher_identity'),(0,'','publisher_identity'),
                                (1,'monitor_probe_source','publisher_identity'),
                                (1,'_NODE_NAME_UNKNOWN_','publisher_unknown'),
                                (1,'/move_base','publisher_identity'),(1,'','publisher_identity'),
                                (2,TYPES[WAIT],'publisher_identity')):
            c = Case()
            c.meta(CODE,0)['publishers_at_callback'][0][k]=value
            failed=self.fail_as(c,reason)
            self.assertEqual(failed['conflicts'][0]['sequence'],c.wire(CODE,0)['sequence'])

    def test_humble_24_byte_gid_nonzero_canonical_and_stable(self):
        for gid in ('','1'*32,'0'*48,'0'*47,'0'*49,'A'*48,'z'*48,'aa '*16):
            c = Case()
            c.meta(WAIT,1)['publishers_at_callback'][0][3]=gid
            self.fail_as(c,'publisher_gid')
        c = Case()
        c.meta(WAIT,1)['publishers_at_callback'][0][3]='ba'*24
        self.fail_as(c,'publisher_changed')
        c = Case()
        for k in range(4):
            c.meta(WAIT,k)['publishers_at_callback'][0][3]=c.meta(CODE,0)['publishers_at_callback'][0][3]
        self.fail_as(c,'publisher_reused')

    def test_only_explicit_probe_identity_allowed_outside_formal(self):
        with self.assertRaises(ValueError):
            Collector(writer_name='_NODE_NAME_UNKNOWN_')
        c = Case(writer_name='monitor_probe_source')
        self.assertTrue(c.review()['ok'])
        self.assertTrue(c.review()['publishers']['synthetic'])
        c.attach_clocks()
        self.fail_as(c,'input')

    def test_deterministic_without_mutating_input(self):
        c = Case()
        before = deepcopy(c.data.wire)
        self.assertEqual(c.review(),c.review())
        self.assertEqual(before,c.data.wire)


if __name__=='__main__':
    unittest.main()
