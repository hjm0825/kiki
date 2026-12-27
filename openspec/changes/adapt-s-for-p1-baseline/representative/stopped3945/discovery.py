"""3945 中断后同机独占域取证。只查看发现顺序，不发布车控、不签发上线或完成回执。"""
import fcntl
import argparse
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
INCIDENT = ROOT/'S/runs/s-q11-ociw3bey/S/runs/tad-sim/runs/48cb581621e84bc8875648d9d2b3d8eb'
BINARY = '4a2c0e3a85daad5fb1939d2f6c9b0891f0729065afbfec2875ca7dc2cf1f0d47'
PARAMS = '5adfed4a79a5499915c94a19bf1395bc3ba36a9db142c5adab43091f63a5dd5c'


def snapshot(node):
    result={}
    for topic in dual.TOPICS:
        get=node.get_subscriptions_info_by_topic if topic==lp.INPUT else node.get_publishers_info_by_topic
        result[topic]=sorted([v.node_namespace,v.node_name,bytes(v.endpoint_gid).hex(),v.topic_type]
                             for v in get(topic))
    return result


def frozen_endpoints(raw):
    """以不再变化的单次原始观察执行正式过滤。拒绝时仍保留原始名称、GID 和话题。"""
    def query(topic):
        return [SimpleNamespace(node_namespace=ns,node_name=name,endpoint_gid=bytes.fromhex(gid),
                                topic_type=msg) for ns,name,gid,msg in raw[topic]]
    obj=SimpleNamespace(get_subscriptions_info_by_topic=query,get_publishers_info_by_topic=query)
    try:
        return dict(ids=lp.endpoints(obj))
    except ValueError as exc:
        return dict(refusal=str(exc))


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
            runtime=SimpleNamespace(root=work,node=node,domain=domain)
            report['implementation_files']={m.__name__:digest_file(Path(m.__file__)) for m in (lp,dual,receipt)}
            with (base/'probe.log').open('wb') as log:
                old=lp.Restart()
                try:
                    old.before=None
                    report['old_pid']=launch(old,log)
                    start=monotonic_ns()
                    while True:
                        old.check_child()
                        spin_ms(400)
                        proof=old.readback(runtime)
                        if proof:break
                        require(monotonic_ns()-start<15_000_000_000,'首次参数核验超时')
                    before=report['before']=proof['after']
                    require(lp.generation(before) and digest(proof['parameters'])==PARAMS,'原代次未证实')
                    spin_ms(1200)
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
                offline=dict(old_pid=report['old_pid'],old_start=started,pidfd_exit=report['pidfd_exit'])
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
                    report['raw_changes']=[]
                    last=None
                    phase='observation'
                    # 高频只读采样，记录原始发现的先后次序。不是仿真步，不推进任务。
                    count=0
                    rejected=[]
                    after=None
                    while (now:=monotonic_ns())-start<15_000_000_000:
                        new.check_child()
                        ex.spin_once(timeout_sec=0.)
                        witness.executor.spin_once(timeout_sec=0.)
                        raw={name:snapshot(n) for name,n in [('primary',node),('fresh',witness.node)]}
                        count+=1
                        stamp=(monotonic_ns()-start)/1e6
                        if raw!=last:
                            processed={k:frozen_endpoints(v) for k,v in raw.items()}
                            entry=dict(ms_from=(now-start)/1e6,ms_to=stamp,raw=raw,
                                       processed=processed,number=count)
                            report['raw_changes'].append(entry)
                            last=raw
                            if any('refusal' in v for v in processed.values()):
                                rejected.append(len(report['raw_changes'])-1)
                                require(phase=='observation','读回期间出现矛盾')
                            else:
                                a,b=(processed[k]['ids'] for k in ('primary','fresh'))
                                try:
                                    entry['joint']=unambiguous(before,a,b)
                                except ValueError as exc:
                                    entry['conflict']=str(exc)
                                    raise
                                if entry['joint'] and after is None:
                                    after=b
                                    report['joint_ms']=stamp
                                    phase='joint'
                        if phase=='joint':
                            require(lp.endpoints(witness.node)==after and
                                    unambiguous(before,lp.endpoints(node),after),'独立核验中端点改变')
                            proof=new.readback(SimpleNamespace(root=work,node=witness.node))
                            if proof:
                                require(proof['new_pid']==report['new_pid'] and
                                        proof['after']==after and digest(proof['parameters'])==PARAMS
                                        and proof['binary']==BINARY and proof['command']==digest(proc['argv'])
                                        and lp.born(new.child.pid)==new.birth and new.child.poll() is None,
                                        '隔离新进程、参数或端点不一致')
                                require(unambiguous(before,lp.endpoints(node),lp.endpoints(witness.node)),
                                        '读回后双路复核失败')
                                report['readback_ms']=(monotonic_ns()-start)/1e6
                                report['after']=after
                                break
                        if mode!='dense' or stamp<25 or stamp>250:
                            spin_ms(1)
                    report.update(samples=count,rejected_indices=rejected,tight_window_ms=[25,250] if mode=='dense' else None)
                    require(after and report.get('readback_ms',float('inf'))<15000,'隔离观察未完成')
                    matching=[]
                    for i in rejected:
                        entry=report['raw_changes'][i]
                        for name,side in entry['raw'].items():
                            for topic in lp.OUTPUT:
                                for ns,n,gid,msg in side[topic]:
                                    if ns!='/' or n!=lp.LP:
                                        matching.append(dict(index=i,side=name,topic=topic,gid=gid,
                                             node=n,namespace=ns,topic_type=msg,
                                             same_gid_later=gid in after[topic],
                                             same_topic_type_later=any(v[2:]==[gid,msg] for v in last[name][topic])))
                    report['rejected_output_identifiers']=matching
                finally:
                    new.close()
                    witness.close()
                report['new_return']=new.child.returncode
        finally:
            ex.shutdown()
            node.destroy_node()
            rclpy.shutdown(context=context)
    require(report['old_return']==-15 and report['new_return']==0,'隔离子进程未按预期退出')
    report.update(diagnostic_only=True,allow_continue=False,confirmed_incident_identity=False)
    return report


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--domain',type=int,required=True)
    cli.add_argument('--dense',action='store_true',help='只在启动后 25 至 250 毫秒内连续查询原始图')
    args=cli.parse_args()
    from probes.isolated import protected
    with (ROOT/'S/runs/Q28-R1.lock').open('r') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        current=protected()
        require(current==lp.read(INCIDENT.parents[4]/'after.json') and not current['services']
                and (INCIDENT.parents[4]/'pause').exists(),'本机状态变化')
        result=run(args.domain,'dense' if args.dense else 'discovery-only')
        require(current==protected(),'主库状态变化')
        print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
