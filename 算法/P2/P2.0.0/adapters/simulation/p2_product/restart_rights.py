"""Q22.15 road permissions and committed-route evidence, without a verdict.

The caller binds the acquisition manifest to the installed modules. No script
state, phase label, trigger time, planned maneuver or terminal score is read.
"""
from copy import deepcopy
import re

from .restart_bound import bound
from .scenarios import STEP, context, digest, header
from .traffic_window import _finite, _near, _require

_NS = 1_000_000
_TTL = 300_000
_BAD = (KeyError, IndexError, TypeError, ArithmeticError, AttributeError, ValueError)


def _same(a, b):
    # Reject JSON number/boolean substitution and unexpected fields.
    return digest(a) == digest(b)


def _case(case, ctx):
    _require(bound(case), 'Q22.15 原条件、借道或超车权限不符')
    p = case['condition']['params']
    build = ctx['composition']
    _require(type(build) is int and 0 < build < 2**52 and re.fullmatch('[a-f0-9]{32}', ctx['task'])
             and _same(ctx, context(ctx['task'], case, format(build, '013x'))),
             '任务、地图、场景、车型或路线版本不符')
    return p['overtake']


def _frame(case, ctx, frame, ms):
    data = frame['p2']
    packet = data['input']
    decision = data['decision']
    _require(type(ms) is int and 0 <= ms <= case['timeout_ms'] and ms % STEP == 0
             and all(type(v) is int and v == ms for v in
                     (frame['sim_ms'], packet['now_ms'], decision['now_ms'], frame['world']['ms']))
             and type(frame['task_start_ms']) is int and frame['task_start_ms'] == 0
             and data['case_id'] == case['case_id'] and _same(data['context'], ctx)
             and _same(decision['permission']['context'], ctx)
             and _same(frame['world']['epoch'], ctx['epoch']) and frame['world']['token'] == ctx['task']
             and _same(decision['version'], 1) and _same(packet['version'], 1) and packet['op'] == 'step',
             '输入或决策上下文、时刻或版本不符')
    if ms:
        _require(_same(decision['permission'], dict(context=ctx, grant=2, move=True, phase='running',
                                                   reason='route_activated')), '非当前运行授权')
    ego = packet['ego']
    _require(set(ego) == {'header','pose','speed','measured'} and ego['measured'] is True
             and _same(ego['header'], header(ctx, 'vehicle', ms, ms//STEP+1))
             and set(ego['pose']) == {'x','y','yaw'} and _near(ego['speed'], frame['speed'])
             and all(_near(ego['pose'][k], frame[k]) for k in ('x','y','yaw')),
             '主车后轴、速度或测量头不符')
    return data, packet, decision, decision['product']


def _observations(packet, frame, ctx, ms):
    obs = packet['observations']
    objects = obs['objects']
    _require(_same(obs, frame['sensor_input']) and obs['complete'] is True
             and set(obs) == {'header','complete','objects'}
             and _same(obs['header'], header(ctx, 'perception', ms, ms//STEP+1))
             and type(objects) is list and len(objects) <= 1, '感知包、目标数或时效不符')
    for obj in objects:
        pose = obj['pose']
        _require(set(obj) == {'id','kind','pose','length','width','vx','vy','dynamic'}
                 and obj['id'] == '3221225473' and obj['kind'] == 'vehicle' and obj['dynamic'] is True
                 and set(pose) == {'x','y','yaw'} and _finite(*pose.values(), obj['length'], obj['width'],
                                                              obj['vx'], obj['vy'])
                 and min(obj['length'], obj['width']) > 0, '目标有额外来源、身份或量测错误')
    return objects


def _scene(case, ctx, frame, ms, overtake, objects, scene):
    requested = dict(source='Q28-R1/condition.params', condition_sha256=case['cid'],
                     case_sha256=case['case_sha256'], map_sha256=case['map_sha256'],
                     map=ctx['map'], scene=ctx['scene'], task=ctx['task'], borrow=True,
                     overtake=overtake, left_opposing=False, occupy_opposite=False)
    expected = dict(lane_left=1.5, lane_right=1.5, zones=[], signals=[], dock=[], dock_edges=[],
                    tracks=[dict(id=o['id'], kind='vehicle', occluded=False) for o in objects],
                    departures=[], input_events=['execution_speed_limit:pilot_follow:1.5'],
                    permit_inbox=[], overtake=overtake, forbid_avoid=False, allow_opposing=False,
                    speed_limit=1.5, left_opposing=False, road_policy=requested)
    native = (frame.get('weather') or {}).get('native') or {}
    if native.get('quality') == 'valid':
        stamp = native['received_ms'] - (frame['sdk_ms'] - ms)
        _require(type(native['received_ms']) is type(frame['sdk_ms']) is int and 0 <= stamp <= ms
                 and ms-stamp < 100, '天气时间戳错误或过期')
        values = native.get('values') or {}
        fields = {out: values[key] for key,out in (('rain_mmh','rain_mm_h'),('visibility_m','visibility_m'))
                  if values.get(key) is not None}
        if fields:
            _require(_finite(*fields.values()), '天气实收值无效')
            expected['weather'] = dict(header=header(ctx, 'environment', stamp, stamp//STEP+1),
                                       origin=native.get('topic') or 'TAD Sim', modeled=False,
                                       **{k:float(v) for k,v in fields.items()})
    _require(_same(scene, expected) and _same(frame['world']['permits'],
             dict(visits={}, sends=[], replies=[], last_send=None, last_reply=None)),
             '道路、借道、超车、对向、外部许可或额外输入不符')


def _previous(packet, frame, ctx, ms, raw):
    keys = {'version','op','now_ms','ego','observations','events','receipt','scene','stationary_ms'}
    if ms:
        keys.add('controller_instance')
        instance = packet['controller_instance']
        _require(re.fullmatch(ctx['task']+'/[1-9][0-9]*/[1-9][0-9]*', instance)
                 and raw['composition']['controller_instance'] == instance, '控制实例不符')
    _require(set(packet) == keys and packet['events'] == []
             and _same(packet['receipt'], frame['execution_receipt']), '有额外输入或前拍回执不一致')
    r = packet['receipt']
    clock = packet['stationary_ms']
    if not ms:
        _require(r is clock is None, '首拍已有前拍控制或停车时长')
        return
    _require(type(clock) is int and 0 <= clock < ms and clock % STEP == 0 and type(r['stopped']) is bool
             and _same(r, dict(header=header(ctx, 'c1', ms-STEP, ms//STEP), grant=1 if ms == STEP else 2,
                               accepted=True, stopped=r['stopped'], at_goal=False)),
             '前拍控制回执或停车时钟不符')


def _module(row, ctx, status, stamp, source, value, reason='', duration=None):
    expected = dict(state=status, instance=ctx['task'], version='P2.0.0',
                    source_ms=stamp, reason=reason, output=value)
    if source is not None:
        expected['input'] = source
    if duration is not None:
        _require(_finite(duration) and duration >= 0, '模块耗时无效')
        expected['elapsed_ms'] = duration/1000.
    _require(_same(row, expected), '模块投影与原回执不符')


def _pair(feed, ctx, source, stamp, ttl, code, cause, ref):
    rows = [x for x in feed['tracks'] if x['source'] == source]
    _require(len(rows) == 2 and {x['track'] for x in rows} == {'business','health'},
             source+' 业务或健康反馈缺失或重复')
    # Map and GP stay at the original commit. Control is a previous-tick receipt.
    business = dict(source=source, instance=ctx['task'], sequence=stamp//STEP+1,
                    source_ns=stamp*_NS, deadline_ns=(stamp+ttl)*_NS, track='business',
                    code=code, cause=cause, reference=ref, usable=True,
                    latency_ns=STEP*_NS if source == 'c1' else 0)
    for row in rows:
        expected = business if row['track'] == 'business' else dict(business, track='health', code='response')
        _require(_same(row, expected), source+' 实收双轨版本、时效或引用不符')
    return business


def _rights(case, ctx, frame, ms):
    overtake = _case(case, ctx)
    data, packet, d, raw = _frame(case, ctx, frame, ms)
    _previous(packet, frame, ctx, ms, raw)
    objects = _observations(packet, frame, ctx, ms)
    _scene(case, ctx, frame, ms, overtake, objects, packet['scene'])
    _require(d['event_results'] == d['pauses'] == raw['constraints'] == raw['events'] == []
             and raw['operation'] == 'not_requested' and _same(raw['commit'], 1)
             and not {'actor_drive','static_centres','reroute','takeover','operation_reply'} & raw.keys()
             and 'route' not in d and 'reroute' not in d, '有绕行、额外规则、事件或其他来源')
    feed = raw['feedback']
    _require(_same(feed['context'], ctx) and feed['evaluated'] is bool(ms)
             and _same((feed['map'],feed['scene']), (ctx['map'],ctx['scene']))
             and (not ms or all(feed[k]['ok'] is True for k in ('business','health','evidence'))),
             '部署反馈缺失、上下文或状态不符')
    if not ms:
        _require('ld' not in raw and 'lp' not in raw and 'constraints' not in d
                 and not {'ld','lp'} & data['product'].keys() and d['trajectory'] is None
                 and not any(x['source'] in ('ld','lp','c1') for x in feed['tracks'])
                 and _same(d['permission'], dict(context=ctx, grant=1, phase='preparing',
                                                move=False, reason='waiting_for_control')),
                 '首拍不得回填 LD、LP、轨迹或放行')
        return None
    seq = ms//STEP + 1
    ld, lp = raw['ld'], raw['lp']
    limit = d['constraints']
    station = min(180., max(0., frame['x']-160.))
    _require(type(ld['route_index']) is int and 0 <= ld['route_index'] < 900
             and _near(ld['station'], station) and _near(lp['station'], station)
             and _same(ld, dict(valid=True, state=0, station=ld['station'], route_index=ld['route_index'],
                         source_ns=ms*_NS, deadline_ns=(ms+100)*_NS, reason='clear', overtake=overtake,
                         avoid=True, reverse=False, left=True, right=False, speed_limit=1.5, headway_s=1.5,
                         margin_m=.1, stop=False, events=[], visits=[], dock=[]))
             and _same((lp['source_ns'], lp['expires_ns'], lp['observation_sequence']),
                       (ld['source_ns'], ld['deadline_ns'], seq)), 'LD 实收权限、限制、位置或 LP 时效不符')
    delivered = [{k:v for k,v in o.items() if k!='kind'} for o in objects]
    _require(_same(limit, dict(header=header(ctx, 'ld', ms, seq), stop=False, reason='clear',
                               speed_limit=1.5, objects=delivered)), 'LD 动态对象、限速、约束或回执头不符')
    _module(data['product']['ld'], ctx, 'evaluated', ms, seq, ld, 'clear',
            d.get('elapsed_us', {}).get('ld'))
    _pair(feed, ctx, 'ld', ms, 100, str(ld['state']), ld['reason'], str(seq))
    actual = {k:ld[k] for k in ('left','right','overtake','avoid')}
    return dict(source_ms=ld['source_ns']//_NS, source_ns=ld['source_ns'], deadline_ns=ld['deadline_ns'],
                borrow_left=ld['left'], borrow_right=ld['right'], overtake=ld['overtake'], avoid=ld['avoid'],
                reverse=ld['reverse'], speed_limit=ld['speed_limit'], headway_s=ld['headway_s'],
                margin_m=ld['margin_m'], requested=deepcopy(packet['scene']['road_policy']), actual=actual,
                op='overtake_permission' if ld['overtake'] else 'borrowing_permission')


def rights(case, ctx, frame, ms):
    """Return the LD reading or None for the empty startup tick, never an authorization."""
    try:
        return _rights(case, ctx, frame, ms)
    except _BAD as exc:
        raise ValueError(f'Q22.15 {ms} ms 权限证据错误 {exc}') from exc


def _path(reply, ctx):
    from .follow_route import segments
    route, summary = reply['route'], reply['summary']
    _require(_same(reply['check'], dict(ok=True, reason='')) and _same(reply['now_ms'], 0)
             and _same(reply['version'], 1) and _same(reply['permission'],
                     dict(context=ctx, grant=1, move=False, phase='preparing', reason='waiting_for_control'))
             and _same(route['header'], header(ctx, 'gp', 0, 1, _TTL))
             and set(route) == {'edges','samples','header','goal'}
             and route['edges'] == ['pilot_follow'] and len(route['samples']) == 901
             and _same(route['goal'], dict(x=340., y=400., yaw=0.)), 'GP 实收、时效、端点或边不符')
    # The native fingerprint also covers fields not exported as samples.
    # Match its references and validate the exported geometry independently.
    _require(re.fullmatch('[0-9a-f]{32}', summary['digest']) and _same(summary,
             dict(cost=180., digest=summary['digest'], distance_m=180., duration_s=120.,
                  method=0, policy=0, request_id='gp/1', segments=1)), 'GP 摘要、请求或路径代价不符')
    for i, point in enumerate(route['samples']):
        pose = point['pose']
        _require(set(point) == {'edge','left','right','speed_limit','borrow_left','borrow_right','pose','s'}
                 and set(pose) == {'x','y','yaw'} and point['edge'] == 'pilot_follow'
                 and point['borrow_left'] is True and point['borrow_right'] is False
                 and point['left'] == 4.5 and point['right'] == point['speed_limit'] == 1.5
                 and _near(point['s'], .2*i) and _near(pose['x'], 160.+point['s'])
                 and _near(pose['y'], 400.) and _near(pose['yaw'], 0.), f'GP 第 {i} 点位置、权限或限速不符')
    return segments(route)


def _tracks(raw, ctx, summary, ms, packet, previous):
    feed = raw['feedback']
    _require(_same(feed['context'], ctx) and feed['route_digest'] == summary['digest']
             and _same((feed['map'],feed['scene'],feed['notification']), (ctx['map'],ctx['scene'],1))
             and feed['evaluated'] is bool(ms) and len(feed['tracks']) == (10 if ms else 4),
             '反馈场景、路线、双轨或发布状态错误')
    pairs = [_pair(feed, ctx, 'map', 0, _TTL, 'installed', 'map_active', f"{ctx['map']}/{ctx['scene']}"),
             _pair(feed, ctx, 'gp', 0, _TTL, 'committed', summary['request_id'], summary['digest'])]
    if not ms:
        _require('ld' not in raw and 'lp' not in raw and _same(feed['grant'],0)
                 and _same(feed['business'],dict(ok=False, reason='ld_business'))
                 and _same(feed['health'],dict(ok=False, reason='ld_health'))
                 and _same(feed['evidence'],dict(ok=False, reason='no_publication')),
                 '首拍已有决策或发布')
    else:
        ld, lp, prior = raw['ld'], raw['lp'], packet['receipt']
        _require(all(_same(feed[k], dict(ok=True, reason='')) for k in ('business','health','evidence'))
                 and _same(feed['grant'], prior['grant'])
                 and type(lp['status']) is type(lp['state']) is int
                 and _same(lp['observation_sequence'],ms//STEP+1), '业务、健康、授权引用或证据无效')
        ref = str(ms//STEP+1)
        pairs += [_pair(feed, ctx, 'ld', ms, 100, str(ld['state']), ld['reason'], ref),
                  _pair(feed, ctx, 'lp', ms, 100, f"{lp['status']}/{lp['state']}", lp['reason'], ref),
                  _pair(feed, ctx, 'c1', ms-STEP, 100, 'stopped' if prior['stopped'] else 'accepted',
                        '', str(prior['grant']))]
    # Execution::observe emits exactly one acknowledged event per change in
    # (code, cause). A new sequence or reference alone is not a new event.
    expected = []
    for row in pairs:
        source = row['source']
        state = row['code'], row['cause']
        if previous.get(source) != state:
            previous[source] = state
            expected.append(dict(row, track='event', acknowledged=True, attempts=1, duplicate=False,
                                 disposition='observed', event=f"{source}/{ctx['route']}/{row['sequence']}"))
    _require(_same(feed['events'], expected), '业务变化事件、来源、时刻或确认不符')


def verify_route(case, reply, frames, ctx):
    """Check deployed GP evidence for a contiguous window from startup. No endpoint test."""
    from .deployment import installed_identity
    from .follow_route import project
    ms = 0
    try:
        _case(case, ctx)
        path = _path(reply, ctx)
        summary = reply['summary']
        installation = installed_identity(reply['deployment'])
        process = ctx['task']+'/[1-9][0-9]*/[1-9][0-9]*'
        _require(re.fullmatch(process, installation['planner_instance']), '规划实例不属于本次任务')
        previous, controller = {}, None
        gp = dict(**reply['check'], edges=reply['route']['edges'], route_rev=ctx['route'],
                  elapsed_us=reply['elapsed_us'])
        _require(len(frames) >= 2, '缺少首拍或启动后的 GP 反馈')
        for i, frame in enumerate(frames):
            ms = i*STEP
            data, packet, decision, raw = _frame(case, ctx, frame, ms)
            _previous(packet, frame, ctx, ms, raw)
            if ms == STEP:
                controller = packet['controller_instance']
                _require(controller.split('/')[1] != installation['planner_instance'].split('/')[1],
                         '规划与控制进程未隔离')
            view = data['product']
            _require(ms < _TTL and _same(data['gp'], gp) and _same(raw['commit'], 1)
                     and _same(view['installation'], installation)
                     and raw['composition']['planner_instance'] == installation['planner_instance']
                     and raw['composition']['controller_instance'] == packet.get('controller_instance') == controller
                     and 'route' not in decision and 'reroute' not in decision,
                     'GP 过期、实装实例变化、另行提交或原实收不符')
            _module(view['gp'], ctx, 'planned', 0, ctx['route'], summary,
                    duration=reply['elapsed_us']['gp'])
            _module(view['map'], ctx, 'loaded', 0, None, dict(map=ctx['map'], scene=ctx['scene']),
                    duration=reply['elapsed_us']['map'])
            _tracks(raw, ctx, summary, ms, packet, previous)
            if ms:
                index, station, _ = project(path, frame)
                ld, lp = raw['ld'], raw['lp']
                _require(_same(ld['route_index'], index) and _near(ld['station'], station)
                         and _near(lp['station'], station)
                         and _same((ld['source_ns'],lp['source_ns'],ld['deadline_ns'],lp['expires_ns']),
                                   (ms*_NS,ms*_NS,(ms+100)*_NS,(ms+100)*_NS)),
                         'LD、LP 路线投影或实收时刻不符')
    except _BAD as exc:
        raise ValueError(f'Q22.15 {ms} ms 路线证据错误 {exc}') from exc
