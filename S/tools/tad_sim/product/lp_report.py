"""Read-only Q16.7 drilldown for one sealed P2 recording. Never write an assessment."""
from contextlib import ExitStack
import fcntl
import json
import math
import re
import threading
from types import SimpleNamespace

from .archive import FinalCatalog, identity
from .contract import ensure, number, stamp, token
from . import ledger

_STEP = 50
_BUSY = threading.Lock()


def _within(t, last):
    return stamp(t) and t <= last and t % _STEP == 0


def _gaps(frame, shape):
    """Use the same full T100 envelope and world objects as plant.World.step."""
    from adapter import editable_world
    from adapter.adapter_core import convex_polygons_distance
    from representative_s03_geometry import clearance

    body = editable_world.ego_box(SimpleNamespace(**{k: frame[k] for k in ('x','y','yaw')}), shape)
    gaps = {}
    for obj in frame['objects']:
        key = obj['id']
        ensure(stamp(key) and key not in gaps, '对象编号缺失或同帧重复')
        if 'analytic_wall' in obj:
            gap = clearance(obj['analytic_wall'], body)
        else:
            ensure(all(number(obj[k]) for k in ('x','y','yaw','length','width'))
                   and min(obj['length'], obj['width']) > 0, '对象轮廓缺证')
            gap = convex_polygons_distance(body, editable_world.box(obj))
        ensure(number(gap) and gap >= 0, '对象净距无有效值')
        gaps[key] = gap
    raw = frame['clearance']
    ensure((not gaps and raw is None) or (gaps and number(raw) and raw == min(gaps.values())),
           f"{frame['sim_ms']} ms 世界轮廓复算与实录净距不符")
    return gaps


def _lp(p, t):
    """TraceClock records only the LP stage. Keep absent calls and timeouts separate."""
    d = p.get('decision') or {}
    output = (d.get('product') or {}).get('lp')
    view = (p.get('product') or {}).get('lp')
    elapsed = (d.get('elapsed_us') or {}).get('lp')
    if not output and not view and elapsed is None:
        # Only an explicit non-planning phase can account for a missing LP cycle.
        why = (d.get('permission') or {}).get('reason')
        if (d.get('now_ms') == t and d.get('version') == 1 and d.get('trajectory') is None
                and why in ('waiting_for_control', 'pose_and_stop_confirmed')):
            return 'skipped', None
        return 'missing', None
    if not (output and d.get('now_ms') == t and d.get('version') == 1
            and output.get('source_ns') == t * 1_000_000 and type(output.get('status')) is int):
        return 'missing', None
    if output['status'] == 4:  # PlanStatus::Timeout, even when no usable trajectory exists.
        return 'timeout', None
    if not (view and view.get('source_ms') == t and view.get('version') == 'P2.0.0'
            and view.get('instance') == p['context']['task'] and number(elapsed) and elapsed > 0
            and number(view.get('elapsed_ms')) and view['elapsed_ms'] == elapsed / 1000.
            and output['status'] in (0,1,2,3)):
        return 'missing', None
    return 'measured', elapsed / 1000.


def _side(p, t):
    from p2_product.metrics import _accepted

    decision = p.get('decision') or {}
    trajectory = decision.get('trajectory') or {}
    header = trajectory.get('header') or {}
    permit = decision.get('permission') or {}
    if not (_accepted(p, t) and header.get('context') == p['context']
            and header.get('instance') == p['context']['task'] and header.get('source') == 'lp'
            and header.get('sequence') == t // _STEP + 1 and header.get('stamp_ms') == t
            and stamp(header.get('expires_ms')) and header['expires_ms'] > t
            and trajectory.get('grant') == permit.get('grant') and trajectory.get('behavior')):
        return None
    return dict(behavior=trajectory['behavior'], reason=trajectory.get('reason'),
                grant=trajectory['grant'], sequence=header['sequence'])


def _samples(run, shape, meta):
    """Reduce the stream once. Do not retain the full trajectory payload in memory."""
    start = run.manifest['p2_context']
    actors, rows = {}, []
    for frame in run.frames({'world', 'decision'}):
        t = frame['sim_ms']
        p, world = frame['p2'], frame['world']
        ctx = p['context']
        ensure(stamp(t) and t == frame['sdk_ms'] == world['ms'] == len(rows)*_STEP
               and p['case_id'] == meta['case_id'] and ctx['task'] == world['token'] == run.run_id
               and ctx['ego'] == meta['ego'] and ctx['epoch'] == world['epoch']
               and dict(start, route=ctx['route']) == ctx
               and (start == ctx or meta['variant'] == 'S08')
               and all(number(frame[k]) for k in ('x','y','yaw'))
               and isinstance(frame['objects'], list) and frame['objects'] == world['entities'],
               '实录时刻、车辆、场景或真值身份不连续')
        gaps = _gaps(frame, shape)
        for obj in frame['objects']:
            key = obj['id']
            desc = {k:obj.get(k) for k in ('id','kind','native_id','source','created_ms')}
            desc['geometry'] = (obj.get('analytic_wall') or {}).get('kind', 'box')
            ensure(actors.setdefault(key, desc) == desc, '同一编号的世界对象身份改变')
        d = p.get('decision') or {}
        station = ((d.get('product') or {}).get('ld') or {}).get('station')
        speed, rate = frame.get('speed'), frame.get('yaw_rate')
        rows.append(dict(ms=t, x=frame['x'], y=frame['y'], route=ctx['route'], station=station,
                         gaps=gaps, lp=_lp(p, t), side=_side(p, t),
                         lat=abs(speed*rate) if number(speed) and number(rate) else None))
    ensure(rows and len(rows) == run.manifest['frame_count'] and rows[-1]['ms'] == run.manifest['last_ms'],
           '实录帧数不足或末帧时刻不符')
    return rows, actors


def _timing(rows):
    from p2_product.metrics import _elapsed

    samples = [(r['lp'][1],r['ms']) for r in rows if r['lp'][0] == 'measured']
    stats = _elapsed(samples) if samples else {}
    result = {k:dict(value=v, ms=t) for k,(v,t) in stats.items() if k in ('p95','p99','max')}
    for state in ('skipped','missing','timeout'):
        result[state] = [r['ms'] for r in rows if r['lp'][0] == state]
    result['samples'] = len(samples)
    return result


def _span(rows, actors):
    objects = {}
    nearest = None
    n = 0
    for row in rows:
        t = row['ms']
        n += bool(row['gaps'])
        for key, gap in row['gaps'].items():
            item = objects.setdefault(key, dict(actors[key], first_ms=t, samples=0, value=gap, ms=t))
            item['samples'] += 1
            item['last_ms'] = t
            if gap < item['value']:
                item.update(value=gap, ms=t)
            if nearest is None or gap < nearest['value']:
                nearest = dict(value=gap, ms=t, ids=[key])
            elif nearest['ms'] == t and nearest['value'] == gap:
                nearest['ids'].append(key)
    peak = None
    if all(number(r['lat']) for r in rows):
        row = max(rows, key=lambda r:r['lat'])
        peak = dict(value=row['lat'], ms=row['ms'])
    return dict(first_ms=rows[0]['ms'], last_ms=rows[-1]['ms'], frames=len(rows),
                observed_frames=n, clearance=nearest, objects=list(objects.values()),
                lat_acc=peak, timing=_timing(rows))


def _maneuver(rows, actors, interval, category):
    begin, end = interval
    segment = rows[begin // _STEP: None if end is None else end // _STEP + 1]
    data = _span(segment, actors)
    data.update(returned_ms=end, distance=None, reference=None, detour=None, switches=None, changes=[])
    if end is None:
        return data
    first, last = segment[0], segment[-1]
    # Keep the evaluator's accumulation order, including the prefix before the maneuver.
    data['distance'] = last['arc'] - first['arc']
    if (all(number(r['station']) and r['route'] == first['route'] for r in segment)
            and last['station'] > first['station']):
        data.update(reference=last['station'] - first['station'], basis='同版路线 LD 进度')
    elif category in ('S01','S02') and last['x'] > first['x']:
        data.update(reference=last['x'] - first['x'], basis='冻结直道东向进度')
    if data['reference'] is not None:
        data['detour'] = data['distance'] - data['reference']
    previous = None
    for r in segment:
        side = r['side']
        if side is None:
            data.update(changes=[], missing_receipt_ms=r['ms'])
            return data
        if side['behavior'] not in ('avoid_left','avoid_right'):
            continue  # Return to center or a trial in scores[] never changes the chosen side.
        if previous is not None and previous != side['behavior']:
            data['changes'].append(dict(side, previous=previous, ms=r['ms'], x=r['x'], y=r['y']))
        previous = side['behavior']
    if previous is not None:
        data['switches'] = len(data['changes'])
    return data


def _events(rows, actors, intervals, category):
    """Only disjoint, explicitly evidenced windows. Never split by object ID or trial side."""
    arc = 0.
    for i, row in enumerate(rows):
        if i:
            prev = rows[i-1]
            arc += math.hypot(prev['x'] - row['x'], prev['y'] - row['y'])
        row['arc'] = arc
    events = []
    last = rows[-1]['ms']
    previous = -1
    for start, end in intervals:
        ensure(_within(start,last) and start > previous and
               (end is None or (_within(end,last) and start < end)), '绕行区间重叠或起止帧无效')
        events.append(_maneuver(rows, actors, (start,end), category))
        previous = last if end is None else end
    return events


def _observations(whole, marks):
    for obj in whole['objects']:
        key = str(obj['id'])
        first, last = obj['first_ms'], obj['last_ms']
        for name in ('first_observation_ms','first_response_ms','rear_passed_ms'):
            value = (marks.get(name) or {}).get(key)
            if value is not None:
                ensure(_within(value, whole['last_ms']), '障碍物事件引用了无效帧')
                obj[name] = value
        section = (marks.get('sections') or {}).get(key)
        if section is not None:
            a, b = section['first_ms'], section['last_ms']
            ensure(_within(a,last) and _within(b,last) and first <= a <= b, '过车断面超出障碍物记录区间')
            obj['section'] = section


def _check_metrics(metrics, whole, events):
    """Reject disagreements. A missing or non-applicable verdict stays missing or N/A."""
    for name in ('clearance','lat_acc'):
        measured, original = whole[name], metrics[name]
        if original.get('value') is not None:
            ensure(measured and number(original['value']) and measured['value'] == original['value']
                   and measured['ms'] == original['ms'] and stamp(original['ms'])
                   and original['samples'] == whole['observed_frames' if name == 'clearance' else 'frames'],
                   '整场复算与原指标、统计帧数或判定帧不符 · '+name)
    for name in ('switches','detour'):
        original = metrics[name]
        if original.get('value') is not None:
            ensure(len(events) == 1 and number(original['value']) and original['value'] == events[0][name]
                   and stamp(original['ms']) and original['ms'] == events[0]['returned_ms'],
                   '绕行复算与原指标或回归帧不符 · '+name)


def _analyse(run, item, shape):
    meta = run.manifest['snapshot']['p2_product']
    rows, actors = _samples(run, shape, meta)
    whole = _span(rows, actors)
    result = item['obligations']
    marks = result.get('events') or {}
    _observations(whole, marks)
    # The current assessment records a single obligation per position, including a
    # whole staggered S02 area. Its 'bypass_start' marker may denote an earlier LP plan.
    beginning, end = result.get('bypass_ms'), result.get('returned_ms')
    required = result.get('bypass')
    intervals = []
    if required is True and beginning is not None:
        intervals.append((beginning, end))
        status = '已回归' if end is not None else '未完成 · 缺回归帧'
    elif required is True:
        ensure(end is None, '绕行缺起点却有回归帧')
        status = '未完成 · 未记录实际驶出'
    elif required is False:
        status = '无绕行义务'
    else:
        status = '绕行义务缺证'
    events = _events(rows, actors, intervals, meta['variant'])
    _check_metrics(item['metrics'], whole, events)
    return dict(whole=whole, events=events, status=status)


def _read(catalog, ident):
    from p2_product.catalog import Catalog, RECORD_FILES, hash_file, secure, digest
    from p2_product.scenarios import S

    base = catalog.inner if isinstance(catalog, FinalCatalog) else catalog
    ensure(type(base) is Catalog and base.freeze.get('acceptance') is True
           and not getattr(catalog, 'diagnostics', False), '仅支持已封存的正式 P2 批次')
    root = base.state
    runs = (S/'runs').resolve(strict=True)
    ensure(root.parent == runs and re.fullmatch('p2-product-batch-[a-z0-9_]+',root.name)
           and base.freeze['gates']['scope'] == 'Q28-R1', '批次目录或冻结身份不符')
    with ExitStack() as stack:
        def hold(path, parent):
            lock = stack.enter_context(secure(path,parent).open('rb'))
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        hold(runs/'.p2-performance.lock', runs)
        hold(runs/'.p2-mvp.lock', runs)
        selected = root/'runs'/ident
        ensure(selected.resolve(strict=True) == selected, '录制目录被替换')
        for marker in (*root.glob('runs/*/.writer'), *root.glob('runs/.diagnostics-*')):
            hold(marker, root)
        files = [root/k for k in ('active.json','freeze.json','dispatch.jsonl','assessment.json','host.jsonl')]
        files += [selected/k for k in (*RECORD_FILES,'audit.json','permits.json')]
        before = tuple(identity(p) for p in files)
        ensure(json.loads(files[0].read_bytes())['token'] is None
               and hash_file(base.file) == base.header_hash, '批次尚未结束或冻结文件已改变')
        report_hash = hash_file(root/'assessment.json')
        selected_rows = [pair for pair in ledger.scoped_rows(catalog, report=True) if pair[0]['run_id'] == ident]
        ensure(len(selected_rows) == 1, '无唯一匹配的原始派发与评估')
        item, = ledger.assessment(selected_rows)
        ensure(item.get('complete') is True and item.get('engineering') is False
               and not any(item.get(k) for k in ('scope_issue','condition_issue','receipt_issue'))
               and item.get('evidence',{}).get('archive') and item.get('metrics')
               and 'obligations' in item and type(item.get('passed')) is bool,
               '缺少完整实录、原始评估或一致的录制条件，仅保留批次原判')
        run = catalog.get(ident)
        manifest = run.manifest
        meta = manifest['snapshot']['p2_product']
        shape = base.freeze['vehicle']
        ensure(run.status == 'complete' and base.verify(run)[0] and manifest['step_ms'] == _STEP
               and meta['version'] == 'P2.0.0' and meta['variant'] == manifest['condition']['category']
               and meta['controller_version'] == 'C1.0.0' and meta['ego'] == 'Ego_001'
               and manifest['p2_context']['vehicle'] == int(digest(shape)[:13],16)
               and all(number(shape[k]) and shape[k] > 0 for k in ('front','rear','left','right')),
               '录制、T100 车身或版本证据不符')
        result = _analyse(run, item, shape)
        catalog.get(ident)
        ensure(tuple(identity(p) for p in files) == before, '核对中原始证据改变，请重新加载批次')
        return dict(**result, **{k:item[k] for k in (*ledger.BINDINGS,'at_ms','verdict')},
                    ego=meta['ego'], build=meta['build'], control=meta['controller_version'],
                    envelope={k:shape[k] for k in ('front','rear','left','right')},
                    proof=dict(campaign=root.name, assessment=report_hash, freeze=base.header_hash,
                               rules=base.freeze['gates']['rules'], archive=item['evidence']['archive']))


def read_report(catalog, ident):
    ensure(token(ident) and getattr(catalog, 'freeze', {}).get('acceptance') is True,
           '请选择唯一、已封存的正式 P2 录制')
    ensure(_BUSY.acquire(blocking=False), '正在核验另一份局部规划记录，请稍后重试')
    try:
        return _read(catalog, ident)
    except BlockingIOError as exc:
        raise ValueError('采样或写入中，不开放局部规划复算') from exc
    except (OSError, AttributeError, KeyError, IndexError, ImportError, TypeError, ArithmeticError) as exc:
        raise ValueError('原始评估、录制或模块证据缺失，无法复核局部规划明细') from exc
    finally:
        _BUSY.release()
