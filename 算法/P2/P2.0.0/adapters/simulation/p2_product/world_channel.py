"""Private, run-scoped messages between the desktop and its engineering runner.

Only a connected, unnamed socketpair is used. Journals and SDK request files are
never read as a source of world commands, permission, or live acknowledgements.
"""
import json
import math
import re
import socket
import threading
import time

EDITS = ('preview_pedestrian', 'undo_pedestrian')
WORLD = ('freeze', 'unfreeze', 'step', *EDITS)
STEP_MS = 50
MAX_AGE_NS = 500_000_000
_MAX_BYTES = 8192


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def tick(value):
    return type(value) is int and 0 <= value < (1 << 53) and value % STEP_MS == 0


def operation(body, token, state):
    """Validate again at the runner. A paused view stays valid only for its exact revision."""
    require(isinstance(body, dict) and set(body) ==
            {'request_id', 'run_id', 'ego', 'action', 'at_ms', 'payload'} and
            isinstance(body['request_id'], str) and re.fullmatch('[0-9a-f]{32}', body['request_id']) and
            body['run_id'] == token == state['run_id'] and body['ego'] == 'Ego_001' and
            body['action'] in WORLD and tick(body['at_ms']), '世界操作编号、运行、主车或时刻错误')
    action, data = body['action'], body['payload']
    require(isinstance(data, dict) and type(data.get('revision')) is int and
            data['revision'] == state['revision'] and state['frozen'] is (action != 'freeze') and
            (body['at_ms'] == state['source_ms'] if state['frozen'] else body['at_ms'] >= state['source_ms']),
            '世界操作已过期或与当前状态冲突')
    if action in EDITS:
        require(state.get('can_edit') is True, '该工程未开放世界编辑')
        draft = state.get('draft')
        if action == 'preview_pedestrian':
            fields = {'longitudinal','lateral','travel','speed'}
            require(not draft and set(data) == fields | {'revision','reference'} and
                    data['reference'] in ('boundary','axle') and
                    all(type(data[k]) in (int,float) and abs(data[k]) <= 1e9 and math.isfinite(data[k])
                        for k in fields) and data['travel'] != 0 and data['speed'] > 0,
                    '请先撤销已有预览，核对行人位置、正速度及非零横穿距离')
        else:
            require(draft and set(data) == {'revision','preview_id'} and
                    data['preview_id'] == draft['preview_id'], '未找到本次可撤销的预览')
        return 0
    if action != 'step':
        require(set(data) == {'revision'}, '世界暂停和恢复不可夹带其他操作')
        return 0
    if set(data) == {'revision', 'steps'}:
        count = data['steps']
    else:
        require(set(data) == {'revision', 'duration_ms'} and tick(data['duration_ms']),
                '步进只能指定拍数或 50 ms 的整数倍时长')
        count = data['duration_ms'] // STEP_MS
    require(type(count) is int and 1 <= count <= 100, '一次推进 1 到 100 拍')
    return count


def send(peer, row):
    data = json.dumps(row, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
    require(len(data) <= _MAX_BYTES and peer.send(data) == len(data), '世界操作传输不完整')


def receive(peer):
    raw = peer.recv(_MAX_BYTES + 1)
    if not raw:
        raise EOFError('世界控制连接已关闭')
    require(len(raw) <= _MAX_BYTES, '世界操作数据超长')
    row = json.loads(raw)
    require(isinstance(row, dict), '世界操作格式错误')
    return row


class WorldDesk:
    """Only the initiating process holds this end of the unnamed socketpair."""
    def __init__(self, peer):
        self.peer = peer
        self.peer.setblocking(False)
        self.lock = threading.Lock()
        self.state = self.pending = None
        self.replies = {}

    def close(self):
        with self.lock:
            self.peer.close()

    def _edit_proof(self, body, state, reply):
        draft = self.state.get('draft')
        current = state.get('draft')
        require(self.state.get('can_edit') == state.get('can_edit'), '世界编辑权限发生变化')
        if body['action'] in EDITS:
            preview = body['action'] == 'preview_pedestrian'
            require(state['source_ms'] == self.state['source_ms'] and
                    reply.get('phase') == ('previewed' if preview else 'withdrawn') and
                    (current and current['preview_id'] == body['request_id'] and
                     current['payload'] == body['payload'] if preview else current is None) and
                    reply.get('preview_id') == (current if preview else draft)['preview_id'] and
                    'edit_result' not in reply, '预览或撤销回执与世界状态不一致')
        elif draft:
            result = reply.get('edit_result') or {}
            require(current is None and result.get('preview_id') == draft['preview_id'] and
                    result.get('object_id') == draft['object_id'] and result.get('release_id') == body['request_id'] and
                    result.get('dispatch_ms') == body['at_ms']+STEP_MS and
                    ((result.get('status') == 'applied' and result.get('effective_ms') == result['dispatch_ms']
                      and result.get('error') == '') or
                     (result.get('status') == 'rejected' and result.get('effective_ms') is None and result.get('error'))),
                    'SDK 未回读本次投放或实际生效时刻')
        else:
            require(not current and 'edit_result' not in reply, '世界回读夹带未发起的操作')

    def _update(self, token, message):
        state, reply = message['state'], message['reply']
        require(isinstance(state, dict) and state.get('run_id') == token and
                type(state.get('revision')) is int and type(state.get('frozen')) is bool and
                type(state.get('epoch')) is int and state['epoch'] > 0 and tick(state.get('source_ms')),
                '世界状态来源无效')
        if self.state is None:
            require(state['revision'] == 1 and not state['frozen'] and not state.get('draft') and reply is None, '世界启动回读错误')
        else:
            body = self.pending
            require(body and isinstance(reply, dict) and
                    all(reply.get(k) == body[k] for k in ('run_id', 'request_id', 'action')) and
                    reply.get('status') in ('applied', 'rejected') and tick(reply.get('source_ms')) and
                    isinstance(reply.get('reason'), str) and reply['reason'].strip(), '世界回执与本次操作不符')
            if reply['status'] == 'rejected':
                require(state == self.state, '被拒命令不能改变世界回读')
            else:
                steps = operation(body, token, self.state)
                self._edit_proof(body,state,reply)
                start, end = body['at_ms'], state['source_ms']
                expected = [start + STEP_MS*i for i in range(1, steps + 1)]
                require(state['revision'] == self.state['revision'] + 1 and
                        state['epoch'] == self.state['epoch'] and state['frozen'] is (body['action'] != 'unfreeze') and
                        reply['source_ms'] == end and reply.get('samples_ms') == expected and
                        (end == expected[-1] if steps else
                         end == start + STEP_MS if body['action'] == 'unfreeze' else end >= start),
                        '世界操作回执的状态代、时刻或逐拍记录错误')
            self.replies[body['request_id']] = reply
            self.pending = None
        self.state = state

    def _poll(self, token):
        while self.peer.fileno() >= 0:
            try:
                self._update(token, receive(self.peer))
            except BlockingIOError:
                break
            except (EOFError, ConnectionError):
                self.peer.close()
            except (KeyError, TypeError, ValueError, OSError) as exc:
                self.peer.close()
                raise ValueError('世界控制回读异常，执行结果待核') from exc

    def snapshot(self, token):
        with self.lock:
            self._poll(token)
            if self.peer.fileno() < 0 or self.state is None or self.state['run_id'] != token:
                return None
            if self.pending:
                return dict(self.state, frozen=None, busy=True)
            return dict(self.state)

    def submit(self, token, body):
        with self.lock:
            self._poll(token)
            require(self.peer.fileno() >= 0 and self.state and not self.pending and
                    body['request_id'] not in self.replies, '世界控制不可用、已有待确认操作或请求重复')
            operation(body, token, self.state)
            self.pending = body
            try:
                send(self.peer, dict(request=body, submitted_ns=time.monotonic_ns()))
            except (OSError, ValueError):
                self.peer.close()
                raise
        return dict(action=body['action'], request_id=body['request_id'], run_id=token,
                    source_ms=body['at_ms'], status='pending', reason='等待原生协调器及实录回读')

    def receipt(self, token, body):
        with self.lock:
            self._poll(token)
            key = body['request_id']
            if key in self.replies:
                reply = self.replies[key]
                require(reply['run_id'] == token == body['run_id'] and reply['action'] == body['action'],
                        '世界回执不属于本次运行')
                return reply
            require(self.pending == body and self.peer.fileno() >= 0,
                    '未收到本次世界操作终态，执行结果待核，禁止重发')
            return None
