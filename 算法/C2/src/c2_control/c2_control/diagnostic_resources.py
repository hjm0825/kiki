"""Read-only host resource evidence, owned by the existing runtime source.

No business callback calls the sampler. Host measurements include other work.
Thermal evidence and approved ET7 resource pressure never authorize control.
"""
from __future__ import annotations

import csv
from collections import deque
import io
import json
import math
from pathlib import Path
import re
import subprocess
import threading
import time

from .diagnostic_health import Problem


GPU_FIELDS = ('uuid', 'driver_version', 'temperature.gpu', 'utilization.gpu',
    'memory.used', 'memory.total', 'power.draw', 'clocks.current.graphics',
    'clocks.current.memory', 'clocks_event_reasons.hw_thermal_slowdown',
    'clocks_event_reasons.sw_thermal_slowdown',
    'clocks_event_reasons_counters.hw_thermal_slowdown',
    'clocks_event_reasons_counters.sw_thermal_slowdown')
GPU_FLAGS = GPU_FIELDS[-4:-2]
GPU_COUNTERS = GPU_FIELDS[-2:]
RESOURCE_BUDGET_VERSION = 'ET7-20261027-APPROVED-RESOURCE-1'


class PressureWindows:
    """Bounded state inside the existing resource worker; no IO or control."""
    def __init__(self):
        self.started = None
        self.cpu = deque()
        self.high_since = {}
        self.active = {}

    def interrupt(self):
        self.started = None
        self.cpu.clear()
        self.high_since.clear()
        # An observation hole is not evidence that known pressure disappeared.

    def update(self, sample, valid):
        started = sample['started_ns']
        if not valid:
            self.interrupt()
            return list(self.active.values()), {'ready': False, 'interrupted': True}, None
        previous, self.started = self.started, started
        if previous is not None:
            self.cpu.append((previous, started, sample['host']['cpu_busy_percent']))
        cutoff = started - 30_000_000_000
        while self.cpu and self.cpu[0][1] <= cutoff:
            self.cpu.popleft()
        if len(self.cpu) > 512:
            self.interrupt()
            return list(self.active.values()), {'ready': False}, 'CPU interval capacity exceeded'
        covered = sum(end-max(begin, cutoff) for begin, end, _ in self.cpu)
        cpu_ready = covered == 30_000_000_000
        average = (sum((end-max(begin, cutoff))*value for begin, end, value in self.cpu)
                   / covered if covered else None)
        windows = dict(ready=cpu_ready, cpu_covered_ns=covered, cpu_average_percent=average,
                       cpu_window_ns=30_000_000_000, cpu_intervals=len(self.cpu),
                       memory_duration_ns=5_000_000_000, memory={}, evaluated_pressure_scopes=[])

        def pressure(code, identity, threshold, severity, value, duration, since):
            return Problem('RESOURCE', code,
                '主机资源%s压力；不是runtime线程损坏或本仿真负载归因' % ('严重' if severity == 2 else '持续'),
                severity=severity, scope='host/resources/' + identity + '/' + str(threshold),
                safety_action='只读资源压力；不制动、不重试、不解除后端锁',
                recovery='新鲜完整观测低于对应门限；健康仍须连续2秒/4份新快照恢复',
                evidence=tuple((k,json.dumps(v,ensure_ascii=False,allow_nan=False)) for k,v in (
                    ('budget_version',RESOURCE_BUDGET_VERSION), ('threshold_percent',threshold),
                    ('observed_percent',value), ('duration_ns',duration),
                    ('window_start_ns',since), ('window_end_ns',started),
                    ('sample_sequence',sample['sequence']))))

        if cpu_ready:
            for threshold, severity in ((85, 1), (95, 2)):
                key = ('cpu', threshold)
                if average >= threshold:
                    self.active[key] = pressure('CPU_PRESSURE', 'cpu', threshold, severity,
                                                average, covered, cutoff)
                    windows['evaluated_pressure_scopes'].append(self.active[key].scope)
                else:
                    self.active.pop(key, None)
        memory = sample['host']['memory_kib']
        total, available = integer(memory['MemTotal']), integer(memory['MemAvailable'])
        metrics = [('ram', 'RAM_PRESSURE', 100*(total-available)/total)]
        for uuid, row in sample['gpus'].items():
            identity = 'gpu/' + uuid + '/' + row['driver_version']
            metrics.append((identity, 'GPU_MEMORY_PRESSURE',
                            100*float(row['memory.used'])/float(row['memory.total'])))
        for identity, code, value in metrics:
            windows['memory'][identity] = dict(used_percent=value, continuous_high_ns={})
            for threshold, severity in ((85, 1), (95, 2)):
                key = (identity, threshold)
                if value < threshold:
                    self.high_since.pop(key, None)
                    self.active.pop(key, None)
                    duration = 0
                else:
                    since = self.high_since.setdefault(key, started)
                    duration = started - since
                    if duration >= 5_000_000_000:
                        self.active[key] = pressure(code, identity, threshold, severity,
                                                    value, duration, since)
                        windows['evaluated_pressure_scopes'].append(self.active[key].scope)
                windows['memory'][identity]['continuous_high_ns'][str(threshold)] = duration
        return list(self.active.values()), windows, None


def read_small(path, limit=65536):
    with Path(path).open('r') as stream:
        value = stream.read(limit + 1)
    if len(value) > limit:
        raise ValueError('resource file exceeds observation limit')
    return value


def integer(value):
    if isinstance(value, bool):
        raise ValueError('boolean is not a resource counter')
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch(r'[0-9]+', value):
        return int(value)
    raise ValueError('resource counter unavailable or invalid')


def parse_gpu(text):
    if len(text) > 65536:
        raise ValueError('GPU response exceeds observation limit')
    rows = list(csv.reader(io.StringIO(text), skipinitialspace=True))
    if not 2 <= len(rows) <= 9:
        raise ValueError('GPU row count outside observation capability')
    header = [re.sub(r'\s+\[[^]]+\]$', '', v.strip()) for v in rows[0]]
    if len(header) != len(set(header)) or set(header) != set(GPU_FIELDS):
        raise ValueError('GPU header mismatch')
    result = {}
    for values in rows[1:]:
        if len(values) != len(header):
            raise ValueError('GPU row width mismatch')
        row = dict(zip(header, (v.strip() for v in values)))
        identity = row['uuid']
        if not identity.startswith('GPU-') or identity in result or len(identity) > 128:
            raise ValueError('GPU identity missing, oversized or duplicated')
        result[identity] = row
    return result


class ResourceStopped(Exception):
    pass


class ResourceSampler:
    """IO runs only in the source-owned worker, never in its heartbeat."""
    def __init__(self, stop_event=None):
        self.sequence = 0
        self.cpu_previous = None
        self.stop_event = stop_event or threading.Event()
        self.query_lock = threading.Lock()
        self.query_process = None

    def _check_stop(self):
        if self.stop_event.is_set():
            raise ResourceStopped()

    def _read(self, path, limit=65536):
        self._check_stop()
        value = read_small(path,limit)
        self._check_stop()
        return value

    def cancel(self):
        # Serialize shutdown with Popen creation. Only this sampler's exact
        # Popen handle is signalled; no process-name or group-wide cleanup.
        self.stop_event.set()
        with self.query_lock:
            child = self.query_process
            if child is not None and child.poll() is None:
                child.kill()
        if child is not None:
            try:
                child.wait(timeout=1.)
            except subprocess.TimeoutExpired:
                return False
        return True

    def _gpu_command(self):
        with self.query_lock:
            self._check_stop()
            if self.query_process is not None and self.query_process.poll() is None:
                raise RuntimeError('previous GPU query has not exited')
            child = subprocess.Popen(['nvidia-smi','--query-gpu='+','.join(GPU_FIELDS),'--format=csv,nounits'],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            self.query_process = child
        try:
            try:
                stdout,stderr = child.communicate(timeout=.8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate(timeout=1.)
                raise TimeoutError('GPU query exceeded .8s candidate IO budget')
            self._check_stop()
            return child.returncode,stdout,stderr
        finally:
            with self.query_lock:
                if child.poll() is not None and self.query_process is child:
                    self.query_process = None

    def sample(self):
        self._check_stop()
        self.sequence += 1
        sample = dict(sequence=self.sequence, started_ns=time.monotonic_ns(),
                      errors={}, host={}, cpu_counters={}, cpu_frequency_khz={}, cpu_temperature_c={}, gpus={})
        def collect(key, function):
            try:
                self._check_stop()
                result = function()
                self._check_stop()
                return result
            except ResourceStopped:
                raise
            except Exception as exc:
                sample['errors'][key] = repr(exc)[:512]
                return None
        def host():
            cpu = [integer(v) for v in self._read('/proc/stat').splitlines()[0].split()[1:9]]
            if len(cpu) != 8:
                raise ValueError('host CPU counters missing')
            delta = [a-b for a,b in zip(cpu,self.cpu_previous)] if self.cpu_previous else []
            self.cpu_previous = cpu
            if delta and min(delta) < 0:
                raise ValueError('host CPU counter regression')
            busy = 100*(sum(delta)-delta[3]-delta[4])/sum(delta) if delta and sum(delta)>0 else None
            memory = {line.split(':')[0]:integer(line.split()[1]) for line in self._read('/proc/meminfo').splitlines()
                      if line.split(':')[0] in ('MemTotal','MemAvailable','SwapTotal','SwapFree')}
            if set(memory) != {'MemTotal','MemAvailable','SwapTotal','SwapFree'}:
                raise ValueError('host memory fields missing')
            sample['host'] = dict(cpu_busy_percent=busy, memory_kib=memory)
        collect('host', host)
        cpu_root = Path('/sys/devices/system/cpu')
        for key, pattern in [('cpu_counters','cpu[0-9]*/thermal_throttle/*throttle_count'),
                             ('cpu_frequency_khz','cpu[0-9]*/cpufreq/scaling_cur_freq')]:
            def cpu_values(key=key, pattern=pattern):
                paths = sorted(cpu_root.glob(pattern))
                if not 1 <= len(paths) <= 512:
                    raise ValueError('CPU metric paths missing or beyond capability')
                for path in paths:
                    value = collect(str(path), lambda path=path: integer(self._read(path,128).strip()))
                    if value is not None:
                        sample[key][str(path)] = value
            collect(key,cpu_values)
        def temperatures():
            paths = sorted(Path('/sys/class/hwmon').glob('hwmon*/temp*_input'))
            if len(paths)>256:
                raise ValueError('temperature path count beyond capability')
            for path in paths:
                if self._read(path.parent/'name',128).strip() != 'coretemp':
                    continue
                value = collect(str(path),lambda path=path: int(self._read(path,128).strip())/1000)
                if value is not None:
                    sample['cpu_temperature_c'][str(path)] = value
            if not sample['cpu_temperature_c']:
                raise ValueError('coretemp unavailable')
        collect('cpu_temperature_c',temperatures)
        query = dict(started_ns=time.monotonic_ns())
        sample['gpu_query'] = query
        def gpu():
            returncode,stdout,stderr = self._gpu_command()
            query['returncode'] = returncode
            query['stdout'] = stdout[:65536]
            query['stderr'] = stderr[:1024]
            if returncode:
                raise ValueError('nvidia-smi failed: '+query['stderr'])
            sample['gpus'] = parse_gpu(stdout)
        collect('gpu',gpu)
        query['finished_ns'] = time.monotonic_ns()
        sample['finished_ns'] = time.monotonic_ns()
        return sample


class ResourceEvaluator:
    """One worker owns comparison baselines. Missing evidence never means zero."""
    def __init__(self):
        self.previous = {}
        self.previous_sequence = 0
        self.flags = {}
        self.inventory = {}
        self.last_started = None
        self.pressure = PressureWindows()

    def evaluate(self, sample, *, now_ns=None):
        errors = dict(sample['errors'])
        started,finished = integer(sample['started_ns']),integer(sample['finished_ns'])
        now = time.monotonic_ns() if now_ns is None else integer(now_ns)
        if finished < started or finished-started > 3_000_000_000:
            errors['sample_span'] = 'sample interval invalid or exceeds approved3s; early reads are stale'
        if now < finished or now-started > 3_000_000_000:
            errors['sample_age'] = 'sample future or older than approved3s at evaluation'
        if self.last_started is not None and not 0 < started-self.last_started <= 1_500_000_000:
            errors['sample_cadence'] = 'sampling start gap outside (0,1.5s]; continuous interval broken'
        self.last_started = started
        try:
            host = sample['host']
            busy = host['cpu_busy_percent']
            memory = host['memory_kib']
            if isinstance(busy,bool) or busy is None or not math.isfinite(busy) or not 0 <= busy <= 100:
                raise ValueError('host CPU interval unavailable')
            total,available = integer(memory['MemTotal']),integer(memory['MemAvailable'])
            swap,free = integer(memory['SwapTotal']),integer(memory['SwapFree'])
            if total == 0 or available>total or free>swap:
                raise ValueError('host memory values inconsistent')
            if any(integer(v)==0 for v in sample['cpu_frequency_khz'].values()):
                raise ValueError('CPU frequency unavailable')
            if any(not math.isfinite(v) for v in sample['cpu_temperature_c'].values()):
                raise ValueError('CPU temperature nonfinite')
        except (ValueError,TypeError,KeyError) as exc:
            errors['host_values'] = str(exc)
        current = {}
        completed = []
        inactive_flags = []
        baseline_missing = False
        def event(code, scope, reason, evidence):
            return Problem('RESOURCE',code,reason,severity=1,scope='host/resources/'+scope,
                recovery='仅表示资源观测；后续新鲜有效采样恢复，不解除后端安全锁',
                evidence=tuple((k,json.dumps(v,ensure_ascii=False,allow_nan=False)) for k,v in evidence))
        def counter(key,value):
            nonlocal baseline_missing
            try:
                value = integer(value)
                previous = self.previous.get(key)
                bounds = (sample['started_ns'], sample['finished_ns'])
                current[key] = (value,bounds)
                before = previous[0] if previous is not None else None
                if before is None:
                    baseline_missing = True
                elif value < before:
                    errors[str(key)] = 'counter regression; interval unknown'
                elif value > before:
                    completed.append(event('THERMAL_COUNTER_INCREASE',str(key),
                        '硬件报告的热计数在两次采样间增加；不证明当前仍降频或由本仿真导致',
                        (('previous',before),('current',value),('delta',value-before),
                         ('sample_sequence',str(sample['sequence'])),
                         ('unit','count' if key[0]=='cpu' else 'microseconds'),
                         ('previous_sample_bounds_ns',previous[1]),
                         ('current_sample_bounds_ns',bounds))))
            except ValueError as exc:
                errors[str(key)] = str(exc)
        for group in ('cpu_counters','cpu_frequency_khz','cpu_temperature_c','gpus'):
            keys = frozenset(sample[group])
            if keys and group not in self.inventory:
                self.inventory[group] = keys
            if not keys or keys != self.inventory.get(group):
                errors[group] = 'resource source inventory missing or changed; restart needed for new inventory'
        sequence = integer(sample['sequence'])
        if sequence <= self.previous_sequence:
            self.pressure.interrupt()
            raise ValueError('resource sample sequence not increasing')
        if self.previous_sequence and sequence != self.previous_sequence+1:
            errors['sample_sequence'] = 'resource samples missing; continuous interval broken'
        self.previous_sequence = sequence
        for path,value in sample['cpu_counters'].items():
            counter(('cpu',path),value)
        if not sample['cpu_counters']:
            errors['cpu_counters'] = 'no CPU thermal counter evidence'
        for uuid,row in sample['gpus'].items():
            if (not set(GPU_FIELDS).issubset(row) or row['uuid'] != uuid or
                    not isinstance(row['driver_version'],str) or not row['driver_version']):
                errors[uuid+'/fields'] = 'required GPU fields or identity unavailable'
                continue
            for key in GPU_FLAGS:
                identity=(uuid,key)
                value=row[key]
                if value == 'Active':
                    self.flags[identity] = event('GPU_THERMAL_ACTIVE',uuid+'/'+key,
                        '驱动报告GPU热降频标志Active；不是本模块损坏或负载归因',
                        (('flag',value),('sample_sequence',str(sequence))))
                elif value == 'Not Active':
                    inactive_flags.append(identity)
                else:
                    errors[uuid+'/'+key] = 'thermal flag unavailable'
            for key in GPU_COUNTERS:
                counter(('gpu',uuid,row['driver_version'],key),row[key])
            for key in GPU_FIELDS[2:9]:
                try:
                    value=float(row[key])
                    if not math.isfinite(value) or value<0:
                        raise ValueError('nonfinite/negative')
                except (ValueError,TypeError):
                    errors[uuid+'/'+key]='numeric GPU observation unavailable'
            try:
                total,used=float(row['memory.total']),float(row['memory.used'])
                if not total>0 or not 0<=used<=total or not 0<=float(row['utilization.gpu'])<=100:
                    raise ValueError('GPU memory/utilization values inconsistent')
            except (ValueError,TypeError) as exc:
                errors[uuid+'/ranges']=str(exc)
        if not sample['gpus']:
            errors['gpu']='GPU evidence unavailable'
        if set(self.previous)-set(current):
            errors['counter_sources']='counter source set changed or missing'
        self.previous=current
        if baseline_missing:
            errors['counter_baseline']='first interval or changed source; no counter delta yet'
        pressure_sources = {'ram', 'cpu'} | {
            'gpu/' + uuid + '/' + row.get('driver_version', '')
            for uuid,row in sample['gpus'].items() if isinstance(row.get('driver_version'),str)}
        if any(key[0] not in pressure_sources for key in self.pressure.active):
            errors['pressure_identity'] = 'known pressure source no longer observed; cannot infer recovery'
        if not errors:
            for identity in inactive_flags:
                self.flags.pop(identity, None)
        # Unknown devices/read failures retain known active flags until a fresh
        # explicit Not Active for that device. No invented recovery on absence.
        pressure, windows, window_error = self.pressure.update(sample, not errors)
        if window_error:
            errors['pressure_window'] = window_error
        active=[*self.flags.values(), *pressure]
        # Retained pressure after a hole is still an active historical condition,
        # but cannot assert current severity until that metric's window is valid.
        evaluated = set(windows.get('evaluated_pressure_scopes', ()))
        current_active = [*self.flags.values(), *[p for p in pressure if p.scope in evaluated]]
        known_health = ('FAULT' if any(p.severity>=2 for p in current_active) else
                        ('DEGRADED' if current_active or completed else 'OK'))
        health = 'UNKNOWN' if errors else known_health
        if not windows['ready'] and health == 'OK':
            health = 'UNKNOWN'
        if not windows['ready']:
            errors['cpu_pressure_window'] = 'complete30s interval unavailable; partial average is not final'
        if errors:
            active.append(event('OBSERVATION_UNAVAILABLE','coverage',
                '资源必要观测或比较区间不完整，不能判断资源正常',
                tuple((str(k),str(v)) for k,v in errors.items())))
        return dict(health=health,active=active,completed=completed,errors=errors,
                    numeric_windows=windows,budget_version=RESOURCE_BUDGET_VERSION)
