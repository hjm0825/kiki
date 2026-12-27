"""4259 与候选监听调度的隔离对照。仅合成 DDS，无 P1、SDK、批次库或派发。

按 stopped4259/experiments.md 加载本机消息环境，执行
S/venv/bin/python -B "$R/terminal4259/perf_observer.py" --repeat 2
输出到标准输出。每个样本独占一个新进程，发布者另起进程，A/B 串行交错。
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import importlib.util
import json
from math import ceil
import multiprocessing as mp
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import zlib

from monitor_probe import E, W, EXECUTOR, check, ros_node


S = Path(__file__).resolve().parents[5] / 'S'
BASE = S / 'runs/s-q11-qiys2knz/S/adapter'
PINS = {'tad_ros_runtime': '5368bc4764f8834c209e32093dacfe17092c9b3a1c2fcd149de9c9df9ab16106',
        'recording': 'c5a654bfbf65850e67edaa7519be2fb565bc62bb6d6511c526bca71bc325fa19'}
CASES = ('empty', 'steady', 'freeze22', 'mixed', 'stress')
SIDE = '/observer_perf_side'
WRITER = 'monitor_probe_source'
MS = 1_000_000
HOLD = 2000 * MS
CTX = mp.get_context('spawn')
BLOCK = b'control and log processing\n' * 1024


def sources(version):
    directory = BASE if version == '4259' else S / 'adapter'
    check(version in ('4259', 'candidate') and directory.resolve() == directory, '版本或路径异常')
    paths = {k: directory / (k + '.py') for k in PINS}
    check(all(p.is_file() and not p.is_symlink() for p in paths.values()), '缺少实际适配器或录制器')
    data = {k: p.read_bytes() for k, p in paths.items()}
    hashes = {k: sha256(raw).hexdigest() for k, raw in data.items()}
    check(version != '4259' or hashes == PINS, '4259 适配器或录制器原件变化')
    return paths, data, hashes


def load(version):
    # 只执行已核对的字节。相对导入也从对应目录解析，不使用旧 pyc 或覆盖 adapter。
    paths, data, hashes = sources(version)
    name = '_observer_perf_' + version
    package = importlib.util.module_from_spec(importlib.util.spec_from_file_location(
        name, paths['recording'].parent / '__init__.py'))
    sys.modules[name] = package
    for key in ('recording', 'tad_ros_runtime'):
        spec = importlib.util.spec_from_file_location(name + '.' + key, paths[key])
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        setattr(package, key, mod)
        exec(compile(data[key], str(paths[key]), 'exec', dont_inherit=True), mod.__dict__)
    return package.tad_ros_runtime, package.recording.Wire, hashes


def stats(values):
    a = sorted(values)
    if not a:
        return dict(n=0)
    return dict(n=len(a), minimum=a[0], mean=sum(a)/len(a), p50=a[ceil(.5*len(a))-1],
                p95=a[ceil(.95*len(a))-1], p99=a[ceil(.99*len(a))-1], maximum=a[-1])


def resources():
    # 跟随 module.py 的定义。CPU 是被测进程全部线程之和，不含发送子进程。
    clock, cpu = time.monotonic_ns(), time.process_time_ns()
    rss = int(Path('/proc/self/statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')/2**20
    return clock, cpu, rss, len(os.listdir('/proc/self/task'))


def performance(rows):
    cpu = []
    for (a, x, *_), (b, y, *_) in zip(rows, rows[1:]):
        check(b > a and y >= x, '进程采样时钟异常')
        cpu.append(100*(y-x)/(b-a))
    peak = max(range(len(cpu)), key=cpu.__getitem__)
    return dict(cpu_pct=stats(cpu), peak_sim_ms=(peak+1)*50,
                process_ms=(rows[-1][1]-rows[0][1])/MS, wall_ms=(rows[-1][0]-rows[0][0])/MS,
                rss_mib=stats(r[2] for r in rows), rss_change_mib=rows[-1][2]-rows[0][2],
                os_threads=stats(r[3] for r in rows), last_cpu_pct=cpu[-1], last_rss_mib=rows[-1][2])


def plan(case, frames):
    # 停稳时留两对已发布的积压，冻结内按 10 Hz 再发 20 对。
    if case == 'freeze22':
        return [0, 1] + [MS*(50+100*i) for i in range(20)]
    if case == 'empty':
        return []
    check(case in CASES, '未知实验')
    period = 10 if case == 'stress' else 100
    return [MS*i for i in range(min(25,period//2), 50*(frames-1), period)]


def pause_until(ns):
    remaining = ns-time.monotonic_ns()
    if remaining > 0:
        time.sleep(remaining/1e9)


def publisher(conn, domain):
    from geometry_msgs.msg import PointStamped
    from std_msgs.msg import Int16
    with conn, ros_node(domain, WRITER) as node:
        pubs = {E: node.create_publisher(Int16,E,1), W: node.create_publisher(PointStamped,W,1)}
        deadline = time.monotonic()+8
        while not all(p.get_subscription_count() == 1 for p in pubs.values()):
            check(time.monotonic() < deadline, '合成双路订阅发现超时')
            time.sleep(.01)
        conn.send('ready')
        sent = []
        while True:
            cmd = conn.recv()
            if cmd == 'report':
                conn.send(sent)
                continue
            if cmd == 'stop':
                return
            origin, targets, ack = cmd
            for delay in targets:
                pause_until(origin+delay)
                i = len(sent)//2+1
                wait = PointStamped()
                wait.header.stamp.sec = 1
                wait.point.x, wait.point.y = 5000., float(i//10)
                wait.point.z = 5000.-wait.point.y
                for topic,msg in ((E,Int16(data=4)),(W,wait)):
                    before, wall = time.monotonic_ns(), time.time_ns()
                    pubs[topic].publish(msg)
                    end_wall, end = time.time_ns(), time.monotonic_ns()
                    sent.append((topic, i, before, wall, end_wall, end))
            if ack:
                conn.send('primed')


def receive(peer, timeout=12):
    check(peer.poll(timeout), '合成子进程响应超时')
    return peer.recv()


@contextmanager
def sender(node):
    peer, child = CTX.Pipe()
    proc = CTX.Process(target=publisher, args=(child, node.context.get_domain_id()))
    proc.start()
    child.close()
    try:
        check(receive(peer) == 'ready', '发布器未就绪')
        deadline = time.monotonic()+5
        while any([p.node_name for p in node.get_publishers_info_by_topic(k)] != [WRITER] for k in (E,W)):
            check(time.monotonic() < deadline, '双路发布者不唯一')
            time.sleep(.01)
        yield peer
    finally:
        try:
            peer.send('stop')
        except BrokenPipeError:
            pass
        peer.close()
        proc.join(5)
        if proc.is_alive():
            proc.terminate()
            proc.join()
    check(proc.exitcode == 0, '独立发布进程未正常退出')


def compare(sent, records, stamp):
    """按实发区间定位而非按数量配对。跨越边界的发布另列，绝不追取补帧。"""
    wanted, crossing, outside = [], [], []
    windows = {E: [], W: []}
    for k,i,a,x,y,b in sent:
        check(a <= b and x <= y and (not windows[k] or windows[k][-1][1] < x), '实发区间不唯一')
        windows[k].append((x,y,i))
        (wanted if b < stamp else outside if a >= stamp else crossing).append((k,i))
    actual, unknown = [], []
    for rec in records:
        k, src = rec['topic'], rec['source']
        hits = [i for x,y,i in windows[k] if x <= src <= y]
        if len(hits) != 1:
            unknown.append(rec['seq'])
        else:
            actual.append((k,hits[0]))
    missing = list((Counter(wanted)-Counter(actual)).elements())
    duplicate = list((Counter(actual)-Counter(set(actual))).elements())
    late = list((Counter(actual)-Counter(wanted)).elements())
    # 独立于漏数检查已实收的原序，例如 E3 在 W2 之前。
    rank = {v:i for i,v in enumerate(wanted)}
    order = [v for v in actual if v in rank]
    reversals = [(a,b) for a,b in zip(order,order[1:]) if rank[a] > rank[b]]
    return dict(sent=len(sent), inside=len(wanted), received=len(records), crossing=crossing,
                outside=outside, missing=missing, duplicate=duplicate, unexpected=late, unknown=unknown,
                inversions=reversals, exact=not crossing and not unknown and wanted == actual)


def analyse(frames, sent, hold):
    from wait_order_trace import decode
    from wait_source_review import publisher_snapshots
    events, wire, issues = [], {E:[], W:[]}, []
    last_seq = last_wire = previous = 0
    for index,(stamp,packet) in enumerate(frames):
        rows = []
        for k,rs in packet['wire'].items():
            if any(b['sequence']<=a['sequence'] for a,b in zip(rs,rs[1:])):
                issues.append(['channel_order',index,k])
            rows.extend((k,r) for r in rs)
        # 合并按话题分开的原始全局序号，不按 topic 或时间重排。
        for k,r in sorted(rows,key=lambda item:item[1]['sequence']):
            ns, seq = r['monotonic_ns'], r['sequence']
            if seq != last_seq+1 or not max(previous,last_wire) < ns < stamp:
                issues.append(['wire',index,seq])
            last_seq,last_wire = seq,ns
            if k == SIDE:
                continue
            wire[k].append(r)
            q = r['q26_observer']
            src,recv,take = (q[x] for x in ('source_timestamp_ns','received_timestamp_ns','take_wall_ns'))
            mono = q['take_mono_ns']
            if not (src and recv and src <= recv <= take and previous < q['round_started_ns'] <= mono <= ns
                    and q['sim_ms']==index*50 and q['phase'] in ('pre','post')
                    and r['observed_sdk_ms']==max(0,index*50-(50 if q['phase']=='pre' else 0))
                    and 0<=q['timeout_ns']<=(5 if q['phase']=='pre' else 2)*MS
                    and ('callback_end_ns' not in q or ns < q['callback_end_ns'] < stamp)):
                issues.append(['clock',index,seq])
            msg = decode(k,r)
            if not (msg == 4 if k == E else msg.point.x == 5000. and msg.point.y+msg.point.z == 5000.):
                issues.append(['payload',index,seq])
            events.append(dict(topic=k,seq=seq,source=src or 0,received=recv,take=take,
                               take_mono=mono,wire=ns,frame=index,round=q['round'],phase=q['phase'],
                               wire_end=q.get('wire_end_ns'),graph_end=q.get('graph_end_ns'),
                               callback_end=q.get('callback_end_ns')))
        if packet['wire_status']['last_sequence'] != last_seq:
            issues.append(['last_sequence', index])
        previous = stamp
    proof = compare(sent,events,previous)
    graph = publisher_snapshots(wire,writer_name=WRITER) if sent else None
    return dict(sequence=proof,issues=issues,publishers=graph,
                receive_to_take_us=stats((e['take']-e['received'])/1000 for e in events if e['received']),
                take_to_wire_us=stats((e['wire']-e['take_mono'])/1000 for e in events),
                peak_callbacks_per_frame=max(Counter(e['frame'] for e in events).values(), default=0),
                terminal=[e for e in events if e['frame']==len(frames)-1],
                held_takes=sum(hold[0] <= e['take_mono'] < hold[1] for e in events) if hold else None,
                held_sends=sum(hold[0] <= e[2] <= e[5] < hold[1] for e in sent) if hold else None,
                backlog_sends=sum(e[5] < hold[0] for e in sent) if hold else None,
                trace_sha256=sha256(json.dumps(events,sort_keys=True).encode()).hexdigest())


def side_callbacks(node, obs, wire):
    from std_msgs.msg import Int16
    events = []
    def side(msg):
        wire.save(SIDE,msg,'S.rx')
        events.append(('subscription',msg.data))
    node.create_subscription(Int16,SIDE,side,100)
    writer = node.create_publisher(Int16,SIDE,10)
    guard = node.create_guard_condition(lambda:events.append(('guard',1)))
    deadline = time.monotonic()+5
    while writer.get_subscription_count()!=1:
        check(time.monotonic()<deadline, '独立旁路订阅未发现')
        time.sleep(.01)
    def enqueue(i):
        writer.publish(Int16(data=i))
        guard.trigger()
        obs.create_task(lambda:events.append(('task',i)))
    return events,enqueue


def work():
    # 仅模拟约 300 µs 的任务与日志处理，使用可释放 GIL 的本机计算。无监听等待。
    start = time.monotonic_ns()
    while time.monotonic_ns()-start < 300_000:
        zlib.crc32(BLOCK)


def measure(runtime, obs, wire, node, peer, version, case, n):
    is_new = version == 'candidate'
    mixed = case in ('mixed','stress')
    side,enqueue = side_callbacks(node, obs, wire) if mixed else ([],None)
    samples, frames, steps = [], [], []
    hold = handoff = rejection = None
    prepared = []
    terminal_sends = 0
    target = SimpleNamespace(executor=obs,_wait_observer=obs)
    schedule = plan(case,n)
    initial = set(threading.enumerate())
    start = time.monotonic_ns()
    if case != 'freeze22':
        peer.send((start,schedule,False))
    try:
        for i in range(n):
            ms = i*50
            if case == 'freeze22' and i == n//2:
                peer.send((time.monotonic_ns(),schedule[:2],True))
                check(receive(peer)=='primed', '两对冻结前消息未发出')
                began = time.monotonic_ns()
                peer.send((began,schedule[2:],False))
                pause_until(began+HOLD)
                hold = [began,time.monotonic_ns()]
            due = start+ms*MS
            obs.begin(ms,'pre')
            runtime.TadRosRuntime._spin(target,max(.001,(due-time.monotonic_ns())/1e9))
            runtime.TadRosRuntime._drain_ready(target)
            pre = time.monotonic_ns()
            wire.sdk_ms = ms
            if mixed:
                enqueue(i)
                if i == n-1:
                    # 末步内叠加一对或三对。独立发送端不等待接收端，按实发时钟分窗。
                    pulse = [400_000] if case == 'mixed' else [300_000,1_000_000,1_500_000]
                    peer.send((time.monotonic_ns(),pulse,False))
                    terminal_sends += len(pulse)
            post = time.monotonic_ns()
            obs.begin(ms,'post')
            if is_new and i == n-1:
                runtime.TadRosRuntime._spin(target,.002,terminal=True)
            else:
                runtime.TadRosRuntime._spin(target,.002)
            runtime.TadRosRuntime._drain_ready(target)
            drained = time.monotonic_ns()
            if mixed and i == n-1:
                # 已结束普通调度。只有后续独立诊断轮才允许消费这组无关事件。
                before = len(side)
                enqueue(-1)
                if case == 'stress':
                    # 主就绪轮后独立发起。若迟到或跨界，保留实际位置。
                    peer.send((time.monotonic_ns(),[0],False))
                    terminal_sends += 1
            work()
            stamp = time.monotonic_ns()
            if is_new and i == n-1:
                try:
                    handoff = obs.finish_terminal(stamp)
                except RuntimeError as error:
                    # 跨截止拒绝须单列，保留未封末帧旁证。禁止补读、重试、归档或按通过处理。
                    obs.cancel_terminal()
                    rejection = dict(error=str(error),cause=repr(error.__cause__),
                                     unsealed_rows=getattr(wire,'rows',{}),sealed_frames=len(frames))
                if rejection is None:
                    check(isinstance(handoff,dict) and handoff['cut_ns']==stamp,'交接凭证与原始截止不符')
            if is_new and i == n-2:
                obs.prepare_terminal()
                prepared = sorted(t.name for t in set(threading.enumerate())-initial if t.is_alive())
            if rejection is None:
                frames.append((stamp,wire.drain()))
            samples.append(resources())
            steps.append([ms,(pre-due)/1000,(drained-post)/1000,(stamp-drained)/1000,
                          (samples[-1][0]-stamp)/1000])
    except BaseException:
        if is_new:
            obs.cancel_terminal()
        raise
    extra = sorted(t.name for t in set(threading.enumerate())-initial if t.is_alive())
    peer.send('report')
    sent = receive(peer)
    check(len(sent)==2*(len(schedule)+terminal_sends),'合成发送未达到指定数')
    if rejection is None:
        report = analyse(frames,sent,hold)
    else:
        report = dict(sequence=None,issues=[['finish_rejected',n-1]],terminal=None)
    if mixed and rejection is None:
        early = side[before:]
        frozen = json.dumps(frames[-1],sort_keys=True)
        for _ in range(6):
            obs.snapshot(.001)
        check(frozen==json.dumps(frames[-1],sort_keys=True),'诊断轮改变了原始末帧')
        expected = [(k,1 if k=='guard' else i) for i in [*range(n),-1]
                    for k in ('subscription','guard','task')]
        report['side'] = dict(during_terminal=early, counts=dict(Counter(k for k,_ in side)),
                              original_count=before, exactly_once=Counter(expected)==Counter(side),
                              after_cut=side[before:])
    report.update(resources=performance(samples), prepared_threads=prepared,new_threads_after_finish=extra,
                  rejection=rejection, sealed_frames=len(frames),
                  terminal_sends=sent[-2*terminal_sends:] if terminal_sends else [],
                  hold_ns=None if not hold else hold[1]-hold[0], handoff=handoff,
                  pre_late_us=stats(r[1] for r in steps), post_us=stats(r[2] for r in steps),
                  task_us=stats(r[3] for r in steps), finish_drain_us=stats(r[4] for r in steps),
                  last_two_steps=steps[-2:], last_stamp_ns=stamp)
    return report


def trial(version, case, n):
    from geometry_msgs.msg import PointStamped
    from std_msgs.msg import Int16
    from rclpy import executors
    from rclpy.utilities import get_rmw_implementation_identifier
    check(sha256(Path(executors.__file__).read_bytes()).hexdigest()==EXECUTOR,'Humble 执行器变化')
    runtime,Wire,hashes = load(version)
    domain,lock = runtime._private_domain(S)
    with lock,ros_node(domain) as node:
        wire = Wire(node,1000)
        wire.sdk_ms = 0
        obs = runtime._WaitObserver(wire,context=node.context)
        obs.add_node(node)
        try:
            wire.monitor(Int16,E)
            wire.monitor(PointStamped,W)
            if version == 'candidate':
                obs.bind_terminal()
            with sender(node) as peer:
                report = measure(runtime,obs,wire,node,peer,version,case,n)
        finally:
            obs.remove_node(node)
            obs.shutdown()
    return dict(case=case,version=version,frames=n,pid=os.getpid(),sha256=hashes,
                rmw=get_rmw_implementation_identifier(),**report)


def run_one(conn,*args):
    with conn:
        conn.send(trial(*args))


def separate(*args):
    parent,child = CTX.Pipe(duplex=False)
    worker = CTX.Process(target=run_one,args=(child,*args))
    worker.start()
    child.close()
    try:
        answer = receive(parent,60+args[-1]/10)
    finally:
        parent.close()
        worker.join(8)
        if worker.is_alive():
            worker.terminate()
            worker.join()
    check(worker.exitcode==0,'被测进程未正常退出')
    return answer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frames',type=int,default=41)
    parser.add_argument('--repeat',type=int,default=2)
    parser.add_argument('--cases',nargs='+',choices=CASES,default=CASES)
    args = parser.parse_args()
    check(args.frames >= 9 and args.repeat > 0, '至少 9 帧和一次对照')
    sys.dont_write_bytecode = True
    os.environ['PYTHONDONTWRITEBYTECODE']='1'
    os.environ['ROS_LOCALHOST_ONLY']='1'
    versions = ('4259','candidate')
    hashes = {k:sources(k)[2] for k in versions}
    rows = []
    for i in range(args.repeat):
        for case in args.cases:
            for version in (versions if i%2==0 else versions[::-1]):
                row = separate(version,case,args.frames)
                check(row['sha256']==hashes[version] and row['rmw']=='rmw_fastrtps_cpp','对照过程中版本变化')
                rows.append(dict(repeat=i+1,**row))
    print(json.dumps(dict(synthetic=True,allow_continue=False,versions=hashes,executor=EXECUTOR,
              rejected=sum(r['rejection'] is not None for r in rows),
              note='仅测独立 DDS 监听。无仿真、算法、控制器或正式评分。t0 后不回填。每例独立进程。',
              step_fields=['ms','pre_late_us','post_us','task_us','finish_drain_us'],samples=rows),
              indent=2,ensure_ascii=False,allow_nan=False))


if __name__ == '__main__':
    main()
