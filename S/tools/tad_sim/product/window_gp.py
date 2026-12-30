"""GP overlays for an already verified, fixed-world P1/P2 observation.

P1 is an S-side raw topic observation, not a planning acknowledgement. A
delivery first becomes visible on the SDK frame that actually archived it.
P2 is the committed static route, conditional on the current GP receipt.
No point is synthesized, shifted, resampled or taken from LP.
"""
import base64
from hashlib import sha256
from itertools import groupby
import json
import math
import re
import struct
import zlib

import view_messages as wire


class Missing(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise Missing(reason)


def _number(x):
    return type(x) in (float, int) and math.isfinite(x)


def _tick(x):
    return _number(x) and x >= 0 and x % 50 == 0


def _same(a, b):
    # Wire identity is strict. Python's True == 1 cannot identify a route.
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def _points(points):
    _need(len(points) >= 2 and any(p != points[0] for p in points[1:]), '缺少可绘制的 GP 路线点')
    return [list(p) for p in points]


class Routes:
    """Index immutable deliveries once. Each sample refers to its own side only."""

    def __init__(self, run, bundle, p2):
        self.run_id = run.run_id
        self.bundle = bundle
        self.p2 = p2
        self.routes = []
        self.current = self.attempt = self.fault = None
        self.last_seq = 0
        self.reason = '当前任务尚未观测到 GP 消息'
        self.version = 'P2.0.0' if p2 else 'P1.0.0'
        try:
            m = run.manifest
            _need(m['binding']['planning']['identity']['version'] == self.version and
                  m['binding']['ego'] == 'Ego_001' and m['snapshot']['bundle_id'] == bundle and
                  re.fullmatch('[0-9a-f]{64}', bundle), 'GP 版本、主车或地图身份不符')
            if p2:
                path = run.path / 'route.json'
                _need(path.is_file() and not path.is_symlink(), 'P2 路线原件缺失或路径不安全')
                self._load(m, path.read_bytes())
        except Missing as exc:
            self.fault = str(exc)
        except (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError):
            self.fault = 'GP 身份或路线原件不完整'

    def _entry(self, **data):
        return dict(run_id=self.run_id, version=self.version, bundle=self.bundle, **data)

    def _load(self, manifest, raw):
        ctx = self.context = manifest['p2_context']
        self.case = manifest['snapshot']['p2_product']['case_id']
        _need(ctx['ego'] == 'Ego_001' and ctx['task'] == self.run_id and
              _same(ctx['route'], 1) and _same(ctx['map'], int(self.bundle[:13], 16)),
              'P2 初始 GP 上下文不符')
        document = json.loads(raw)
        req, rep = document['request'], document['reply']
        _need(rep['check']['ok'] is True and rep.get('route'), 'P2 未交付可用 GP 路线')
        route = rep['route']
        header, nav = route['header'], req['request']['header']
        _need(_same(rep['permission']['context'], ctx) and
              all(h['source'] == source and _same(h['context'], ctx) and h['instance'] == self.run_id and
                  _same(h['sequence'], 1) and _same(h['version'], 1) and _same(h['stamp_ms'], 0) and
                  type(h['expires_ms']) is int and h['expires_ms'] > 0 for h, source in
                  ((header, 'gp'), (nav, 'nav'))) and _same(rep['now_ms'], 0) and _same(req['now_ms'], 0),
              'P2 GP 请求、交付任务、版本或时刻不符')
        summary = self.summary = rep['summary']
        self.edges = route['edges']
        pts = route['samples']
        _need(isinstance(pts, list) and len(pts) >= 2 and
              all(_number(p['s']) and all(_number(p['pose'][k]) for k in ('x','y','yaw')) for p in pts) and
              pts[0]['s'] == 0 and all(a['s'] < b['s'] for a, b in zip(pts, pts[1:])) and
              _same(pts[-1]['pose'], route['goal']) and
              [k for k, _ in groupby(p['edge'] for p in pts)] == self.edges and
              _number(summary['distance_m']) and summary['distance_m'] == pts[-1]['s'] and
              isinstance(summary['digest'], str) and summary['digest'], 'P2 GP 几何、边序或摘要不符')
        self.template = self._entry(source='route.json', task=ctx['task'], sequence=header['sequence'],
                                    source_ms=header['stamp_ms'], expires_ms=header['expires_ms'],
                                    digest=summary['digest'], sha256=sha256(raw).hexdigest(),
                                    points=_points([(p['pose']['x'], p['pose']['y']) for p in pts]))

    def _p2(self, f):
        p, t = f['p2'], f['sim_ms']
        _need(p['case_id'] == self.case and p['map']['id'] == self.bundle and
              _same(p['context'], self.context) and _same(p['decision']['permission']['context'], self.context),
              'P2 当前任务、场景或地图与交付不符')
        gp, module = p['gp'], p['product']['gp']
        _need(gp['ok'] is True and _same(gp['route_rev'], self.context['route']) and
              gp['edges'] == self.edges and module['state'] == 'planned' and module['version'] == self.version
              and module['instance'] == self.run_id and _same(module['input'], self.context['route']) and
              _same(module['source_ms'], self.template['source_ms']) and _same(module['output'], self.summary),
              'P2 本帧 GP 回执与路线原件不符')
        _need(self.template['source_ms'] <= t < self.template['expires_ms'], 'P2 路线不在有效期内')
        if not self.routes:
            self.routes.append(dict(self.template, committed_ms=t))
        return 0

    def _p1(self, f):
        nav, out, status, t = f['navigation'], f['outputs'], f['wire_status'], f['sim_ms']
        task, start = nav['task'], out['attempt_sdk_ms']
        _need(isinstance(task, str) and re.fullmatch(re.escape(self.run_id)+r'/[1-9][0-9]*(?:-retry)?', task)
              and out['applied_task'] == task and _tick(start) and start <= t, 'P1 任务尚未下发或尝试身份不符')
        if self.attempt != (task, start):
            self.attempt, self.current = (task, start), None
            self.reason = '当前任务尚未观测到 GP 消息'
        _need(nav['active'] is True, 'P1 导航未激活')
        _need(wire.GP in status['watched'] and wire.GP not in status['unsupported'] and
              wire.GP in status['monitor_since_ms'], 'S 未持续监视 P1 GP 话题')
        since = status['monitor_since_ms'][wire.GP]
        _need(since is None or (_tick(since) and since <= t), 'P1 GP 监视时刻不符')
        rows = f.get('wire', {}).get(wire.GP, [])
        _need(isinstance(rows, list), 'P1 GP 观测记录格式不符')
        prior, ceiling = self.last_seq, status['last_sequence']
        _need(type(ceiling) is int and ceiling >= prior, 'P1 观测序号回退')
        self.last_seq = ceiling
        for row in rows:
            seq = row['sequence']
            _need(type(seq) is int and prior < seq <= ceiling, 'P1 GP 观测序号错位或重复')
            prior = seq
        if rows:
            # Only the final callback in this SDK block can be current. An
            # empty or unreadable update invalidates the previous route.
            row = rows[-1]
            obs = row['observed_sdk_ms']
            _need(row['type'] == 'nav_msgs/msg/Path' and row['source'] == 'S.monitor' and
                  row['clock'] == 'raw_only' and row['sdk_ms'] is None and row['ros_ns'] is None and
                  row['clock_origin_ms'] == out['clock_origin_ms'] == 1000 and _tick(obs) and
                  start <= obs <= t and t-obs <= 50 and (since is None or since <= obs),
                  'P1 GP 来源或旁路观测时钟不符')
            c = wire.CDR(row['cdr_zlib'])
            stamp, route = wire.route(c)
            c.finish()
            source = stamp - row['clock_origin_ms']
            _need(_tick(source) and start <= source <= obs, 'P1 GP 源时刻越界')
            _need(route['points'], 'P1 已发布空路线')
            self.routes.append(self._entry(source=wire.GP, task=task, attempt_ms=start, sequence=prior,
                               source_ms=source, observed_ms=obs, committed_ms=t,
                               sha256=sha256(base64.b64decode(row['cdr_zlib'], validate=True)).hexdigest(),
                               points=_points(route['points'])))
            self.current = len(self.routes)-1
        _need(self.current is not None, self.reason)
        current = self.routes[self.current]
        _need((since is None or since <= current['observed_ms']) and current['committed_ms'] <= t,
              'P1 监视中断，等待新 GP 观测')
        return self.current

    def sample(self, f):
        if self.fault:
            return dict(gp=None, gp_issue=self.fault)
        try:
            _need(_tick(f['sim_ms']) and f['sdk_ms'] == f['sim_ms'], 'GP 归档时钟不符')
            index = self._p2(f) if self.p2 else self._p1(f)
            return dict(gp=index, gp_issue=None)
        except Missing as exc:
            self.reason = str(exc)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError, OverflowError, struct.error, zlib.error):
            self.reason = 'P2 本帧 GP 回执不完整' if self.p2 else 'P1 GP 通道、CDR 或地图坐标缺证'
        self.current = None
        return dict(gp=None, gp_issue=self.reason)
