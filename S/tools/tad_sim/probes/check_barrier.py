"""核对独立静物源、完整真值、实发感知、净距与只读回放。"""
from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path
import sys

from barrier import Hold, ROS_ID, ROOT
from timing import archived

sys.path.extend([str(ROOT), str(ROOT / 'tools/tad_sim')])
from adapter.adapter_core import convex_polygons_distance, oriented_box_corners
from history import RecordedRun
import yaml


def hold_cases():
    gate = Hold()
    for ms in range(0, 20051, 50):
        speed = -.06 if ms in (9950, 14000) else -.05
        assert gate.update(ms, 42, speed) == (ms == 20050)
    assert gate.low == 14050
    for x in (10, 45):
        idle = Hold()
        assert not any(idle.update(ms, x, 0.) for ms in range(0, 10000, 50))


def check(out, export=None):
    hold_cases()
    assert (out / 'before.json').read_bytes() == (out / 'after.json').read_bytes()
    result = json.loads((out / 'result.json').read_bytes())
    assert result['service_stopped']
    token = result['barrier']['run_id']
    run = RecordedRun(out / 'S/runs/tad-sim/runs' / token)
    frames = archived(run.path)
    records = [json.loads(s) for s in (out / 'owner.jsonl').read_text().splitlines()]
    states = {p['ms']: p for p in records}
    assert all(p['token'] == token for p in records)
    assert len(records) == len(states) == len(frames)
    assert list(states) == list(frames) == list(range(0, len(frames)*50, 50))
    events = [p for p in records if p['event']]
    assert [e['event'] for e in events] == ['add', 'remove']
    add, remove = events
    cfg = run.manifest['snapshot']['probe_only']
    assert add['ms'] == cfg['add_ms'] and cfg['token'] == token
    for p in records:
        expected = [cfg['object']] if add['ms'] <= p['ms'] < remove['ms'] else []
        assert p['entities'] == expected
    observed = defaultdict(dict)
    for line in (out / 'perception.jsonl').read_text().splitlines():
        ms, k, v = json.loads(line)
        assert k not in observed[ms]
        observed[ms][k] = v
    dims = yaml.safe_load((ROOT / 'vehicle/t100.yaml').read_text())['envelope_m']
    missing = []
    mismatches = []
    for t, f in frames.items():
        p = states.get(t-50)
        present = bool(p and p['entities'])
        assert f['static_owner_ms'] == (p['ms'] if p else None)
        assert len(f['objects']) == int(present)
        if present:
            o, = f['objects']
            assert o['id'] == ROS_ID and o['kind'] == 'static'
            assert math.dist((o['x'], o['y']), (50, 1.5)) < .001
            assert (o['length'], o['width']) == (2, 6)
            assert abs(f['yaw']) < .001 and abs(f['y']) < .1
            assert abs(f['clearance'] - max(0, 49 - f['x'] - dims['front'])) < .002
        else:
            assert f['clearance'] is None
        obs = observed[t]
        if len(obs) < 3:
            missing.append([int(t), sorted({'objects', 'cloud', 'grid'} - obs.keys())])
        # 使用存档中的实际局部轮廓，浮点平移可能使一条边略长于整倍采样间距。
        count = sum(math.ceil(math.dist(a, b)/.1) for poly in f['grid_polygons']
                    for a, b in zip(poly, poly[1:]+poly[:1]))
        assert (160 <= count <= 164) if present else count == 0
        if (obs.get('objects', None) is not None and obs['objects'] != ([[ROS_ID, 101]] if present else [])
                or 'cloud' in obs and obs['cloud'] != count
                or not present and obs.get('grid', 0)):
            mismatches.append(t)
    low = remove['low_ms']
    assert remove['ms'] == low + 6050
    assert frames[low-50]['speed'] > .05
    assert all(abs(frames[t]['speed']) <= .05 for t in range(low, low+6000+1, 50))
    assert [e['action'] for e in run.events] == ['add', 'remove']
    assert [e['sim_ms'] for e in run.events] == [p['ms']+50 for p in events]
    seen = remove['ms'] + 50
    keys = [add['ms'], add['ms']+50, low, low+1000, seen-50, seen, seen+50]
    passage = next((int(t) for t, f in frames.items() if f['x'] > 51+dims['rear']), None)
    assert passage and passage > seen and all(t < add['ms'] or t > passage for t, _ in missing)
    restart = next(int(t) for t, f in frames.items() if t > seen and f['speed'] > .05)
    assert restart < passage
    keys.extend([restart, passage])
    samples = []
    for ms in keys:
        replay = run.at(ms)
        f = frames[ms]
        assert replay['status'] == 'ok' and replay['sample_ms'] == ms
        for name in ('objects', 'clearance', 'collision', 'speed', 'x', 'static_owner_ms'):
            assert replay['frame'][name] == f[name]
        samples.append(dict(ms=ms, x=f['x'], speed=f['speed'], clearance=f['clearance'],
                            replay_ids=[o['id'] for o in f['objects']], ros=observed[ms]))
    # 同一占用位置的几何对照，区别于实车撞击试验。
    occupied = frames[seen-50]['objects'][0]
    crossing = min(frames.values(), key=lambda f: abs(f['x']-50))
    assert crossing['sim_ms'] > seen and crossing['clearance'] is None
    collision_distance = convex_polygons_distance(
        oriented_box_corners(crossing['x'] + (dims['front']-dims['rear'])/2,
                             crossing['y'] + (dims['left']-dims['right'])/2, 0,
                             (dims['front']+dims['rear'])/2, (dims['left']+dims['right'])/2),
        oriented_box_corners(occupied['x'], occupied['y'], occupied['yaw'],
                             occupied['length']/2, occupied['width']/2))
    assert collision_distance == 0
    assert observed[seen-50].get('grid', 0) > 0 and observed[seen] == dict(grid=0, cloud=0, objects=[])
    assert not mismatches and not any(f['collision'] for f in frames.values())
    if export:
        writer = csv.writer(export, lineterminator='\n')
        writer.writerow(['sdk_ms', 'owner_event', 'owner_count', 'consumed_owner_ms', 'world_count',
                         'rear_x_m', 'speed_mps', 'clearance_m', 'collision', 'ros_objects',
                         'cloud_points', 'occupied_cells', 'tracker'])
        for ms, f in frames.items():
            obs = observed[ms]
            writer.writerow([int(ms), states[ms]['event'], len(states[ms]['entities']),
                             f['static_owner_ms'], len(f['objects']), round(f['x'], 6), round(f['speed'], 6),
                             round(f['clearance'], 6) if f['clearance'] is not None else None,
                             int(f['collision']), len(obs['objects']) if 'objects' in obs else None,
                             obs.get('cloud'), obs.get('grid'), f.get('tracker_reason')])
    return dict(run_id=token, scene=run.manifest['snapshot']['scene_digest'], steps=len(frames),
                status=run.status, owner_events=events, hold_confirmed=low+1000,
                sdk_removed=seen, min_clearance=min(f['clearance'] for f in frames.values()
                                                   if f['clearance'] is not None),
                restart=restart, first_full_pass=passage, hypothetical_clearance_if_retained=collision_distance,
                cloud_counts=Counter(v['cloud'] for v in observed.values() if 'cloud' in v),
                first_occupied_grid=min(t for t, v in observed.items() if v.get('grid')),
                missing=missing, mismatches=mismatches, samples=samples)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('需要启用断言检查')
    if sys.argv[2:] == ['--csv']:
        check(Path(sys.argv[1]), sys.stdout)
    else:
        print(json.dumps(check(Path(sys.argv[1])), indent=2, ensure_ascii=False))
