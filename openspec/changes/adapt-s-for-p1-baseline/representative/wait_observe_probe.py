"""只测原始两订阅的零等待快照。t0 后的实收永不合入 t0，禁止接入正式适配器。"""
from contextlib import ExitStack
from copy import deepcopy
from hashlib import sha256
import inspect
import json
from pathlib import Path
import time

from monitor_probe import E, W, EXECUTOR, check, isolated, publish, record_and_read, sender
from wait_order_trace import decode
from wait_terminal_review import log_window


def ready_only(executor, subscriptions):
    """本地实验专有等待集合。不从通用迭代器丢弃任何任务。"""
    from rclpy.impl.implementation_singleton import rclpy_implementation as impl
    with ExitStack() as stack:
        handles=[]
        for sub in subscriptions:
            check(executor.can_execute(sub), '有已领取或不可执行的订阅')
            stack.enter_context(sub.handle)
            handles.append(sub.handle)
        stack.enter_context(executor.context.handle)
        watch=impl.WaitSet(len(handles), 0, 0, 0, 0, 0, executor.context.handle)
        watch.clear_entities()
        for handle in handles:
            watch.add_subscription(handle)
        watch.wait(0)
        ready=set(watch.get_ready_entities('subscription'))
        return [sub for sub in subscriptions if sub.handle.pointer in ready]


def synthetic_observer():
    from adapter.tad_ros_runtime import _WaitObserver

    class Probe(_WaitObserver):
        only=False
        observed=None
        hook=None

        def _wait_for_ready_callbacks(self, *args, **kwargs):
            if not self.only:
                yield from super()._wait_for_ready_callbacks(*args, **kwargs)
                return
            check(not args and kwargs==dict(timeout_sec=0.), '只允许单次零等待')
            node,=self.get_nodes()
            check(node.get_name().startswith('monitor_check_'), '仅用于独立的合成节点')
            # 保留节点的原订阅遍历次序，不按想要的 E/W 顺序排序。
            subs=[s for s in node.subscriptions if s.topic_name in (E,W)]
            check(len(subs)==2 and {s.topic_name for s in subs}=={E,W} and all(s.raw for s in subs),
                  '两条监听身份不明确')
            chosen=ready_only(self,subs)
            self.observed=[s.topic_name for s in chosen]
            if self.hook:
                self.hook()
            for sub in chosen:
                check(self.can_execute(sub), '已取或执行中')
                yield self._make_handler(sub,node,self._take_subscription,self._execute_subscription),sub,node
    return Probe


def relation(data, lines, cut, end):
    """用真实不可改的读界检查合成控制日志。只给定已知的 t0 或 t1。"""
    from representative_wait_window import align, branch_rows, cycles
    raw=b''.join(b'[move_base-2] '+v for v in lines)+b'[launch] shutdown\n'
    groups,window=log_window(raw,b''.join(lines),cut,end)
    errors=[(decode(E,r),r['sequence'],r['monotonic_ns']) for r in data[E]]
    waits=data[W]
    check(all(decode(W,r).point.x==5000 for r in waits),'合成 W 取值不符')
    # 完整前缀中出现超出已读范围的新事件时，绝不补挪原始读界。
    try:
        align(cycles(branch_rows(raw[:cut],native=True)),errors,waits)
    except ValueError:
        aligned=False
    else:
        aligned=True
    return dict(logged=len(groups),callbacks=[len(errors),len(waits)],align=aligned,
                unread=window['unread_before_end'],outside=window['after_end_waits'],
                same_cycle_count=len(errors)==len(waits)==len(groups))


def offset():
    before=time.monotonic_ns()
    wall=time.time_ns()
    after=time.monotonic_ns()
    return [before,wall,after]


def trial(root, mode):
    from std_msgs.msg import Int16
    from geometry_msgs.msg import PointStamped
    from adapter.recording import Wire
    from wait_source_review import publisher_snapshots
    with isolated(root) as node:
        wire=Wire(node,1000)
        wire.sdk_ms=0
        wire.monitor(Int16,E)
        wire.monitor(PointStamped,W)
        wire.sdk_ms=41000
        executor=synthetic_observer()(wire,context=node.context)
        executor.begin(41000,'post')
        executor.add_node(node)
        try:
            with sender(node) as peer:
                published=[]
                def send(order):
                    published.append(publish(peer,order))
                send('EW')
                executor.snapshot(0.)
                check(wire.sequence==2, '首个完整控制周期未取出')
                if mode=='early':
                    send('EW')
                elif mode in ('split','after_end_W','adjacent'):
                    send('E')
                    time.sleep(.05)
                # 控制对照，模拟正常 post 最后一次选择完成后才出现的发布。
                if mode in ('busy','split','two','adjacent'):
                    key={'busy':'EW','split':'W','two':'EWEW','adjacent':'WEW'}[mode]
                    busy=node.create_guard_condition(lambda:send(key))
                    busy.trigger()
                executor.snapshot(0.)
                # 为无关实体布置混合就绪状态。用等待集确认真实订阅就绪，不取消息。
                side=[]
                other=node.create_subscription(Int16,'/observer_experiment',lambda msg:side.append(('sub',msg.data)),10)
                writer=node.create_publisher(Int16,'/observer_experiment',1)
                deadline=time.monotonic()+3
                while writer.get_subscription_count()!=1:
                    check(time.monotonic()<deadline, '无关订阅未发现')
                    time.sleep(.005)
                writer.publish(Int16(data=7))
                while not ready_only(executor,[other]):
                    check(time.monotonic()<deadline, '无关订阅未就绪')
                    time.sleep(.005)
                guard=node.create_guard_condition(lambda:side.append(('guard',1)))
                guard.trigger()
                task=executor.create_task(lambda:side.append(('task',1)))
                first=published[-1][1]
                cut=sum(len(b'[move_base-2] ')+len(v) for v in first)
                end0=offset()
                packet=wire.drain()
                baseline=deepcopy(packet)
                if mode=='after_end_W':
                    send('W')
                if mode=='after_selection':
                    executor.hook=lambda:send('EW')
                executor.only=True
                started=offset()
                executor.snapshot(0.)
                end1=offset()
                extra=wire.drain()
                check(not task.done() and not side and ready_only(executor,[other])==[other],
                      '无关订阅、任务或 guard 被抢跑')
                check(packet==baseline, '追加取证修改了原截止帧')
                executor.only=False
                # 脱离候选观察后，再正常执行。已取下来的原帧和补充样本都不再变化。
                for _ in range(6):
                    executor.snapshot(0.)
                check(task.done() and sorted(side)==[('guard',1),('sub',7),('task',1)],
                      '原执行器未保留无关任务或执行了多次')
                rest=wire.drain()
                original=record_and_read(packet)
                emitted,lines=published[-1]
                records=[]
                all_rows={}
                for k in (E,W):
                    all_rows[k]=original[k]+extra['wire'].get(k,[])+rest['wire'].get(k,[])
                    check(len(all_rows[k])==len(emitted[k]), '仅用于收尾取证的常规轮次仍有缺口')
                    for index,r in enumerate(all_rows[k]):
                        obs=r['q26_observer']
                        x,y=emitted[k][index]
                        source=obs['source_timestamp_ns']
                        received=obs['received_timestamp_ns']
                        take=obs['take_wall_ns']
                        check(x<=source<=y and source<=received<=take, '实际取数时钟冲突')
                        when='t0' if r['sequence']<=packet['wire_status']['last_sequence'] else (
                             't1' if r['sequence']<=extra['wire_status']['last_sequence'] else 'later')
                        check((when=='t0')==(take<end0[1]) and (when=='later')==(take>end1[1]),
                              '实收取时与测试截止不符')
                        records.append(dict(slot=index+1,topic=k,origin=when,sequence=r['sequence'],
                                           actual_source_ns=source,received_ns=received,take_ns=take,
                                           wire_mono_ns=r['monotonic_ns'],round=obs['round']))
                check(publisher_snapshots(all_rows,writer_name='monitor_probe_source')['ok'],
                      '合成双路发布者不符')
                probe_data={k:original[k]+extra['wire'].get(k,[]) for k in (E,W)}
                # 这是分开的反事实比较，不写回原始帧。只要有 t0 后的 take 就不能算成 t0 通过。
                t0=relation(original,lines,cut,(end0[1],end0[1]+end0[2]-end0[0]))
                t1=relation(probe_data,lines,cut,(end1[1],end1[1]+end1[2]-end1[0]))
                got=[x['topic'] for x in sorted(records,key=lambda a:a['sequence']) if x['origin']=='t1']
                check(got==executor.observed, '选择就绪集与取出原序不一致')
                if mode in ('busy','split'):
                    check(not t0['align'] and t1['align'] and not t1['unread']
                          and all(e['received_ns']<end0[1] for e in records), '已在中间件就绪的对照未复现')
                if mode=='after_end_W':
                    check(not t0['align'] and t1['align'] and any(e['actual_source_ns']>end0[1]
                          and e['origin']=='t1' for e in records), '跨窗误计反例未复现')
                if mode=='early':
                    check(t0['align'] and t1['align'] and not got, '已齐备时重复收取')
                if mode=='adjacent':
                    check(not t1['align'] and got==[E,W] and t0['callbacks']==[2,1]
                          and t1['callbacks']==[3,2], '相邻周期错序未被保留')
                if mode=='two':
                    check(t1['callbacks']==[2,2] and not t1['align'], '一个订阅多条积压时误判')
                if mode=='after_selection':
                    check(t0['align'] and t0['outside']==1 and t1['unread']==3 and not got, '右边界误判')
                return dict(mode=mode,t0=end0,probe_start=started,t1=end1,log_cut=cut,observed=executor.observed,
                            original=t0,comparison=t1,extra_work_ns=end1[0]-started[0],
                            unrelated_callbacks_during=0,unrelated_after=sorted(side),observations=records,
                            merge_into_original=False)
        finally:
            executor.remove_node(node)
            executor.shutdown()


def main():
    from rclpy import executors
    from rclpy.utilities import get_rmw_implementation_identifier
    from representative import ROOT
    check(sha256(Path(inspect.getfile(executors)).read_bytes()).hexdigest()==EXECUTOR,'执行器实现变化')
    modes=['early','busy','split','after_end_W','adjacent','two','after_selection']
    doc=dict(synthetic=True, executor=EXECUTOR, rmw=get_rmw_implementation_identifier(),
             comparison_only=True, committed=False, cases=[trial(ROOT,m) for m in modes],
             note='两端时间均保留。t0 是原样本结束，t1 是同一进程额外观察结束。任何新增实收都不属于 t0。')
    print(json.dumps(doc,ensure_ascii=False,allow_nan=False,indent=2))


if __name__=='__main__':
    main()
