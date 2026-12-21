"""Persistent per-drive evidence and comparisons on task-relative simulation time."""
import csv
import fcntl
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import uuid
import time
from collections import deque
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import evidence_blocks as blocks
import retention


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def _save(path, value, *, durable=False):
    tmp = path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8') as file:
        file.write(_json(value) + '\n')
        if durable:
            file.flush()
            os.fsync(file.fileno())
    os.replace(tmp, path)
    if durable:
        for directory in (path.parent, path.parent.parent):
            fd = os.open(directory,os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


class RunArchive:
    """One writer per task. Committed frames survive an interrupted process."""
    def __init__(self, root, manifest, run_id=None):
        if not isinstance(manifest.get('snapshot'), dict) or not manifest.get('version'):
            raise ValueError('缺少场景快照或规划版本')
        if not _finite(manifest.get('step_ms')) or manifest['step_ms'] <= 0:
            raise ValueError('仿真步长必须为正')
        self.run_id = run_id or uuid.uuid4().hex
        self.path = Path(root) / self.run_id
        self.path.mkdir(parents=True)
        self.lock = (self.path / '.writer').open('wb')
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.db = sqlite3.connect(self.path / 'history.db')
        blocks.create(self.db)
        self.writer = blocks.Writer(self.path,'sdk')
        self.frame_count = self.event_count = 0
        self.failure = None
        self.protected = False
        self.last_t = self.last_event = -1
        self.manifest = dict(manifest, run_id=self.run_id, schema=2, status='recording',
                             retention_managed=manifest.get('recording') in ('auto','locked'),
                             events_complete=False, deceleration_rule=calibration(),
                             created_utc=datetime.now(timezone.utc).isoformat())
        _save(self.path / 'manifest.json', self.manifest, durable=True)

    def _commit(self, t, parts, **options):
        if self.failure:
            raise OSError(self.failure)
        try:
            self.writer.commit(self.db, t, parts, **options)
        except (OSError, sqlite3.Error, ValueError, TypeError) as exc:
            self.failure = f'{t} ms 录制中断：{exc}'
            self.manifest['failed_ms'] = t
            self.interrupt(self.failure)
            raise

    def append(self, frame):
        t = frame['sim_ms']
        if not all(_finite(frame.get(k)) for k in ('sim_ms', 'x', 'y', 'yaw', 'speed')):
            raise ValueError('车辆时刻或位姿无效')
        if t < 0 or t <= self.last_t:
            raise ValueError('运行帧时刻必须严格递增')
        if not self.protected and self.manifest['retention_managed']:
            reason = retention.anomaly(frame)
            if reason:
                retention.protect(self.path,reason,t)
                self.protected = True
        start=time.monotonic_ns()
        self._commit(t, blocks.split(frame), position=(frame['x'],frame['y']))
        if self.manifest.get('pilot') or self.manifest.get('formal'):
            self.manifest.setdefault('frame_write_us',[]).append((time.monotonic_ns()-start)//1000)
        self.frame_count += 1
        self.last_t = t

    def event(self, sim_ms, object_id, action, params):
        if not _finite(sim_ms) or sim_ms < 0 or sim_ms < self.last_event:
            raise ValueError('外部事件时刻无效')
        item = dict(sim_ms=sim_ms, object_id=object_id, action=action, params=params)
        self._commit(sim_ms, [('event','S.event',sim_ms,None,'recorded',item)], event=True)
        self.event_count += 1
        self.last_event = sim_ms

    def _close(self, status, outcome):
        if not self.lock.closed:
            try:
                self.db.close()
                self.writer.file.close()
                self.manifest.update(status=status, events_complete=status == 'complete', outcome=outcome,
                                     frame_count=self.frame_count, event_count=self.event_count, last_ms=self.last_t)
                _save(self.path / 'manifest.json', self.manifest, durable=True)
            finally:
                self.lock.close()

    def finish(self, outcome):
        self._close('complete', outcome)

    def interrupt(self, reason):
        self._close('interrupted', dict(reason=reason))


class RecordedRun:
    def __init__(self, path):
        self.path = path
        self.manifest = json.loads((path / 'manifest.json').read_text(encoding='utf-8'))
        self.run_id = self.manifest['run_id']
        self.schema = self.manifest.get('schema',1)
        if self.schema not in (1,2):
            raise ValueError(f'不支持录制格式 schema={self.schema}')
        self.status = self.manifest['status']
        if self.status == 'recording':
            with (path / '.writer').open('rb') as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    pass
                else:
                    # The writer exited before closing the manifest.
                    self.manifest = json.loads((path / 'manifest.json').read_text(encoding='utf-8'))
                    self.status = self.manifest['status']
                    if self.status == 'recording':
                        self.status = 'interrupted'
        self.outcome = self.manifest.get('outcome', {})
        self.expected_last = max(self.manifest.get('last_ms',-1),self.manifest.get('failed_ms',-1))
        self.sdk_error = None
        if self.schema == 2 and self.status != 'recording':
            try:
                sdk = json.loads((self.path/'sdk-execution.json').read_bytes())
                if sdk.get('steps'):
                    self.expected_last = max(self.expected_last,sdk['last_sdk_ms']-sdk['first_sdk_ms'])
            except FileNotFoundError:
                if self.manifest.get('binding'):
                    self.sdk_error = 'SDK 结束回执缺失'
            except (ValueError, TypeError, KeyError, OSError):
                self.sdk_error = 'SDK 结束回执损坏'
            if (self.path/'worker-error.log').is_file():
                self.sdk_error = '规划进程异常，详见 worker-error.log'
            if self.sdk_error:
                self.outcome = dict(self.outcome,sdk_error=self.sdk_error)
        if self.status == 'interrupted' and self.manifest['status']=='recording':
            self.outcome = dict(reason='写入进程异常中断，末尾未提交的数据缺失')
            self.manifest.update(events_complete=False)

    def connect(self):
        options = '?mode=ro'
        # 只读 SQLite 也可能重写共享内存头。已关停且没有待合并事务的归档独立读取。
        wal=self.path/'history.db-wal'
        if (self.status=='complete' and not blocks.diagnostics_active(self.path)
                and not retention.active(self.path) and (not wal.exists() or wal.stat().st_size==0)):
            options += '&immutable=1'
        return closing(sqlite3.connect((self.path / 'history.db').resolve().as_uri() + options, uri=True))

    @property
    def events(self):
        with self.connect() as db:
            if self.schema == 1:
                return [json.loads(d) for d, in db.execute('SELECT data FROM events ORDER BY seq')]
            items = []
            for seq,t,block in db.execute('SELECT seq,t,block FROM events ORDER BY seq'):
                if seq!=len(items)+1:
                    items.append(dict(sim_ms=None,missing={'event':'事件序号不连续'}))
                data, gaps = blocks.read(self.path,db,block,t)
                items.append(data.get('event',dict(sim_ms=t,missing=gaps or {'event':'事件缺失'})))
            if len(items)!=self.manifest.get('event_count',len(items)):
                items.append(dict(sim_ms=None,missing={'event':'事件数量不符'}))
            return items

    def _sample(self, db, t, ref, only=None):
        if self.schema == 1:
            return json.loads(ref), {}
        data, gaps = blocks.read(self.path,db,ref,t,only)
        frame = blocks.unpack(data)
        if frame.get('sim_ms') != t:
            gaps['motion'] = '运动帧缺失或时刻不符'
            return None, gaps
        return frame, gaps

    @property
    def _ref(self):
        return 'block' if self.schema == 2 else 'data'

    def frames(self, only=None):
        """Raw frames for verification. Never repair, interpolate or silently skip damage."""
        with self.connect() as db:
            for t, ref in db.execute(f'SELECT t,{self._ref} FROM frames ORDER BY t'):
                frame, gaps = self._sample(db,t,ref,None if only is None else set(only)|{'motion'})
                if gaps:
                    raise ValueError(f'{t} ms 录制缺失：{gaps}')
                yield frame

    def channel(self, name, start, end):
        if self.schema == 1:
            return dict(status='legacy',samples=[])
        if not _finite(start) or not _finite(end) or end < start:
            raise ValueError('通道时间范围无效')
        samples = []
        with self.connect() as db:
            for block,t,source,stamp,expires,quality in db.execute(
                    'SELECT b.id,b.t,c.source,c.sample_ms,c.expires_ms,c.quality FROM blocks b '
                    'LEFT JOIN channels c ON c.block=b.id AND c.name=? WHERE b.t BETWEEN ? AND ? '
                    'AND (c.block IS NOT NULL OR EXISTS(SELECT 1 FROM json_each(b.catalog) WHERE key=?)) '
                    'ORDER BY b.t,b.id',(name,start,end,name)):
                data,gaps = blocks.read(self.path,db,block,t,{name})
                gaps = {k:v for k,v in gaps.items() if k in (name,'index','sdk','diagnostics')}
                samples.append(dict(block=block,sim_ms=t,source=source,sample_ms=stamp,expires_ms=expires,
                                    quality=quality if not gaps else 'missing',gaps=gaps,value=data.get(name)))
        status = 'missing' if any(s['gaps'] for s in samples) else 'ok' if samples else 'unavailable'
        return dict(status=status,samples=samples)

    def audit(self):
        """Verify the complete committed stream, independently of the visible layers."""
        if self.schema == 1:
            return dict(status='legacy',gaps=[],channels=[])
        gaps, unsupported = [], {}
        def gap(t, channel, reason):
            gaps.append(dict(sim_ms=t,channel=channel,reason=reason))
        if self.sdk_error:
            gap(None,'sdk',self.sdk_error)
        if self.manifest['status']=='recording' and self.status=='interrupted' or self.manifest.get('failed_ms') is not None:
            gap(self.manifest.get('failed_ms'),'sdk',self.outcome['reason'])
        step, expected = self.manifest['step_ms'], 0
        frames = events = 0
        diag_end = False
        sdk_times, diag_times = {}, set()
        with self.connect() as db:
            db.execute('BEGIN')
            channels = [dict(name=n,count=count,first_ms=first,last_ms=last) for n,count,first,last in
                        db.execute('SELECT name,count(*),min(t),max(t) FROM channels GROUP BY name')]
            for t,block,x,y,pos in db.execute('SELECT t,block,x,y,position_digest FROM frames ORDER BY t'):
                frames += 1
                if abs(t-expected)>1e-4:
                    gap(expected,'frame',f'帧时刻不连续，下一个时刻 {t} ms')
                expected = t+step
                frame, damage = self._sample(db,t,block)
                for channel, reason in damage.items():
                    gap(t,channel,reason)
                if frame:
                    if (x,y)!=(frame['x'],frame['y']) or blocks.position_digest(t,x,y)!=pos:
                        gap(t,'motion','位置索引与原始记录不符')
                    sdk_times[frame.get('sdk_ms',t)] = t
                    unsupported.update(frame.get('wire_status',{}).get('unsupported',{}))
            for seq,t,block in db.execute('SELECT seq,t,block FROM events ORDER BY seq'):
                events += 1
                parts,damage = blocks.read(self.path,db,block,t)
                if seq!=events or damage or parts.get('event',{}).get('sim_ms')!=t:
                    gap(t,'event',str(damage or '事件序号或时间不符'))
            for t,block in db.execute("SELECT t,id FROM blocks WHERE stream='diagnostics' ORDER BY id"):
                parts,damage = blocks.read(self.path,db,block,t)
                packet = parts.get('diagnostics',{}).get('packet',{})
                diag_end = packet.get('end') is True
                if t>=0:
                    diag_times.add(t)
                if damage or diag_end and packet.get('error'):
                    gap(t,'diagnostics',str(damage or packet['error']))
            if self.manifest.get('record') and not blocks.diagnostics_active(self.path):
                if not diag_end:
                    gap(None,'diagnostics','协调器诊断未完整结束')
                missing = sdk_times.keys()-diag_times
                if missing:
                    gap(sdk_times[min(missing)],'diagnostics',f'协调器缺少 {len(missing)} 步记录')
            for key,count in [('event',events),('frame',frames)]:
                if count != self.manifest.get(key+'_count',count):
                    gap(None,key,'清单计数与索引不符')
            if expected<=self.expected_last or not frames:
                gap(expected,'frame','末尾缺帧')
        return dict(status='missing' if gaps else 'verified' if self.status!='recording' else 'recording',
                    gaps=gaps,unsupported=unsupported,channels=channels)

    def at(self, sim_ms, *, observed=False):
        if sim_ms is not None and not _finite(sim_ms):
            raise ValueError('请选择有效时刻')
        with self.connect() as db:
            db.execute('BEGIN')
            first, last = db.execute('SELECT (SELECT min(t) FROM frames), (SELECT max(t) FROM frames)').fetchone()
            if sim_ms is None:
                sim_ms = last if last is not None else 0
            row = db.execute(f'SELECT t,{self._ref} FROM frames WHERE t<=? ORDER BY t DESC LIMIT 1', (sim_ms,)).fetchone()
            frame, gaps = self._sample(db,*row) if row else (None,{})
            if self.schema == 1:
                path = [list(p) for p in db.execute('SELECT x,y FROM frames WHERE t<=? ORDER BY t', (sim_ms,))]
            else:
                path = []
                for t,x,y,digest in db.execute('SELECT t,x,y,position_digest FROM frames WHERE t<=? ORDER BY t',(sim_ms,)):
                    if blocks.position_digest(t,x,y)==digest:
                        path.append([x,y])
                    else:
                        gaps['actual_path']=f'{t} ms 位置索引校验失败'
            # SDK delivery may lag a ROS publication. Index decisions by their native
            # publication time while keeping the ego pose on the SDK truth timeline.
            validity = self.manifest.get('plan_valid_ms', 500)
            publications = () if 'binding' in self.manifest else db.execute(
                f'SELECT t,{self._ref} FROM frames WHERE t BETWEEN ? AND ? ORDER BY t',
                (sim_ms - validity, sim_ms + validity))
            plan = None
            for moment, ref in publications:
                candidate, damage = self._sample(db,moment,ref,{'motion','plan'})
                if damage:
                    continue
                stamp = candidate.get('plan_ms')
                if (_finite(stamp) and 0 <= candidate['sim_ms'] - stamp <= validity
                        and 0 <= sim_ms - stamp <= validity
                        and (plan is None or stamp > plan['plan_ms'])):
                    plan = candidate
        status = 'ok'
        if first is None:
            status = 'missing'
        elif sim_ms < first:
            status = 'missing' if self.schema==2 and sim_ms>=0 else 'before_start'
        elif sim_ms > last:
            status = 'missing' if sim_ms <= self.expected_last else 'ended'
        elif sim_ms - row[0] >= self.manifest['step_ms'] or frame is None:
            status = 'missing'
        else:
            if observed:
                from decision_status import plan_sample
                original = plan_sample(frame)
            if plan is not None and 'plan' not in gaps and (frame.get('plan_status') != 'missing' or
                                     plan['plan_ms'] >= frame['sim_ms']):
                for k in ('trajectory', 'plan_status', 'plan_ms', 'plan_valid', 'plan_speed', 'target_speed'):
                    frame[k] = plan.get(k)
            if not _valid_plan(frame, sim_ms, self.manifest):
                frame['trajectory'] = []
                if frame.get('plan_status') == 'valid':
                    frame.update(plan_status='missing', plan_valid=False)
        if status != 'ok':
            frame = None
        if status=='missing' and not gaps:
            gaps['frame']='该时刻无已提交帧'
        return dict(status=status, gaps=gaps, sample_ms=row[0] if frame else None, frame=frame,
                    **({'observed_plan':original} if observed and frame else {}),
                    actual_path=path, plan_status=frame.get('plan_status') if frame else None,
                    plan_ms=frame.get('plan_ms') if frame else None)

    def listing(self):
        with self.connect() as db:
            count, first, last = db.execute('SELECT count(*),min(t),max(t) FROM frames').fetchone()
        binding = self.manifest.get('binding',{})
        selected = {role:binding[role]['identity']['version'] for role in ('planning','control')
                    if isinstance(binding.get(role),dict) and isinstance(binding[role].get('identity'),dict)
                    and binding[role]['identity'].get('version')}
        members = {}
        if selected:
            try:
                receipts = json.loads((self.path/'sdk-members.json').read_bytes())
                for role in selected:
                    item = receipts[role]
                    if (item['role']==role and item['token']==self.run_id and
                            item['scheme_id']==self.manifest['scheme_id'] and
                            item['identity']==binding[role]['identity']):
                        members[role] = item['identity']
            except (OSError, ValueError, KeyError, TypeError):
                members = {}
        return dict(run_id=self.run_id, schema=self.schema, baseline_id=self.manifest.get('baseline_id'),
                    campaign=self.manifest.get('campaign'),
                    selected=selected, sdk_members=members, ego=binding.get('ego'),
                    recording=self.manifest.get('recording'),mode=self.manifest.get('mode'),**retention.state(self),
                    version=self.manifest['version'], control=self.manifest.get('control'),
                    request_id=self.manifest.get('request_id'), snapshot=self.manifest['snapshot'],
                    scheme_name=self.manifest.get('scheme_name'),
                    status=self.status, outcome=self.outcome, frame_count=count,
                    first_ms=first, last_ms=last, created_utc=self.manifest['created_utc'])

    @property
    def locked(self):
        return retention.state(self)['locked']

    def summary(self):
        result = self.listing()
        result.update(_measure(self))
        return result


def read_run(root, run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', run_id):
        raise ValueError('无效的运行编号')
    path = Path(root) / run_id
    if path.is_symlink():
        raise ValueError('无效的录制目录')
    run = RecordedRun(path)
    if run.run_id != run_id:
        raise ValueError('录制标识与目录不一致')
    return run


def list_runs(root):
    root = Path(root)
    if not root.exists():
        return []
    listings = []
    for path in root.iterdir():
        if path.is_symlink() or not re.fullmatch(r'[A-Za-z0-9_-]+', path.name):
            continue
        if (path / 'manifest.json').is_file():
            try:
                listings.append(read_run(root, path.name).listing())
            except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as exc:
                if path.exists():
                    listings.append(dict(run_id=path.name,locked=True,status='unreadable',created_utc='',
                                         outcome=dict(reason=str(exc)),frame_count=0,snapshot={},version={}))
    return sorted(listings, key=lambda r: r['created_utc'], reverse=True)


def delete_run(root, run_id):
    """Unlink one inactive archive by identity. Resume an interrupted deletion."""
    root = Path(root)
    if not isinstance(run_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', run_id):
        raise ValueError('无效的录制编号')
    with retention.guard(root):
        return _delete_guarded(root,run_id)


def _delete_guarded(root,run_id):
    path = root / run_id
    trash = root / ('.deleting-' + run_id)
    if path.is_symlink() or trash.is_symlink():
        raise ValueError('无效的录制目录')
    if path.exists():
        if blocks.diagnostics_active(path) or retention.active(path):
            raise ValueError('录制仍在写入')
        run = read_run(root, run_id)
        if trash.exists() or run.run_id != run_id:
            raise ValueError('录制标识与目录不一致')
        if run.locked:
            raise ValueError('录制已锁定，禁止删除')
        if run.manifest.get('retention_managed') and run_id in retention.references(root):
            raise ValueError('录制仍被其他运行引用')
        with (path / '.writer').open('rb') as writer:
            try:
                fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('录制仍在写入') from None
            path.rename(trash)
    if trash.is_dir():
        shutil.rmtree(trash)
    return dict(deleted=run_id)


def _valid_plan(frame, at_ms, manifest):
    stamp = frame.get('plan_ms')
    return (frame.get('plan_valid') is True and frame.get('plan_status') == 'valid' and
            bool(frame.get('trajectory')) and _finite(stamp) and
            0 <= at_ms - stamp <= manifest.get('plan_valid_ms', 500))


def calibration():
    """Select the lowest 0.01 m/s threshold above all labelled non-requests."""
    path = Path(__file__).with_name('deceleration_calibration.csv')
    with path.open(encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    groups = {0: [], 1: []}
    for r in rows:
        groups[int(r['requested'])].append(abs(float(r['plan_speed'])) - abs(float(r['target_speed'])))
    tolerance = math.ceil(max(0, max(groups[0])) * 100) / 100
    if min(groups[1]) <= tolerance:
        raise ValueError('标注片段无法区分规划减速与稳态波动')
    return dict(tolerance_mps=tolerance, criterion='projected-speed-v1',
                calibration_sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def _measure(run):
    method = calibration()
    period = run.manifest['step_ms']
    decel = dict(status='none', sim_ms=None, speed=None, target_speed=None, **method)
    stop = dict(status='none', sim_ms=None, x=None, y=None)
    prev_ms = last_plan = stop_candidate = None
    incomplete = stop_gap = False
    collision = arrived = False
    previous_speeds = deque()
    with run.connect() as db:
        for moment, ref in db.execute(f'SELECT t,{run._ref} FROM frames ORDER BY t'):
            frame, damage = run._sample(db,moment,ref,{'motion','plan'})
            if damage:
                incomplete = stop_gap = True
                stop_candidate = None
                continue
            t = frame['sim_ms']
            collision |= frame.get('collision') is True
            arrived |= frame.get('arrived') is True
            gap = t > (0 if prev_ms is None else prev_ms + period) + 1e-4
            if gap:
                if decel['status'] == 'none':
                    incomplete = True
                elif stop['status'] == 'none':
                    stop_gap = True
                stop_candidate = None
            prev_ms = t
            previous_speeds.append((t, abs(frame['speed'])))
            # Only the window in which a publication remains usable is needed.
            validity = run.manifest.get('plan_valid_ms', 500)
            while len(previous_speeds) > 2 and previous_speeds[1][0] < t - validity:
                previous_speeds.popleft()
            if decel['status'] == 'event':
                if abs(frame['speed']) <= .05:
                    if stop_candidate is None:
                        stop_candidate = frame
                    if t - stop_candidate['sim_ms'] >= 1000 and stop['status'] == 'none':
                        stop = dict(status='insufficient' if stop_gap else 'event',
                                    sim_ms=stop_candidate['sim_ms'], x=stop_candidate['x'], y=stop_candidate['y'])
                else:
                    stop_candidate = None
                continue
            if frame.get('plan_status') in ('waiting', 'protective'):
                continue
            stamp, target = frame.get('plan_ms'), frame.get('target_speed')
            if not _valid_plan(frame, t, run.manifest) or not _finite(target):
                incomplete = True
                continue
            if stamp == last_plan:
                continue
            if last_plan is not None and stamp < last_plan:
                incomplete = True
                continue
            last_plan = stamp
            speed = frame.get('plan_speed')
            if not _finite(speed):
                aligned = next(((ms, v) for ms, v in reversed(previous_speeds) if ms <= stamp), None)
                if aligned is None or stamp - aligned[0] >= period:
                    incomplete = True
                    continue
                speed = aligned[1]
            if abs(speed) - abs(target) > method['tolerance_mps']:
                if incomplete:
                    decel['status'] = 'insufficient'
                else:
                    decel.update(status='event', sim_ms=stamp, speed=abs(speed), target_speed=abs(target))
    if decel['status'] == 'none' and (prev_ms is None or incomplete or run.status != 'complete'):
        decel['status'] = 'insufficient'
    if stop['status'] == 'none' and (decel['status'] == 'insufficient' or stop_gap or run.status != 'complete'):
        stop['status'] = 'insufficient'
    outcome = dict(run.outcome)
    if prev_ms is not None:
        outcome.update(arrived=arrived or outcome.get('arrived') is True,
                       collision=collision or outcome.get('collision') is True)
    return dict(deceleration=decel, stop=stop, outcome=outcome)


def _measure_delta(metric, old, new):
    left, right = old[metric], new[metric]
    if left['status'] != 'event' or right['status'] != 'event':
        return None
    if metric == 'deceleration':
        return (left['sim_ms'] - right['sim_ms']) / 1000
    return math.hypot(left['x'] - right['x'], left['y'] - right['y'])


def compare_runs(baseline, candidate, repeats=()):
    """Compare only runs with the same initial world, tick and effective input log."""
    def conditions(run):
        return (run.manifest['snapshot'], run.manifest['step_ms'], run.events)

    for run in (baseline,candidate,*repeats):
        if run.schema==2 and run.audit()['gaps']:
            raise ValueError('录制存在缺帧或损坏，无法完整比较')

    expected = conditions(baseline)
    if (candidate.manifest['snapshot'], candidate.manifest['step_ms']) != expected[:2]:
        raise ValueError('初态或步长不一致，无法比较')
    end = candidate.listing()['last_ms']
    scheduled = [e for e in baseline.events if end is not None and e['sim_ms'] <= end]
    if candidate.events != scheduled:
        raise ValueError('重跑的生效事件与基线不一致，无法比较')
    if candidate.manifest.get('baseline_id') != baseline.run_id:
        raise ValueError('所选新版未关联此基线')
    old, new = baseline.summary(), candidate.summary()
    samples = {baseline.run_id: old} if baseline.status == 'complete' else {}
    for run in repeats:
        if (run.run_id not in samples and run.manifest['version'] == baseline.manifest['version']
                and run.manifest.get('control') == baseline.manifest.get('control')
                and run.status == 'complete' and conditions(run) == expected):
            samples[run.run_id] = run.summary()
    result = dict(baseline_id=baseline.run_id, candidate_id=candidate.run_id, baseline=old, candidate=new)
    for metric, field in [('deceleration', 'deceleration_seconds'), ('stop', 'stop_distance_m')]:
        delta = _measure_delta(metric, old, new)
        eligible = [r for r in samples.values() if r[metric]['status'] == 'event']
        distances = (abs(_measure_delta(metric, left, right)) for idx, left in enumerate(eligible)
                     for right in eligible[idx + 1:])
        bound = max(distances, default=None)
        if delta is None:
            classification = 'unavailable'
        elif bound is None:
            classification = 'unmeasured'
        else:
            classification = 'within' if abs(delta) <= bound else 'outside'
        result[field] = dict(delta=delta, range_max=bound, classification=classification,
                             repeat_ids=[r['run_id'] for r in eligible])
    return result
