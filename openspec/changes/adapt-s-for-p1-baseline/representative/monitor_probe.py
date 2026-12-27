"""本机 DDS 双路回放。无仿真、无 P1、无正式派车，只在独占的本地域使用合成消息。"""
import argparse
import base64
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
import inspect
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import uuid
import zlib

E = '/nav_error_code'
W = '/obstime_count'
EXECUTOR = 'cfd24d4952d061299d395820bfffae3afb95a87ac186ca131194be349846e7fd'


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


@contextmanager
def ros_node(domain, name=None):
    os.environ['ROS_LOCALHOST_ONLY'] = '1'
    import rclpy
    from rclpy.context import Context
    from rclpy.signals import SignalHandlerOptions
    ctx = Context()
    rclpy.init(args=[], context=ctx, domain_id=domain, signal_handler_options=SignalHandlerOptions.NO)
    try:
        node = rclpy.create_node(name or 'monitor_check_'+uuid.uuid4().hex, context=ctx,
                                 enable_rosout=False, start_parameter_services=False)
        try:
            yield node
        finally:
            node.destroy_node()
    finally:
        rclpy.shutdown(context=ctx)


@contextmanager
def isolated(root):
    from adapter.tad_ros_runtime import _private_domain
    domain, lock = _private_domain(root)
    with lock, ros_node(domain) as node:
        yield node


def record_and_read(packet):
    """走实际分通道录制和回读。合成帧仅存于临时目录。"""
    from history import RunArchive, RecordedRun
    with TemporaryDirectory() as folder:
        archive = RunArchive(Path(folder),dict(snapshot={},step_ms=50,version='synthetic'))
        try:
            archive.append(dict(sim_ms=41000,sdk_ms=41000,x=0.,y=0.,yaw=0.,speed=0.,**packet))
            archive.finish({})
        except Exception:
            archive.interrupt('合成帧写入失败')
            raise
        frame, = RecordedRun(archive.path).frames({'wire:'+E,'wire:'+W})
        check(frame['wire']==packet['wire'] and frame['wire_status']==packet['wire_status'],
              '归档改变了实收原文、顺序或监视元数据')
        return frame['wire']


def log_cycle(lines, index):
    """合成与 P1 同结构的分支行，独立取墙钟，不能用接收元数据生成。"""
    from wait_terminal_review import ZONE
    def log(number,text):
        ns = time.time_ns()
        t = datetime.fromtimestamp(ns//10**9,ZONE)
        lines.append(f"I{t:%m%d %H:%M:%S}.{ns%10**9//1000:06d} 1 move_base.cpp:{number}] {text}\n".encode())
    log(3226, 'compute_velocity_command:0 setlimitok:1')
    log(3227, 'error_code:4')
    log(3274, 'error_obstacle_stop')
    if index%10==0:
        log(3299, f'sleep {index//10} of 5000 seconds, and replan globalpath')


def source_check(rows, lines, start, end, offsets):
    from block_review import count_item
    from wait_order_trace import decode
    from wait_source_review import Collector
    from wait_terminal_review import log_window, parse
    from wait_pause_review import strict_order
    glog = b''.join(lines)
    native = b''.join(b'[move_base-1] '+line for line in lines)
    cycles,window = log_window(native,glog,len(native),(end+min(offsets),end+max(offsets)))
    # 本例只合成冻结步之前的时间坐标，最后两步界限及双路回调均取实际单调时间。
    frames = [dict(ms=i*50,stamp=start-(819-i)*50000000) for i in range(820)]
    frames.append(dict(ms=41000,stamp=end))
    collector = Collector(writer_name='monitor_probe_source')
    errors,waits = [],[]
    for topic in (E,W):
        for i,rec in enumerate(rows[topic]):
            collector.record(topic,rec,41000,start,end)
            msg = decode(topic,rec)
            if topic==E:
                errors.append(dict(code=msg,sequence=rec['sequence'],monotonic_ns=rec['monotonic_ns'],
                                   observed_ms=40950,frame_ms=41000))
            else:
                waits.append(count_item(rec,msg,41000,i))
    strict_order(cycles,errors,waits)
    out = collector.review(cycles,parse(glog,False),window,errors,waits,frames,dict(status='unreached'))
    check(out['ok'] and out['cycles']==out['waits']==22, str(out['conflicts'][:3]))
    return out['cycles']


def receive(rows, observed, emitted):
    """按保存的全局序号恢复不同字典中的原始交织。绝不改变实收和单通道次序。"""
    from geometry_msgs.msg import PointStamped
    from rclpy.serialization import deserialize_message
    from std_msgs.msg import Int16
    from representative_wait_window import align
    errors, waits, trace = [], [], []
    for key, typ, stream in ((E, Int16, errors), (W, PointStamped, waits)):
        check(len(rows[key]) == 22, '本次预置的 22 条消息没有全部收到')
        last = 0
        for i,rec in enumerate(rows[key]):
            n, mono = rec['sequence'], rec['monotonic_ns']
            check(n > last and rec['source']=='S.monitor', '原始序号变化')
            last = n
            msg = deserialize_message(zlib.decompress(base64.b64decode(rec['cdr_zlib'])), typ)
            if key==E:
                check(msg.data==4, '错误码值变化')
                stream.append((msg.data, n, mono))
            else:
                check((msg.header.stamp.sec, msg.header.stamp.nanosec)==(41, 950000000)
                      and msg.point.x==5000 and msg.point.y==(i+1)//10
                      and msg.point.z==5000-(i+1)//10, '等待值变化')
                stream.append(rec)
            item = rec.get('q26_observer')
            check(bool(item)==observed, '观测记录适用范围错误')
            if item:
                start,end = emitted[key][i]
                check(0 < start <= item['source_timestamp_ns'] <= end <= item['take_wall_ns']
                      and 0 < item['round_started_ns'] <= item['round_clock_end_ns'] <= item['take_mono_ns'] <= mono
                      and item['round_wall_ns'] <= item['take_wall_ns']
                      and item['round'] > 0 and item['phase']=='pre'
                      and item['sim_ms']==41000 and item['timeout_ns'] in (0, 1000000)
                      and rec['observed_sdk_ms']==40950, '时间基准或观测阶段不符')
                received = item['received_timestamp_ns']
                check(not received or item['source_timestamp_ns']<=received<=item['take_wall_ns'],
                      '所报告的中间件接收时间不在发布至取出之间')
            trace.append((n, 'E' if key==E else 'W', mono, item))
    trace.sort(key=lambda row:row[0])
    check([r[0] for r in trace]==list(range(1,45))
          and all(a[2]<b[2] for a,b in zip(trace,trace[1:])), '全局顺位或时间不符')
    if observed:
        check(all(a[3]['round'] <= b[3]['round'] for a,b in zip(trace,trace[1:])), '轮次回退')
    try:
        align([dict(code=4, wait=True)]*22, errors, waits)
    except ValueError as exc:
        check(str(exc).endswith('导航错误码或等待到达顺序不符'), str(exc))
        passed = False
    else:
        passed = True
    return dict(order=''.join(row[1] for row in trace), strict=passed,archive_roundtrip=True,
                publication_windows=44 if observed else None,
                rounds=[row[3]['round'] for row in trace] if observed else None,
                publication_sequence_available=all(row[3].get('publication_sequence_number') not in
                                                     (None,0) for row in trace) if observed else None)


def publish(peer, order):
    peer.send(order)
    check(peer.poll(10), '跨进程发布未完成')
    return peer.recv()


def publisher(child, domain):
    """跨进程传输复现正式实录的 CDR 对齐。同进程 Fast DDS 快速通路的字节长度不同。"""
    from rclpy.duration import Duration
    from geometry_msgs.msg import PointStamped
    from std_msgs.msg import Int16
    with child, ros_node(domain,'monitor_probe_source') as node:
        # Match move_base's two depth-one writers and nominal 10 Hz cadence.
        pubs = {k:node.create_publisher(cls, k, 1) for cls,k in ((Int16,E),(PointStamped,W))}
        deadline = time.monotonic()+3
        while any(p.get_subscription_count()==0 for p in pubs.values()) and time.monotonic()<deadline:
            time.sleep(.01)
        check(all(p.get_subscription_count()==1 for p in pubs.values()),'订阅发现不符')
        child.send('ready')
        emitted,lines = {E:[],W:[]},[]
        while child.poll(10):
            order = child.recv()
            if order is None:
                check(all(p.wait_for_all_acked(Duration(seconds=2)) for p in pubs.values()),
                      'DDS 消费后仍有未确认发送')
                return
            for letter in order:
                key = E if letter=='E' else W
                if key==E:
                    msg = Int16(data=4)
                else:
                    msg = PointStamped()
                    msg.header.stamp.sec, msg.header.stamp.nanosec = 41, 950000000
                    msg.point.x, msg.point.y = 5000., float((len(emitted[W])+1)//10)
                    msg.point.z = 5000.-msg.point.y
                start = time.time_ns()
                pubs[key].publish(msg)
                emitted[key].append((start,time.time_ns()))
                if key==E:
                    log_cycle(lines,len(emitted[E])-1)
                else:
                    time.sleep(.1)
            child.send((emitted,lines))
        raise TimeoutError('未等到订阅进程结束信号')


@contextmanager
def sender(node):
    from multiprocessing import get_context
    ctx = get_context('spawn')
    peer,child = ctx.Pipe()
    worker = ctx.Process(target=publisher,args=(child,node.context.get_domain_id()))
    worker.start()
    child.close()
    try:
        check(peer.poll(10) and peer.recv()=='ready', '跨进程监听未就绪')
        # A newly discovered DDS endpoint can briefly have no ROS graph name.
        deadline = time.monotonic()+3
        while True:
            endpoints = [[(p.node_namespace,p.node_name) for p in node.get_publishers_info_by_topic(k)]
                         for k in (E,W)]
            if endpoints==[[('/','monitor_probe_source')]]*2:
                break
            check(time.monotonic()<deadline, '跨进程发布端未在两路唯一就绪')
            time.sleep(.01)
        yield peer
    finally:
        try:
            peer.send(None)
        except BrokenPipeError:
            pass
        peer.close()
        worker.join(15)
    check(worker.exitcode==0, '跨进程发布未正常收尾')


def case(root, mode):
    from rclpy.executors import SingleThreadedExecutor
    from geometry_msgs.msg import PointStamped
    from std_msgs.msg import Int16
    from adapter.recording import Wire
    from adapter.tad_ros_runtime import TadRosRuntime
    from types import SimpleNamespace
    with isolated(root) as node:
        wire = Wire(node, 1000)
        wire.sdk_ms = 0
        wire.monitor(Int16, E)
        wire.monitor(PointStamped, W)
        wire.sdk_ms = 40950
        if mode=='old':
            executor = SingleThreadedExecutor(context=node.context)
        else:
            from adapter.tad_ros_runtime import _WaitObserver
            executor = _WaitObserver(wire, context=node.context)
            executor.begin(41000, 'pre')
        executor.add_node(node)
        try:
            offsets = []
            def anchor():
                a = time.monotonic_ns()
                wall = time.time_ns()
                b = time.monotonic_ns()
                offsets.extend((wall-b,wall-a))
                return b
            with sender(node) as peer:
                start = anchor()
                if mode=='late':
                    # 真迟到。前两条 E 都处理后才发布第一条 W。
                    for _ in range(2):
                        publish(peer,'E')
                        executor.snapshot(.001)
                    check(wire.sequence==2 and W not in wire.rows, '未复现真实迟到')
                emitted,lines = publish(peer,'WW'+'EW'*20 if mode=='late' else 'EW'*22)
                # 只在合成实验中积压消息。实际就绪与收取顺序再用中间件时间核验。
                time.sleep(.05)
                if mode=='old':
                    # 与旧步内轮询相同的两次调用。第二次改变等待参数。
                    for timeout in (.001, .0009):
                        executor.spin_once(timeout_sec=timeout)
                    for _ in range(23):
                        TadRosRuntime._drain_ready(SimpleNamespace(executor=executor))
                else:
                    executor.snapshot(.001)
                    for _ in range(23):
                        executor.snapshot(0.)
                end = anchor()
            rows = record_and_read(wire.drain())
            trace = receive(rows, mode!='old', emitted)
            if mode!='old':
                from wait_source_review import publisher_snapshots
                endpoints = publisher_snapshots(rows,writer_name='monitor_probe_source')
                check(endpoints['ok'],str(endpoints['conflicts'][:2]))
                trace['verified_writer_snapshots'] = sum(d['verified'] for d in endpoints['topics'].values())
                trace['message_gid_verified'] = endpoints['message_gid_verified']
            if mode=='complete':
                check(trace['strict'] and trace['order']=='EW'*22
                      and trace['rounds']==[n for n in range(1,23) for _ in range(2)],
                      '同轮就绪的两路未完整执行')
                meta = [r['q26_observer'] for k in (E,W) for r in rows[k]]
                check(all(v['received_timestamp_ns'] and
                          v['received_timestamp_ns'] < meta[0]['round_wall_ns'] for v in meta),
                      '首轮前未证实两路全量积压')
                trace['synthetic_log_cycles'] = source_check(rows,lines,start,end,offsets)
            else:
                check(not trace['strict'] and trace['order'].startswith('EE'), '交错未复现或错误放行')
            return trace
        finally:
            executor.remove_node(node)
            executor.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-only', action='store_true')
    opt = parser.parse_args()
    from rclpy import executors
    from rclpy.utilities import get_rmw_implementation_identifier
    from representative import ROOT
    path = Path(inspect.getfile(executors))
    check(sha256(path.read_bytes()).hexdigest()==EXECUTOR, 'ROS 执行器实现已变化')
    modes = ['old'] if opt.baseline_only else ['old','complete','late']
    observations = {m:case(ROOT,m) for m in modes}
    print(json.dumps(dict(executor=EXECUTOR,rmw=get_rmw_implementation_identifier(),
                          cross_process=True,writer_depth=1,reader_depth=100,
                          samples=observations,synthetic=True),indent=2))


if __name__=='__main__':
    main()
