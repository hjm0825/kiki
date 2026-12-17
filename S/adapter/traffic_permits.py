"""S-side visits and transmission records. Only move_base decides whether to drive."""
import json

from .scene_events import crosses, inside, milliseconds

TOPIC = '/ui/traffic_state'
REPLY = TOPIC + '/reply'
ORIGIN_MS = 1000


def validate(cmd, elements):
    area = elements.get(cmd.get('target'))
    if not area or area['kind'] != 'traffic' or not area.get('enabled', True):
        raise ValueError('请选择已启用的 Traffic 区域')
    mode = cmd.get('mode', 'once')
    fields = {'op', 'target', 'mode', 'metadata', 'send_zone', 'replay_seq'}
    if mode not in ('once', 'none', 'periodic', 'count', 'reply'):
        raise ValueError('未知许可发送方式')
    if mode in ('periodic', 'count', 'reply'):
        fields.add('interval_ms')
        period = milliseconds(cmd.get('interval_ms'))
        if period < 50 or period % 50:
            raise ValueError('发送间隔须为 50 ms 的正整数倍')
    if mode == 'periodic':
        fields.add('duration_ms')
        if not milliseconds(cmd.get('duration_ms')):
            raise ValueError('周期发送须指定持续时间')
    if mode == 'count':
        fields.add('count')
        if type(cmd.get('count')) is not int or cmd['count'] < 1:
            raise ValueError('发送总次数须为正整数')
    zone = cmd.get('send_zone', area.get('zone'))
    if type(zone) is not int or not 0 <= zone < 2**31:
        raise ValueError('发送区域编号超出 P1 整数范围')
    if 'replay_seq' in cmd and (mode != 'once' or 'send_zone' in cmd or
                                type(cmd['replay_seq']) is not int or cmd['replay_seq'] < 1):
        raise ValueError('重播须指定已发送的原文序号，不能同时改号或重复发送')
    meta = cmd.get('metadata', {})
    if not isinstance(meta, dict) or meta.keys() - {
            'vehicle', 'request', 'visit', 'map_version', 'business_version', 'expires_ms'}:
        raise ValueError('许可附注字段无效')
    for key, value in meta.items():
        if key in ('visit', 'expires_ms'):
            milliseconds(value)
        elif not isinstance(value, str):
            raise ValueError('许可身份须为文本')
    if cmd.keys() - fields:
        raise ValueError('许可动作包含多余字段')


def wire(zone, ms):
    sec, rem = divmod(ms + ORIGIN_MS, 1000)
    return dict(header=dict(frame_id='map', stamp=dict(sec=sec, nanosec=rem * 1000000)),
                point=dict(x=float(zone), y=0., z=0.))


class Permits:
    def __init__(self, elements):
        self.rows = elements
        self.zones = {k: v for k, v in elements.items()
                      if v['kind'] == 'traffic' and v.get('enabled', True)}
        self.previous = None
        self.visits = {}
        self.sent = []
        self.by_wire = {}
        self.answered = set()
        self.last_reply = None

    def begin(self, ms, state, replies, publish):
        self.ms, self.publish = ms, publish
        xy = [state.x, state.y]
        for key, area in self.zones.items():
            visit = self.visits.get(key, dict(visit=0, inside=False))
            now = inside(xy, area['points'])
            if now and not visit['inside']:
                candidates = []
                for entry in area['entries']:
                    points = self.rows[entry]['points']
                    if self.previous is not None and any(crosses(self.previous, xy, a, b) or
                            crosses(xy, self.previous, a, b)
                            for a, b in zip(points, points[1:])):
                        candidates.append(entry)
                entry = candidates[0] if len(candidates) == 1 else None
                stop = area['entries'].get(entry)
                visit = dict(visit=visit['visit'] + 1, entered_ms=ms, entry=entry,
                             entry_candidates=candidates, configured_point=stop,
                             stop=stop if stop and self.rows[stop]['kind'] == 'stop' else None)
            elif not now and visit['inside']:
                visit = dict(visit, exited_ms=ms)
            self.visits[key] = dict(visit, zone=area['zone'], inside=now)
        self.previous = xy
        self.frame = dict(visits=dict(self.visits), sends=[], replies=[],
                          last_send=self.sent[-1] if self.sent else None, last_reply=self.last_reply)
        self.receive(replies, 'before')

    def receive(self, replies, phase):
        for item in replies:
            raw = item['raw']
            matches = self.by_wire.get(json.dumps(raw, sort_keys=True), [])
            seq = matches[0] if len(matches) == 1 else None
            record = dict(observed_ms=item['observed_ms'], monotonic_ns=item['monotonic_ns'],
                          frame_ms=self.ms, phase=phase, raw=raw, seq=seq, candidates=list(matches))
            if record['observed_ms'] not in (self.ms-50, self.ms):
                raise RuntimeError('许可回显采样时刻无效')
            if seq is not None:
                self.answered.add(self.sent[seq-1]['action'])
            self.frame['replies'].append(record)
            self.frame['last_reply'] = self.last_reply = record

    def tick(self, uid, cmd, action, stop, timeout):
        mode = cmd.get('mode', 'once')
        key = '/'.join(map(str, uid))
        t = self.ms
        if mode == 'none':
            action['sent_ms'] = None
            return dict(completed_ms=t)
        elapsed = t - action['sent_ms']
        if (stop or mode == 'reply' and key in self.answered or
                mode == 'periodic' and elapsed >= cmd['duration_ms']):
            return dict(completed_ms=t)
        if timeout and action.get('send_count'):
            return dict(error='许可发送超时，未确认完成')
        if elapsed % cmd.get('interval_ms', 50):
            return {}
        visit = self.visits[cmd['target']]
        raw = wire(cmd.get('send_zone', visit['zone']), t)
        if 'replay_seq' in cmd:
            if cmd['replay_seq'] > len(self.sent):
                action['sent_ms'] = None
                return dict(error='待重发的许可原文不存在')
            raw = self.sent[cmd['replay_seq']-1]['raw']
        self.publish(raw)
        seq = len(self.sent) + 1
        action['send_count'] = action.get('send_count', 0) + 1
        record = dict(seq=seq, action=key, target=cmd['target'], visit=visit,
                      sent_ms=t, raw=raw, metadata=cmd.get('metadata', {}),
                      replay_seq=cmd.get('replay_seq'), ordinal=action['send_count'])
        self.by_wire.setdefault(json.dumps(raw, sort_keys=True), []).append(seq)
        self.sent.append(record)
        self.frame['sends'].append(record)
        self.frame['last_send'] = record
        if mode == 'once' or mode == 'count' and action['send_count'] == cmd['count']:
            return dict(completed_ms=t)
        return {}
