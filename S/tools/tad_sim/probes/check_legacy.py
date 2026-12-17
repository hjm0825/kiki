"""只读复核三份固定旧档案。直接运行需要本机原始数据。"""
import hashlib
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
from editor_scenes import EditorScenes
from history import read_run

S = TOOLS.parents[1]
REFERENCE = S.parent / 'openspec/changes/design-p2-planning/review/stage-3/results.json'
ROOTS = {'b074981e': 'tad-sim', 'bba24769': 'tad-sim', '7ee56582': '节点三-20261216'}


def inspect(root, ref, case):
    run = read_run(root / 'runs', case['id'])
    for name, expected in case['sha256'].items():
        path = run.path / ('glog' if name.endswith('.log') else '') / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, path
    assert run.manifest['version'] == ref['planning'] and run.manifest['control'] == ref['control']
    assert run.manifest['snapshot']['scene_digest'] == case['scenario_digest']
    scene = EditorScenes(root / 'desktop/userdata', root / 'scene-snapshots').restore(case['scenario_digest'])
    dims = ET.parse(scene.scenario_path).find('planner/egolist/egoinfo/dimensions')
    assert (None if dims is None else dims.attrib) == case['xml_dimensions']
    if dims is not None:
        assert float(dims.get('length')) < .005 < ref['dimensions_m'][0]
    sdk = json.loads((run.path / 'sdk-execution.json').read_bytes())
    measurement, = sdk['native_reset']['vehicle_measurements']
    assert hashlib.sha256(bytes.fromhex(measurement['protobuf_hex'])).hexdigest() == ref['sdk_vehicle_sha256']

    with run.connect() as db:
        frames = [json.loads(raw) for raw, in db.execute('SELECT data FROM frames ORDER BY t')]
    assert len(frames) == case['sdk_frames']
    assert all(f['sim_ms'] == f['sdk_ms'] == i * 50 for i, f in enumerate(frames))
    available = sorted(set().union(*(f.keys() for f in frames)))
    moving = next((f['sim_ms'] for f in frames if any(abs(o['speed']) > .01 for o in f['objects'])), None)
    assert moving == case['first_actor_moving_ms']
    assert [e['sim_ms'] for e in run.events] == case['events_ms']
    if moving is not None:
        event, = run.events
        assert event['action'] == 'native_time_condition' and event['sim_ms'] == 8000 and moving == 8100
    report = dict(run_id=run.run_id, scene=scene.digest, frames=len(frames), fields=available,
                  xml_dimensions=case['xml_dimensions'], first_motion_ms=moving,
                  event_ms=case['events_ms'], status=run.status)
    if run.run_id.startswith('b074981e'):
        raw = frames[80]
        packet = run.at(4000)
        assert packet['sample_ms'] == 4000 and packet['status'] == 'ok'
        for f in (raw, packet['frame']):
            assert f['tracker_reason'] == 'cross-track error exceeds 0.5 m'
            assert f['speed'] == 0 and f['control']['brake'] == 1 and f['control']['accepted']
            assert f['control']['source_ms'] == 3950
        assert raw['plan_ms'] == 3900
        report['braking_ms'] = dict(raw_plan=raw['plan_ms'], control=raw['control']['source_ms'],
                                    sample=raw['sim_ms'], replay_plan=packet['plan_ms'],
                                    replay_plan_first_stored=next(f['sim_ms'] for f in frames
                                                                  if f['plan_ms'] == packet['plan_ms']))
    return report


def check():
    roots = {key: S / 'runs' / folder for key, folder in ROOTS.items()}

    def inventory():
        return sorted(str(p) for root in set(roots.values())
                      for name in ('runs', 'sessions', 'scene-snapshots') for p in (root / name).glob('*'))

    ref = json.loads(REFERENCE.read_bytes())
    assert [case['id'][:8] for case in ref['runs']] == list(roots)
    before = inventory()
    reports = [inspect(roots[case['id'][:8]], ref, case) for case in ref['runs']]
    assert inventory() == before
    return dict(runs=reports, inventory_unchanged=True)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('请勿关闭断言')
    print(json.dumps(check(), ensure_ascii=False, indent=2))
