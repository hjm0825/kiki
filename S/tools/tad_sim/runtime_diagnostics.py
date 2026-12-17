"""Per-run telemetry from the Tencent coordinator and its real module logs."""
from collections import deque
import json
import math
from pathlib import Path
import re
import struct
import sqlite3
import sys
from functools import lru_cache
from threading import Event, Lock, Thread
from urllib.parse import urlsplit, urlunsplit

import websocket
from google.protobuf.json_format import MessageToDict
from google.protobuf.message import DecodeError


@lru_cache(maxsize=1)
def topic_types():
    sdk = str(Path(__file__).resolve().parents[2]/'vendor/tad-python-sdk-1.0.0')
    if sdk not in sys.path:
        sys.path.append(sdk)
    from location_pb2 import Location
    from trajectory_pb2 import Trajectory
    from traffic_pb2 import Traffic
    from adapter.weather import weather_message
    return {'LOCATION': Location, 'TRAJECTORY': Trajectory, 'TRAFFIC': Traffic,
            'ENVIRONMENTAL':weather_message()}


def decode_raw(raw):
    """Read CommandStatus::EncodeRawMsgs for the pinned amd64 Tencent runtime."""
    timestamp, count = struct.unpack_from('<QI', raw)
    if count > (len(raw)-12)//12:
        raise ValueError('消息帧长度不足')
    offset = 12
    def member():
        nonlocal offset
        size, = struct.unpack_from('<I', raw, offset)
        offset += 4
        end = offset + size
        if end > len(raw):
            raise ValueError('消息内容长度不足')
        payload = raw[offset:end]
        offset = end
        return payload
    result = []
    for _ in range(count):
        group = member().decode()
        topic = member().decode()
        data = member()
        item = dict(timestamp=timestamp, group=group, topic=topic, size=len(data))
        if message_type := topic_types().get(topic):
            item['content'] = MessageToDict(message_type.FromString(data),
                                            preserving_proto_field_name=True)
        result.append(item)
    if offset != len(raw):
        raise ValueError('消息帧含有额外数据')
    return result


class LogTail:
    """Read just this invocation's log bytes, including truncation on relaunch."""
    def __init__(self, path, existing=False):
        self.path = Path(path)
        self.offset = 0
        self.identity = None
        self.anchor = b''
        self.fragment = b''
        self.lines = deque(maxlen=60)
        if existing and self.path.is_file():
            with self.path.open('rb') as stream:
                self.identity = self.path.stat().st_ino
                self.offset = stream.seek(0, 2)
                stream.seek(max(0, self.offset-96))
                self.anchor = stream.read()

    def read(self):
        try:
            with self.path.open('rb') as stream:
                inode = self.path.stat().st_ino
                end = stream.seek(0, 2)
                stream.seek(max(0, self.offset-len(self.anchor)))
                if inode != self.identity or end < self.offset or stream.read(len(self.anchor)) != self.anchor:
                    self.offset = 0
                    self.fragment = b''
                self.identity = inode
                # Bound work when a verbose native module outputs an unusually large burst.
                begin = max(self.offset, end-131072)
                stream.seek(begin)
                raw = stream.read(end-begin)
                if begin != self.offset:
                    raw = raw.partition(b'\n')[2]
                    self.fragment = b''
                self.offset = end
                stream.seek(max(0, end-96))
                self.anchor = stream.read(end-stream.tell())
        except FileNotFoundError:
            return []
        complete = (self.fragment+raw).split(b'\n')
        self.fragment = complete.pop()[-4096:]
        new = [line[-2048:].decode('utf-8','replace').rstrip('\r') for line in complete if line]
        self.lines.extend(new)
        return new


class RuntimeDiagnostics:
    def __init__(self, state, coordinator, manifest):
        state = Path(state)
        token = manifest['request_id']
        self.directory = state/'runs'/token if manifest.get('record') else state/'sessions'/token/'work'/token
        self.log_root = state/'native-profile/log'
        url = urlsplit(coordinator)
        self.base = urlunsplit(('ws', url.netloc, '/api/data', '', ''))
        self.rows = {}
        self.logs = {}
        for role in ('version', 'control'):
            name = manifest[role]['id']
            self.rows['Ego_001-'+name] = self._row(name, 'Ego_001')
        self.rows['Traffic'] = self._row('Traffic', 'global')
        if manifest.get('weather_source'):
            self.rows['Enviroment'] = self._row('Enviroment', 'global')
        self.names = {row['name']: wire for wire, row in self.rows.items()}
        self.topics = []
        self.error = ''
        self.lock = Lock()
        self.done = Event()
        self.readers = []
        self.raw = None
        self.archive = None
        if manifest.get('record'):
            from evidence_blocks import Diagnostics
            self.archive = Diagnostics(self.directory.resolve())

    @staticmethod
    def _row(name, group):
        return dict(name=name, group=group, connected=False, initialized=False, step_ms=None, fps=None)

    def start(self):
        with self.lock:
            self.coordinator_log = LogTail(self.log_root/'txsim-local-service.INFO', existing=True)
            for wire, row in self.rows.items():
                sources = [LogTail(self.log_root/(wire+'.log'), existing=True)]
                if row['group'] != 'global':
                    role = 'planning' if row['name'].startswith('P') else 'control'
                    sources.append(LogTail(self.directory/('native-'+role+'.log')))
                self.logs[wire] = sources
        # Complete the upgrade before the native run command triggers module initialization.
        for channel in ('status', 'raw_msg'):
            try:
                socket = websocket.create_connection(self.base+'/'+channel, timeout=3, suppress_origin=True)
            except (OSError, websocket.WebSocketException) as error:
                with self.lock:
                    self.error = f'{channel}: {error}'
                continue
            socket.settimeout(None)
            thread = Thread(target=self._receive, args=(channel, socket), name='tadsim-'+channel, daemon=True)
            self.readers.append((socket, thread))
            thread.start()

    def _receive(self, channel, socket):
        try:
            while not self.done.is_set():
                raw = socket.recv()
                if not raw:
                    if not self.done.is_set():
                        with self.lock:
                            self.error = f'{channel} 诊断流中断'
                    break
                with self.lock:
                    if self.done.is_set():
                        break
                    if channel == 'status':
                        self._apply(json.loads(raw))
                    elif len(raw) >= 12 and struct.unpack_from('<I', raw, 8)[0]:
                        # Keep one SDK sample. Protobuf decoding occurs only when requested by the desktop.
                        self.raw = raw
        except (OSError, ValueError, sqlite3.Error, websocket.WebSocketException) as error:
            if not self.done.is_set():
                with self.lock:
                    self.error = f'{channel}: {error}'

    def _apply(self, packet):
        stamp = packet.get('stepMessage') or {}
        messages = stamp.get('msgInfo') or []
        if self.archive:
            self.archive.append(packet,stamp.get('timestamp') if messages or stamp.get('timestamp') else None)
        if messages:
            self.topics = [dict(timestamp=stamp.get('timestamp'), **item) for item in messages if isinstance(item,dict)]
        for entry in packet.get('initStatus') or []:
            row = self.rows.get(entry.get('name'))
            if row is not None:
                row['init_state'] = entry.get('state')
        for entry in packet.get('moduleStatus') or []:
            wire = entry.get('name')
            row = self.rows.get(wire) or self.rows.get(self.names.get(wire))
            ms = entry.get('elapsedTime')
            step = messages or (stamp.get('timestamp') or 0) > 0
            if row is not None and entry.get('ec') == 0 and step and type(ms) in (int,float) and math.isfinite(ms) and ms >= 0:
                # The official ModuleChart reports theoretical FPS from module runtime.
                row.update(connected=True, initialized=True, step_ms=ms, native_fps=entry.get('fps'),
                           fps='>1000' if ms < 1 else math.floor(1000/ms + .5))

    def _read_logs(self):
        for line in self.coordinator_log.read():
            for wire, row in self.rows.items():
                if 'got registered module '+wire+' address:' in line:
                    row['connected'] = True
                if re.search(r'setup finish module name: '+re.escape(wire)+r'(?:$|\s)', line):
                    row['initialized'] = True
                if 'module '+wire+' disconnected' in line:
                    row['connected'] = False
        for sources in self.logs.values():
            for source in sources:
                source.read()

    def snapshot(self):
        with self.lock:
            if hasattr(self,'coordinator_log') and not self.done.is_set():
                self._read_logs()
            result=[]
            for name,row in self.rows.items():
                log=[]
                for source in self.logs.get(name, []):
                    log.extend(source.lines)
                result.append(dict(row, log=log[-90:]))
            messages = list(self.topics)
            raw, error = self.raw, self.error
        if raw:
            try:
                messages = decode_raw(raw)
            except (ValueError, struct.error, DecodeError) as exc:
                error = f'原生消息解码失败：{exc}'
        if error:
            messages.append(dict(error=error))
        return dict(modules=result, messages=messages)

    def close(self):
        with self.lock:
            if hasattr(self,'coordinator_log') and not self.done.is_set():
                self._read_logs()
            self.done.set()
        for socket, thread in self.readers:
            try:
                socket.abort()  # Wake recv during a simulation pause.
            except OSError:
                pass
            thread.join(timeout=1)
            socket.shutdown()
        if self.archive:
            self.archive.close(self.error)
