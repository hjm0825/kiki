"""Read only committed observations. Keep same-time records separate from causal links."""

from .contract import ensure, number, stamp, token
from .conditions import status

LANES = ('perception', 'navigation', 'gp', 'ld', 'lp', 'control')


def module_at(record, tick):
    return (isinstance(record, dict) and stamp(record.get('source_ms')) and
            record['source_ms'] <= tick and isinstance(record.get('state'), str) and bool(record['state']))


def visible_values(p, tick):
    if not isinstance(p, dict):
        return {}
    values = {}
    for name in ('gp', 'ld', 'lp', 'control'):
        module = p.get(name)
        if module_at(module, tick) and number(module.get('elapsed_ms')) and module['elapsed_ms'] >= 0:
            values[('c' if name == 'control' else name)+'_ms'] = module['elapsed_ms']
    return values


def sample(row, p):
    """Only overlay data supplied by this version, keeping the original S motion channels."""
    if not isinstance(p, dict):
        return row
    tick = row['t']
    for i, key in enumerate(LANES, start=1):
        if key in p:
            record = p[key]
            row['states'][i] = record['state'] if module_at(record, tick) else None
    events = p.get('events')
    if isinstance(events, list):
        for event in events:
            if module_at(event, tick) and event['source_ms'] == tick:
                row['marks'].append(dict(name=event['state'], at_ms=tick, params=event,
                                         object_id=event.get('object_id'), event_id=event.get('id')))
        if row['marks']:
            row['states'][0] = ' · '.join(m['name'] for m in row['marks'])
    for key in ('gp', 'ld', 'lp', 'control'):
        if key in p:
            row['values'].pop(('c' if key == 'control' else key)+'_ms', None)
    row['values'].update(visible_values(p, tick))
    if module_at(p.get('ld'),tick):
        maximum = (p['ld'].get('output') or {}).get('speed_limit')
        if number(maximum) and maximum >= 0:
            row['values']['maximum'] = maximum
    return row


def operator_mark(raw, ident):
    """Caption only an actual recorded response. Keep the wire payload intact."""
    if raw.get('action') != 'operator_reply':
        return raw
    body = raw.get('params')
    actions = {'pause':'暂停导航', 'resume':'恢复导航', 'cancel':'取消任务'}
    states = {'accepted':'已受理', 'applied':'已执行', 'rejected':'已拒绝'}
    t = raw.get('sim_ms')
    if (not isinstance(body, dict) or body.get('run_id') != ident or not token(ident) or
            not token(body.get('request_id')) or not ((type(t) in (float,int)) and number(t) and stamp(int(t)) and int(t)==t) or not stamp(body.get('source_ms')) or
            body['source_ms'] != t or not isinstance(body.get('action'),str) or body['action'] not in actions or
            not isinstance(body.get('status'),str) or body['status'] not in states or
            not isinstance(body.get('reason'),str) or not body['reason'].strip()):
        return dict(raw, action='操作回执 · 身份或时间待核')
    return dict(raw, action=actions[body['action']]+' · '+states[body['status']]+' · '+body['request_id'][:8])


class Collected:
    """Capture product channels while the native analysis reader walks one bounded page."""
    def __init__(self, run, trace=None):
        self.run, self.frames = run, {}
        self.trace = trace

    @property
    def events(self):
        return [operator_mark(event, self.run.run_id) for event in self.run.events]

    def __getattr__(self, attr):
        return getattr(self.run, attr)

    def _sample(self, db, t, ref, channels):
        frame, gaps = self.run._sample(db, t, ref, channels)
        if not frame:
            return frame, gaps
        raw = frame.get('p2') or {}
        context = raw.get('context') or {}
        metadata = self.run.manifest['snapshot']['p2_product']
        if (context.get('task') != self.run.run_id or frame.get('sim_ms') != t or
                raw.get('case_id') != metadata.get('case_id') or
                metadata.get('ego') and metadata['ego'] != context.get('ego')):
            return None, dict(gaps, product='身份或时刻不符')
        if self.trace is not None:
            if not gaps:
                self.trace.observe(frame)
            return frame, gaps
        supplied = raw.get('product')
        if supplied:
            supplied = dict(supplied)
            for key in LANES:
                record = supplied.get(key)
                version = metadata.get('controller_version' if key == 'control' else 'version')
                if record and (not isinstance(record,dict) or record.get('instance') != self.run.run_id
                               or not version or record.get('version') != version):
                    supplied[key] = None
        self.frames[t] = supplied
        return frame, gaps


class IndexScan(Collected):
    """Decode a sealed SDK stream once. Retain only the fields _measure consumes."""

    def __init__(self, run):
        from .trace import Trace
        super().__init__(run, Trace(run.run_id, run.manifest['snapshot']['p2_product'].get('slot')))
        self.reducing = False
        self.motion = {}
        self.step = run.manifest['step_ms']
        ensure(run.status == 'complete' and self.step == 50, '全程索引需要完整的 50 ms 录制')

    @property
    def events(self):
        items = super().events
        ensure(not any('missing' in item for item in items), '场景事件有缺失')
        return items

    def _sample(self, db, t, ref, channels):
        if self.reducing:
            ensure(channels == {'motion', 'plan'} and (t,ref) in self.motion, '摘要与原始索引不一致')
            return self.motion.pop((t,ref)), {}
        f, gaps = super()._sample(db,t,ref,channels)
        ensure(f and not gaps and t == len(self.motion)*self.step, '整条时间线有缺帧或来源不一致')
        keys=('sim_ms','speed','x','y','collision','arrived','plan_status','plan_valid',
              'plan_ms','target_speed','plan_speed')
        # history._valid_plan only tests trajectory presence. Do not retain point arrays.
        row={k:f[k] for k in keys if k in f}
        row['trajectory']=bool(f.get('trajectory'))
        self.motion[t,ref]=row
        return f, gaps


def indexed(run):
    """Use the same marker logic and S deceleration calibration as uncached review."""
    from history import _measure
    reader = IndexScan(run)
    listing = run.listing()
    data = marker_rows(reader)
    count = len(reader.motion)
    ensure(count > 0 and count == listing['frame_count'] == run.manifest['frame_count']
           and listing['first_ms'] == 0 and listing['last_ms'] == (count-1)*reader.step,
           '索引帧数或起止位置不一致')
    reader.reducing = True
    summary = _measure(reader)
    condition = run.manifest.get('condition') or {}
    profile = condition.get('speed_exercise')
    if profile is not None:
        from p2_product.speed_exercise import exercise
        summary['speed_profile'] = exercise(condition)['profile']
    ensure(not reader.motion, '存在未经摘要核验的时间线帧')
    data['frames'] = count
    return summary, data


def markers(run):
    from .trace import Trace
    trace = Trace(run.run_id, run.manifest['snapshot']['p2_product'].get('slot'))
    return marker_rows(Collected(run,trace))


def marker_rows(reader):
    from runtime_diagnostics import replay_markers
    result = replay_markers(reader)
    result.extend(dict(sim_ms=entry['ms'],name=entry['label']) for entry in reader.trace.rows
                  if entry['kind'] != 'operator')
    return dict(markers=sorted(result,key=lambda r:r['sim_ms']), run_id=reader.run_id, trace=reader.trace.rows)


def analysis(run, start, end):
    from runtime_diagnostics import analysis_page
    from .motion_page import MotionPage
    observed = MotionPage(run)
    page = analysis_page(observed, start, end)
    page['run_id'] = run.run_id
    for row in page['rows']:
        product = observed.frames.get(row['t'])
        sample(row, product)
        # The scene may have multiple events at one timestamp. Only show a
        # common source if every mark has an explicit identical timestamp.
        at = [m.get('at_ms') for m in row['marks']]
        scene = row['t'] if at and all(type(t) in (float,int) and t==row['t'] for t in at) else None
        row['sources'] = [scene]
        for name in LANES:
            record = (product or {}).get(name)
            row['sources'].append(record['source_ms'] if module_at(record, row['t']) else None)
        observed.annotate(row, page['step'])
    return page


def compare(base, child, query):
    from comparison import review, transitions
    a, b = base.manifest['snapshot']['p2_product'], child.manifest['snapshot']['p2_product']
    ensure(base.status == child.status == 'complete' and base.run_id != child.run_id and
           child.manifest.get('baseline_id') == base.run_id, '需要真实关联且已完成的闭环回放')
    ensure(not status(a) and not status(b), '原始条件缺证或变化，不能联动对比')
    ensure(a.get('layer') == b.get('layer') != '新增' and
           not any(r.manifest.get('condition',{}).get('supplement') for r in (base,child)),
           '原始分层不同或含新增专项，不能按原始位置联动对比')
    ensure(a.get('controller_version') == b.get('controller_version') == 'C1.0.0',
           '控制器与冻结条件不一致，不能联动对比')
    for key in ('condition_hash', 'case_id', 'repeat', 'controller_version', 'ego'):
        ensure(a.get(key) and a[key] == b.get(key), '条件不符或缺证，不能联动对比 · ' + key)
    ensure(base.manifest['snapshot'].get('bundle_id') and
           base.manifest['snapshot']['bundle_id'] == child.manifest['snapshot'].get('bundle_id') and
           base.manifest['step_ms'] == child.manifest['step_ms'] == 50, '录制地图或共同步长不符')
    if 'start' not in query:
        return review(base, child, query)
    sides = [Collected(base), Collected(child)]
    result = review(*sides, query)
    for row in result['rows']:
        for side, reader in zip(row['sides'], sides, strict=True):
            sample(side, reader.frames.get(side['t']))
        x, y = (a['values'] for a in row['sides'])
        row['delta'] = {}
        if all(side['status'] == 'ok' and not side.get('gaps') for side in row['sides']):
            row['delta'] = {k:round(y[k]-x[k],10) for k in x.keys() & y.keys() if number(x[k]) and number(y[k])}
    if result['rows']:
        result['rows'][0]['transitions'] = transitions(result['rows'])
    return result
