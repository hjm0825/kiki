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
from threading import Condition, Event, Lock, Thread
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


# A page contains committed samples only. Never use the replay publication look-ahead
# here: a later callback is not evidence available to the controller at this step.
_ANALYSIS_CHANNELS = {'motion', 'control', 'decision', 'world', 'observation', 'navigation',
                      'plan', 'wire:/move_base/GlobalPlanner/plan'}


def _q18_marks(frame):
    task = frame.get('q18')
    if not task:
        return
    clock = frame.get('world',{}).get('clearances',{}).get('q18_clear',{})
    for source,key,name in [(task,'dispatch_ms','首测任务派发'),(task,'started_ms','首测实速起步'),
                            (clock,'low_ms','清障低速起点'),(clock,'confirmed_ms','清障停稳确认'),
                            (clock,'trigger_ms','清障条件触发')]:
        if source.get(key) is not None and source[key]==frame.get('sdk_ms'):
            yield name


def _event_label(event):
    if event['action']=='task_timeout':
        return event['params']['reason']
    return event['action']


def analysis_sample(f, previous, step):
    from decision_status import plan_sample

    t = f['sim_ms']
    sdk = f.get('sdk_ms', t)
    nav = f.get('navigation') or {}
    obs = f.get('observation') or {}
    out = f.get('outputs') or {}
    ld = out.get('ld') or {}
    control = f.get('control') or {}
    plan = plan_sample(f)
    tracker = out.get('tracker') or {}
    gp = f.get('wire', {}).get('/move_base/GlobalPlanner/plan')
    attempt = out.get('attempt_sdk_ms')
    latest = nav.get('states') or []
    stage = latest[-1] if latest else {}
    fresh = (ld.get('valid') and attempt is not None and ld['sdk_ms'] >= attempt
             and 0 <= sdk-ld['sdk_ms'] <= 500)
    if plan.get('status')=='valid' and 'lateral' not in plan:
        plan = {}
    # Seven independent observations. In particular S self-subscription is not P1 receipt.
    states = [None, obs.get('state'), stage.get('run_state') if attempt is not None and stage.get('observed_ms',-1)>=attempt else None,
              '发布' if gp else None, ld.get('behavior') if fresh else None,
              plan.get('status') if plan.get('status') not in ('missing', 'waiting') else None,
              tracker.get('reason') or (f.get('tracker_reason') if 'outputs' not in f else None)]
    if states[6] is None and control:
        states[6] = '应用' if control.get('accepted') else '门控拒绝'
    values = {k:f.get(k) for k in ('speed','acceleration','yaw','yaw_rate','clearance')}
    values.update(target=plan.get('target'), lateral=plan.get('lateral'),
                  heading_error=plan.get('heading_error'), maximum=ld.get('maximum') if fresh else None,
                  throttle=control.get('throttle'), brake=control.get('brake'), steer=out.get('steer_deg'))
    if f.get('p2'):
        p2 = f['p2']
        decision = p2.get('decision') or {}
        guard = decision.get('origin') == 'independent_guard'
        ctl = p2.get('control') or {}
        gp_ok = (p2.get('gp') or {}).get('ok')
        constraints = decision.get('constraints') or {}
        states[2:] = [
            None if guard else (decision.get('permission') or {}).get('phase'),
            {True:'已规划',False:'已拒绝'}.get(gp_ok),
            None if guard else constraints.get('reason'),
            None if guard else (decision.get('trajectory') or {}).get('behavior'),
            ctl.get('reason')]
        values.update(target=ctl.get('target_speed'),lateral=ctl.get('cte'),
                      maximum=None if guard else constraints.get('speed_limit'),
                      steer=f.get('steer_deg'))
    speed, yaw_rate = values['speed'], values['yaw_rate']
    if speed is not None and yaw_rate is not None:
        values['lat_acc'] = speed*yaw_rate
        if abs(speed) > .01:
            values['curvature'] = yaw_rate/speed
    if speed is not None and values['target'] is not None:
        values['speed_error'] = speed-values['target']
    if (previous and previous['sim_ms'] == t-step and previous.get('acceleration') is not None
            and values['acceleration'] is not None and (previous.get('navigation') or {}).get('task')==nav.get('task')):
        values['jerk'] = (values['acceleration']-previous['acceleration'])*1000/step
    marks = [dict(name='交通对象运动 · 仿真观测', object_id=o['id'])
             for o in f.get('traffic_changes', []) if o.get('state')=='moving']
    return dict(t=t, states=states, marks=marks,
                values={k:v for k,v in values.items() if v is not None and math.isfinite(v)})


def analysis_page(run, start, end):
    """Bound CPU and memory even for long runs. Include one preceding sample for jerk."""
    step = int(run.manifest['step_ms'])
    if step<=0 or step!=run.manifest['step_ms'] or start < 0 or end < start or start % step or end % step or end-start >= 400*step:
        raise ValueError('运行分析每页限 400 帧，请按仿真步长选择时段')
    rows = []
    events = run.events
    triggers = {}
    by_time = {}
    for event in events:
        at = event.get('sim_ms')
        if at is None or 'missing' in event:
            continue
        if event.get('action')=='native_time_condition':
            triggers.setdefault(event.get('object_id'), []).append(at)
        by_time.setdefault(math.ceil(at/step)*step, []).append(event)
    previous = None
    with run.connect() as db:
        db.execute('BEGIN')
        refs = dict(db.execute(f'SELECT t,{run._ref} FROM frames WHERE t BETWEEN ? AND ?',
                               (start-step,end)))
        for t in range(max(0,start-step),end+1,step):
            f,gaps = run._sample(db,t,refs[t],_ANALYSIS_CHANNELS) if t in refs else (None,{'frame':'未录制此帧'})
            if t >= start:
                row = analysis_sample(f,previous,step) if f else dict(t=t,states=[None]*7,values={},marks=[])
                for mark in row['marks']:
                    # A clock difference for the same native ID, never a planning response.
                    times = [v for v in triggers.get(mark['object_id'],[]) if v<=t]
                    if len(times)==1:
                        mark.update(trigger_ms=times[0],elapsed_ms=t-times[0])
                for event in by_time.get(t,[]):
                    row['marks'].append(dict(name=_event_label(event),object_id=event.get('object_id'),
                                             at_ms=event['sim_ms'],params=event.get('params')))
                if f:
                    row['marks'].extend(dict(name=name,at_ms=t) for name in _q18_marks(f))
                if row['marks']:
                    row['states'][0] = ' · '.join(m['name'] for m in row['marks'])
                rows.append(dict(row,gaps=gaps))
            previous = f
    return dict(step=step,rows=rows,event_gaps=[e for e in events if 'missing' in e])


def replay_markers(run):
    """Index one selected recording on demand. Never open another run or dispatch a command."""
    from decision_status import plan_sample
    marks = set()
    def mark(t,label):
        if isinstance(t,(int,float)) and math.isfinite(t) and t>=0:
            marks.add((t,label))
    for e in run.events:
        action = e.get('action')
        if not action:
            continue
        name = {'native_time_condition':'脚本触发','manual_request':'人工申请','navigation':'导航请求',
                'tuning':'调参','weather':'天气动作','perception':'感知动作'}.get(action,_event_label(e))
        mark(e['sim_ms'],name+(' #'+str(e['object_id']) if e.get('object_id') else ''))
    step = run.manifest['step_ms']
    channels = {'motion','control','decision','observation','plan','navigation'}
    if 'q18' in run.manifest:
        channels.add('world')
    prev, moving, still, stopped = None, False, None, False
    last = {}
    seen = set()
    route = None
    def edge(key,value,label):
        if value and last.get(key)!=value:
            mark(t,label)
        last[key]=value
    def once(key,value,label):
        if value and key not in seen:
            mark(t,label)
            seen.add(key)
    with run.connect() as db:
        db.execute('BEGIN')
        for t,ref in db.execute(f'SELECT t,{run._ref} FROM frames ORDER BY t'):
            f,gaps = run._sample(db,t,ref,channels)
            if prev is None or t-prev!=step or f is None:
                if prev is not None and t-prev>step:
                    mark(prev+step,'录制缺帧')
                last.clear()
                route = None
                moving,still,stopped = False,None,False
            prev = t
            if not f or gaps:
                once('gap',True,'数据缺失')
                if not f:
                    continue
            for key,label in [('collision','碰撞'),('failed','任务失败'),('arrived','到达终点')]:
                once(key,f.get(key),label)
            if f.get('p2'):
                p2=f['p2']
                d=p2.get('decision') or {}
                pg=d.get('permission') or {}
                if d.get('origin')=='independent_guard':
                    once('p2guard',True,'独立保护 · '+str(pg.get('reason')))
                else:
                    edge('p2nav',pg.get('phase'),'NAV · '+str(pg.get('reason')))
                    for k,desc in [('constraints','LD'),('trajectory','LP')]:
                        why=(d.get(k) or {}).get('reason')
                        edge('p2'+k,why,desc+' · '+str(why))
                once('p2stop',((p2.get('control') or {}).get('receipt') or {}).get('stopped'),'C1 实测停稳')
            for name in _q18_marks(f):
                mark(t,name)
            obs = f.get('observation') or {}
            once('detected',obs.get('objects') and obs.get('delivered_ms') is not None,'感知首次交付障碍物')
            out = f.get('outputs') or {}
            ld = out.get('ld') or {}
            fresh = ld.get('valid') and 0 <= f['sdk_ms']-ld['sdk_ms'] <= 500
            edge('avoid',fresh and ld.get('behavior')==4,'LD 绕障或换道')
            nav = f.get('navigation') or {}
            if 'navigation' in gaps:
                route = None
            for r in nav.get('routes',[]):
                ids = tuple(c['id'] for c in r['curves'])
                if ids and nav.get('task'):
                    if route and route[0]==nav['task'] and route[1]!=ids:
                        mark(t,'全局路线段变化')
                    route = (nav['task'],ids)
            report = out.get('tracker') or out.get('recent_tracker') or {}
            reason = report.get('reason') if 'outputs' in f else f.get('tracker_reason')
            edge('fault',report.get('fault'),'C1 异常报告')
            edge('protective',f.get('plan_status')=='protective','LP 保护状态')
            if reason=='cross-track error exceeds 0.5 m' and not last.get('lateral'):
                mark(t,'横偏超限报告')
                mark((f.get('control') or {}).get('source_ms'),'该帧指令来源')
                mark(plan_sample(f).get('plan_ms'),'该帧观测轨迹')
            last['lateral']=reason=='cross-track error exceeds 0.5 m'
            if abs(f['speed'])>.05:
                if stopped:
                    mark(t,'恢复行驶')
                moving,still,stopped=True,None,False
            elif moving and not stopped:
                if still is None:
                    still=t
                if t-still>=1000:
                    mark(still,'停车 · 实速复算')
                    stopped=True
    return [dict(sim_ms=t,name=name) for t,name in sorted(marks)]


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
        self.recorded = Condition()
        self.last_recorded = -1
        self.done = Event()
        self.readers = []
        self.raw = None
        self.archive = None
        self.formal = manifest.get('mode')=='formal'
        if manifest.get('record'):
            if manifest.get('mode')=='formal':
                from formal_writer import FormalDiagnostics
                self.archive = FormalDiagnostics(self.directory.resolve())
            else:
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
        processing = False
        try:
            while not self.done.is_set():
                processing = False
                raw = socket.recv()
                if not raw:
                    if not self.done.is_set():
                        with self.lock:
                            self.error = f'{channel} 诊断流中断'
                    break
                processing = True
                with self.lock:
                    # 已经收到的状态包必须先入队。close 等待读线程退出后才关闭录制。
                    if self.done.is_set() and not (channel=='status' and self.formal):
                        break
                    if channel == 'status':
                        packet=json.loads(raw)
                        if not isinstance(packet,dict):
                            raise ValueError('状态包不是对象')
                        self._apply(packet)
                    elif len(raw) >= 12 and struct.unpack_from('<I', raw, 8)[0]:
                        # Keep one SDK sample. Protobuf decoding occurs only when requested by the desktop.
                        self.raw = raw
        except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError,
                sqlite3.Error, websocket.WebSocketException) as error:
            # 主动关闭引发的 recv 异常可以忽略，已读出的包解码或写入失败不能忽略。
            if processing or not self.done.is_set():
                with self.lock:
                    self.error = f'{channel}: {error}'

    def _apply(self, packet):
        stamp = packet.get('stepMessage') or {}
        messages = stamp.get('msgInfo') or []
        if self.archive:
            t=stamp.get('timestamp') if messages or stamp.get('timestamp') else None
            self.archive.append(packet,t)
            if t is not None:
                with self.recorded:
                    # 正式模式在此确认已收到并入队。close 需等待队尾和诊断结束标志落盘。
                    self.last_recorded=t
                    self.recorded.notify_all()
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

    def _drain(self, timeout=2):
        # HTTP resume may return before the final status websocket packet.
        # A timeout leaves an actual gap for Run.audit to report.
        if self.archive and self.readers:
            try:
                manifest=json.loads((self.directory/'manifest.json').read_bytes())
            except (OSError, ValueError):
                return
            last=manifest.get('last_ms')
            try:
                last=json.loads((self.directory/'sdk-execution.json').read_bytes())['last_sdk_ms']
            except (OSError, ValueError, KeyError, TypeError):
                pass
            if manifest.get('status')=='complete' and type(last) in (int,float):
                with self.recorded:
                    self.recorded.wait_for(lambda: self.last_recorded>=last or self.error,timeout)

    def close(self):
        self._drain()
        with self.lock:
            if hasattr(self,'coordinator_log') and not self.done.is_set():
                self._read_logs()
            self.done.set()
        for socket, thread in self.readers:
            try:
                socket.abort()  # Wake recv during a simulation pause.
            except OSError:
                pass
            thread.join(timeout=None if self.formal else 1)
            socket.shutdown()
        if self.archive:
            self.archive.close(self.error)
