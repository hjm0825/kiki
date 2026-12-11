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
from collections import deque
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def _save(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(_json(value) + '\n', encoding='utf-8')
    os.replace(tmp, path)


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
        self.db.executescript("""
          CREATE TABLE frames(t REAL PRIMARY KEY, x REAL NOT NULL, y REAL NOT NULL, data TEXT NOT NULL);
          CREATE TABLE events(seq INTEGER PRIMARY KEY, t REAL NOT NULL, data TEXT NOT NULL);
        """)
        self.last_t = self.last_event = -1
        self.manifest = dict(manifest, run_id=self.run_id, schema=1, status='recording',
                             events_complete=False, deceleration_rule=calibration(),
                             created_utc=datetime.now(timezone.utc).isoformat())
        _save(self.path / 'manifest.json', self.manifest)

    def append(self, frame):
        t = frame['sim_ms']
        if not all(_finite(frame.get(k)) for k in ('sim_ms', 'x', 'y', 'yaw', 'speed')):
            raise ValueError('车辆时刻或位姿无效')
        if t < 0 or t <= self.last_t:
            raise ValueError('运行帧时刻必须严格递增')
        with self.db:
            self.db.execute('INSERT INTO frames VALUES(?,?,?,?)', (t, frame['x'], frame['y'], _json(frame)))
        self.last_t = t

    def event(self, sim_ms, object_id, action, params):
        if not _finite(sim_ms) or sim_ms < 0 or sim_ms < self.last_event:
            raise ValueError('外部事件时刻无效')
        with self.db:
            self.db.execute('INSERT INTO events(t,data) VALUES(?,?)', (sim_ms, _json(
                dict(sim_ms=sim_ms, object_id=object_id, action=action, params=params))))
        self.last_event = sim_ms

    def _close(self, status, outcome):
        if not self.lock.closed:
            self.db.close()
            self.manifest.update(status=status, events_complete=status == 'complete', outcome=outcome)
            _save(self.path / 'manifest.json', self.manifest)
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

    def connect(self):
        return closing(sqlite3.connect((self.path / 'history.db').resolve().as_uri() + '?mode=ro', uri=True))

    @property
    def events(self):
        with self.connect() as db:
            return [json.loads(d) for d, in db.execute('SELECT data FROM events ORDER BY seq')]

    def at(self, sim_ms):
        if sim_ms is not None and not _finite(sim_ms):
            raise ValueError('请选择有效时刻')
        with self.connect() as db:
            db.execute('BEGIN')
            first, last = db.execute('SELECT (SELECT min(t) FROM frames), (SELECT max(t) FROM frames)').fetchone()
            if sim_ms is None:
                sim_ms = last if last is not None else 0
            row = db.execute('SELECT t,data FROM frames WHERE t<=? ORDER BY t DESC LIMIT 1', (sim_ms,)).fetchone()
            path = [list(p) for p in db.execute('SELECT x,y FROM frames WHERE t<=? ORDER BY t', (sim_ms,))]
            # SDK delivery may lag a ROS publication. Index decisions by their native
            # publication time while keeping the ego pose on the SDK truth timeline.
            validity = self.manifest.get('plan_valid_ms', 500)
            publications = db.execute('SELECT data FROM frames WHERE t BETWEEN ? AND ? ORDER BY t',
                                      (sim_ms - validity, sim_ms + validity))
            plan = None
            for raw, in publications:
                candidate = json.loads(raw)
                stamp = candidate.get('plan_ms')
                if (_finite(stamp) and 0 <= candidate['sim_ms'] - stamp <= validity
                        and 0 <= sim_ms - stamp <= validity
                        and (plan is None or stamp > plan['plan_ms'])):
                    plan = candidate
        status = 'ok'
        frame = None
        if first is None:
            status = 'missing'
        elif sim_ms < first:
            status = 'before_start'
        elif sim_ms > last:
            status = 'ended'
        elif sim_ms - row[0] >= self.manifest['step_ms']:
            status = 'missing'
        else:
            frame = json.loads(row[1])
            if plan is not None and (frame.get('plan_status') != 'missing' or
                                     plan['plan_ms'] >= frame['sim_ms']):
                for k in ('trajectory', 'plan_status', 'plan_ms', 'plan_valid', 'plan_speed', 'target_speed'):
                    frame[k] = plan.get(k)
            if not _valid_plan(frame, sim_ms, self.manifest):
                frame['trajectory'] = []
                if frame.get('plan_status') == 'valid':
                    frame.update(plan_status='missing', plan_valid=False)
        return dict(status=status, sample_ms=row[0] if frame else None, frame=frame,
                    actual_path=path, plan_status=frame.get('plan_status') if frame else None,
                    plan_ms=frame.get('plan_ms') if frame else None)

    def listing(self):
        with self.connect() as db:
            count, first, last = db.execute('SELECT count(*),min(t),max(t) FROM frames').fetchone()
        return dict(run_id=self.run_id, baseline_id=self.manifest.get('baseline_id'),
                    version=self.manifest['version'], control=self.manifest.get('control'),
                    request_id=self.manifest.get('request_id'), snapshot=self.manifest['snapshot'],
                    scheme_name=self.manifest.get('scheme_name'),
                    status=self.status, outcome=self.outcome, frame_count=count,
                    first_ms=first, last_ms=last, created_utc=self.manifest['created_utc'])

    def summary(self):
        result = self.listing()
        result.update(_measure(self))
        return result


def read_run(root, run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', run_id):
        raise ValueError('无效的运行编号')
    return RecordedRun(Path(root) / run_id)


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
            except (FileNotFoundError, sqlite3.OperationalError):
                if path.exists():
                    raise
    return sorted(listings, key=lambda r: r['created_utc'], reverse=True)


def delete_run(root, run_id):
    """Unlink one inactive archive by identity. Resume an interrupted deletion."""
    root = Path(root)
    if not isinstance(run_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', run_id):
        raise ValueError('无效的录制编号')
    path = root / run_id
    trash = root / ('.deleting-' + run_id)
    with (root / '.delete.lock').open('a') as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if path.is_symlink() or trash.is_symlink():
            raise ValueError('无效的录制目录')
        if path.exists():
            if trash.exists() or read_run(root, run_id).run_id != run_id:
                raise ValueError('录制标识与目录不一致')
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
        for raw, in db.execute('SELECT data FROM frames ORDER BY t'):
            frame = json.loads(raw)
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
