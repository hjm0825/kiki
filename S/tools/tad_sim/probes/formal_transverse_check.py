"""Q19.3 横向位置扫描及 Q19.4 同余宽对照。只读已关闭、已锁定的单障实录。"""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
from types import SimpleNamespace

import yaml

from adapter.editable_world import ego_box, object_id
from first_trace import T100
from formal import BATCH, PLAN, approved, digest, require
from formal_archive import Catalog, ReadLedger
from formal_static_profile import ORIGIN, StopIntervals, matches, outcome, profile, trace
from probes.isolated import ROOT
from release_store import digest_file


def section(actual, shape):
    """车体朝向与道路平行。净距为零是接触，正余量也不代表存在合法可达的全程轨迹。"""
    half = actual['width_m'] / 2
    low, high = actual['center_m'] - half, actual['center_m'] + half
    left, right = shape['left'], shape['right']
    require(all(math.isfinite(v) and v > 0 for v in (half, left, right, actual['lane_m']))
            and abs(1.5 * actual['lane_m'] - high - actual['left_m']) < 1e-8
            and abs(low + .5 * actual['lane_m'] - actual['right_m']) < 1e-8, '单障横断面')
    return dict(low_m=low, high_m=high, left_spare_m=actual['left_m'] - (left + right),
                right_spare_m=actual['right_m'] - (left + right),
                both_fit=all(actual[k] > left + right for k in ('left_m', 'right_m')),
                centered_clearance_m=max(-right - high, low - left))


def motion(frames, shape, command, actual, times, token, epoch):
    """从首次可见到整车通过前或观测结束，记录实速变化和车身横向投影完全让开的一侧。"""
    cut = section(actual, shape)
    x, y = ORIGIN
    require(command['yaw'] == 0 and command['x'] == x + 50 and command['length'] == 2
            and abs(command['y'] - y - actual['center_m']) < 1e-8
            and abs(command['width'] - actual['width_m']) < 1e-8, '横断面与实物不符')
    first, last = times.get('visible'), times['last']
    require(type(last) is int and last >= 0 and last % 50 == 0, '末帧')
    for k in ('visible', 'forwarded', 'passed', 'deceleration', 'started', 'stopped', 'planner_stop'):
        t = times.get(k)
        require(t is None or type(t) is int and 0 <= t <= last and t % 50 == 0, '时刻越界或不在原始帧')
    stats = dict(intervals=[], switches=[], observed_steps=0)
    lateral = []
    changes = []
    yaw = []
    speed = []
    passed = times.get('passed')
    until = last + 50 if passed is None else passed

    def checked():
        prior = None
        for i, f in enumerate(frames):
            t, w = i * 50, f['world']
            require(t == f['sdk_ms'] == f['sim_ms'] == w['ms'] and w['token'] == token
                    and w['epoch'] == epoch and all(math.isfinite(f[k]) for k in
                    ('x', 'y', 'yaw', 'speed', 'acceleration')), '轨迹时钟、位姿或场次')
            offset = f['y'] - y
            if lateral:
                changes.append(abs(offset - lateral[-1]))
            lateral.append(offset)
            yaw.append(f['yaw'])
            if first is not None and t + 50 == first:
                stats['prior_speed_mps'] = abs(f['speed'])
            if first is not None and first <= t < until:
                speed.append((t, abs(f['speed'])))
                if abs(f['speed']) > .05 and f['acceleration'] < 0:
                    stats.setdefault('deceleration_ms', t)
                poly = ego_box(SimpleNamespace(x=f['x'], y=f['y'], yaw=f['yaw']), shape)
                lo, hi = min(b for _, b in poly), max(b for _, b in poly)
                side = ('左侧' if lo > command['y'] + command['width'] / 2 else
                        '右侧' if hi < command['y'] - command['width'] / 2 else None)
                visits = stats['intervals']
                if side and prior != side:
                    if visits and visits[-1]['side'] != side:
                        stats['switches'].append(dict(previous_ms=visits[-1]['last_ms'], ms=t,
                                                      s_m=f['x'] - x, to=side))
                    visits.append(dict(side=side, first_ms=t, first_s_m=f['x'] - x))
                if side:
                    visits[-1].update(last_ms=t, last_s_m=f['x'] - x)
                prior = side
            yield f
    path = trace(checked(), shape, command, actual['lane_m'])
    require(path['samples'] * 50 == last + 50 and all(
        path['marks'].get(k, {}).get('ms') == times.get(k) for k in ('cross_left', 'passed', 'returned')),
        '整车通过、越线、回归或总帧数不符')
    decel = times.get('deceleration')
    if decel is not None and decel >= until:
        decel = None
    require(stats.get('deceleration_ms') == decel, '接近阶段减速时刻')
    stats.update(min_y_m=min(lateral), max_y_m=max(lateral), lateral_variation_m=math.fsum(changes),
                 max_abs_yaw_rad=max(map(abs, yaw)), observed_steps=len(speed))
    if speed:
        peak = start = end = speed[0]
        for p in speed:
            if p[1] > peak[1]:
                peak = p
            if peak[1] - p[1] > start[1] - end[1]:
                start, end = peak, p
        stats.update(start_ms=speed[0][0], end_ms=speed[-1][0], visible_speed_mps=speed[0][1],
                     min_speed_mps=min(v for _, v in speed), largest_drop_mps=start[1] - end[1],
                     from_ms=start[0], to_ms=end[0])
    return cut, path, stats


def stop_phases(stops, times):
    """低速起点与满一秒确认分开，跨过首次观测的低速段不得整体归到观测后。"""
    visible, passed = times.get('visible'), times.get('passed')

    def phase(t):
        if passed is not None and t >= passed:
            return '整车通过后'
        if visible is None:
            return '无观测'
        return '观测前' if t < visible else '观测后'

    result = []
    previous = -1
    for stop in stops:
        a, b, c = (stop[k] for k in ('first_ms', 'confirmed_ms', 'last_ms'))
        resumed = stop.get('motion_resumed_ms')
        require(previous < a and b - a == 1000 and b <= c <= times['last'] and
                (resumed == c + 50 if c < times['last'] else resumed is None), '低速段与恢复时刻')
        result.append(dict(**stop, beginning=phase(a), confirmed=phase(b),
                           contains_visibility=visible is not None and a <= visible <= c,
                           resumed=phase(resumed) if resumed is not None else None))
        previous = resumed if resumed is not None else c
    return result


def observed_samples(run, command, times):
    """核对封存判定中的首次可见帧与前一帧。保留实际对象身份和回放时刻。"""
    first = times.get('visible')
    if first is None:
        return []
    ident = object_id(command)
    result = []
    for t in (first - 50, first):
        if t < 0:
            continue
        s = run.at(t, observed=True)
        require(s['status'] == 'ok' and not s['gaps'] and s['sample_ms'] == t, '观测关键帧')
        f = s['frame']
        obs = f['observation']
        ids = obs['capture']['ids']
        require(f['world']['token'] == run.run_id and f['sim_ms'] == f['sdk_ms'] == t
                and obs['capture']['ms'] == obs['sample_ms'] == obs['delivered_ms'] == t
                and ids == ([ident] if t == first else []), '首次可见时刻或对象身份')
        result.append(dict(ms=t, ids=ids))
    return result


def observation(run, row, result, shape):
    if result['platform'] != '通过' or not result.get('triggered'):
        return dict(behavior='无有效实测', reason=result.get('reason', ''))
    review, m = result['review'], run.manifest
    snap = m['snapshot']
    require(m['frame_count'] == result['frame_count'] and result['locked'] and result['audit'] == 'verified'
            and result['run_id'] == run.run_id and m['formal']['condition_sha256'] == digest(row)
            and review['frames']['last'] == result['last_ms'] == m['last_ms'], '实录身份或完成状态')
    actual = profile(row, snap, review['road'], shape)
    command = snap['barriers'][0]['command']
    stops = StopIntervals()

    def frames():
        for f in run.frames({'motion', 'world', 'control', 'decision'}):
            stops.observe(f)
            yield f
    cut, path, stats = motion(frames(), shape, command, actual, review['frames'], run.run_id, review['epoch'])
    stats['stops'] = stop_phases(stops.result(review), review['frames'])
    stats['visibility_samples'] = observed_samples(run, command, review['frames'])
    require(abs(abs(path['peak']['lateral_m']) - review['extrema']['lateral_offset_m']['value']) < 1e-8
            and path['samples'] == m['frame_count'], '轨迹峰值或帧数不符')
    behavior = outcome(path, result)
    return dict(behavior=behavior, actual=actual, section=cut, movement=stats, path=path,
                original_times=review['frames'], measurements={k:result['metrics'][k] for k in
                ('clearance', 'duration', 'jerk', 'accel', 'curvature_change', 'steer_jitter')})


def summary(records):
    originals = [r for r in records if r['kind'] == 'original']
    reps = [r['rep'] for r in originals]
    require(len(set(reps)) == len(reps) and set(reps) <= {1, 2, 3}, '原始重复号')
    measured = [r for r in originals if 'movement' in r and r['behavior'] != '无有效实测']
    shapes = Counter(r['behavior'] for r in measured)
    stable = None
    if len(measured) == 3 and len(shapes) == 1:
        behavior, = shapes
        if behavior in ('左侧车道内通过', '右侧车道内通过', '左侧借道回归', '右侧借道回归'):
            stable = behavior
    def span(key):
        values = [r['movement'][key] for r in measured if key in r['movement']]
        return [min(values), max(values)] if values else None
    return dict(originals=len(originals), measured=len(measured), behaviors=shapes,
                stable_pass=stable, drop_mps=span('largest_drop_mps'), variation_m=span('lateral_variation_m'),
                switched_slots=[r['slot'] for r in measured if r['movement']['switches']],
                extra=Counter(r['kind'] for r in records if r['kind'] != 'original'))


def transitions(groups):
    """只对相邻两档都有三次一致通行的实录报告变化区间。空档不能用补测跨接。"""
    lateral = sorted((g for g in groups if g['clause'] == 'Q19.3'), key=lambda g:g['center_m'])
    require([g['center_m'] for g in lateral] == [i / 10 for i in range(-5, 36)], '横向偏移梯度')
    changes = []
    for a, b in zip(lateral, lateral[1:]):
        u, v = a['summary']['stable_pass'], b['summary']['stable_pass']
        if u and v and u != v:
            changes.append(dict(from_m=a['center_m'], to_m=b['center_m'], before=u, after=v,
                                earlier=a['positions'], later=b['positions']))
    return dict(adjacent_changes=changes, measured_both_fit=[g['positions'] for g in lateral
                if g['actual_section'] and g['actual_section']['both_fit']],
                missing_triplets=[g['positions'] for g in lateral if g['summary']['measured'] != 3])


def check(closed):
    require(closed.parent == ROOT / 'runs' and closed.resolve(strict=True) == closed
            and (closed / 'before.json').read_bytes() == (closed / 'after.json').read_bytes(),
            '仅检查已关闭的采集实例')
    state = closed / 'S/runs/tad-sim'
    dbfile = state / 'batches.sqlite'
    before = digest_file(dbfile)
    rows, candidates, *_ = approved(state)
    selected = {digest(r):(i, r) for i, r in enumerate(rows) if matches(r)}
    require(Counter(r['clause'] for i, r in selected.values()) ==
            {'Q19.1':3, 'Q19.2':24, 'Q19.3':41, 'Q19.4':11} and set(selected) <= candidates,
            '横向位置和同余宽参照范围')
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    with ReadLedger(state).transaction() as db:
        require(not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(), '存在未决尝试')
        slots = db.execute('SELECT slot,cid,kind,rep,result FROM slots WHERE batch=? ORDER BY slot',
                           (BATCH,)).fetchall()
    book = Catalog(state, ROOT)
    records = defaultdict(list)
    for slot, cid, kind, rep, raw in slots:
        if cid not in selected or not raw:
            continue
        i, row = selected[cid]
        result = json.loads(raw)
        token = result['run_id']
        source = book.entries[token]
        require(result['executed'] and digest(result) == source['result'] and source['slot'] == slot
                and all(source['campaign'][k] == v for k, v in
                        dict(kind=kind, rep=rep, cid=cid, slot=slot, batch=BATCH).items())
                and (slot == 3 * i + rep if kind == 'original' else slot > 4026), '原始与附加位置身份')
        data = observation(book.recorded_run(token), row, result, shape)
        records[cid].append(dict(slot=slot, token=token, kind=kind, rep=rep, source=source,
                                 platform=result['platform'], algorithm=result['algorithm'], **data))
    groups = []
    for cid, (i, row) in selected.items():
        current = records[cid]
        observed = [v for v in current if 'actual' in v]
        require(all(r['actual'] == observed[0]['actual'] for r in observed), '同组实测几何变化')
        groups.append(dict(cid=cid, id=row['id'], clause=row['clause'], positions=[3 * i + j for j in (1, 2, 3)],
                           center_m=row['params']['obstacles'][0]['y_m'], planned_left_m=row['params']['left_m'],
                           actual_section=observed[0]['section'] if observed else None,
                           records=current, summary=summary(current)))
    require(before == digest_file(dbfile), '复核期间台账变化')
    return dict(batch=BATCH, plan=PLAN, source=closed.name, ledger=before, vehicle=digest_file(T100),
                groups=groups, comparison=transitions(groups),
                scope='车道内通行不等于绝对直行。两侧放得下车身不证明有合法全程轨迹。减速、横向总变差和完全让开的一侧仅为实测量，未另设通过门限。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('closed', type=Path)
    print(json.dumps(check(parser.parse_args().closed.resolve(strict=True)), ensure_ascii=False, allow_nan=False))
