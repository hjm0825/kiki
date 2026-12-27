"""One append-only stream per producer. Only committed offsets are visible."""
import hashlib
import json
import os
import sqlite3
import time
import fcntl
import zlib
from recording_storage import open_binary


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def number(value):
    return None if value is None else float(value) or 0.


def position_digest(t,x,y):
    return checksum(encode([number(v) for v in (t,x,y)]))


def create(db):
    db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE blocks(id INTEGER PRIMARY KEY, stream TEXT, t REAL, catalog TEXT, digest TEXT);
        CREATE TABLE channels(block INTEGER, name TEXT, t REAL, source TEXT, sample_ms REAL,
                              expires_ms REAL, quality TEXT, offset INTEGER, size INTEGER, digest TEXT,
                              PRIMARY KEY(block,name)) WITHOUT ROWID;
        CREATE INDEX timeline ON channels(name,t);
        CREATE INDEX streams ON blocks(stream,t);
        CREATE TABLE frames(t REAL PRIMARY KEY, x REAL NOT NULL, y REAL NOT NULL, block INTEGER UNIQUE,
                            position_digest TEXT NOT NULL);
        CREATE TABLE events(seq INTEGER PRIMARY KEY, t REAL NOT NULL, block INTEGER UNIQUE);
    """)


# The remainder includes the SDK tick, motion and all fields added by older adapters.
GROUPS = {
    'native': ('native_messages',),
    'world': ('objects','world','traffic_changes','clearance','script_feedback'),
    'observation': ('observation','grid_polygons','grid_samples'),
    'self_rx': ('perception_rx','perception_subscribers'),
    'weather': ('weather',),
    'navigation': ('navigation','manual_requests','tuning','fixed_inputs'),
    'control': ('control','tracker_reason'),
    'decision': ('outputs','constraints'),
    'plan': ('trajectory','plan_ms','target_speed','plan_speed','plan_valid','plan_status'),
}


def split(frame):
    rest = dict(frame)
    t = frame['sim_ms']
    sdk = frame.get('sdk_ms', t)
    for name, keys in GROUPS.items():
        data = {k:rest.pop(k) for k in keys if k in rest}
        if not data:
            continue
        stamp, end, quality = t, None, 'recorded'
        if name == 'observation':
            obs = data.get('observation') or {}
            quality = obs.get('state','legacy')
            stamp, end = [obs[k]-sdk+t if obs.get(k) is not None else None
                          for k in ('sample_ms','expires_ms')]
        elif name == 'plan':
            stamp, quality = data.get('plan_ms'), data.get('plan_status','missing')
        elif name == 'weather':
            native = (data.get('weather') or {}).get('native') or {}
            quality = native.get('quality','missing')
            stamp = native.get('source_ms')
            stamp = None if stamp is None else stamp-sdk+t
        elif name == 'self_rx':
            stamp = (data.get('perception_rx') or {}).get('sdk_ms')
            quality = 'missing' if stamp is None else 'last_seen'
            stamp = None if stamp is None else stamp-sdk+t
        yield name, 'S.'+name, stamp, end, quality, data
    for topic, rows in rest.pop('wire', {}).items():
        # Multiple callbacks per SDK step are kept in receive order, with their own stamps.
        stamp = rows[0].get('sdk_ms')
        stamp = None if stamp is None else stamp-sdk+t
        yield 'wire:'+topic, rows[0]['source'], stamp, None, 'observed', rows
    yield 'motion', 'SDK', t, None, 'recorded', rest


class Writer:
    def __init__(self, path, stream):
        self.stream = stream
        self.file = (path/(stream+'.blocks')).open('xb')

    def commit(self, db, t, parts, *, position=None, event=False):
        # Sync the compressed members first. A crash before COMMIT leaves only
        # an unreferenced tail. Never infer success by scanning to EOF.
        entries = []
        for name, source, sample, expires, quality, data in parts:
            raw = zlib.compress(encode(data), 1)
            entries.append((name,number(t),source,number(sample),number(expires),quality,
                            self.file.tell(),len(raw),checksum(raw)))
            if self.file.write(raw) != len(raw):
                raise OSError('录制块写入不完整')
        self.file.flush()
        os.fsync(self.file.fileno())
        entries.sort()
        catalog = encode({e[0]:checksum(encode(e)) for e in entries}).decode()
        with db:
            block = db.execute('INSERT INTO blocks(stream,t,catalog,digest) VALUES (?,?,?,?)',
                               (self.stream,t,catalog,checksum(catalog.encode()))).lastrowid
            db.executemany('INSERT INTO channels VALUES (?,?,?,?,?,?,?,?,?,?)',
                           ((block,*e) for e in entries))
            if position is not None:
                db.execute('INSERT INTO frames VALUES(?,?,?,?,?)', (t,*position,block,position_digest(t,*position)))
            if event:
                db.execute('INSERT INTO events(t,block) VALUES(?,?)', (t,block))
        return block


def diagnostics_active(path):
    marker = path.parent/('.diagnostics-'+path.name)
    try:
        with marker.open('rb') as lock:
            fcntl.flock(lock,fcntl.LOCK_SH | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


class Diagnostics:
    """Coordinator callbacks may precede SDK reset and outlive SDK stop."""
    def __init__(self, path):
        self.path = path
        self.pending = []
        self.writer = self.db = None
        self.failed = False
        path.parent.mkdir(parents=True,exist_ok=True)
        self.marker = path.parent/('.diagnostics-'+path.name)
        self.lock = self.marker.open('xb')
        fcntl.flock(self.lock,fcntl.LOCK_EX)

    def append(self, packet, stamp=None, received_ns=None):
        if self.failed:
            return
        self.pending.append((stamp,dict(packet=packet,monotonic_ns=time.monotonic_ns() if received_ns is None else received_ns)))
        try:
            if not self.writer:
                if not (self.path/'manifest.json').is_file():
                    return
                self.db = sqlite3.connect((self.path/'history.db').as_uri()+'?mode=rw', uri=True,
                                          check_same_thread=False)
                if getattr(self,'queued',False):
                    self.db.execute('PRAGMA busy_timeout=60000')
                    self.db.execute('PRAGMA synchronous=FULL')
                self.writer = Writer(self.path,'diagnostics')
                directory = os.open(self.path,os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            for t, data in self.pending:
                self.writer.commit(self.db,-1 if t is None else t,
                    [('diagnostics','coordinator',t,None,'untimed' if t is None else 'recorded',data)])
            self.pending.clear()
        except (OSError, sqlite3.Error, ValueError, TypeError):
            self.failed = True
            raise

    def close(self, error):
        try:
            self.append(dict(end=True,error=error))
            # 正式队列排空后，在最后一个写连接关闭前请求合并。并发读者可能仍占用
            # 日志，合并不成时保留 WAL，由 seal 在释放原块前再次检查并暂停。
            if getattr(self, 'queued', False) and self.db and not self.failed and not error:
                self.db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
        finally:
            try:
                if self.db:
                    self.db.close()
                if self.writer:
                    self.writer.file.close()
            finally:
                self.lock.close()
                self.marker.unlink(missing_ok=True)


def read(path, db, block, t, only=None):
    row = db.execute('SELECT stream,t,catalog,digest FROM blocks WHERE id=?',(block,)).fetchone()
    if not row or row[0] not in ('sdk','diagnostics') or row[1] != t:
        return {}, {'index':'块索引缺失或时刻不符'}
    stream, _, catalog, digest = row
    entries = db.execute('SELECT name,t,source,sample_ms,expires_ms,quality,offset,size,digest '
                         'FROM channels WHERE block=? ORDER BY name',(block,)).fetchall()
    if checksum(catalog.encode()) != digest:
        return {}, {'index':'通道索引缺失或校验失败'}
    expected_entries = json.loads(catalog)
    data = {}
    gaps = {name:'通道索引缺失' for name in expected_entries.keys()-{e[0] for e in entries}}
    try:
        with open_binary(path,stream+'.blocks') as file:
            for entry in entries:
                name, _, source, sample, expires, quality, offset, size, expected = entry
                if checksum(encode(entry)) != expected_entries.get(name):
                    gaps[name] = '通道索引校验失败'
                    continue
                if only is not None and name not in only:
                    continue
                file.seek(offset)
                raw = file.read(size)
                if len(raw) != size or checksum(raw) != expected:
                    gaps[name] = '块截断或校验失败'
                    continue
                try:
                    data[name] = json.loads(zlib.decompress(raw))
                except (zlib.error, ValueError):
                    gaps[name] = '解压或解析失败'
    except OSError as exc:
        gaps[stream] = str(exc)
    return data, gaps


def unpack(parts):
    frame = {}
    for name, data in parts.items():
        if name.startswith('wire:'):
            frame.setdefault('wire', {})[name[5:]] = data
        else:
            frame.update(data)
    return frame
