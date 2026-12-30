"""Validate UI requests before the simulation boundary. No chassis commands here."""

import json
import math
import re
import threading

START = {'check', 'start'}
REROUTE = {'reroute_accept', 'reroute_reject'}
FAULT = {'confirm', 'reset'}
EDITS = {'preview_pedestrian', 'undo_pedestrian'}
WORLD = {'freeze', 'unfreeze', 'step'} | EDITS
ACTIONS = START | REROUTE | FAULT | WORLD | {
    'pause', 'resume', 'cancel', 'place', 'place_relative', 'remove', 'rerun'}
TERMINAL = {'complete', 'interrupted', 'unreadable'}
MODULES = ('task', 'navigation', 'operation', 'map', 'gp', 'ld', 'lp', 'control', 'perception')
BOUND = ('vehicle', 'planning', 'controller')


def ensure(value, message):
    if not value:
        raise ValueError(message)


def stamp(t):
    return type(t) is int and 0 <= t < (1 << 53)


def token(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{32}', value) is not None


def number(n):
    return type(n) in (int, float) and -1e9 < n < 1e9 and math.isfinite(n)


def identifier(v):
    return (isinstance(v, str) and bool(re.fullmatch('[A-Za-z0-9_.:/-]{1,160}', v))) or stamp(v)


def request(body):
    ensure(isinstance(body, dict) and set(body) ==
           {'request_id', 'action', 'run_id', 'ego', 'at_ms', 'payload'}, '操作请求字段不完整或包含额外字段')
    ensure(token(body['request_id']), '缺少唯一请求号')
    ensure(isinstance(body['action'], str) and body['action'] in ACTIONS, '未知操作')
    ensure(isinstance(body['ego'], str) and re.fullmatch('Ego_[0-9]{3}', body['ego']), '请选择主车')
    ensure(stamp(body['at_ms']), '查看时刻缺失')
    action, p = body['action'], body['payload']
    ensure(isinstance(p, dict), '操作参数无效')
    if action in START:
        ensure(body['run_id'] is None and body['at_ms'] == 0, '起步检查不能携带历史运行或帧时刻')
        ensure({'record', 'config', 'rep'} <= p.keys() <= {'scene_id', 'slot', 'rep', 'goal', 'record', 'config'},
               '请核对场景条件、重复号与配置字段')
        ensure(('scene_id' in p) ^ ('slot' in p), '应按唯一条件编号或位置发起')
        if 'scene_id' in p:
            ensure(isinstance(p['scene_id'], str) and re.fullmatch('S0[1-9]-[a-f0-9]{16}',p['scene_id']),
                   '需要原始专项条件编号')
        else:
            ensure(type(p['slot']) is int and 1 <= p['slot'] <= 4026, '原始位置应为 1 至 4026')
        ensure(type(p['rep']) is int and 1 <= p['rep'] <= 3, '重复号应为 1、2 或 3')
        ensure(type(p['record']) is bool, '请选择是否录制')
        ensure(isinstance(p['config'], dict) and all(isinstance(p['config'].get(k), str)
               and p['config'][k].strip() for k in BOUND), '缺少车型、规划版本或控制版本')
        config = p['config']
        mode = config.get('recording', 'locked' if p['record'] else 'off')
        ensure(mode in ('auto','locked','off') and p['record'] == (mode != 'off'), '录制策略与录制开关不一致')
        ensure((config['vehicle'],config['planning'],config['controller']) == ('T100','P2.0.0','C1.0.0'),
               '当前批次只支持 T100、P2.0.0 和 C1.0.0')
        if 'goal' in p:
            goal = p['goal']
            ensure(isinstance(goal, dict) and set(goal) == {'x', 'y', 'yaw'} and
                   all(number(v) for v in goal.values()) and abs(goal['yaw']) <= math.pi,
                   '目标点必须使用地图坐标(m)与有效航向(rad)')
    else:
        ensure(token(body['run_id']), '须绑定当前运行')
        if action == 'rerun':
            ensure(set(p) == {'baseline_id'} and p['baseline_id'] == body['run_id'], '重跑基线不一致')
        elif action in REROUTE:
            ensure(set(p) == {'candidate_id', 'revision'} and all(identifier(v) for v in p.values()),
                   '需要本次改路候选及其修订号')
        elif action in FAULT:
            ensure(set(p) == {'fault_id'} and identifier(p['fault_id']), '需要本次故障编号')
        elif action in WORLD:
            ensure(stamp(p.get('revision')) and p['revision'] > 0 and body['at_ms'] % 50 == 0,
                   '缺少世界状态版本或时刻不是实际仿真步')
            if action == 'preview_pedestrian':
                fields={'longitudinal','lateral','travel','speed'}
                ensure(set(p) == fields | {'reference','revision'} and p['reference'] in ('boundary','axle')
                       and all(number(p[k]) for k in fields) and p['travel'] != 0 and p['speed'] > 0,
                       '请核对行人落点、非零横穿距离和正速度')
            elif action == 'undo_pedestrian':
                ensure(set(p) == {'revision','preview_id'} and token(p['preview_id']), '缺少待撤销预览号')
            elif action != 'step':
                ensure(set(p) == {'revision'}, '冻结或恢复不接受其他参数')
            else:
                ensure((set(p) == {'revision', 'steps'} and type(p['steps']) is int and
                        1 <= p['steps'] <= 100) or
                       (set(p) == {'revision', 'duration_ms'} and stamp(p['duration_ms']) and
                        50 <= p['duration_ms'] <= 5000 and p['duration_ms'] % 50 == 0),
                       '步进仅支持 1 到 100 拍或 50 至 5000 ms 内的 50 ms 整数倍')
        elif action == 'place':
            ensure(set(p) == {'x', 'y', 'yaw', 'width', 'length'} and all(number(v) for v in p.values())
                   and abs(p['yaw']) <= math.pi and 0 < p['width'] <= 30 and 0 < p['length'] <= 30,
                   '障碍物坐标、尺寸或航向无效')
        elif action == 'place_relative':
            ensure(set(p) == {'reference', 'longitudinal', 'lateral', 'yaw', 'width', 'length', 'height'}
                   and p['reference'] in ('boundary', 'origin')
                   and all(number(p[k]) for k in p if k != 'reference') and abs(p['yaw']) <= math.pi
                   and all(0 < p[k] <= 30 for k in ('width', 'length', 'height')),
                   '相对基准、间距、尺寸或航向无效')
        elif action == 'remove':
            ensure(set(p) == {'object_id'} and identifier(p['object_id']), '请选择已生效的对象')
        else:
            ensure(not p, '不支持附加操作参数')
    return action


def current(body, live):
    """Only use fresh server-side identity. History controls never mutate a live run."""
    action, payload = body['action'], body['payload']
    run, packet = live.get('run') or {}, live.get('packet') or {}
    frame = packet.get('frame') or {}
    p2 = frame.get('p2') or {}
    context, product = p2.get('context') or {}, p2.get('product') or {}
    ensure(run.get('status') == 'recording' and body['run_id'] == run.get('run_id') ==
           context.get('task') and body['ego'] == context.get('ego'), '运行或主车已变化，请返回实况')
    ensure(stamp(packet.get('sample_ms')) and packet['sample_ms'] == frame.get('sim_ms')
           and 0 <= packet['sample_ms'] - body['at_ms'] <= 500, '查看帧过期，请返回实时')
    if action in REROUTE | FAULT:
        allow=product.get('operator_actions')
        ensure(isinstance(allow,list) and action in allow,'当前场景未开放此类人工处置')
        ensure((product.get('freeze') or {}).get('frozen') is False, '当前世界冻结或缺少有效回读')
    if action in REROUTE:
        r = product.get('reroute') or {}
        ensure(r.get('state') == 'pending' and r.get('source_ms') == packet['sample_ms']
               and all(r.get(k) == v for k, v in payload.items())
               and stamp(r.get('expires_ms')) and packet['sample_ms'] < r['expires_ms'],
               '本次改路候选已变化、已过期或未申请')
    if action in FAULT:
        f = product.get('fault') or {}
        ensure(f.get('level') == (3 if action == 'confirm' else 4) and f.get('source_ms') == packet['sample_ms']
               and f.get('id') == payload['fault_id'] and f.get('clearable') is True,
               '故障编号、等级或解除条件不符')
    world = product.get('freeze') or {}
    if action in WORLD:
        ensure(world.get('frozen') is (action != 'freeze') and
               world.get('revision') == payload.get('revision'), '整场冻结状态未确认或已变化')
        if action != 'freeze':
            ensure(packet['sample_ms'] == body['at_ms'], '世界时刻已变化，请重新核对')
        if action in EDITS:
            draft = world.get('draft')
            ensure(world.get('can_edit') is True and world.get('run_id') == body['run_id'] and
                   world.get('source_ms') == body['at_ms'] and world.get('epoch') == context.get('epoch')
                   and not product.get('operator_actions'), '当前工程未开放行人编辑')
            ensure((action == 'preview_pedestrian' and not draft) or
                   (action == 'undo_pedestrian' and draft and draft['preview_id'] == payload['preview_id']),
                   '已有待应用行人或预览已变化')
    elif action in {'pause', 'resume', 'cancel'} and world:
        ensure(world.get('frozen') is False, '当前全场冻结或正等待世界回读，请先恢复仿真')


def response(body, reply):
    ensure(isinstance(reply, dict) and reply.get('request_id') == body['request_id']
           and reply.get('action') == body['action'] and 'run_id' in reply, '操作回执错配，执行状态未知')
    if body['action'] not in {'start', 'rerun'} or reply.get('status') == 'rejected':
        ensure(reply['run_id'] == body['run_id'], '运行回执错配，执行状态未知')
    else:
        ensure(token(reply['run_id']), '新运行缺少运行号')
    ensure(reply.get('status') in {'accepted', 'rejected', 'pending', 'applied'}
           and isinstance(reply.get('reason'), str) and reply['reason'].strip()
           and stamp(reply.get('source_ms')), '回执缺少有效状态、原因或来源时间，执行状态未知')
    return reply


class Actions:
    """One-shot dispatch. Never re-issue a request on a transport error."""

    def __init__(self, catalog, enabled, live, views=None):
        self.catalog, self.live = catalog, live
        self.views = views
        self.supported = sorted(ACTIONS.intersection(getattr(catalog, 'actions', ()))) if (
            enabled and callable(getattr(catalog, 'command', None))) else []
        modes = getattr(catalog,'recording_modes',('locked',))
        self.recording_modes = [key for key in ('auto','locked','off') if key in modes]
        self.issued = set()
        self.checked = {}
        self.lock = threading.Lock()

    def call(self, body):
        action = request(body)
        ensure(action in self.supported, '只读复核或当前仿真适配器未开放此操作，未向车辆发出任何指令')
        with self.lock:
            ensure(body['request_id'] not in self.issued, '相同请求不重复派发，请核对原始回执')
            self.issued.add(body['request_id'])
            if action in START:
                mode = body['payload']['config'].get('recording', 'locked' if body['payload']['record'] else 'off')
                ensure(mode in self.recording_modes, '仿真适配器不支持本次录制策略')
                serialized = json.dumps(body['payload'], sort_keys=True, allow_nan=False)
                checked = self.checked.pop(body['ego'], None)
                ensure(not self.live().get('run'), '已有正在执行的仿真，不能重复启动')
                if action == 'start':
                    ensure(checked == serialized, '本次条件或主车已变化，请重新检查')
            elif action == 'rerun':
                rows = [entry for _,entry in self.catalog.rows(use_assessment=False)
                        if entry and entry.get('run_id') == body['run_id']]
                ensure(len(rows) == 1 and not self.live().get('run'), '请核对唯一基线，并先结束当前仿真')
                meta = rows[0].get('snapshot', {}).get('p2_product') or {}
                ensure(rows[0].get('status') == 'complete' and meta.get('complete') is True and
                       rows[0].get('ego') == meta.get('ego') == body['ego'],
                       '无完整基线，不能重跑')
            elif action in REROUTE | FAULT or (
                    self.views is not None and action in {'pause', 'resume', 'cancel', 'freeze'}):
                ensure(self.views is not None, '缺少本次工程实况画面')
                self.views.check(body, self.live())
            else:
                current(body, self.live())
            reply = response(body, self.catalog.command(body))
            if action == 'check' and reply['status'] == 'applied' and reply.get('ready') is True:
                self.checked[body['ego']] = serialized
            return reply
