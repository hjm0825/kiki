"""Bind acquisition to real hardware, inputs and a single dispatch interval."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import platform
from queue import Queue
import threading
import time

from .candidate import S, PROJECT, sha


ENGINE_FILES=('txsim-local-service','local_service.config.in','traffic/txSimTraffic','envpb/libenvpb.so')


def frozen_inputs(acceptance):
    from .runtime import PLAN_BUDGET_S
    rules = PROJECT/'openspec/changes/adapt-s-for-p1-baseline/evidence/formal/rules.json'
    from .efficiency import sources
    paths=[S/'vehicle/t100.yaml',S/'release.json',rules,*sources(rules),
           rules.parent.parent/'conditions/plan.json.gz',
           rules.parents[2]/'representative/selection.json',
           rules.parents[2]/'representative/deferred.jsonl',
           rules.parents[2]/'representative/delivery4283/priorities.md',
           PROJECT/'openspec/changes/design-p2-planning/design.md',
           PROJECT/'openspec/changes/design-p2-planning/review/functions.md']
    for folder in ('adapter','maps','tools/tad_sim','vendor/tad-python-sdk-1.0.0'):
        paths.extend(p for p in (S/folder).glob('*.py') if not p.name.startswith('test'))
    if acceptance:
        for folder in ('desktop','product'):
            paths.extend(p for p in (S/'tools/tad_sim'/folder).rglob('*') if p.is_file() and
                         p.suffix in ('.css','.js','.py','.cjs','.html') and not p.name.startswith('test'))
        paths.append(S/'p2-product.sh')
    base=S/'vendor/tadsim-1.0.0/opt/tadsim/resources/app/service'
    paths.extend(base/k for k in ENGINE_FILES)
    return dict(inputs={str(p.relative_to(PROJECT)):sha(p) for p in sorted(set(paths))},
                campaign='P2.0.0 Q28-R1' if acceptance else '工程探针，不计正式验收',
                budgets_ms=dict(sdk_step=50,step_timeout=60000,dispatch_margin=2,
                                planner_wait=round(1000*PLAN_BUDGET_S),control_wait=200,
                                observation_ttl=100,route=300000),
                gates=dict(rules=sha(rules),scope='Q28-R1',
                           standard='P1/Q28 原阈值，逐项报告适用性和缺证',
                            zero_safety_violations=True,exact_replay_required=True,platforms=['Linux','Windows']))


# Compare process namespaces, without reading command lines or signalling any
# other program. The sampling thread is outside our private PID namespace.
TRACKED={'txsim-local-ser','txSimTraffic','txsim-module-la','p2_sim','p2_lp','s03_dds_pub',
         'cmake','ninja','cc1','cc1plus','clang','clang++','ld.lld','colcon','ctest'}


def pressure():
    counts={}
    native={}
    processes={}
    publishers={}
    for path in Path('/proc').glob('[0-9]*/stat'):
        try:
            stat=path.read_bytes()
            name=stat[stat.index(b'(')+1:stat.rindex(b')')].decode(errors='replace')
            if name in TRACKED and not stat.split(b') ')[-1].startswith(b'Z '):
                if name in ('p2_sim','p2_lp'):
                    fields=stat[stat.rindex(b')')+2:].split()
                    processes[int(path.parent.name)]=dict(parent=int(fields[1]),name=name,start_ticks=int(fields[19]))
                if name=='s03_dds_pub':
                    fields=stat[stat.rindex(b')')+2:].split()
                    parent=int(fields[1])
                    owner=Path('/proc',str(parent),'stat').read_bytes()
                    publishers[int(path.parent.name)]=dict(
                        parent=parent,start_ticks=int(fields[19]),
                        parent_start_ticks=int(owner[owner.rindex(b')')+2:].split()[19]))
                if name=='txsim-local-ser':
                    # Between fork and exec S's module launchers briefly have
                    # their parent's name. Retain the tree and count its roots.
                    native[int(path.parent.name)]=int(stat[stat.rindex(b')')+2:].split()[1])
                else:
                    counts[name]=counts.get(name,0)+1
        except (OSError,ValueError):
            continue  # process disappeared during the scan
    stalls={}
    for key in ('cpu','io','memory'):
        try:
            stalls[key]=Path('/proc/pressure',key).read_text().splitlines()
        except OSError:
            stalls[key]=None
    if native:
        counts['txsim-local-ser']=sum(parent not in native for parent in native.values())
    # System counters only. Keep raw values to distinguish resets and deltas.
    wanted={'nr_dirty','nr_writeback','nr_dirtied','nr_written','pgpgin','pgpgout','pswpin','pswpout'}
    try:
        vmstat={k:int(v) for k,v in (line.split() for line in Path('/proc/vmstat').read_text().splitlines())
                if k in wanted}
    except (OSError,ValueError):
        vmstat=None
    return dict(processes=counts,coordinator_tree=native,planning_tree=processes,wall_publishers=publishers,
                psi=stalls,vmstat=vmstat)


def host():
    row=Path('/proc/stat').read_text().splitlines()[0].split()
    return dict(utc=datetime.now(timezone.utc).isoformat(),monotonic_ns=time.monotonic_ns(),
                cpu_ticks=list(map(int,row[1:9])),load=os.getloadavg(),**pressure())


_PERIOD_S=1.
_MAX_PENDING=60
_JOIN_S=30.


def _append(fd, row, *, sync=False):
    """One unbuffered write. On short write or failed sync retain the valid prefix."""
    data=(json.dumps(row,allow_nan=False)+'\n').encode()
    offset=os.lseek(fd,0,os.SEEK_CUR)
    try:
        if os.write(fd,data)!=len(data):
            raise OSError('主机采样写入不完整')
        if sync:
            os.fsync(fd)
    except OSError:
        os.ftruncate(fd,offset)
        raise


class _Monitor:
    """Single sampler and single writer. Only the owner may seal host.jsonl."""
    def __init__(self):
        self.stop=threading.Event()
        # One extra slot reserved for shutdown even when the consumer has died.
        self.pending=Queue(_MAX_PENDING+1)
        self.submitted=self.written=self.peak=self.max_write_us=0
        self.sample_error=self.write_error=None

    def sample(self):
        try:
            deadline=time.monotonic()+_PERIOD_S
            while not self.stop.wait(max(0.,deadline-time.monotonic())):
                deadline=time.monotonic()+_PERIOD_S
                row=host()
                if self.pending.qsize()>=_MAX_PENDING:
                    raise RuntimeError('主机采样队列已满，存在未写入样本')
                self.submitted+=1
                self.pending.put_nowait(dict(sample_seq=self.submitted,**row))
                self.peak=max(self.peak,self.pending.qsize())
        except BaseException as exc:
            self.sample_error=exc
            self.stop.set()

    def write(self, fd):
        try:
            while True:
                row=self.pending.get()
                if row is None:
                    return
                before=time.monotonic_ns()
                _append(fd,row)
                self.max_write_us=max(self.max_write_us,(time.monotonic_ns()-before)//1000)
                self.written+=1
        except BaseException as exc:
            self.write_error=exc
            self.stop.set()
        finally:
            os.close(fd)

    @contextmanager
    def recording(self, log):
        # The duplicate shares the offset and remains valid if a stalled writer
        # outlives a bounded join. It can never append a successful end marker.
        fd=os.dup(log.fileno())
        writer=threading.Thread(target=self.write,args=(fd,),daemon=True,name='p2-host-write')
        sampler=threading.Thread(target=self.sample,daemon=True,name='p2-host-sample')
        try:
            writer.start()
        except BaseException:
            os.close(fd)
            raise
        try:
            sampler.start()
            yield
        finally:
            self.stop.set()
            try:
                if sampler.is_alive():
                    sampler.join(_JOIN_S)
                if sampler.is_alive() or sampler.ident is None:
                    raise RuntimeError('主机采样线程未正常结束')
                # Timestamp the actual end of dispatch, before waiting for disk.
                end=host()
            finally:
                self.pending.put_nowait(None)
                writer.join(_JOIN_S)
            if writer.is_alive():
                raise RuntimeError('主机采样写入排空超时')
            if self.write_error:
                raise RuntimeError('主机采样写入失败') from self.write_error
            if self.sample_error:
                raise RuntimeError('主机采样失败: '+str(self.sample_error)) from self.sample_error
            if self.written!=self.submitted:
                raise RuntimeError('主机采样排空数量不一致')
            audit=dict(version=1,period_s=_PERIOD_S,capacity=_MAX_PENDING,peak_pending=self.peak,
                       submitted=self.submitted,committed=self.written,max_write_us=self.max_write_us)
            _append(log.fileno(),dict(end=True,sample_seq=self.written+1,host_queue=audit,**end),sync=True)


@contextmanager
def capture(state,acceptance,*,interactive=False):
    if interactive and acceptance:
        raise ValueError('交互模式禁止正式测量')
    with (S/'runs/.p2-performance.lock').open('a') as lock:
        fcntl.flock(lock,(fcntl.LOCK_SH if interactive else fcntl.LOCK_EX)|fcntl.LOCK_NB)
        machine=dict(system=platform.platform(),python=platform.python_version(),cpus=sorted(os.sched_getaffinity(0)),
                     model=next(line.split(':',1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                                if line.startswith('model name')),clock_ticks=os.sysconf('SC_CLK_TCK'),
                     exclusive=acceptance,interactive=interactive,kind='host',sample_seq=0,**host())
        with (state/'host.jsonl').open('xb',buffering=0) as log:
            _append(log.fileno(),machine)
            if acceptance and machine['processes']:
                raise RuntimeError('发现其他仿真、编译或测试任务，尚未派发 '+str(machine['processes']))
            with _Monitor().recording(log):
                yield
