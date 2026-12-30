"""Read the S03-12 observation at one presented tick. No scene or geometry reconstruction."""

from base64 import b64decode
from hashlib import sha256
import json
from math import isfinite
import re
import sqlite3
import struct
from types import SimpleNamespace
import zlib

STEP = 50
SOURCE = 'S.adapter.observation.Sensor'
FORMAT = 'grid-i8+xyz-f64le/zlib-1'
LOSS = 's03_wall_drop'
ERRORS = (ValueError, KeyError, IndexError, TypeError, AttributeError, ArithmeticError,
          OSError, RuntimeError, sqlite3.Error, zlib.error, struct.error)


def _check(condition):
    if not condition:
        raise ValueError('原件、来源、时刻或实收记录不符')


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                             allow_nan=False).encode()).hexdigest()


def _finite(*values):
    return all(type(v) in (int, float) and isfinite(v) for v in values)


def _metadata(run, name):
    path = run.path/name
    _check(path.is_file() and not path.is_symlink() and path.stat().st_size <= 65536)
    return json.loads(path.read_bytes())


def _decode(raw, grid, count):
    """Keep raster indices in S's row-major rear-axle plane. Never sample or interpolate."""
    size = grid['width'] * grid['height']
    cells = raw[:size]
    occupied, unknown = cells.count(100), cells.count(255)
    _check(occupied + unknown + cells.count(0) == size)
    spans = []
    for part in re.finditer(rb'\xff+|\x64+', cells):
        _check(len(spans) < 65536)
        spans.append([part.start(), part.end(), 100 if cells[part.start()] == 100 else -1])
    cloud = list(struct.iter_unpack('<ddd', memoryview(raw)[size:]))
    _check(len(cloud) == count and all(_finite(*p) for p in cloud))
    return dict(width=grid['width'], height=grid['height'], resolution=grid['resolution'],
                origin=[grid['origin_x'], grid['origin_y'], 0], spans=spans,
                occupied=occupied, unknown=unknown), cloud


def _original(case, context, t, sample, carrier, item):
    grid = case['sensor']['grid']
    w, h, n = grid['width'], grid['height'], item['xyz_count']
    _check(type(w) is type(h) is type(n) is int and 0 < w*h <= 1048576 and w > 0
           and 0 <= n <= 32768 and _finite(grid['resolution'], grid['origin_x'], grid['origin_y'])
           and grid['resolution'] > 0 and bool(n) == bool(sample.objects))
    expected = dict(source=SOURCE, format=FORMAT, token=context['task'], epoch=context['epoch'],
                    slot=case['slot'], case_sha256=case['case_sha256'], sensor_sha256=_digest(case['sensor']),
                    expected_ms=t, recorded_ms=carrier, sample_ms=t, due_ms=t, expires_ms=sample.expires,
                    target_id=case['program']['formal_obstacle']['commands']['wall_drop']['target_id'],
                    valid=True, sample_event=sample.event, pose=sample.pose, ids=[o['id'] for o in sample.objects],
                    grid=grid, grid_bytes=w*h, xyz_count=n)
    _check(_digest({k:v for k,v in item.items() if k not in ('raw_sha256','payload')}) == _digest(expected))
    size = w*h + 24*n
    payload = item['payload']
    _check(type(payload) is str and 0 < len(payload) <= 2*size+128)
    stream = zlib.decompressobj()
    raw = stream.decompress(b64decode(payload, validate=True), size+1)
    _check(len(raw) == size and stream.eof and not stream.unused_data and not stream.unconsumed_tail
           and sha256(raw).hexdigest() == item['raw_sha256'])
    raster, cloud = _decode(raw, grid, n)
    _check(sample.objects or not raster['occupied'])
    return dict(state='ok' if n else 'empty', source=SOURCE, frame='rear_axle',
                pose=sample.pose, sample_ms=t, expires_ms=sample.expires,
                grid=raster, cloud=cloud, raw_sha256=item['raw_sha256'])


def _frame(packet, case, context, t):
    f = packet['frame']
    _check(packet['status'] == 'ok' and not packet.get('gaps') and packet['sample_ms'] == t
           and f['sim_ms'] == t and f['p2']['case_id'] == case['case_id']
           and _digest(f['p2']['context']) == _digest(context))
    return f


def _sample(case, t, f):
    log = f['observation']
    pose, capture, objects = log['pose'], log['capture'], log['objects']
    expires = t + case['sensor']['ttl_ms']
    ids = [o['id'] for o in objects]
    _check(log['source'] == 'S' and log['state'] == ('observed' if objects else 'empty')
           and log['sample_ms'] == log['delivered_ms'] == capture['ms'] == capture['due_ms'] == t
           and type(log['expires_ms']) is int and log['expires_ms'] == capture['expires_ms'] == expires > t
           and _finite(pose['x'],pose['y'],pose['yaw']) and all(pose[k] == f[k] for k in ('x','y','yaw'))
           and type(objects) is list and len(objects) <= 2 and ids == capture['ids']
           and len(set(ids)) == len(ids) and all(type(key) is int for key in ids))
    # Only use the delivered capture and the identity of the requested intervention.
    event = log['sample_event']
    target = case['program']['formal_obstacle']['commands']['wall_drop']['target_id']
    _check(event in (None, LOSS) and capture['missed'] == ([target] if event else [])
           and (not event or target not in ids))
    return SimpleNamespace(ms=t, due=t, expires=expires, pose=pose, objects=objects, event=event)


def _read_sensor(run, case, context, f, t, sample):
    log = f['observation']
    records = log.get('s03_samples', [])
    carrier = t
    if run.status == 'complete':
        trigger = _metadata(run, 'trigger.json')
        start = trigger['trigger_ms']
        _check(all(trigger[k] == case[k] for k in ('slot','cid','case_sha256')))
        if start is None and not records:
            return dict(state='missing')
        _check(type(start) is int and start >= STEP and start % STEP == 0)
        end = start + STEP*case['condition']['params']['drop_frames']
        if not start-STEP <= t <= end:
            _check(not records and sample.event is None)
            return dict(state='missing')
        _check((sample.event == LOSS) == (start <= t < end))
        if t == start-STEP:
            # The original delivered at t was stored once in the trigger record.
            # Nothing from the later observation is returned, not even its event or IDs.
            _check(not records)
            carrier = start
            later = _frame(run.at(start), case, context, start)['observation']
            _check(later['sample_ms'] == later['delivered_ms'] == start and later['sample_event'] == LOSS)
            records = later.get('s03_samples', [])
        expected = [start-STEP,start] if carrier == start else [t]
    else:
        # A live view never reads a later tick, even if it has since been committed.
        if not records:
            return dict(state='missing')
        expected = [t-STEP,t] if log.get('override') and log['override']['effective_ms'] == t else [t]
        _check(sample.event == LOSS or log.get('recovered_delivery_ms') == t)
    if not records:
        return dict(state='missing')
    _check(type(records) is list and [row['expected_ms'] for row in records] == expected
           and all(row['recorded_ms'] == carrier for row in records))
    return _original(case, context, t, sample, carrier, records[expected.index(t)])


def _observed(f, context, t, sample):
    obs = f['p2']['input']['observations']
    header = dict(context=context, source='perception', instance=context['task'], sequence=t//STEP+1,
                  stamp_ms=t, expires_ms=t+100, version=1)
    _check(f['p2']['input']['now_ms'] == t and obs.get('complete') is True
           and _digest(obs['header']) == _digest(header) and type(obs['objects']) is list
           and len(obs['objects']) == len(sample.objects))
    for entry, source in zip(obs['objects'], sample.objects):
        _check(entry['id'] == str(source['id']) and entry['kind'] == source['kind'] == 'static'
               and entry['dynamic'] is False and entry['vx'] == entry['vy'] == source['speed'] == 0
               and _finite(*(source[k] for k in ('x','y','yaw','length','width')))
               and all(entry['pose'][k] == source[k] for k in ('x','y','yaw'))
               and entry['width'] == source['width'] > 0 and entry['length'] == source['length'] > 0)
    return obs


def _prediction(catalog, run, case, context, f, t, sample, obs):
    if not f.get('s03_prediction'):
        return dict(state='missing')
    from p2_product.cases import wall_array, wall_prediction, wall_proof
    freeze = getattr(catalog, 'bindings', {}).get(run.run_id, catalog).freeze
    wire = f['s03_prediction']
    dds = wire['format'] == wall_array.FORMAT
    _check(wall_prediction.enabled(case) and dds == wall_proof.required(freeze, case))
    if dds and run.status == 'complete':
        life = _metadata(run, 'sdk-execution.json')['wall_dds']
        _check(life['exit_code'] == 0 and life['binding'] == wire['binding']
               and life['stop']['binding_sha256'] == wire['proof']['binding_sha256'])
    # Validates each archived CDR sample against the visible contour, P2 input and LD receipt.
    ids = wall_prediction.audit_frame(case, context, t, f, sample, obs)
    channel = f['p2']['input']['scene']['static_centres']
    centres = [dict(id=row['id'], xyz=row['points'][0][1:], count=len(row['points']),
                    through_ms=row['points'][-1][0]) for row in channel['tracks']]
    return dict(state='ok' if centres else 'empty', frame='map', sample_ms=t,
                expires_ms=channel['header']['expires_ms'], ld=ids is not None,
                transport='DetectedObjectArray' if dds else 'PointStamped', centres=centres)


def attach(catalog, run, packet):
    """The main map and route are untouched. Fail individual layers closed on bad evidence."""
    m = run.manifest
    case = m.get('condition') or {}
    if not (case.get('category') == 'S03' and case.get('clause') == 'Q21.15'
            and case.get('source') == 'P2-Q28-R1' and case.get('layer') == '扩展'
            and case.get('condition', {}).get('cases') == ['S03-12'] and not case.get('supplement')):
        return
    result = dict(state='invalid', sensor=dict(state='invalid'), prediction=dict(state='invalid'),
                  objects='invalid')
    packet['layers']['perception'] = result
    try:
        context, meta, t = m['p2_context'], m['snapshot']['p2_product'], packet['sample_ms']
        _check(type(t) is int and t >= 0 and t % STEP == 0 and m['step_ms'] == case['step_ms'] == STEP
               and run.run_id == m['request_id'] == context['task']
               and context['epoch'] == (int(run.run_id[:13],16) or 1)
               and context['scene'] == int(case['case_sha256'][:13],16)
               and context['map'] == int(case['bundle_id'][:13],16)
               and meta['slot'] == case['slot'] and meta['case_id'] == case['case_id']
               and meta['ego'] == context['ego'] == 'Ego_001')
        f = _frame(packet, case, context, t)
        result.update(run_id=run.run_id, context=context, case_id=case['case_id'], sample_ms=t)
        log = f.get('observation') or {}
        if log.get('state') in ('interrupted','expired','pending') or not log:
            state = log.get('state', 'missing')
            result.update(state=state, sensor=dict(state=state), prediction=dict(state=state), objects=state)
            return
        sample = _sample(case, t, f)
        result.update(state='ok', loss=sample.event == LOSS, recovery=log.get('recovered_delivery_ms') == t)
    except ERRORS:
        return
    try:
        result['sensor'] = _read_sensor(run, case, context, f, t, sample)
    except ERRORS:
        pass
    try:
        obs = _observed(f, context, t, sample)
        result['objects'] = 'ok' if obs['objects'] else 'empty'
        result['prediction'] = _prediction(catalog, run, case, context, f, t, sample, obs)
    except ImportError:
        result['prediction'] = dict(state='unsupported')
    except ERRORS:
        pass
