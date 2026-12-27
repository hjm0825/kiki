"""Pure in-memory counterexamples. No services or recorded runs."""
from contextlib import nullcontext
from datetime import datetime
from io import BytesIO
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import wait_terminal_review as review
from wait_terminal_review import CODE, WAIT, DRAIN, ZONE, log_window, terminal, align, inspect_frames

WALL = int(datetime(2026,12,26,12,0,tzinfo=ZONE).timestamp())*10**9 + 500_000_000
LIMITS = (WALL-1000,WALL+1000)


def cycle(us, code=4, index=0):
    ok = int(code == 0)
    body = [(3226,f'compute_velocity_command:{ok} setlimitok:{ok}'), (3227,f'error_code:{code}')]
    if code == 4:
        body.append((3274,'error_obstacle_stop'))
        if index % 10 == 0:
            body.append((3299,f'sleep {index//10} of 5000 seconds, and replan globalpath'))
    return [f'I1226 12:00:00.{us+i:06}   9 move_base.cpp:{n}] {s}\n'.encode() for i,(n,s) in enumerate(body)]


def logs(lines):
    return b''.join(b'[move_base-3] '+line for line in lines), b''.join(lines)


def callback(topic, seq, ns, t=180000):
    return dict(sequence=seq, monotonic_ns=ns, observed_sdk_ms=t, cdr_zlib='same', source='S.monitor',
                clock='raw_only', clock_origin_ms=1000, sdk_ms=None, ros_ns=None,
                type='std_msgs/msg/Int16' if topic == CODE else 'geometry_msgs/msg/PointStamped')


def frame(t, seq, cut):
    return dict(sim_ms=t, sdk_ms=t, monotonic_ns=t*1000+500, arrived=False, failed='', task_start_ms=0,
                planning_log_read=dict(offset=cut, transferred=cut+46), wire_status=dict(last_sequence=seq),
                resources=dict(cpu_pct=34., rss_mib=100.))


def fixture():
    native, glog = logs(cycle(400000))
    a, b = frame(179950,100,0), frame(180000,102,len(native))
    b[DRAIN] = dict(ms=180000, dispatch_ms=0, sequence_before=100, sequence_after=102,
                    offset_before=0, offset_after=len(native), start_ns=180000100, end_ns=180000300)
    b['wire'] = {WAIT:[callback(WAIT,102,180000202)], CODE:[callback(CODE,101,180000201)]}
    return a,b,native,glog


class TestWindow(unittest.TestCase):
    def test_split_by_clock_not_by_log_pointer(self):
        pre = cycle(199900)
        lines = pre + cycle(399900,index=1) + cycle(699900,index=2)
        raw, glog = logs(lines)
        cycles, boundary = log_window(raw,glog,len(logs(pre)[0]),LIMITS)
        self.assertEqual(cycles,[(4,0),(4,1)])
        self.assertEqual(boundary['read_rows'],4)
        self.assertEqual(boundary['unread_before_end'],3)
        self.assertEqual(boundary['after_end_waits'],1)
        with self.assertRaises(ValueError):
            log_window(raw,glog,len(raw),LIMITS)

    def test_reset_by_success_and_every_tenth_log(self):
        lines = sum((cycle(10000+i*10000,index=i) for i in range(11)),[])
        lines += cycle(200000,code=0)+cycle(210000)
        raw, glog = logs(lines)
        checked, _ = log_window(raw,glog,len(raw),LIMITS)
        self.assertEqual(checked, [(4,i) for i in range(11)]+[(0,None),(4,0)])
        wrong = [line.replace(b'sleep 1 ',b'sleep 2 ') for line in lines]
        raw, glog = logs(wrong)
        with self.assertRaises(ValueError):
            log_window(raw,glog,len(raw),LIMITS)

    def test_refuse_unknown_order_or_loss(self):
        first, late = cycle(10000), cycle(600000)
        for lines in (cycle(500000),first[:2]+late[2:],first[:-1],first+first,first[1:]):
            raw, glog = logs(lines)
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                log_window(raw,glog,len(logs(lines[:2])[0]),LIMITS)
        raw, glog = logs(first)
        for native, gl, cut in ((raw,glog[:-1],len(raw)),(raw,glog[:-5],len(raw)),(raw,glog,len(raw)-1),(raw,glog,len(raw)+46)):
            with self.assertRaises(ValueError):
                log_window(native,gl,cut,LIMITS)

    def test_errors_and_waits_alternate_without_deduplication(self):
        expected = [(0,None),(4,0),(4,1)]
        rows = [(CODE,0,1,10),(CODE,4,2,20),(WAIT,0,3,30),(CODE,4,4,40),(WAIT,1,5,50)]
        align(expected,rows)
        for data in (rows[:-1], rows[1:], rows+[rows[-1]], rows[:3]+rows[:1]+rows[-1:],
                     rows[:-1]+[(WAIT,1,5,39)], rows[:-1]+[(WAIT,1,4,51)]):
            with self.assertRaises(ValueError):
                align(expected,data)

    def test_new_sequence_must_be_in_frame(self):
        a,b,_,_ = fixture()
        proof = terminal(a,b)
        self.assertEqual(proof['topics'], {CODE:1,WAIT:1})
        self.assertEqual([r['sequence'] for r in proof['received']], [101,102])
        self.assertEqual(proof['elapsed_ns'],200)
        for key, value in (('offset_before',1),('offset_after',b[DRAIN]['offset_after']+46),
                           ('dispatch_ms',50),('sequence_after',101),('start_ns',180000202),
                           ('end_ns',180000201),('ms',180050),('sequence_before',True)):
            x,y,_,_ = fixture()
            y[DRAIN][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                terminal(x,y)
        for key, value in (('source','S.tx'),('observed_sdk_ms',179950),('sequence',101),
                           ('monotonic_ns',180000180)):
            x,y,_,_ = fixture()
            y['wire'][WAIT][0][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                terminal(x,y)

    def test_idle_executor_is_legal_without_fabricated_reception(self):
        a,b,_,_ = fixture()
        b[DRAIN].update(sequence_before=102,start_ns=180000250)
        self.assertEqual(terminal(a,b)['received'],[])

    def test_frame_scan_real_count_decoder_contract(self):
        a,b,native,glog = fixture()
        path = Path('fake')
        readlog = dict(final=b['planning_log_read'], log_sha256=review.sha(native),
                       consumed_sha256=review.sha(native))
        run = NS(path=path,run_id='synthetic',connect=lambda:nullcontext(NS(
                 execute=lambda *args:NS(fetchone=lambda:(1,)))),
                 _sample=lambda *args:(b,{}),frames=lambda columns:iter_frames())
        sdk = dict(last_sdk_ms=180000,task_start_ms=0,steps=3601)

        def iter_frames():
            for t in range(0,179950,50):
                yield frame(t,100,0)
            yield a
            yield b

        def decode(rec):
            if rec['type'] == 'std_msgs/msg/Int16':
                return NS(data=4)
            return NS(header=NS(stamp=NS(sec=181,nanosec=0),frame_id=''),
                      point=NS(x=5000.,y=0.,z=5000.))

        fake = dict(recording_storage=NS(logs=lambda *args:[path/'glog'],
                    open_binary=lambda folder,file:BytesIO(glog if file=='glog' else native)),
                    pilot_readback=NS(decode=decode),
                    representative_wait_window=NS(monitor_offsets=lambda root,n,token,t:[w-t for w in LIMITS]))
        with patch.dict(sys.modules,fake):
            proof = inspect_frames(run,Path('origin'),4256,sdk,readlog)
            self.assertEqual((proof['cycles'],proof['errors'],proof['waits']), (1,1,1))
            self.assertEqual(proof['last_wait']['stamp_ms'],180000)
            b['wire'][WAIT][0]['clock']='simulation'
            with self.assertRaises(ValueError):
                inspect_frames(run,Path('origin'),4256,sdk,readlog)

    def test_old_attempts_and_unfinished_diagnostics_are_distinct(self):
        self.assertTrue({4249,4255} <= review.EARLIER)
        self.assertFalse({4250,4251,4252,4253,4254,4256} & review.EARLIER)

    def test_single_uses_sealed_receipt_without_opening_ledger(self):
        root = Path(__file__).resolve().parent/'s-q11-fake0000'
        n, token = 4256, 'a'*32
        runpath = root/'S/runs/tad-sim/runs'/token
        campaign = dict(slot=n, cid=review.CID, kind='retest',
                        versions=dict(planning='P1.0.0',control='C1.0.0'))
        m = dict(campaign=campaign, run_id=token, request_id=token, mode='formal',
                 binding=dict(planning=dict(values={'move_base/obs_time':5000.})),
                 formal=dict(condition_sha256=review.CID,observation_ms=180000),
                 snapshot=dict(environment_sha256='env'),events_complete=True,recording='locked',
                 step_ms=50,frame_count=3601,last_ms=180000)
        last = frame(180000,102,100)
        run = NS(path=runpath,manifest=m,status='complete',locked=True,
                 connect=lambda:nullcontext(NS(execute=lambda *args:NS(fetchone=lambda:(1,)))),
                 _sample=lambda *args:(last,{}))
        meta = review.sha(b'manifest')
        archive = dict(run=token,manifest=meta)
        proof = dict(run_id=token,result_sha256='result',archive_sha256=review.digest(archive))
        entry = dict(slot=n, origin=root.name, campaign=campaign, result='result',
                     archive=review.digest(archive),manifest=meta)
        replay = dict(token=token, mapping=dict(last=180000),entry=entry,platform='通过',
                      algorithm='证据不足',proof=review.digest(proof))
        timing = dict(token=token,slot=n,origin=root.name,samples=3601,platform='通过',manifest=meta,
                      terminal=dict(at=180000))
        log = dict(token=token,slot=n,manifest=meta,environment='env',frames=3601)
        ticket = dict(out=root.name,implementation='adapter',scope=[review.CID],stage_index=2,
                      preview_only=False)
        ready = dict(slot=n,token=token,ticket=review.digest(ticket),manifest=meta,
                     replay=review.digest(replay),log=review.digest(log),timing=review.digest(timing))
        docs = {'4256.ready':ready, 'position-4256.json':proof, 'replay-4256.json':replay,
                'dispatch':ticket, 'log-receipt-4256.json':log, '4256.json':timing,
                'sdk-execution.json':dict(steps=3601,first_sdk_ms=0,last_sdk_ms=180000,task_start_ms=0)}
        stubs = dict(history=NS(read_run=lambda folder,t:run),retention=NS(active=lambda path:False),
                     recording_storage=NS(STORE='.zstd-v1',index=lambda path:archive),
                     evidence_blocks=NS(diagnostics_active=lambda path:False))
        with patch.dict(sys.modules,stubs), patch.object(review,'read',lambda p:docs[p.name]), \
                patch.object(review,'inspect_frames',return_value={'checked':True}) as inspect, \
                patch.object(Path,'read_bytes',return_value=b'manifest'), \
                patch.object(review.sqlite3,'connect',side_effect=AssertionError('ledger opened')):
            self.assertEqual(review.review(root,n)['facts'],{'checked':True})
            last['arrived']=True
            self.assertNotIn('facts',review.review(root,n))
            self.assertEqual(inspect.call_count,1)
            last[DRAIN] = {}
            with self.assertRaises(ValueError):
                review.review(root,n)
            del last[DRAIN]
            ready['log']='wrong'
            with self.assertRaises(ValueError):
                review.review(root,n)

    def test_closed_tracks_all_later_positions_and_pending(self):
        import json
        import sqlite3
        root = Path(__file__).resolve().parent/'s-q11-fake0000'
        checkpoint = dict(source=root.name,before_after_equal=True,services=[],pending_attempts=[],
                          sha256={'S/runs/tad-sim/batches.sqlite':review.sha(b'closed')},
                          batch='ledger',records=[])
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE slots (batch, cid, slot, kind, result)')
        for n in sorted(review.EARLIER | set(range(4250,4257))):
            kind = 'original' if n<4000 else ('diagnostic' if 4248<=n<=4254 else 'retest')
            result = dict(run_id=str(n),platform='证据不足',algorithm='证据不足')
            if n == 4254:
                value = None
            else:
                value = json.dumps(result)
                checkpoint['records'].append(dict(slot=n,kind=kind,token=str(n),source='origin',
                                                 result_digest=review.digest(result)))
            db.execute('INSERT INTO slots VALUES(?,?,?,?,?)',('ledger',review.CID,n,kind,value))
        with patch.object(review,'read',return_value=checkpoint), \
                patch.object(Path,'open',return_value=BytesIO(b'closed')), \
                patch.object(review.sqlite3,'connect',return_value=db) as connect:
            jobs, report = review.closed(root)
            self.assertIn('?mode=ro&immutable=1', connect.call_args.args[0])
            self.assertEqual([r[0] for r in jobs],[4250,4251,4252,4253,4256])
            self.assertEqual(report['pending'],[4254])
            self.assertEqual({i['slot'] for i in report['prior']}, review.EARLIER)
            checkpoint['services'] = ['active']
            with self.assertRaises(ValueError):
                review.closed(root)


if __name__ == '__main__':
    unittest.main()
