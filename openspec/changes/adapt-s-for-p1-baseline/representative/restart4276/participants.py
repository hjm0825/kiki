"""4276 的三参与者、异名发布者与真实订阅者退出隔离对照。没有场景、运动任务或正式结果。"""
import argparse
import fcntl
import representative_lp_identity as identity
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import tempfile
from time import monotonic_ns
from types import SimpleNamespace

from formal import digest, require
from probes.representative_lp_check import files
from release_store import digest_file
import representative_lp_restart as lp
from representative_lp_dual import Observer,unambiguous
import representative_lp_dual as dual
import representative_lp_receipt as receipt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
PRIOR = ROOT/'S/runs/s-q11-lkj2_b9o/S/runs/tad-sim/runs/c1491332d3454185bc130bc2d1b0afbc'
INCIDENT = ROOT/'S/runs/s-q11-v66j_8rv/S/runs/tad-sim/runs/1203a2c8e4204101a8d750908cf80d2e'
BINARY = '4a2c0e3a85daad5fb1939d2f6c9b0891f0729065afbfec2875ca7dc2cf1f0d47'
PARAMS = '5adfed4a79a5499915c94a19bf1395bc3ba36a9db142c5adab43091f63a5dd5c'


def run(domain, mode):
    import rclpy
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.node import Node
    from rclpy.utilities import get_rmw_implementation_identifier
    from rclpy.signals import SignalHandlerOptions
    require(90<=domain<=99 and os.environ.get('ROS_LOCALHOST_ONLY')=='1' and
            Path.cwd()==ROOT, '仅限本机独占测试域')
    require((INCIDENT.parents[4]/'after.json').is_file() and
            not lp.read(INCIDENT.parents[4]/'after.json')['services'], '采集未退出')
    require(lp.lp_parameters(PRIOR)==lp.lp_parameters(INCIDENT) and
            digest(lp.lp_parameters(PRIOR))==PARAMS and
            [p['sha256'] for p in lp.original(PRIOR)['parameters']]==
            [p['sha256'] for p in lp.original(INCIDENT)['parameters']], '参考参数错配')
    report=dict(scope='只启动本工具自己的独立 LP。无真实任务，不代替实录或准入。',mode=mode,
                original=INCIDENT.name,source=PRIOR.name,domain=domain,binary=BINARY,params=PARAMS,
                checks=137,rmw=get_rmw_implementation_identifier(),transitions=[],
                formal=False,signed_off=False)
    with tempfile.TemporaryDirectory(prefix='lp-private-',dir=HERE) as tmp:
        base=Path(tmp)
        for p in ('tmp','logs','home'):
            (base/p).mkdir()
        work=base/'S'
        proc,binary=files(PRIOR,work)
        require(binary==BINARY==digest_file(Path(lp.original(INCIDENT)['entry'])), '二进制变化')
        env=dict(os.environ,ROS_LOG_DIR=str(base/'logs'),ROS_DOMAIN_ID=str(domain),
                 PLANNING_SIM_ROOT=str(work),HOME=str(base/'home'),PLANNING_SIM_VEHICLE='t100',
                 TMPDIR=str(base/'tmp'))
        os.environ.update(ROS_LOG_DIR=env['ROS_LOG_DIR'],ROS_DOMAIN_ID=str(domain))
        context=Context()
        rclpy.init(args=[],context=context,domain_id=domain,signal_handler_options=SignalHandlerOptions.NO)
        node=Node('tad_t100_runtime',context=context)
        ex=SingleThreadedExecutor(context=context)
        ex.add_node(node)
        peers=[]
        def spin_ms(ms):
            end=monotonic_ns()+ms*1000000
            while (rem:=end-monotonic_ns())>0:
                ex.spin_once(timeout_sec=min(.005,rem/1e9))
        def launch(handle,log):
            child=subprocess.Popen(lp.invocation(work,proc),env=env,cwd=base,
                  stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            try:
                handle.child=child
                handle.child_fd=os.pidfd_open(child.pid)
            except BaseException:
                if child.poll() is None:child.terminate()
                child.wait(timeout=10)
                raise
            require(os.getsid(child.pid)==child.pid, '非私有进程')
            handle.proc=proc
            handle.binary=binary
            handle.params=lp.lp_parameters(PRIOR)
            return child.pid
        try:
            spin_ms(1200)
            require(node.get_node_names()==[node.get_name()] and not any(lp.endpoints(node).values()),
                    '本机测试域已占用')
            from ld_decider_msgs.msg import PlanningInput
            for name in ('q28_probe_subscriber_a','q28_probe_subscriber_b'):
                side=Context()
                rclpy.init(args=[],context=side,domain_id=domain,signal_handler_options=SignalHandlerOptions.NO)
                other=Node(name,context=side,start_parameter_services=False,enable_rosout=False)
                peers.append(other)
                require(other.context.get_domain_id()==domain,'独立订阅者域错误')
            for participant in [node,*peers]:
                participant.create_subscription(PlanningInput,lp.INPUT,lambda msg:None,10)
            runtime=SimpleNamespace(root=work,node=node,domain=domain)
            report['implementation_files']={m.__name__:digest_file(Path(m.__file__)) for m in (lp,dual,receipt,identity)}
            with (base/'probe.log').open('wb') as log:
                old=lp.Restart()
                try:
                    old.before=None
                    report['old_pid']=launch(old,log)
                    start=monotonic_ns()
                    while True:
                        old.check_child()
                        spin_ms(300)
                        proof=old.readback(runtime)
                        if proof:break
                        require(monotonic_ns()-start<15_000_000_000,'首次参数核验超时')
                    before=report['before']=proof['after']
                    require(lp.generation(before) and digest(proof['parameters'])==PARAMS,'原代次未证实')
                    spin_ms(1200)
                    baseline=report['baseline']={}
                    identity.capture(node,baseline)
                    bound=identity.baseline(before,baseline)
                    require(len(bound)==3 and set(bound.values())==
                            {('/',item.get_name()) for item in [node,*peers]},'原订阅基准错配')
                    started=lp.born(old.child.pid)
                    p=select.poll()
                    p.register(old.child_fd,select.POLLIN)
                    signal.pidfd_send_signal(old.child_fd,signal.SIGTERM)
                    require(p.poll(5000),'隔离 LP 未退出')
                    exit_ns=monotonic_ns()
                    report['old_return']=old.child.wait(timeout=2)
                    report['pidfd_exit']=True
                finally:
                    old.close()
                # 测试间隔与原正式故障的 1 秒离线观察窗一致，不先等发现缓存清除。
                sent=dict(ms=0,old_pid=report['old_pid'],old_start=started,domain=domain,before=before,baseline=baseline)
                offline=dict(ms=50,old_pid=sent['old_pid'],old_start=started,pidfd_exit=report['pidfd_exit'])
                witness=Observer(domain,offline)
                report['init_ms']=witness.init_ns/1e6
                spin_ms(max(0,1000-(monotonic_ns()-exit_ns)/1e6))
                report['before_spawn']=lp.endpoints(node)
                new=lp.Restart()
                try:
                    new.before=before
                    start=monotonic_ns()
                    report['gap_ms']=(start-exit_ns)/1e6
                    report['new_pid']=launch(new,log)
                    require(report['old_pid']!=report['new_pid'],'新旧进程冲突')
                    new.birth=lp.born(new.child.pid)
                    new.sent,new.offline=sent,offline
                    new.spawned=dict(ms=1050,new_pid=new.child.pid,new_start=new.birth,domain=domain)
                    new.observer=witness
                    new.phase='starting'
                    new.stamps={'starting':1050}
                    new.last=1050
                    report['observations']=[]
                    last=None
                    proof=None
                    old_set={v[0] for v in before.values()}
                    while (now:=monotonic_ns())-start<15_000_000_000:
                        new.check_child()
                        spin_ms(50)
                        ms=(monotonic_ns()-start)/1e6
                        if not proof:
                            runtime.sim_ms=new.last+50
                            result=new.step(runtime)
                            proof,graph=result['receipt'],result['graph']
                            ids,fresh=graph['primary'],graph['fresh']
                            report['observations'].append(graph)
                            if proof:
                                require(proof['new_pid']==report['new_pid'] and
                                        lp.generation(proof['after'],before) and
                                        digest(proof['parameters'])==PARAMS,'新代次或参数错误')
                                report['readback_ms']=(monotonic_ns()-start)/1e6
                                report['relative_step_ms']=runtime.sim_ms-1050
                                report['command_match']=proof['command']==digest(proc['argv'])
                                require(report['command_match'] and proof['binary']==BINARY,'读回进程身份不符')
                                report['after']=proof['after']
                        state=dict(ids=ids,fresh=fresh,joint=graph['joint'],peer_pending=graph['peer_pending'],peer_missing=graph['peer_missing'],pending=graph['pending'],old_counts=[len(old_set.intersection(x)) for x in ids.values()],
                                   valid=lp.generation(ids,before),client=new.client is not None,
                                   requested=new.future is not None,readback=bool(proof))
                        if state!=last:
                            report['transitions'].append(dict(ms=ms,**state))
                            last=state
                        if proof:
                            require(unambiguous(before,ids,fresh) and state['joint'],'新代次身份仍未确认')
                            break
                    require(proof and proof['readback'],'缺少正向隔离结果')
                    from ld_decider_msgs.msg import PlanningResult
                    # 完成真实进程回读后，用无数据的具名端点和基准订阅者消失分别检查拒绝。
                    endpoint=peers[0].create_publisher(PlanningResult,lp.OUTPUT[1],10)
                    def sample_pair():
                        snap={'primary':{},'fresh':{}}
                        identity.capture(node,snap['primary'])
                        identity.capture(witness.node,snap['fresh'])
                        return snap
                    def await_change(predicate):
                        deadline=monotonic_ns()+4_000_000_000
                        while monotonic_ns()<deadline:
                            spin_ms(50)
                            v=sample_pair()
                            if predicate(v):return v
                        raise ValueError('独立域未发现目标变化')
                    def reject_changed(key,change,reason):
                        gate=identity.Identity(before,baseline)
                        require(gate.observe(graph['confirmed']['raw'])['joint'],'正常对照未确认')
                        gate.requested=True
                        try:gate.observe(change)
                        except ValueError as exc:
                            require(reason in str(exc),'拒绝原因不符')
                            report[key]=dict(raw=change,reason=str(exc))
                        else:
                            raise ValueError('未拒绝变化的端点')
                    wrong=await_change(lambda s:all(any(r[1]==peers[0].get_name() for r in v[lp.OUTPUT[1]])
                                                         for v in s.values()))
                    reject_changed('named_foreign',wrong,'其他发布者')
                    require(peers[0].destroy_publisher(endpoint),'临时发布者未退出')
                    await_change(lambda s:all(all(r[1]==lp.LP for r in v[lp.OUTPUT[1]]) for v in s.values()))
                    peer=peers[-1]
                    own,=[s for s in peer.subscriptions if s.topic_name==lp.INPUT]
                    require(peer.destroy_subscription(own),'订阅者未退出')
                    dropped=await_change(lambda s:all(all(r[1]!=peer.get_name() for r in v[lp.INPUT]) for v in s.values()))
                    reject_changed('lost_subscriber',dropped,'已见共享订阅端消失')
                    report['events']=dict(sent=dict(sent,scope='isolated-probe'),
                                          offline=dict(offline,observer_domain=domain,observer_init_ns=witness.init_ns),
                                          starting=new.spawned,online=proof)
                finally:
                    new.close()
                    witness.close()
                report['new_return']=new.child.returncode
                report['within_15000_ms']=report.get('readback_ms',float('inf'))<=15000
        finally:
            ex.shutdown()
            for other in peers:
                ctx=other.context
                other.destroy_node()
                rclpy.shutdown(context=ctx)
            node.destroy_node()
            rclpy.shutdown(context=context)
    require(report['old_return']==-15 and report['new_return']==0 and report['within_15000_ms']
            and 0<report['relative_step_ms']<=15000 and report['transitions'][-1]['readback']
            and report['after']==report['transitions'][-1]['fresh']
            and all(v['ms']==1100+i*50 for i,v in enumerate(report['observations'])),
            '新代次或隔离试验的全周期核验失败')
    from recovery_sources import dual_observations
    graphs=[(g['ms'],g) for g in report['observations']]
    report['review']=dual_observations([dict(ms=t,process=dict(graph=g),lp_outputs=[]) for t,g in graphs],
                    report['events'],dict(count=len(graphs),digest=digest(graphs)),formal_run=True)
    require(report['review']['version']==identity.SHARED_VERSION and report['review']['baseline']==digest(baseline)
            and report['review']['elapsed_ms']==report['relative_step_ms'],'独立核验不一致')
    return report


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--domain',type=int,required=True)
    cli.add_argument('--mode',choices=['dual'],required=True)
    args=cli.parse_args()
    from probes.isolated import protected
    with (ROOT/'S/runs/Q28-R1.lock').open('r') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        status=protected()
        require(not status['services'] and status==lp.read(INCIDENT.parents[4]/'after.json')
                and (INCIDENT.parents[4]/'pause').is_file(),'本机服务或停派状态变化')
        answer=run(args.domain,args.mode)
        require(protected()==status and all(g['version']==identity.SHARED_VERSION and g['raw'] for g in answer['observations']),
                '本机环境或新版原始观察不符')
    print(json.dumps(answer,ensure_ascii=False,indent=2,allow_nan=False))
