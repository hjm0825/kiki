"""用相同的原始 step、单调时钟、ROS 和录制器核末帧交接，不运行规划或 SDK。

在独立进程发布两路消息及同源的两份合成日志。主线程不等待发送结果，
只在末帧截止已固定之后取回发送进程的原始时钟。脚本不读取任何批次库。
"""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
import json
import multiprocessing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from types import MethodType
from unittest.mock import patch
import zlib

import test_terminal_wait as fixture
from monitor_probe import E, W, check, log_cycle, ros_node
from terminal4259.perf_observer import S, BASE, WRITER, load, receive
from terminal4259.verify_schedule import verify, verify_listener

LAST = 182250
BASELINE = ('busy', 'split', 'read')
VALID = ('early', 'busy', 'split', 'read', 'empty', 'pre')
NEGATIVE = ('after', 'lost', 'duplicate', 'wrong', 'adjacent', 'graph_cross', 'notification')
MODES = VALID + NEGATIVE
NAME = {'E': E, 'W': W}
BLOCK = bytes(range(256))*1024
EDGE = b'[INFO] [launch]: diagnostic workload\n'


def emit(pipe, domain, path):
    from geometry_msgs.msg import PointStamped
    from std_msgs.msg import Int16
    root = Path(path)
    with pipe, ros_node(domain, WRITER) as node:
        e = node.create_publisher(Int16, E, 1)
        w = node.create_publisher(PointStamped, W, 1)
        wait = PointStamped()
        wait.header.stamp.sec, wait.header.stamp.nanosec = 41, 950000000
        wait.point.x = wait.point.z = 5000.
        code = Int16(data=4)
        log_cycle([], 0)  # 预载时区和日志格式模块，不在实测发送区间内首次导入。
        end = time.monotonic()+6
        while any(p.get_subscription_count()!=1 for p in (e,w)):
            check(time.monotonic()<end, '独立发送端发现超时')
            time.sleep(.005)
        pipe.send('ready')
        history = []
        count = 0
        while pipe.poll(12):
            word = pipe.recv()
            if word is None:
                return
            if word == 'result':
                pipe.send(history)
                continue
            for char in word:
                if char == 'L':
                    lines = []
                    log_cycle(lines, count)
                    count += 1
                    with (root/'glog').open('ab') as g, (root/'native').open('ab') as n:
                        g.writelines(lines)
                        n.writelines(b'[move_base-1] '+line for line in lines)
                    continue
                a, x = time.monotonic_ns(), time.time_ns()
                if char == 'W':
                    w.publish(wait)
                else:
                    e.publish(code)
                y, b = time.time_ns(), time.monotonic_ns()
                history.append([char, a, x, y, b])
        raise RuntimeError('独立场景未结束')


@contextmanager
def writer(node, root):
    ctx = multiprocessing.get_context('spawn')
    peer, end = ctx.Pipe()
    process = ctx.Process(target=emit, args=(end,node.context.get_domain_id(),root))
    process.start()
    end.close()
    try:
        check(receive(peer)=='ready', '合成发送端启动异常')
        deadline = time.monotonic()+4
        while any([p.node_name for p in node.get_publishers_info_by_topic(k)]!=[WRITER] for k in (E,W)):
            check(time.monotonic()<deadline, '合成发布端点不唯一')
            time.sleep(.005)
        yield peer
    finally:
        try:
            peer.send(None)
        except (BrokenPipeError, EOFError):
            pass
        peer.close()
        process.join(5)
        if process.is_alive():
            process.terminate()
            process.join()
    check(process.exitcode==0, '合成发送端未正常退出')


def work():
    # 模仿末轮其他处理器中的反序列化和压缩，释放 GIL。耗时计入真实时间。
    # 此处无等待确认或等待队列。4259 最后一对预期消息距离实际末界约 5.2ms。
    start = time.monotonic_ns()
    while time.monotonic_ns()-start < 5_200_000:
        zlib.crc32(BLOCK)


def archive(packet):
    from history import RunArchive, RecordedRun
    with TemporaryDirectory() as folder:
        a = RunArchive(Path(folder), dict(snapshot={},step_ms=50,version='synthetic'))
        try:
            a.append(dict(sim_ms=LAST,sdk_ms=LAST,x=0.,y=0.,yaw=0.,speed=0.,**packet))
            a.finish({})
        except Exception:
            a.interrupt('独立测试录制异常')
            raise
        out, = RecordedRun(a.path).frames()
        check({k:out[k] for k in packet}==packet, '原实收、交接或截止在录制往返时改变')


def run_step(runtime, obs, wire, mode, peer, root, old):
    from adapter import log_tail
    from std_msgs.msg import Int16
    node = wire.node
    fixture_case = fixture.DeadlineDrain()
    with patch.object(fixture, 'SOURCE', (BASE if old else S/'adapter')/'tad_ros_runtime.py'):
        s = fixture_case.fixture(log=b'',start=2250,delta=LAST-2250,clause='Q26.8')
    # 加载实装 step 代码，替换 SDK 场景和驾驶动作。执行器、时钟、日志、录制为实物。
    type(s).step.__globals__.update(time=time,log_tail=log_tail)
    s.wire, s._wait_observer, s.executor = wire, obs, obs
    s.goal_future = object()  # 本次已派发，任务处理只模拟本周期租约，不会重新发车。
    s._spin = MethodType(runtime.TadRosRuntime._spin,s)
    s.traffic_log = log_tail.open_log(root/'native',True)
    s.lease.wall = time.monotonic()
    s.node = node
    s.lease.stamp = (s.sim_ms+1000)/1000
    s._traffic_checks = MethodType(type(s)._traffic_checks,s)
    counters = []
    actions = []
    original = obs.snapshot
    get_graph = node.get_publishers_info_by_topic
    release = threading.Event()
    sent = []

    def command(word):
        sent.append(word)
        peer.send(word)

    def busy():
        actions.append('guard')
        if mode in ('busy','adjacent','duplicate','graph_cross'):
            command({'busy':'ELW','adjacent':'ELELWW','duplicate':'EELW','graph_cross':'ELW'}[mode])
        elif mode=='split':
            command('W')
        elif mode=='wrong':
            command('WEL')
        # 无关通道记录可夹在 E 和 W 之间，实际原序不能补排。
        wire.save('/ordinary', Int16(data=7), 'S.rx')
        work()
        wire.save('/ordinary', Int16(data=8), 'S.rx')

    guard = node.create_guard_condition(busy)
    hold = node.create_guard_condition(lambda:actions.append('after'))
    def graph(topic):
        if mode=='graph_cross' and topic in (E,W):
            check(release.wait(1), '未在截止后解除图查询')
        return get_graph(topic)
    node.get_publishers_info_by_topic = graph

    def poll(timeout):
        if obs._phase=='post' and timeout==0.:
            guard.trigger()
            obs.create_task(lambda:actions.append('pending'))
        counters.append((obs._phase,timeout))
        original(timeout)
    obs.snapshot = poll
    send = s._send
    def output(topic,msg):
        send(topic,msg)
        if topic=='/sim/applied_control':
            wire.save(topic,Int16(data=1),'S.tx')
            if mode in ('early','split','lost','after'):
                command('ELW' if mode=='early' else 'EL')
    s._send = output
    read = s.traffic_log
    class Log:
        raw, tell, seek = read.raw, read.tell, read.seek
        def readline(self):
            line = read.readline()
            if line==EDGE and mode=='read':
                command('ELW')
                work()
            return line
    s.traffic_log = Log()
    tick = s._task_tick
    def control(stamp):
        tick(stamp)
        actions.append('task')
        hold.trigger()
        wire.save('/sim/control_lease',Int16(data=1),'S.tx')
    s._task_tick = control
    end = []
    if not old:
        finish = obs.finish_terminal
        def complete(stamp):
            end.append(stamp)
            release.set()
            if mode=='notification':
                # 手动延迟通知，只为证明先取得的原截止不能被后来取得的两条数据覆盖。
                command('ELW')
                work()
            return finish(stamp)
        obs.finish_terminal = complete
    previous = time.monotonic_ns()
    if mode=='pre':
        command('ELW')
        work()
    frame, rejected = None, None
    try:
        try:
            frame = s.step(LAST,[])
        except RuntimeError as exc:
            if mode not in ('notification','graph_cross'):
                raise
            rejected = str(exc)
            check('跨过原截止' in rejected and 'cdr_zlib' in rejected, '跨界事件未保留失败原件')
            try:
                wire.drain()
            except RuntimeError:
                pass
            else:
                raise AssertionError('跨界原件仍可进入帧')
        stamp = frame['monotonic_ns'] if frame else end[0]
        if mode=='after':
            command('W')
        peer.send('result')
        times = receive(peer)
        check(''.join(r[0] for r in times)==''.join(sent).replace('L',''), '独立发送不完整')
    finally:
        read.close()
        release.set()
        node.get_publishers_info_by_topic = get_graph
        obs.snapshot = original
    check(actions==['pending','guard','task'] and [p for p,t in counters if t==0.]==['pre','post'],
          f'普通任务被抢跑、重复或顺序改变 {actions}')
    check(fixture_case.events.count(('tick',LAST+1000))==1
          and [x[0] for x in fixture_case.sent]==['/clock','/sim/applied_control'], '重复发车或控制')
    check(old or (end==[stamp] and not obs._terminal.thread.is_alive()), '截止改变或监听线程未退出')
    info = dict(mode=mode,previous=previous,cut=stamp,emitted=times,ordinary=actions[:],
                before_cut=[a[0] for a in times if a[4]<stamp],
                after_cut=[a[0] for a in times if a[1]>=stamp])
    if rejected:
        return dict(**info, decision='跨界阻断',error=rejected,archived=False)
    check(mode not in ('notification','graph_cross'), '跨界处理被误放行')
    packet = {k:frame[k] for k in ('wire','wire_status','monotonic_ns','planning_log_read','wait_terminal_listener')
              if k in frame}
    archive(packet)
    saved = json.dumps(packet, sort_keys=True)
    for _ in range(3):
        original(.001)
    check(actions==['pending','guard','task','after'] and json.dumps(packet,sort_keys=True)==saved,
          '普通事件丢失或后续调度改变原帧')
    native = (root/'native').read_bytes()
    glog = (root/'glog').read_bytes()
    read_size = frame['planning_log_read']['offset']
    check(read_size==len(native) and native==EDGE+b''.join(b'[move_base-1] '+l for l in glog.splitlines(True)),
          f'两份日志或原读界不符 {mode} {read_size}/{len(native)}，截止 {stamp}，发送 {times}')
    expected = list('EW'*(2 if mode=='adjacent' else int(mode!='empty')))
    check(glog.count(b'move_base.cpp:3226]')==glog.count(b'move_base.cpp:3274]')==len(expected)//2,
          '独立日志周期不完整')
    actual = [(x['sequence'],k,x['q26_observer']) for k in (E,W) for x in frame['wire'].get(k,())]
    actual.sort(key=lambda x:x[0])
    for _,k,q in actual:
        hits = [a for a in times if NAME[a[0]]==k and a[2]<=q['source_timestamp_ns']<=a[3]]
        check(len(hits)==1 and hits[0][4]<stamp, '取数未对应唯一窗内原始发布')
    info.update(archived=True,expected=expected,packet=packet,
                observed=['E' if k==E else 'W' for _,k,_ in actual])
    if old:
        check(info['observed']!=expected, '旧版没有复现预置缺口')
        return dict(**info,decision='旧版缺口')
    try:
        verdict = verify(packet,stamp,before_sequence=0,previous_stamp=previous,frame_ms=LAST,
                         expected_topics=expected,writer_name=WRITER)
        handoff = verify_listener(verdict,frame['wait_terminal_listener'])
    except ValueError as exc:
        if mode in VALID:
            raise
        return dict(**info,decision='独立拒绝',error=str(exc))
    check(mode in VALID and not info['after_cut'], '异常两路或越界消息被当作成功')
    return dict(**info,decision='按原序实收',verification=verdict,handoff=handoff)


def trial(version, mode):
    from geometry_msgs.msg import PointStamped
    from std_msgs.msg import Int16
    runtime, Wire, hashes = load(version)
    old = version=='4259'
    domain, lock = runtime._private_domain(S)
    with lock, ros_node(domain) as node, TemporaryDirectory() as directory:
        root = Path(directory)
        (root/'native').write_bytes(EDGE)
        (root/'glog').write_bytes(b'')
        wire = Wire(node,1000)
        obs = runtime._WaitObserver(wire,context=node.context)
        obs.add_node(node)
        try:
            if not old:
                obs.bind_terminal()
            wire.sdk_ms=0
            wire.monitor(Int16,E)
            wire.monitor(PointStamped,W)
            wire.sdk_ms=LAST-50
            with writer(node,root) as peer:
                if not old:
                    obs.prepare_terminal()
                report = run_step(runtime,obs,wire,mode,peer,root,old)
        finally:
            if not old:
                obs.cancel_terminal()
            obs.remove_node(node)
            obs.shutdown()
    return dict(version=version,sha256=hashes,**report)


def main():
    from rclpy import executors
    from rclpy.utilities import get_rmw_implementation_identifier
    from monitor_probe import EXECUTOR
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--cases',nargs='+',choices=MODES,default=MODES)
    args = parser.parse_args()
    check(os.environ.get('ROS_LOCALHOST_ONLY')=='1' and
          sha256(Path(executors.__file__).read_bytes()).hexdigest()==EXECUTOR
          and get_rmw_implementation_identifier()=='rmw_fastrtps_cpp', '限定本机隔离环境与执行器')
    reports = []
    for mode in args.cases:
        if mode in BASELINE:
            reports.append(trial('4259',mode))
        reports.append(trial('candidate',mode))
    print(json.dumps(dict(synthetic=True,executor=EXECUTOR,allow_continue=False,
          packets=reports,scope='原始执行器与合成 step。普通负载、模拟时钟、控制与日志由测试构造。'),
          ensure_ascii=False,allow_nan=False,indent=2))


if __name__=='__main__':
    main()
