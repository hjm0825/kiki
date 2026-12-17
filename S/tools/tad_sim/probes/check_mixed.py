"""同一原生横车脚本有无 S 路障时，逐帧核查实际轨迹和独立碰撞结果。"""
import json
import math
from pathlib import Path
import sys

from barrier import ROOT, ROS_ID
from check_runtime import read

sys.path.insert(0, str(ROOT / 'tools/tad_sim'))
from history import RecordedRun


def inspect(out, mode):
    data, run, frames = read(out, mode)
    raw = list(map(json.loads, (out / 'owner.jsonl').read_text().splitlines()))
    replay = RecordedRun(run)
    assert [p['ms'] for p in raw] == list(frames)
    assert all(p['token'] == data['run_id'] for p in raw)
    assert all(not f['collision'] for f in frames.values())
    assert [p['event'] for p in raw if p['event']] == (
        ['add', 'rejected_overlap', 'move', 'remove'] if mode == 'mixed' else [])
    assert not frames[0]['objects']
    trace = {}
    for ms, f in frames.items():
        if not ms:
            continue
        car, = [o for o in f['objects'] if o['kind'] == 'vehicle']
        assert car['id'] == 1
        trace[ms] = (car['native_lon'], car['native_lat'], car['native_yaw'], car['speed'])
        prev = raw[int(ms//50)-1]
        assert prev['ms'] == f['static_owner_ms']
        static = [o for o in f['objects'] if o['kind'] == 'static']
        assert len(static) == len(prev['entities']) == int(mode == 'mixed' and 2050 <= ms < 12550)
        if static:
            obj, = static
            assert obj['id'] == ROS_ID and obj['native_lon'] == prev['entities'][0]['x']
        if f['script_contacts']:
            assert static and car['speed'] == 1.4
            contact, = f['script_contacts']
            assert (contact['vehicle'], contact['static']) == (1, ROS_ID)
            assert contact['vehicle_xy'] == [car['x'], car['y']]
    data['first_speed'] = int(next(t for t, pose in trace.items() if pose[3] > 0))
    assert not any(f['script_contacts'] for f in frames.values()) if mode == 'mixed_base' else True
    if mode == 'mixed':
        assert raw[40]['entities'] == raw[60]['entities'] and raw[40]['entities'] != raw[100]['entities']
        actions = [e for e in replay.events if e['object_id'] == ROS_ID]
        assert [e['sim_ms'] for e in actions] == [2050, 3050, 5050, 12550]
        contacts = [int(ms) for ms, f in frames.items() if f['script_contacts']]
        assert contacts == list(range(contacts[0], 12550, 50))
        data.update(first_contact=contacts[0], last_contact=contacts[-1], contacts=len(contacts),
                    commands=replay.manifest['snapshot']['probe_only']['actions'],
                    observations=[[e['sim_ms'], e['action']] for e in actions],
                    first_pair=frames[contacts[0]]['script_contacts'][0])
        for t in (2050, 3050, 5050, contacts[0], 12500, 12550):
            assert replay.at(t)['frame']['script_contacts'] == frames[t]['script_contacts']
            assert replay.at(t)['frame']['objects'] == frames[t]['objects']
    return data, trace


def compare(baseline, mixed):
    reference, a = inspect(baseline, 'mixed_base')
    case, b = inspect(mixed, 'mixed')
    assert reference['scene'] == case['scene']
    times = list(range(50, 14001, 50))
    delta = [max(abs(a[t][k] - b[t][k]) for t in times) for k in range(4)]
    assert all(math.isfinite(v) and v < 1e-9 for v in delta)
    return dict(reference=reference, mixed=case, compared=len(times), max_abs_delta_lon_lat_yaw_speed=delta)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('需要启用断言检查')
    print(json.dumps(compare(Path(sys.argv[1]), Path(sys.argv[2])), indent=2, ensure_ascii=False))
