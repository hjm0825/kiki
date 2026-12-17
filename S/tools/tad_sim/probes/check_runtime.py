"""复查两次试验的 SDK、ROS、运行日志与原始录制，区分证据来源。"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

from timing import archived
from world import rows


def read(out, mode):
    assert (out / 'before.json').read_bytes() == (out / 'after.json').read_bytes()
    result = json.loads((out / 'result.json').read_bytes())
    assert result['service_stopped']
    data = result[mode]
    run = out / 'S/runs/tad-sim/runs' / data['run_id']
    manifest = json.loads((run / 'manifest.json').read_bytes())
    sdk = json.loads((run / 'sdk-execution.json').read_bytes())
    frames = archived(run)
    assert list(frames) == list(range(0, sdk['steps'] * 50, 50))
    data.update(steps_total=sdk['steps'], scene=manifest['snapshot']['scene_digest'])
    return data, run, frames


def timing(out):
    data, run, frames = read(out, 'clock')
    raw = rows(out)
    assert [r['ms'] for r in raw] == list(frames)
    at = {r['ms']: r for r in raw}
    ms = data['pause_at']
    assert at[ms+50]['wall'] - at[ms]['wall'] >= data['frozen_wall'] >= 3
    assert data['steps'] == list(range(ms+50, ms+551, 50))
    assert all(frames[t]['control']['frame'] == t//50 + 1 for t in data['steps'])
    data['weather'] = [{k: r[k] for k in ('ms', 'weather', 'payload')}
                       for i, r in enumerate(raw) if r.get('weather') and
                       (not i or r['weather'] != raw[i-1].get('weather'))]
    assert [r['weather'] for r in data['weather']] == [[30000, 0, 0], [120, 1, .8]]
    data['after_pause'] = dict(first_tracker=frames[ms+50]['tracker_reason'],
                               first_reaccepted=next((t for t, f in frames.items()
                                                      if t > ms and f['control']['accepted']), None))
    return data


def controls(samples, frames):
    def key(m, seq):
        return m['scene_epoch'], m['task_id'], m[seq]

    cmds = {key(m, 'sequence'): m for _, k, m in samples if k == '/sim/control_cmd'}
    receipts = [m for _, k, m in samples if k == '/sim/applied_control']
    matches = []
    missed = []
    for m in receipts:
        n = m['applied_frame']
        t = (n - 1) * 50
        archived_cmd = frames[t]['control']
        assert archived_cmd['frame'] == n and archived_cmd['sequence'] == m['source_sequence']
        assert archived_cmd['accepted'] == m['accepted'] and archived_cmd['reason'] == m['reason']
        if not m['accepted']:
            continue
        cmd = cmds.get(key(m, 'source_sequence'))
        if cmd is None:
            missed.append(n)
            continue
        for field in ('throttle', 'brake', 'steer'):
            assert abs(m[field] - cmd[field]) < 1e-6 and abs(m[field] - archived_cmd[field]) < 1e-6
        matches.append(dict(ms=t, command=cmd, applied=m, speed=frames[t]['speed'],
                            next_speed=frames.get(t+50, {}).get('speed')))
    return dict(unique_requests=len(cmds), receipts=len(receipts), reasons=Counter(m['reason'] for m in receipts),
                matched=len(matches), missing_request_frames=missed,
                sample=next(m for m in matches if m['ms'] >= 6000 and m['command']['brake'] == 1))


def navigation(out):
    data, run, frames = read(out, 'navigation')
    planning = (run / 'native-planning.log').read_text(errors='replace')
    logs = (run / 'glog/LOCAL_DECISION.INFO').read_text(errors='replace').splitlines()
    inputs = [line for line in logs if '[输入快照]' in line and 'received_perception=1' in line]
    assert inputs and data['self_only']['p1_consumption'] is None
    data['callbacks'] = [next(line for line in planning.splitlines() if s in line)
                         for s in ('[uipause_cb] control is pause', '[uicontinue_cb] control is continue')]
    a, b = dict(data['events']).values()
    stop = next(t for t, f in frames.items() if a < t < b and f['speed'] == 0)
    assert frames[a]['speed'] > 0 and all(frames[t]['speed'] == 0 for t in range(int(stop), b, 50))
    data.update(first_zero_ms=int(stop), first_restart_ms=int(next(t for t, f in frames.items()
                if t > b and f['speed'] > 0)), crossing_ms=int(next(t for t, f in frames.items()
                if a < t < b and any(o['speed'] > 0 for o in f['objects']))))
    samples = list(map(json.loads, (out / 'observed.jsonl').read_text().splitlines()))
    decisions = [v for _, k, v in samples if k == 'LD']
    data['ld'] = dict(snapshots_received=len(inputs), example=inputs[-1], outputs=len(decisions),
                      valid_maps=sum(v[2] for v in decisions), full_grid=sum(bool(v[5]) for v in decisions),
                      highest_risk=Counter(v[6] for v in decisions))
    data['controls'] = controls(samples, frames)
    data['topics'] = json.loads((out / 'nav.json').read_bytes())['topics']
    data['parameters_sha256'] = hashlib.sha256((out / 'parameters.json').read_bytes()).hexdigest()
    return data


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('需要启用断言检查')
    print(json.dumps(dict(clock=timing(Path(sys.argv[1])), navigation=navigation(Path(sys.argv[2]))),
                     ensure_ascii=False, indent=2))
