"""以真实本机 ROS 双进程验证就绪集合与末帧边界。全部为合成控制输入，不启动 P1 或 SDK。"""
from hashlib import sha256
import inspect
import json
from pathlib import Path
import time
from types import SimpleNamespace

from monitor_probe import E, W, EXECUTOR, check, isolated, publish, record_and_read, sender


def snapshot(runtime):
    from adapter.tad_ros_runtime import TadRosRuntime
    TadRosRuntime._drain_ready(runtime)


def trial(root, mode, extra=0):
    """额外采样仅为隔离实验取证，始终保留原截止帧实收。"""
    from std_msgs.msg import Int16
    from geometry_msgs.msg import PointStamped
    from adapter.recording import Wire
    from adapter.tad_ros_runtime import _WaitObserver
    from wait_order_trace import decode
    from representative_wait_window import partition, branch_rows, cycles, align
    from wait_source_review import publisher_snapshots

    with isolated(root) as node:
        wire = Wire(node, 1000)
        wire.sdk_ms = 0
        wire.monitor(Int16, E)
        wire.monitor(PointStamped, W)
        wire.sdk_ms = 41000
        executor = _WaitObserver(wire, context=node.context)
        executor.begin(41000, 'post')
        executor.add_node(node)
        runtime = SimpleNamespace(_wait_observer=executor)
        observed = []
        try:
            with sender(node) as peer:
                # 先收一个完整周期，避免空前缀。
                publish(peer, 'EW')
                snapshot(runtime)
                check(wire.sequence==2, '首周期未完成')
                for _ in range(extra):
                    snapshot(runtime)
                check(wire.sequence==2, '空轮收到计划外的消息')
                if mode=='early':
                    observed.append(publish(peer, 'EW'))
                elif mode=='split':
                    publish(peer, 'E')
                    time.sleep(.05)

                def while_busy():
                    # 仅在执行器已选出本轮就绪集合后，才通过控制管道通知另一个进程。
                    observed.append(publish(peer, 'W' if mode=='split' else 'EW'))

                if mode in ('busy','split'):
                    wake = node.create_guard_condition(while_busy)
                    wake.trigger()
                before = time.time_ns()
                snapshot(runtime)
                returned = time.time_ns()
                if mode=='after_snapshot':
                    observed.append(publish(peer, 'EW'))
                if mode!='outside':
                    check(len(observed)==1, '指定就绪轮未触发')
                cut_wall = time.time_ns()
                original = wire.drain()
                # 到这里已截断本次实收。此后未实收的消息不能追补到原帧。
                if mode=='outside':
                    observed.append(publish(peer, 'EW'))
                emitted, lines = observed[0]
                snapshot(runtime)
                probe = wire.drain()
                recorded = record_and_read(original)
                events = []
                all_rows = {}
                for k in (E,W):
                    a, b = recorded.get(k, []), probe['wire'].get(k, [])
                    all_rows[k] = a+b
                    check(len(a+b)==len(emitted[k])==2, '追加取证仍缺消息或出现重复')
                    for i,r in enumerate(a+b):
                        timing = r['q26_observer']
                        x,y = emitted[k][i]
                        src,recv = timing['source_timestamp_ns'], timing['received_timestamp_ns']
                        take = timing['take_wall_ns']
                        msg = decode(k,r)
                        check(msg==4 if k==E else (msg.point.x,msg.point.y,msg.point.z)==(5000.,0.,5000.),
                              '实收 CDR 与合成发送不一致')
                        check(x<=src<=y and src<=recv<=take and (take<cut_wall)==(i<len(a)),
                              '取数、接收、源时间和原始截止时钟不符')
                        if i==1:
                            check((recv<cut_wall)==(mode!='outside'), '中间件接收未落在预设区间')
                            if mode=='busy' or mode=='split' and k==W:
                                check(before<x<=y<returned, '控制管道没有在就绪轮内送达')
                            if mode=='after_snapshot':
                                check(returned<x<=y<cut_wall, '控制管道没有落在轮末与截止之间')
                            if mode=='outside':
                                check(cut_wall<x, '应为窗外发布')
                        events.append(dict(cycle=i+1, topic=k, sequence=r['sequence'],
                                           cut=i<len(a), tx=[x,y], source_ns=src, received_ns=recv,
                                           take_ns=take, round=timing['round']))
                check(publisher_snapshots(all_rows,writer_name='monitor_probe_source')['ok'],
                      '跨进程发布端点异常')
                order = [x['topic'] for x in sorted(events,key=lambda e:e['sequence'])]
                check(order==[E,W,E,W], '取证后两路实收原序异常')
                native = b''.join(b'[move_base-2] '+l for l in lines)
                off = len(native) if mode!='outside' else len(b''.join(b'[move_base-2] '+l for l in lines[:4]))
                native += b'[launch] synthetic end\n'
                glog = b''.join(lines)
                left, right = branch_rows(native[:off], native=True), branch_rows(native[off:], native=True)
                check([r[1] for r in left+right]==[r[1] for r in branch_rows(glog,native=False)],
                      '合成双日志不一致')
                e = [(4,r['sequence'],r['monotonic_ns']) for r in recorded[E]]
                w = recorded[W]
                actual = [len(e),len(w)]
                expected = dict(early=[2,2], split=[2,1], outside=[1,1], busy=[1,1], after_snapshot=[1,1])
                check(actual==expected[mode], '末帧实收次数与实验安排不符')
                if mode in ('early','outside'):
                    if mode=='outside':
                        left,right = partition(native,glog,off)
                        check(len(cycles(right))==1, '缺少帧外对照')
                    align(cycles(left),e,w)
                    reason = '窗内原序一致'
                else:
                    try:
                        partition(native,glog,off)
                    except ValueError as exc:
                        check(str(exc).endswith('两份原始控制、错误与等待日志不符') and left and not right,
                              '未复现目标拒绝')
                        reason = '已读原文一致，尾部无控制行，按原门槛拒绝'
                    else:
                        raise ValueError('缺少回调却继续')
                check(original['wire_status']['last_sequence']==sum(actual)
                      and probe['wire_status']['last_sequence']==4, '额外取证改变截止时刻回执')
                return dict(mode=mode, empty_rounds=extra, original=actual, later=[2-len(e),2-len(w)],
                            branch_counts=[len(left),len(right)], outcome=reason,
                            final_started_ns=before, returned_ns=returned, cut_ns=cut_wall, observations=events)
        finally:
            executor.remove_node(node)
            executor.shutdown()


def main():
    from rclpy import executors
    from rclpy.utilities import get_rmw_implementation_identifier
    from representative import ROOT
    check(sha256(Path(inspect.getfile(executors)).read_bytes()).hexdigest()==EXECUTOR, '执行器实现变化')
    tests=[('early',0),('busy',0),('split',0),('after_snapshot',0),('outside',0),('busy',32)]
    report = dict(synthetic=True, executor=EXECUTOR, rmw=get_rmw_implementation_identifier(),
                  producer_depth=1, subscriber_depth=100, cross_process=True, signed_off=False,
                  cases=[trial(ROOT,mode,n) for mode,n in tests],
                  note='发布进程依照管道信号执行，等待时长人为放大。追加取证只在帧截止后做，未改写已封存实收。')
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
