"""Control the native coordinator outside SDK callbacks, for one engineering drive."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import select
import socket
import stat
import time

from .world_channel import EDITS, MAX_AGE_NS, STEP_MS, operation, receive, require, send, tick


def connected():
    return stat.S_ISSOCK(os.fstat(0).st_mode)


def run(url, state, manifest, diagnostics, timeout):
    from coordinator_commands import play_command
    from history import read_run
    from .interactive import _folder
    from .runtime import check_reply
    token = manifest['request_id']
    require(manifest['snapshot']['p2_product']['acceptance'] is False and
            manifest['step_ms'] == STEP_MS and manifest['recording'] == 'locked' and
            _folder(state).is_dir() and diagnostics.token == token, '世界控制仅限独立工程实录')
    # The desk passes one socket as stdin. No inherited extra descriptor, pathname,
    # TCP listener, or connection to another drive. Native SDKs have stdin=/dev/null.
    with socket.fromfd(0, socket.AF_UNIX, socket.SOCK_SEQPACKET) as peer:
        require(peer.getsockopt(socket.SOL_SOCKET, socket.SO_DOMAIN) == socket.AF_UNIX and
                peer.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) == socket.SOCK_SEQPACKET and
                not peer.getsockname() and not peer.getpeername(), '拒绝外部世界控制连接')
        with (state/'sessions'/token/'world-control.jsonl').open('x', encoding='utf8') as journal:
            drive = WorldControl(peer, manifest['p2_context'], diagnostics, journal,
                                 lambda name, limit: play_command(url, name, {}, limit),
                                 lambda: read_run(state/'runs', token), check_reply, timeout)
            from .engineering_actors import Pending, enabled
            from .scenarios import SPEC
            if enabled(manifest['condition']):
                plan = json.loads((state/'sessions'/token/'planning-reset.json').read_bytes())
                require(plan['token']==token and plan['role']=='planning', '行人通道绑定错误')
                drive.edits = Pending(token,manifest['p2_context']['epoch'],SPEC['envelope_m'],plan['pid'])
            drive.run()


class WorldControl:
    def __init__(self, peer, context, diagnostics, journal, play, recording, check_reply, timeout):
        self.peer, self.context, self.diagnostics = peer, context, diagnostics
        self.journal, self.play, self.recording, self.check_reply = journal, play, recording, check_reply
        self.token, self.timeout = context['task'], timeout
        self.state = self.held = self.running = None
        self.seen = set()
        self.edits = None

    def log(self, event, **data):
        row = dict(event=event, run_id=self.token, wall_ns=time.monotonic_ns(), **data)
        print(json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(',', ':')),
              file=self.journal, flush=True)

    def snapshot(self, index=None):
        with self.diagnostics.lock:
            require(not self.diagnostics.error and self.diagnostics.process.poll() is None,
                    '原生协调器已退出或诊断中断')
            records = self.diagnostics.proof['steps']
            if not records or (index is not None and len(records) <= index):
                return None
            i = len(records)-1 if index is None else index
            row = records[i]
            require(row['seq'] == i+1 and tick(row['sdk_ms']) and row['sdk_ms'] == i*STEP_MS,
                    '原生调度计数或时刻不连续')
            return dict(ms=row['sdk_ms'], count=i+1, received_ns=row['received_ns'],
                        packet_sha256=row['packet_sha256'])

    def check_frame(self, stamp, *, latest):
        """Require the corresponding committed SDK sample, not a successful HTTP call alone."""
        ms = stamp['ms']
        limit = time.monotonic() + 2
        while True:
            run = self.recording()
            packet = run.at(None if latest else ms)
            if packet.get('frame') and packet.get('sample_ms', -1) >= ms:
                break
            require(run.status == 'recording' and time.monotonic() < limit, '缺少原生调度对应的 SDK 实录')
            time.sleep(.01)
        frame = packet['frame']
        world, p = frame['world'], frame['p2']
        ctx, permission, control = p['context'], p['decision']['permission'], p['control']
        require(run.run_id == self.token == ctx['task'] == world['token'] and
                ctx['ego'] == 'Ego_001' and ctx['epoch'] == self.context['epoch'] == world['epoch'] and
                packet['status'] == 'ok' and not packet['gaps'] and
                packet['sample_ms'] == frame['sim_ms'] == frame['sdk_ms'] == world['ms'] == ms and
                len(packet['actual_path']) == stamp['count'] and permission['context'] == ctx,
                '调度、世界、车辆或实录回读不一致')
        reason = self.check_reply(control, ctx, ms, permission['grant'])
        receipt, diagnostic = control.get('receipt') or {}, control.get('diagnostics') or {}
        observed = dict(status=run.status, phase=permission['phase'], grant=permission['grant'],
                        move=permission['move'], pauses=p['decision'].get('pauses'),
                        stopped=receipt.get('stopped') if not reason else None, speed=frame['speed'],
                        c1_accepted=not reason, c1_reason=reason or control.get('reason'),
                        lease_gap_s=diagnostic.get('lease_gap_s'), lease_closed=diagnostic.get('lease_closed'),
                        protection=p.get('protection'), failed=frame.get('failed'))
        self.log('sample', stamp=stamp, observation=observed)
        return observed

    def next_sample(self, prior, *, exact):
        limit = time.monotonic()+2
        while not (stamp := self.snapshot(prior['count'])):
            require(time.monotonic() < limit, '原生回执后没有收到下一拍')
            time.sleep(.005)
        require(stamp['ms'] == prior['ms'] + STEP_MS and stamp['received_ns'] > prior['received_ns'] and
                (not exact or self.snapshot() == stamp), '步进出现丢拍、跳拍或额外推进')
        return stamp, self.check_frame(stamp, latest=exact)

    def stable(self, stamp):
        begin = time.monotonic_ns()
        require(self.snapshot() == stamp, '冻结开始时世界已变化')
        time.sleep(.1)
        require(self.snapshot() == stamp, '冻结期间原生协调器仍在推进')
        self.log('frozen', begin_ns=begin, stamp=stamp)
        self.held = stamp

    def publish(self, stamp, reply=None):
        revision = self.state['revision']+1 if self.state else 1
        self.state = dict(run_id=self.token, epoch=self.context['epoch'], source_ms=stamp['ms'],
                          revision=revision, frozen=self.held is not None,
                          can_edit=self.edits is not None, draft=self.edits.draft if self.edits else None)
        self.log('state', state=self.state, reply=reply, stamp=stamp)
        send(self.peer, dict(state=self.state, reply=reply))

    def execute(self, message):
        body = message['request']
        key = body['request_id']
        action = body['action']
        self.log('requested', message=message, state=self.state)
        prior = self.snapshot()
        reply = dict(action=action, request_id=key, run_id=self.token)
        try:
            require(key not in self.seen, '重复的世界操作')
            self.seen.add(key)
            count = operation(body, self.token, self.state)
            require(type(message['submitted_ns']) is int and
                    0 <= time.monotonic_ns()-message['submitted_ns'] <= MAX_AGE_NS and
                    0 <= prior['ms']-body['at_ms'] <= (0 if self.held else 500), '世界操作已过期')
            if action in EDITS:
                require(self.held==prior and self.edits is not None, '该工程未取得本次冻结回读')
                change = self.edits.edit(body,self.recording())
        except ValueError as exc:
            reply.update(source_ms=prior['ms'], status='rejected', reason=str(exc))
            self.log('rejected', reply=reply)
            send(self.peer, dict(state=self.state, reply=reply))
            return
        if action in EDITS:
            require(self.snapshot()==prior, '预览期间世界时钟变化')
            self.publish(prior, dict(reply, status='applied', source_ms=prior['ms'], samples_ms=[], **change))
            return
        samples = []
        if action == 'freeze':
            require(self.running and not self.running.done(), '当前运行已结束')
            self.play('pause', 20)
            self.running.result(timeout=20)
            self.running = None
            self.log('paused', request_id=key)
            # The command tail can arrive ahead of the diagnostics reader.
            time.sleep(.05)
            stamp = self.snapshot()
            observed = self.check_frame(stamp, latest=True)
            require(observed['status'] == 'recording', '原生暂停时录制已结束')
            self.stable(stamp)
            reason = '协调器已冻结，世界和 SDK 时钟一致'
        else:
            require(self.held == prior and self.running is None, '本次冻结窗内调度回读已变化')
            self.log('release', request_id=key, stamp=prior, mode=action)
            if self.edits is not None and self.edits.draft:
                self.edits.dispatch(body)
                self.log('dispatched', request_id=key, preview_id=self.edits.draft['preview_id'])
            if action == 'unfreeze':
                self.running = self.pool.submit(self.play, 'resume', self.timeout)
                stamp, observed = self.next_sample(prior, exact=False)
                self.confirm_edit(body,reply)
                self.held = None
                reason = '世界已恢复首拍，未发送导航恢复'
            else:
                stamp = prior
                for _ in range(count):
                    self.play('step', 20)
                    stamp, observed = self.next_sample(stamp, exact=True)
                    samples.append(stamp['ms'])
                    if len(samples)==1:
                        self.confirm_edit(body,reply)
                    # A fully recorded last step may carry a real control
                    # refusal. Preserve the result and stay paused for review.
                    # Never issue additional steps after a failure.
                    require(observed['status'] == 'recording' and
                            (not observed['failed'] or len(samples)==count),
                            '步进期间录制结束或发生保护，保留已推进的实际帧')
                self.stable(stamp)
                reason = f'实际前进 {count} 拍（{count*STEP_MS} ms），世界已再次冻结'
        if 'edit_result' in reply:
            result = reply['edit_result']
            reason += (' · 行人投放被拒 '+result['error'] if result['error'] else
                       f" · 行人已投放 {result['effective_ms']} ms")
        if not observed['c1_accepted'] or observed['protection'] or observed['failed']:
            reason += ' · 控制受限 ' + str(observed['protection'] or observed['failed'] or observed['c1_reason'])
        reply.update(status='applied', source_ms=stamp['ms'], reason=reason,
                     samples_ms=samples, observation=observed)
        self.publish(stamp, reply)

    def confirm_edit(self, body, reply):
        if self.edits is not None and self.edits.draft:
            result = self.edits.confirm(body,self.recording())
            reply['edit_result'] = result
            self.log('edit_result', result=result)

    def run(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        try:
            self.running = self.pool.submit(self.play, 'resume', self.timeout)
            while True:
                if self.running and self.running.done():
                    self.running.result()
                    self.log('returned')
                    return
                if self.held:
                    require(self.snapshot() == self.held, '暂停失效，世界意外推进')
                elif not self.state and (first := self.snapshot()):
                    self.publish(first)
                if select.select([self.peer], [], [], .025)[0]:
                    try:
                        row = receive(self.peer)
                    except EOFError:
                        require(self.running is not None, '冻结时桌面已断开，中止并保留实录，不自动恢复')
                        self.log('detached')
                        self.running.result()
                        return
                    require(self.state is not None, '世界尚无启动回读')
                    self.execute(row)
        except BaseException as exc:
            self.log('interrupted', reason=str(exc))
            raise
        finally:
            # runner.drive owns stop on failure. Never wait for the outstanding
            # resume here before it has had the opportunity to send that stop.
            self.pool.shutdown(wait=False, cancel_futures=True)
