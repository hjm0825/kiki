"""Synthetic, deterministic Q26 read/receive boundary. Never launch ROS or read a run."""
from types import MethodType, SimpleNamespace as NS
import unittest

from adapter import log_tail
import representative_wait_window as policy
import test_terminal_wait as base
import test_wait_observer_snapshot as snapshot
import test_wait_window_integration as window

E,W=snapshot.E,snapshot.W
TYPES={E:'std_msgs/msg/Int16',W:'geometry_msgs/msg/PointStamped'}
LAST=window.END_MS
BACKLOG=b'[INFO] [launch]: synthetic backlog\n'
EXIT=b'[INFO] [launch]: synthetic exit\n'


class Schedule:
    """One prior pair and one controlled late pair. Only the second cycle is varied."""
    def __init__(self,case,*,clause='Q26.8',cross=False):
        self.case=case
        self.clock=snapshot.Clock()
        self.clock.now=185.49
        self.clock.time_ns=lambda: window.BASE_NS+round(self.clock.now*1e9)
        self.events=[]
        self.pending=[]
        self.read_count=0
        self.event_hooks={}
        self.ms=LAST-50 if cross else LAST
        self.run=r=window.WindowRun(case,clause=clause,pre=(4,),post=())
        r.frame(self.ms-50,185_440_000_000)
        r.push(E,ms=self.ms-50,seq=99,ns=185_410_000_000)
        r.push(W,ms=self.ms-50,seq=100,ns=185_411_000_000)
        self.h=h=base.DeadlineDrain()
        self.runtime=s=h.fixture(log=b'',start=2250,delta=self.ms-2250,clause=clause)
        # Keep the real append-only reader, including tell(), half-line rollback and transfer counts.
        s.traffic_log=log_tail.open_log(r.native,True)
        case.addCleanup(s.traffic_log.close)
        # Read as complete lines, not .read(), which can bypass _LogInput.readinto.
        s._traffic_checks()
        self.read_count=0
        case.assertEqual(log_tail.receipt(s.traffic_log)['transferred'],r.cut)
        case.assertEqual(s.traffic_log.tell(),r.cut)
        with r.native.open('ab') as stream:
            stream.write(BACKLOG)
        original=s.traffic_log
        def readline():
            line=original.readline()
            if line==BACKLOG:
                # Actual _traffic_checks() is midway through reading this frame.
                self.signal('within_read')
            return line
        s.traffic_log=NS(readline=readline,tell=original.tell,seek=original.seek,raw=original.raw)
        s.lease.wall=self.clock.now
        s.lease.stamp=(s.sim_ms+1000)/1000
        s.wire.sdk_ms=s.sim_ms
        s.wire.node=NS(get_publishers_info_by_topic=snapshot.endpoint)
        s.wire.watched.update([E,W])
        s.wire.since.update({E:0.,W:0.})
        impl=snapshot.load(self.clock)()
        type(s).step.__globals__.update(time=self.clock,log_tail=NS(receipt=self.receipt))
        s._spin=MethodType(type(impl)._spin,s)
        if clause=='Q26.8':
            s.representative.cid=snapshot.CID
            obs=impl._wait_observer
            obs._wire=s.wire
            obs._wait_for_ready_callbacks=self.ready
            s.executor=s._wait_observer=obs
        else:
            # Humble's public iterator is reused until exhausted by _drain_ready.
            self.iterator=None
            s.executor=NS(spin_once=lambda timeout_sec:self.clock.advance(timeout_sec),
                          wait_for_ready_callbacks=self.next_handler)
        tick=s._task_tick
        def on_tick(stamp):
            tick(stamp)
            self.signal('after_post')
        s._task_tick=on_tick
        read=s._traffic_checks
        def read_log():
            self.read_count+=1
            self.signal('read'+str(self.read_count))
            result=read()
            self.signal('cut'+str(self.read_count))
            return result
        s._traffic_checks=read_log

    def signal(self,name):
        self.clock.advance(.000010)
        self.events.append((name,self.clock.monotonic_ns()))
        if name in self.event_hooks:
            self.event_hooks.pop(name)()

    def receipt(self,stream):
        value=log_tail.receipt(stream)
        self.signal('after_receipt')
        self.clock.advance(.000010)
        return value

    def ready(self,*,timeout_sec):
        obs=getattr(self.runtime,'_wait_observer',None)
        post=obs and obs._phase=='post' and timeout_sec==0.
        if post:
            self.signal('before_ready')
        current,self.pending=self.pending,[]
        if post:
            self.signal('ready_fixed')
        if not obs and self.read_count:
            self.signal('drain'+str(self.read_count)+'_fixed')
        if not current:
            self.clock.advance(timeout_sec)
            raise TimeoutError
        for name,when,ms in current:
            def save(data,name=name,ms=ms):
                self.signal('take_E' if name==E else 'take_W')
                self.runtime.wire.save(name,None,'S.monitor',data,TYPES[name])
                rec=self.runtime.wire.rows[name][-1]
                sec,nano=divmod((int(ms)+1000)*1_000_000,10**9)
                msg=NS(data=4) if name==E else NS(
                    header=NS(frame_id='',stamp=NS(sec=sec,nanosec=nano)),point=NS(x=5000.,y=0.,z=5000.))
                self.run.recorded[id(rec)]=msg
            if obs:
                info=dict(source_timestamp=when,received_timestamp=when+100,publication_sequence_number=2)
                handler=snapshot.callback(obs,name,info=info,write=save)
            else:
                handler=snapshot.handler(lambda fn=save:fn(b'synthetic'))
            yield handler,None,None

    def next_handler(self,*,timeout_sec):
        if self.iterator is None:
            self.iterator=self.ready(timeout_sec=timeout_sec)
        try:
            return next(self.iterator)
        except (TimeoutError,StopIteration):
            self.iterator=None
            raise TimeoutError from None

    def publish(self,topic):
        self.signal('E' if topic==E else 'W')
        self.pending.append((topic,self.clock.time_ns(),self.runtime.sim_ms))

    def write_cycle(self,*,split=False):
        self.signal('log')
        t=self.clock.monotonic_ns()
        # Second wait in one continuous branch. Only the first emits a 3299 counter.
        raw=window.log_cycles([(4,t-100_000_000),(4,t)])[1]
        native=window.raw_copy(raw)
        with self.run.log.open('ab') as stream:
            stream.write(raw)
        with self.run.native.open('ab') as stream:
            stream.write(native[:-6] if split else native)
        if split:
            def rest():
                with self.run.native.open('ab') as stream:
                    stream.write(native[-6:])
            self.event_hooks['after_receipt']=rest

    def pair(self,*,split=False):
        self.publish(E)
        self.write_cycle(split=split)
        self.publish(W)

    def step(self,ms=None,*,close_line=True):
        ms=self.ms if ms is None else ms
        f=self.runtime.step(ms,[])
        self.events.append(('frame',f['monotonic_ns']))
        if ms==LAST:
            self.signal('after_frame')
            if close_line:
                with self.run.native.open('ab') as stream:
                    stream.write(EXIT)
        row=self.run.frame(ms,f['monotonic_ns'])
        for name in ('wire','wire_status','wait_terminal_drain','monotonic_ns','task_start_ms',
                     'arrived','failed','planning_log_read'):
            if name in f:
                row[name]=f[name]
        self.case.assertEqual(self.h.events.count(('tick',ms+1000)),1)
        self.case.assertEqual(len(self.runtime.history)*2,len(self.h.sent))
        return f

    def compare(self,f,expected):
        raw=self.run.native.read_bytes()
        glog=self.run.log.read_bytes()
        cut=f['planning_log_read']['offset']
        self.case.assertLessEqual(cut,f['planning_log_read']['transferred'])
        b=policy.branch_rows(raw[:cut],native=True)
        a=policy.branch_rows(raw[cut:],native=True)
        g=policy.branch_rows(glog,native=False)
        self.case.assertEqual((len(b),len(a),len(g)),expected)
        self.case.assertEqual([r[1] for r in b+a],[r[1] for r in g])
        self.case.assertEqual(window.raw_copy(glog),raw.replace(BACKLOG,b'').removesuffix(EXIT))
        self.case.assertEqual(raw.count(BACKLOG),1)
        self.case.assertFalse(self.event_hooks)

    def order(self,*tags):
        times=[next(t for name,t in self.events if name==tag) for tag in tags]
        self.case.assertTrue(all(a<b for a,b in zip(times,times[1:])),self.events)


class TerminalGap(unittest.TestCase):
    def rejected(self,s,f,reason='两份原始控制、错误与等待日志不符'):
        with self.assertRaisesRegex(ValueError,reason):
            s.run.review()
        self.assertEqual(s.run.boundary.call_count,1)
        self.assertEqual(f['monotonic_ns'],s.run.terminal['monotonic_ns'])

    def test_q268_pair_ready_before_last_zero_wait(self):
        s=Schedule(self)
        s.event_hooks['before_ready']=s.pair
        f=s.step()
        s.compare(f,(7,0,7))
        self.assertEqual([(f['wire'][k][0]['sequence'],f['wire'][k][0]['q26_observer']['phase'])
                          for k in (E,W)],[(101,'post'),(102,'post')])
        self.assertEqual(s.pending,[])
        self.assertEqual(s.run.review()['calls'],2)
        self.assertEqual(s.run.boundary.call_count,0)

    def test_q268_pair_ready_after_ready_snapshot_or_during_read(self):
        for edge in ('ready_fixed','after_post','read1','within_read'):
            with self.subTest(edge=edge):
                s=Schedule(self)
                s.event_hooks[edge]=s.pair
                f=s.step()
                s.order('ready_fixed','E','log','W','cut1','after_receipt','frame')
                s.compare(f,(7,0,7))
                self.assertEqual([n for n,*_ in s.pending],[E,W])
                self.assertEqual(f['wire'],{})
                self.assertNotIn('wait_terminal_drain',f)
                self.assertEqual(s.run.native.read_bytes()[f['planning_log_read']['offset']:],EXIT)
                if edge=='within_read':
                    s.order('read1','within_read','E','log','W','cut1')
                self.rejected(s,f)

    def test_q268_only_error_ready(self):
        s=Schedule(self)
        s.event_hooks['before_ready']=lambda:s.publish(E)
        s.event_hooks['ready_fixed']=lambda:(s.write_cycle(),s.publish(W))
        f=s.step()
        s.order('E','ready_fixed','log','W','take_E','cut1','frame')
        s.compare(f,(7,0,7))
        self.assertEqual(list(f['wire']),[E])
        self.assertEqual([n for n,*_ in s.pending],[W])
        self.rejected(s,f)

    def test_cross_frame_keeps_real_pre_phase_and_previous_observation(self):
        s=Schedule(self,cross=True)
        s.event_hooks['before_ready']=lambda:s.publish(E)
        s.event_hooks['ready_fixed']=lambda:(s.write_cycle(),s.publish(W))
        first=s.step()
        second=s.step(LAST)
        s.compare(second,(7,0,7))
        self.assertEqual(list(first['wire']),[E])
        self.assertEqual(list(second['wire']),[W])
        w=second['wire'][W][0]
        self.assertEqual((w['observed_sdk_ms'],w['q26_observer']['sim_ms'],w['q26_observer']['phase']),
                         (LAST-50,LAST,'pre'))
        self.assertLess(first['monotonic_ns'],w['monotonic_ns'])
        self.assertEqual(s.run.review()['calls'],2)
        self.assertEqual(s.run.boundary.call_count,0)

    def test_unread_before_frame_is_not_after_frame(self):
        for clause in ('Q26.8','Q26.1'):
            with self.subTest(clause=clause):
                s=Schedule(self,clause=clause)
                s.event_hooks['after_receipt']=s.pair
                f=s.step()
                s.order('cut1','after_receipt','E','log','W','frame')
                s.compare(f,(4,3,7))
                if clause=='Q26.1':
                    self.assertIsNone(f['wait_terminal_drain']['second'])
                self.rejected(s,f,'附加等待日志与末帧时序不清')

    def test_half_line_keeps_byte_boundary_and_rejects_split_cycle(self):
        s=Schedule(self)
        s.event_hooks['after_post']=lambda:s.pair(split=True)
        f=s.step()
        s.compare(f,(6,1,7))
        read=f['planning_log_read']
        self.assertGreater(read['transferred'],read['offset'])
        self.rejected(s,f,'等待日志截断或缺失')

    def test_genuine_after_frame_branch_is_distinct(self):
        s=Schedule(self)
        s.event_hooks['after_frame']=s.pair
        f=s.step()
        s.order('frame','E','log','W')
        s.compare(f,(4,3,7))
        q=s.run.review()
        self.assertEqual((q['calls'],q['after_frame']['after_calls']),(1,1))
        self.assertEqual(s.run.verify(),[window.BASE_NS+f['monotonic_ns']]*2)

    def test_q261_second_snapshot_has_a_right_edge(self):
        for when in ('cut2','after_receipt'):
            with self.subTest(when=when):
                s=Schedule(self,clause='Q26.1')
                s.event_hooks['read1']=lambda:(s.publish(E),s.write_cycle())
                s.event_hooks[when]=lambda:s.publish(W)
                f=s.step()
                d=f['wait_terminal_drain']
                self.assertEqual((d['sequence_before'],d['second']['sequence_before']),(100,101))
                s.compare(f,(7,0,7))
                if when=='cut2':
                    self.assertEqual(d['sequence_after'],102)
                    self.assertEqual(s.run.review()['calls'],2)
                else:
                    self.assertEqual(d['sequence_after'],101)
                    self.assertEqual([n for n,*_ in s.pending],[W])
                    self.rejected(s,f)

    def test_q261_empty_first_drain_can_leave_pending_input(self):
        s=Schedule(self,clause='Q26.1')
        s.event_hooks['drain1_fixed']=s.pair
        f=s.step()
        s.order('cut1','drain1_fixed','E','log','W','after_receipt','frame')
        d=f['wait_terminal_drain']
        self.assertEqual(d['sequence_before'],d['sequence_after'])
        self.assertIsNone(d['second'])
        self.assertEqual([n for n,*_ in s.pending],[E,W])
        s.compare(f,(4,3,7))
        self.rejected(s,f,'附加等待日志与末帧时序不清')

    def test_offset_at_literal_end_has_a_different_diagnostic(self):
        s=Schedule(self)
        s.event_hooks['after_post']=s.pair
        f=s.step(close_line=False)
        s.compare(f,(7,0,7))
        self.assertEqual(f['planning_log_read']['offset'],len(s.run.native.read_bytes()))
        self.rejected(s,f,'末帧缺少完整的已读日志边界')

    def test_extra_round_can_take_a_pair_that_was_already_pending(self):
        s=Schedule(self)
        s.event_hooks['after_post']=s.pair
        s.event_hooks['after_receipt']=s.runtime._drain_ready
        f=s.step()
        s.order('E','log','W','cut1','after_receipt','take_E','take_W','frame')
        s.compare(f,(7,0,7))
        self.assertEqual(s.pending,[])
        self.assertEqual(s.run.review()['calls'],2)
        self.assertEqual(s.run.boundary.call_count,0)

    def test_finite_extra_empty_rounds_still_have_a_right_edge(self):
        for n in (1,2,8,32):
            for edge in ('after_post','after_receipt'):
                with self.subTest(n=n,edge=edge):
                    s=Schedule(self)
                    def extra():
                        before=s.runtime.executor._round
                        for _ in range(n):
                            s.runtime._drain_ready()
                        self.assertEqual(s.runtime.executor._round-before,n)
                        s.pair()
                    s.event_hooks[edge]=extra
                    f=s.step()
                    self.assertFalse(f['wire'])
                    self.assertEqual([k for k,*_ in s.pending],[E,W])
                    if edge=='after_post':
                        s.compare(f,(7,0,7))
                        self.rejected(s,f)
                    else:
                        s.compare(f,(4,3,7))
                        self.rejected(s,f,'附加等待日志与末帧时序不清')


if __name__=='__main__':
    unittest.main()
