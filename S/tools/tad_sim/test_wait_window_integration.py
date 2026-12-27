"""Q26 合成收尾日志、回调和暂停回执，只运行证据链，不启动 ROS 或仿真。"""
from datetime import datetime
import ast
import itertools
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from probes.formal_block_check import COUNT
from representative_business_findings import Findings
from representative_freeze import CID
import representative_wait_window as window


BASE=int(datetime(2026,12,25,17,26,0,tzinfo=window.ZONE).timestamp())
BASE_NS=BASE*10**9
END_NS=185_500_000_000
END_MS=182250
CODE=window.CODE


def log_line(ns,src,body):
    seconds,nanos=divmod(ns,10**9)
    time=datetime.fromtimestamp(BASE+seconds,window.ZONE)
    return f'I{time:%m%d %H:%M:%S}.{nanos//1000:06d} 1 move_base.cpp:{src}] {body}\n'.encode()


def raw_copy(data):
    return b''.join(b'[move_base-3] '+row for row in data.splitlines(keepends=True))


def log_cycles(rows):
    parts=[]
    k=0
    for code,ns in rows:
        success=int(code==0)
        if success:
            k=0
        group=log_line(ns,3226,f'compute_velocity_command:{success} setlimitok:1')
        group+=log_line(ns,3227,f'error_code:{code}')
        if code==4:
            group+=log_line(ns,3274,'error_obstacle_stop')
            if k%10==0:
                group+=log_line(ns,3299,f'sleep {k//10} of 5000 seconds, and replan globalpath')
            k+=1
        parts.append(group)
    return parts


def freeze_claim(token):
    request=dict(ms=40900,due=40900,stamp=43_000_000_000,speed=0.)
    frozen=dict(ms=40950,due=40900,stamp=43_050_000_000,speed=0.)
    return dict(token=token,cid=CID,status='resumed',request=request,request_ns=request['stamp']+1000,
                frozen=frozen,begin_ns=43_100_000_000,end_ns=45_100_000_000,
                resume=dict(token=token,phase='running'))


class WindowRun:
    """临时目录仅含合成文本。以记录对象代替 ROS 反序列化、录制读取，其他核验走原函数。"""
    def __init__(self,case,clause='Q26.8',pre=(4,),post=(4,),late_ns=2000,paused=False,pre_times=None):
        self.clause=clause
        self.run_id='1'*32
        self.slot=12
        folder=TemporaryDirectory()
        case.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.path=self.root/'S/runs/tad-sim/runs'/self.run_id
        self.log=self.path/'glog/20261225/move_base/move_base_2026-a'
        self.log.parent.mkdir(parents=True)
        self.native=self.path/'native-planning.log'
        self.manifest=dict(binding={'planning':{'values':{'move_base/obs_time':5000.}}},
                           last_ms=END_MS,campaign=dict(slot=self.slot))
        self.claim=freeze_claim(self.run_id) if paused else dict(token=self.run_id,cid=CID,status='unreached')
        self.sequence=0
        self.frames_by_ms={}
        self.recorded={}
        if pre_times is None:
            pre_times=[END_NS-(len(pre)-i)*100_000_000 for i in range(len(pre))]
        self.parts=log_cycles(list(zip(pre,pre_times,strict=True))+
                              [(v,END_NS+late_ns+i*100_000_000) for i,v in enumerate(post)])
        self.log.write_bytes(b''.join(self.parts))
        self.native.write_bytes(raw_copy(self.log.read_bytes()))
        self.cut=len(raw_copy(b''.join(self.parts[:len(pre)])))
        self.terminal=self.frame(END_MS,END_NS)
        self.terminal['planning_log_read']=dict(offset=self.cut,transferred=self.cut)
        if paused:
            for key in ('request','frozen'):
                at=self.claim[key]
                self.frame(at['ms'],at['stamp'])
            self.frame(41000,self.claim['end_ns']+1_000_000)
        journal=[dict(ns=10**9,wall=BASE+1,event='发车写盘检查',ok=True),
                 dict(ns=2*10**9,wall=BASE+2,event='开始',token=self.run_id,slot=self.slot)]
        (self.root/'progress.jsonl').write_text(''.join(json.dumps(v)+'\n' for v in journal))
        self.clocks()

    def clocks(self,shift=0):
        for name,label in (('pressure','mono_ns'),('native-waits','monotonic_ns')):
            path=self.root/name/f'{self.slot}-{self.run_id}.json'
            path.parent.mkdir(exist_ok=True)
            samples=[[n,BASE_NS+n] for n in (10**9,END_NS-1000,END_NS+10**9)]
            if name=='native-waits':
                samples[1][1]+=shift
            path.write_text(json.dumps(dict(stage=self.root.name,slot=self.slot,token=self.run_id,
                                            columns=[label,'wall_ns'],samples=samples)))

    def frame(self,t,ns):
        ctrl=dict(accepted=False,lease_age={},sequence=0,brake=1.,reason='control_not_allowed')
        return self.frames_by_ms.setdefault(t,dict(sim_ms=t,sdk_ms=t,monotonic_ns=ns,speed=0.,y=510.,
                                                  objects=[{}],wire={},control=ctrl))

    def frames(self,channels):
        return (self.frames_by_ms[t] for t in sorted(self.frames_by_ms))

    def push(self,topic,*,ms=END_MS,stamp=None,seq=None,ns=None,value=None,observed=None):
        f=self.frames_by_ms[ms]
        self.sequence=seq if seq is not None else self.sequence+1
        if ns is None:
            ns=f['monotonic_ns']-1_000_000+self.sequence
        if topic==CODE:
            kind='std_msgs/msg/Int16'
            msg=NS(data=4 if value is None else value)
        else:
            assert topic==COUNT
            kind='geometry_msgs/msg/PointStamped'
            sec,nano=divmod(((ms if stamp is None else stamp)+1000)*10**6,10**9)
            seconds=0 if value is None else value
            msg=NS(header=NS(frame_id='',stamp=NS(sec=sec,nanosec=nano)),
                   point=NS(x=5000.,y=float(seconds),z=5000.-seconds))
        rec=dict(sequence=self.sequence,monotonic_ns=ns,type=kind,source='S.monitor',clock='raw_only',
                 clock_origin_ms=1000,sdk_ms=None,ros_ns=None,observed_sdk_ms=ms if observed is None else observed,
                 cdr_zlib=f'synthetic-{topic}-{self.sequence}')
        self.recorded[id(rec)]=msg
        f['wire'].setdefault(topic,[]).append(rec)
        return rec

    def send(self,letters):
        return [self.push({'E':CODE,'W':COUNT}[s]) for s in letters]

    def review(self):
        (self.path/'formal-finished.json').write_text(json.dumps(dict(pause=self.claim)))
        fake=NS(decode=lambda r:self.recorded[id(r)])
        with patch.dict(sys.modules,{'pilot_readback':fake}),patch.object(window,'boundary',wraps=window.boundary) as spy:
            self.boundary=spy
            self.audit=Findings(dict(category='S08',clause=self.clause),self)
            for f in self.frames(None):
                if self.clause=='Q26.8':
                    due=40900 if self.claim['status']=='resumed' and f['sim_ms']>=40900 else None
                    self.audit.pause.step(f,dict(freeze_due_ms=due))
                self.audit.wait(f,None)
            self.triggered=self.audit.blockage()
        return self.audit.data['waiting']

    def verify(self):
        with patch('history.read_run',return_value=self):
            return window.verify_after(self.root,self.slot,self.run_id,self.audit.data['waiting'])

    def server(self,stop=None):
        """只加载等待上车核验函数。放入已生成的合成报告，不构建服务。"""
        from formal import digest,require
        path=Path(window.__file__).parent/'probes/representative_server.py'
        node=next(n for n in ast.parse(path.read_text()).body
                  if isinstance(n,ast.FunctionDef) and n.name=='wait_for_review')
        events=[dict(event='回读',slot=self.slot,token=self.run_id,audit='verified')]
        ns=dict(require=require,digest=digest,time=NS(monotonic=lambda:0.),
                events=lambda _:events,read=lambda path:json.loads(path.read_bytes()))
        exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),'exec'),ns)
        class Log:
            def __call__(self,event,**kwargs):
                events.append(dict(event=event,**kwargs))
        out=Log()
        out.capacity=NS(evidence=None)
        ready=self.root/f'timing/{self.slot}.ready'
        ready.parent.mkdir(exist_ok=True)
        ready.write_text('{}')
        doc=self.root/f'verified/position-{self.slot}.json'
        doc.parent.mkdir(exist_ok=True)
        doc.write_text(json.dumps(dict(result=dict(review=dict(details=self.audit.data)))))
        with patch.dict(sys.modules,{'probes.representative_post':NS(receipt=lambda *a:{})}), \
                patch('history.read_run',return_value=self), \
                patch.object(window,'verify_after',wraps=window.verify_after) as checked:
            self.secondary=checked
            decision=ns['wait_for_review'](self.root,out,{},self.slot,lambda:stop)
            if decision:
                return decision
        return events[-1]['event']


def crossing(case,post=(4,)):
    """复现前 410 个控制周期的序位关系。其余时刻为构造值，不能充当原件。"""
    count=378
    pre=(0,)*count+(4,)*32
    pre_times=[(i+1)*100_000_000 for i in range(count)]
    pre_times.extend(42_095_000_000+i*100_000_000 for i in range(32))
    run=WindowRun(case,pre=pre,post=post,pre_times=pre_times,paused=True)
    for i in range(count):
        ms=2300+i*100
        run.frame(ms,(i+1)*100_000_000+5_000_000)
        run.push(CODE,ms=ms,value=0)
    for i in range(30):
        stamp=min(40050+i*100,40950)
        ms=stamp if i<10 else 41000+50*((i-10)//2)
        if ms not in run.frames_by_ms:
            run.frame(ms,(ms+2100+(2000 if ms>=41000 else 0))*10**6)
        run.push(CODE,ms=ms)
        run.push(COUNT,ms=ms,stamp=stamp,value=(i+1)//10)
    run.frame(41500,45_650_000_000)
    run.push(CODE,ms=41500,seq=26237,observed=41450,ns=45_600_000_000)
    run.push(CODE,ms=41500,seq=26238,observed=41450,ns=45_600_905_748)
    run.push(COUNT,ms=41500,seq=26239,observed=41450,stamp=40950,value=3,ns=45_600_950_387)
    run.push(COUNT,ms=41500,seq=26274,stamp=41000,value=3,ns=45_616_895_681)
    return run


def actual_step(case,clause='Q26.1',first=(CODE,),second=(COUNT,),during=b'',post=(4,)):
    """使用现有适配器离线夹具。保留真实读界、回调序号、时序和收取轮次。"""
    from test_terminal_wait import DeadlineDrain
    h=DeadlineDrain()
    run=WindowRun(case,clause=clause,post=post)
    pre=run.native.read_bytes()[:run.cut]
    s=h.fixture(pre,rows=first,second_rows=second,during=during,clause=clause,start=2250)
    save=s.wire.save
    types={CODE:'std_msgs/msg/Int16',COUNT:'geometry_msgs/msg/PointStamped'}
    s.wire.save=lambda name,msg,source,raw,kind:save(name,msg,source,raw,types.get(name,kind))
    # 固定单调钟原点。步内相对顺序由适配器决定。
    ticks=5+len(first)+len(second) if first and clause=='Q26.1' else 3 if clause=='Q26.1' else 1
    s.step.__globals__['time'].monotonic_ns=itertools.count(END_NS+1-ticks).__next__
    f=s.step(h.ms,[])
    case.assertEqual(f['monotonic_ns'],END_NS)
    # 夹具输出中 SDK 帧头由外层写入，只有整行日志且无重复读取。
    f['planning_log_read']['transferred']=f['planning_log_read']['offset']
    fields=('wire','wire_status','wait_terminal_drain','monotonic_ns','task_start_ms','arrived','failed','planning_log_read')
    run.terminal.update({k:f[k] for k in fields if k in f})
    for name,rows in f['wire'].items():
        for rec in rows:
            if name==COUNT:
                stamp=NS(sec=183,nanosec=250_000_000)
                msg=NS(header=NS(stamp=stamp,frame_id=''),point=NS(x=5000.,y=0.,z=5000.))
            else:
                msg=NS(data=4)
            run.recorded[id(rec)]=msg
    return run,h


class WindowIntegration(unittest.TestCase):
    def test_after_frame_margin_and_real_second_clock_path(self):
        for clause in ('Q26.1','Q26.8'):
            run=WindowRun(self,clause=clause,late_ns=2000)
            run.send('EW')
            waiting=run.review()
            self.assertEqual(waiting['calls'],1)
            self.assertEqual(waiting['after_frame']['after_calls'],1)
            self.assertEqual(run.verify(),[BASE_NS+END_NS]*2)
            self.assertEqual(run.server(),'前车复核完成')
            run.secondary.assert_called_once()
            run.clocks(shift=1000)
            with self.assertRaisesRegex(ValueError,'末帧时序不清'):
                run.server()
            self.assertEqual(run.server(stop='计划暂停'),'计划暂停')
            run.secondary.assert_not_called()
            for shift in (-2000,0,1000):
                bad=WindowRun(self,clause=clause,late_ns=shift)
                bad.send('EW')
                with self.assertRaisesRegex(ValueError,'末帧时序不清'):
                    bad.review()

    def test_unread_does_not_mean_after_end(self):
        for late in (-5_000_000,-2_000):
            run=WindowRun(self,late_ns=late)
            run.send('EW')
            with self.assertRaisesRegex(ValueError,'附加等待日志与末帧时序不清'):
                run.review()
            run.boundary.assert_called_once()
        for ms in (0,1):
            run=WindowRun(self)
            run.push(CODE)
            run.push(COUNT,ns=END_NS+ms)
            with self.assertRaisesRegex(ValueError,'末帧或回调接收边界不符'):
                run.review()

    def test_control_group_split_or_mismirrored(self):
        for n in (1,2,3):
            run=WindowRun(self)
            run.send('EW')
            offset=len(b''.join(run.native.read_bytes().splitlines(True)[:n]))
            run.terminal['planning_log_read']['offset']=offset
            with self.assertRaisesRegex(ValueError,'等待日志截断或缺失|收尾跨越控制计算周期'):
                run.review()
        run=WindowRun(self)
        run.send('EW')
        run.native.write_bytes(run.native.read_bytes().replace(b'error_code:4',b'error_code:0',1))
        with self.assertRaisesRegex(ValueError,'两份原始'):
            run.review()

    def test_log_first_does_not_create_a_callback(self):
        for clause in ('Q26.1','Q26.8'):
            complete=WindowRun(self,clause=clause)
            e,w=complete.send('EW')
            self.assertLess(END_NS-100_000_000,e['monotonic_ns'])
            self.assertLess(e['monotonic_ns'],w['monotonic_ns'])
            self.assertEqual(complete.review()['calls'],1)
            for post in ((),(4,)):
                missing=WindowRun(self,clause=clause,post=post)
                missing.send('E')
                with self.assertRaisesRegex(ValueError,'两份原始|末帧缺少完整|等待分支缺少对应消息'):
                    missing.review()
                missing.boundary.assert_called_once()

    def test_cross_frame_receipts_in_order_are_usable(self):
        run=WindowRun(self)
        run.frame(END_MS-50,END_NS-50_000_000)
        run.push(CODE,ms=END_MS-50)
        run.push(COUNT,stamp=END_MS-50,observed=END_MS-50)
        waiting=run.review()
        self.assertEqual(waiting['first']['stamp_ms'],END_MS-50)
        self.assertEqual(waiting['first']['frame_ms'],END_MS)
        self.assertEqual(waiting['after_frame']['observed'],1)
        self.assertEqual(run.server(),'前车复核完成')

    def test_single_channel_corruption_before_boundary(self):
        for key,value in [('sequence',2),('monotonic_ns',END_NS-1_000_000+2)]:
            run=WindowRun(self,pre=(4,4))
            *_,last=run.send('EWEW')
            last[key]=value
            with self.assertRaisesRegex(ValueError,'接收顺序'):
                run.review()
            run.boundary.assert_not_called()
        run=WindowRun(self,post=())
        run.send('EWW')
        with self.assertRaisesRegex(ValueError,'等待消息多于'):
            run.review()
        run=WindowRun(self)
        run.push(CODE)
        run.push(COUNT,value=1)
        with self.assertRaisesRegex(ValueError,'计数值'):
            run.review()

    def test_duplicate_missing_and_reverse_when_tail_checked(self):
        for letters,why in [('EEW','导航错误码原文不符'),('W','末帧或回调接收边界'),
                            ('WE','等待回调早于错误码'),('EWW','等待回调数量不符')]:
            run=WindowRun(self,post=(4,4))
            run.send(letters)
            with self.assertRaisesRegex(ValueError,why):
                run.review()
        run=WindowRun(self,pre=(0,4))
        run.push(CODE,value=4)
        run.push(CODE,value=0)
        run.push(COUNT)
        with self.assertRaisesRegex(ValueError,'导航错误码原文不符'):
            run.review()

    def test_4265_status_depends_on_extra_logged_branch(self):
        bad=crossing(self)
        with self.assertRaisesRegex(ValueError,'导航错误码或等待到达顺序不符'):
            bad.review()
        bad.boundary.assert_called_once()
        # 对照同一批实收。无尾差时，现有等待路径不做跨话题验收。
        same=crossing(self,post=())
        report=same.review()
        self.assertTrue(same.triggered)
        self.assertEqual(report['calls'],32)
        self.assertNotIn('after_frame',report)
        same.boundary.assert_not_called()
        self.assertEqual(same.server(),'前车复核完成')
        same.secondary.assert_not_called()
        hold=same.audit.data['clock_pause']
        self.assertEqual(len(hold['at_hold']),22)
        self.assertEqual(len(hold['received_during_hold']),0)
        self.assertEqual(hold['simulation_advance_ms'],0)
        self.assertEqual(hold['elapsed_ns'],2_000_000_000)
        self.assertEqual([q['point'][1] for q in hold['at_hold'][:1]+hold['at_hold'][-1:]],[1.,3.])
        self.assertEqual(hold['at_hold'][-1]['sequence'],26239)
        self.assertEqual(hold['at_hold'][-1]['branch_index'],30)

    def test_untriggered_or_insufficient_callback_samples(self):
        for post in ((4,),()):
            run=WindowRun(self,pre=(0,),post=post)
            run.push(CODE,value=0)
            q=run.review()
            self.assertFalse(run.triggered)
            self.assertEqual(q['calls'],0)
            self.assertEqual('after_frame' in q,bool(post))
            self.assertEqual(run.audit.data['clock_pause'],dict(receipt=run.claim))
        run=WindowRun(self,pre=(0,),post=(),paused=True)
        run.push(CODE,value=0)
        run.review()
        self.assertTrue(run.triggered)
        self.assertTrue(any('样本不足' in note for note in run.audit.notes))
        run.frames_by_ms[41000]['monotonic_ns']=run.claim['end_ns']-1
        with self.assertRaisesRegex(ValueError,'暂停窗口内推进'):
            run.review()
        run=WindowRun(self)
        run.claim['begin_ns']=123
        with self.assertRaisesRegex(ValueError,'未触发但存在暂停凭证'):
            run.review()

    def test_q261_two_polls_and_q268_no_terminal_poll(self):
        q1,h=actual_step(self)
        self.assertEqual(q1.review()['calls'],1)
        self.assertEqual(q1.server(),'前车复核完成')
        d=q1.terminal['wait_terminal_drain']
        self.assertEqual((d['sequence_before'],d['second']['sequence_before'],d['sequence_after']),(100,101,102))
        self.assertFalse(d['result_unrecorded'])
        self.assertEqual(h.events.count('read'),2)
        self.assertEqual(h.events.count(('tick',183250)),1)
        q8,h=actual_step(self,clause='Q26.8')
        self.assertNotIn('wait_terminal_drain',q8.terminal)
        self.assertEqual(h.events.count('read'),1)
        self.assertEqual(h.pending,[CODE])
        with self.assertRaisesRegex(ValueError,'末帧或回调接收边界不符'):
            q8.review()

    def test_q261_second_poll_is_bounded_and_cannot_invent_result(self):
        q1,h=actual_step(self,second=())
        with self.assertRaisesRegex(ValueError,'等待分支缺少对应消息'):
            q1.review()
        self.assertEqual(h.events.count('read'),2)
        quiet,h=actual_step(self,first=(),second=(COUNT,))
        self.assertEqual(h.events.count('read'),1)
        self.assertIsNone(quiet.terminal['wait_terminal_drain']['second'])
        self.assertFalse(quiet.terminal['wire'])
        q1,h=actual_step(self)
        for state in (True,None,0):
            q1.terminal['wait_terminal_drain']['result_unrecorded']=state
            with self.assertRaisesRegex(ValueError,'动作结果未落盘'):
                q1.review()
