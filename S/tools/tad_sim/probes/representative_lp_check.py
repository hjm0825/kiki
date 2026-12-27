"""离线核验已封存 LP 的两次独立启动。只管理本工具创建的进程，不接入采集或发布执行命令。"""
import argparse
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import tempfile
import time
from types import SimpleNamespace

from formal import digest,require
from representative import ROOT
from representative_lp_restart import (LP,Restart,assert_inputs,born,endpoints,generation,
                                       invocation,lp_parameters,original,read)
from release_store import digest_file


def files(run,work):
    """只复制本次归档指向的随包二进制和已签发的六份参数。"""
    import copy
    src=run.parents[3]
    require(run.name==read(run/'manifest.json')['run_id'] and src.parent.parent==ROOT/'runs'
            and src.name=='S' and run.parent==src/'runs/tad-sim/runs'
            and (src.parent/'summary.json').is_file() and run.resolve(strict=True)==run,
            '仅检查已关闭的本地正式录制')
    proc=original(run)
    invocation(src,proc)
    prefix=work/'runs/tad-sim/modules/P1_Planning/install'
    src_prefix=src/'runs/tad-sim/modules/P1_Planning/install'
    lp=Path(proc['entry'])
    require(lp.resolve()==lp and digest_file(lp)==digest_file(ROOT/lp.relative_to(src)),'随包 LP 不符')
    dest=prefix/lp.relative_to(src_prefix)
    dest.parent.mkdir(parents=True)
    shutil.copy2(lp,dest)
    trial=copy.deepcopy(proc)
    trial.update(entry=str(dest),executable=str(dest))
    trial['argv'][0]=str(dest)
    for f in trial['parameters']:
        file=Path(f['path'])
        if file.is_relative_to(src_prefix):
            require(digest_file(file)==f['sha256'] and file.resolve()==file,'配置失配')
            tmp=prefix/file.relative_to(src_prefix)
            tmp.parent.mkdir(parents=True,exist_ok=True)
        else:
            tmp=work.parent/'tmp'/file.name
        tmp.write_bytes(f['contents'].encode())
        trial['argv'][trial['argv'].index(f['path'])]=f['path']=str(tmp)
    return trial,assert_inputs(work,trial)


def wait_for(node,check,limit=20):
    import rclpy
    end=time.monotonic()+limit
    while time.monotonic()<end:
        rclpy.spin_once(node,timeout_sec=.05)
        result=check()
        if result:
            return result
    raise TimeoutError('私有 ROS 端点或参数读回超时')


def run_check(run,domain):
    import rclpy
    from rclpy.node import Node
    require(90<=domain<=99 and os.environ.get('ROS_LOCALHOST_ONLY')=='1','仅限本地隔离测试域')
    evidence=dict(scope='两次 LP 独立启动与 137 项参数复核，不含正式任务、注入或真实恢复判定',
                  reference=run.name,domain=domain,generations=[])
    with tempfile.TemporaryDirectory(prefix='q28-lp-') as folder:
        path=Path(folder)
        work=path/'S'
        for name in ('tmp','logs','home'):
            (path/name).mkdir()
        params=lp_parameters(run)
        proc,binary=files(run,work)
        env=dict(os.environ,ROS_LOG_DIR=str(path/'logs'),ROS_DOMAIN_ID=str(domain),
                 PLANNING_SIM_ROOT=str(work),HOME=str(path/'home'),PLANNING_SIM_VEHICLE='t100',
                 TMPDIR=str(path/'tmp'))
        os.environ.update(ROS_LOG_DIR=env['ROS_LOG_DIR'],ROS_DOMAIN_ID=env['ROS_DOMAIN_ID'])
        rclpy.init(args=[],domain_id=domain)
        node=Node('q28_lp_local_readback')
        try:
            for _ in range(10):
                rclpy.spin_once(node,timeout_sec=.05)
            require(set(node.get_node_names())=={node.get_name()},'测试域已被占用')
            previous=None
            with (path/'check.log').open('wb') as log:
                for _ in range(2):
                    child=subprocess.Popen(invocation(work,proc),env=env,cwd=path,
                            stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                    try:
                        fd=os.pidfd_open(child.pid)
                        try:
                            probe=Restart()
                            probe.params=params
                            probe.before=previous
                            probe.child=child
                            probe.proc=proc
                            probe.binary=binary
                            runtime=SimpleNamespace(root=work,node=node)
                            def step():
                                require(child.poll() is None,'测试 LP 意外退出')
                                return probe.readback(runtime)
                            result=wait_for(node,step)
                            previous=result['after']
                            require(generation(previous) and result['readback'] and child.pid==result['new_pid']
                                    and os.getsid(child.pid)==child.pid,'独立 LP 启动未证实')
                            entry=dict(pid=child.pid,born=born(child.pid),endpoints=previous,executable=binary,
                                       parameters=digest(result['parameters']),items=len(params))
                            poll=select.poll()
                            poll.register(fd,select.POLLIN)
                            signal.pidfd_send_signal(fd,signal.SIGTERM)
                            require(poll.poll(10000),'自有测试进程无退出回执')
                            entry['returncode']=child.wait(timeout=2)
                            entry['pidfd_exit']=True
                            evidence['generations'].append(entry)
                        finally:
                            os.close(fd)
                    except BaseException:
                        log.flush()
                        import sys
                        print((path/'check.log').read_text(errors='replace')[-1500:],file=sys.stderr)
                        raise
                    finally:
                        if child.poll() is None:
                            child.terminate()
                            child.wait(timeout=10)
                    wait_for(node,lambda:not any(endpoints(node).values()))
            one,two=evidence['generations']
            require(one['pid']!=two['pid'] and generation(two['endpoints'],one['endpoints']) and
                    one['parameters']==two['parameters']==digest(params),'LP 代次或实参不符')
        finally:
            node.destroy_node()
            rclpy.shutdown()
    return evidence


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path)
    parser.add_argument('--domain',type=int,default=98)
    args=parser.parse_args()
    print(json.dumps(run_check(args.run.resolve(),args.domain),ensure_ascii=False,indent=2))
