"""正式运行的只读旁路采样。限本轮服务及其模块，采集期间只存内存，单车结束后写独立文件。"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import time

FIELDS=['mono_ns','wall_ns','io_some_us','io_full_us','cpu_some_us','cpu_full_us',
        'mem_some_us','mem_full_us','sdk_b','sdk_mtime_ns','diag_b','diag_mtime_ns',
        'wal_b','wal_mtime_ns','probe_ns','latest_b','latest_mtime_ns',
        'planning_log_b','planning_log_mtime_ns','planning_log_atime_ns']
STOP={'异常','停派','暂停','录制无进展','本段结束'}
PROC=Path('/proc')


def process_name(pid):
    return (PROC/str(pid)/'comm').read_text().strip()


def coordinator(pid,state):
    if type(pid)!=int or pid<=1:
        raise ValueError('需要隔离服务进程号')
    path=PROC/str(pid)
    parts=(path/'cmdline').read_bytes().split(b'\0')
    if (path.stat().st_uid!=os.getuid() or Path(os.fsdecode(parts[0])).name!='txsim-local-service'
            or os.fsencode('--root='+str(state/'native-profile')) not in parts):
        raise ValueError('进程不属于本轮本机服务')
    return pid


def children(pid):
    for t in (PROC/str(pid)/'task').iterdir():
        try:
            yield from map(int,(t/'children').read_text().split())
        except FileNotFoundError:
            pass


def modules(pid,state):
    # 限当前服务、它启动的 SDK 和这几个 SDK 的工作进程。
    root=state.parents[1]/'tools/tad_sim'
    current={pid:'coordinator'}
    for child in children(coordinator(pid,state)):
        try:
            if process_name(child)=='txSimTraffic':
                current[child]='traffic'
                continue
            args=(PROC/str(child)/'cmdline').read_bytes().split(b'\0')
            if (len(args)>=3 and Path(os.fsdecode(args[0])).name=='txsim-module-launcher'
                    and args[1]==b'Enviroment' and Path(os.fsdecode(args[2])).name=='libenvpb.so'):
                current[child]='environment'
                continue
            for name in ('module','control_module'):
                if os.fsencode(root/(name+'.py')) not in args:
                    continue
                current[child]=name
                for worker in children(child):
                    cmd=(PROC/str(worker)/'cmdline').read_bytes().split(b'\0')
                    if os.fsencode(root/'worker.py') in cmd:
                        current[worker]='worker'
        except (FileNotFoundError,ProcessLookupError):
            pass
    return current


def blocked(procs):
    waits=[]
    for pid,name in procs.items():
        try:
            for t in (PROC/str(pid)/'task').iterdir():
                try:
                    if (t/'stat').read_bytes().rsplit(b') ',1)[1][:1]!=b'D':
                        continue
                    channel=(t/'wchan').read_text().strip()
                    waits.append([name,pid,int(t.name),channel])
                except (FileNotFoundError,ProcessLookupError):
                    pass
        except (FileNotFoundError,ProcessLookupError):
            pass
    return waits


def measure(files):
    a=time.monotonic_ns()
    vals=[a,time.time_ns()]
    for p in ('io','cpu','memory'):
        data={line.split()[0]:int(line.split('total=')[-1])
              for line in (PROC/'pressure'/p).read_text().splitlines()}
        vals.extend((data['some'],data.get('full',0)))
    for p in files:
        try:
            st=p.stat(follow_symlinks=False)
            vals.extend((st.st_size,st.st_mtime_ns))
        except FileNotFoundError:
            st=None
            vals.extend((-1,-1))
    vals.append(st.st_atime_ns if st else -1)
    vals.insert(14,time.monotonic_ns()-a)
    return vals


def observe(out,pid=None,*,finish_active=False):
    state=out/'S/runs/tad-sim'
    if pid is not None:
        coordinator(pid,state)
    destination=out/'pressure'
    destination.mkdir(exist_ok=True)
    if destination.is_symlink():
        raise ValueError('只写本轮独立采样目录')
    data=[]
    def save():
        if not data:
            return
        detail=dict(token=token,slot=slot,stage=out.name,wall=start,columns=FIELDS,samples=data,
                    processes=seen,uninterruptible=waits)
        with (destination/f'{slot}-{token}.json').open('x') as stream:
            json.dump(detail,stream,separators=(',',':'))
    token=None
    with (out/'progress.jsonl').open() as stream:
        while True:
            prev=stream.tell()
            line=stream.readline()
            if not line.endswith('\n'):
                stream.seek(prev)
                if (out/'after.json').is_file():
                    save()
                    return
                if token:
                    data.append(measure(files))
                    low=shutil.disk_usage(out).free<51*2**30
                    if low and finish_active and not (out/'pause').exists():
                        from representative_guard import request_pause
                        request_pause(out,'压力监测检测余量不足')
                    if len(data)>18000 or (low and not finish_active):
                        save()
                        if finish_active:
                            raise RuntimeError('压力监测窗口用尽')
                        return
                    if pid is not None:
                        if len(data)%20==1:
                            procs=modules(pid,state)
                            seen.update(procs)
                        # PSI 在近两次读数间累计。只在出现等待时额外采样 D 状态。
                        if len(data)>1 and data[-1][2]-data[-2][2]>2000:
                            t=time.monotonic_ns()
                            stuck=blocked(procs)
                            waits.append([t,time.monotonic_ns()-t,stuck])
                    time.sleep(.1)
                else:
                    time.sleep(.5)
                continue
            event=json.loads(line)
            label=event['event']
            if label=='开始':
                save()
                slot,token,start=event['slot'],event['token'],event['wall']
                if type(slot)!=int or not re.fullmatch('[a-f0-9]{32}',token):
                    raise ValueError('场次或位置')
                data,waits,seen=[],[],{}
                files=[state/'runs'/token/k for k in ('sdk.blocks','diagnostics.blocks','history.db-wal')]
                files.append(state/'sessions'/token/'latest.json')
                files.append(state/'runs'/token/'native-planning.log')
            if label in STOP or label in ('回读','归档对账'):
                save()
                token=None
                data=[]
                if label in STOP:
                    return


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('isolation',type=Path)
    parser.add_argument('--coordinator',type=int)
    parser.add_argument('--finish-active',action='store_true')
    args=parser.parse_args()
    out=args.isolation.resolve(strict=True)
    if (out.parent!=Path(__file__).resolve().parents[3]/'runs' or
            not re.fullmatch('s-q11-[a-z0-9_]{8}',out.name)):
        raise ValueError('非正式副本')
    observe(out,args.coordinator,finish_active=args.finish_active)
