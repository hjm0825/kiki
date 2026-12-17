"""从完成的两个隔离实例复查原生交通，并保存与 S 归档的时间差异。"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import xml.etree.ElementTree as ET

from timing import archived
from world import rows
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from native_scene import traffic_inputs


def rejection():
    scene = Path(__file__).resolve().parents[1] / 'desktop/scenes/横车穿行_traffic.xml'
    doc = ET.parse(scene)
    event = doc.find('scene_event/event')
    event.set('action', event.get('action').replace('type:velocity', 'type:remove'))
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'traffic.xml'
        doc.write(path, encoding='utf-8')
        try:
            traffic_inputs(SimpleNamespace(traffic_path=path, name='移除试验'))
        except ValueError as exc:
            assert 'remove' in str(exc)
            return str(exc)
        raise AssertionError('原有动作校验已改变，请复核')


def inspect(directory, mode):
    out = Path(directory)
    assert (out / 'before.json').read_bytes() == (out / 'after.json').read_bytes()
    result = json.loads((out / 'result.json').read_bytes())
    assert result['service_stopped']
    token = result[mode]['run_id']
    run = out / 'S/runs/tad-sim/runs' / token
    frames = archived(run)
    raw = rows(out)
    stamps = [r['ms'] for r in raw]
    assert stamps == list(frames) == list(range(0, stamps[-1]+1, 50))
    assert all(r['received'] and '1' in r['cars'] for r in raw)
    points = {r['ms']: r for r in raw}
    first = next(r['ms'] for r in raw if r['cars']['1'][3] > .01)
    first_move = next((r['ms'] for r in raw if r['cars']['1'][:2] != raw[0]['cars']['1'][:2]), None)
    first_s = next(t for t, frame in frames.items() if any(
        o['id'] == 1 and o['speed'] > .01 for o in frame['objects']))
    report = dict(run_id=token, frames=len(raw), end_ms=stamps[-1], first_speed=first,
                  first_position_change=first_move, sdk_first_speed=int(first_s),
                  scene=json.loads((run / 'manifest.json').read_bytes())['snapshot']['scene_digest'])
    if mode == 'script':
        start = next(r['ms'] for r in raw if '2' in r['cars'])
        assert all(r['cars']['2'][3] == 0 for r in raw if r['ms'] >= start)
        report.update(first_seen_2=start, trigger_2=50000, trigger_1=8000)
        times = (start-50, start, 8000, 8050, 8100, 11000)
    else:
        assert all('77' not in r['cars'] for r in raw)
        sent = [r for r in raw if r.get('sent')]
        assert [r['ms'] for r in sent] == list(range(9000, 9500, 50))
        log = (out / 'S/runs/tad-sim/native-profile/log/UNKNOWN.INFO').read_text(errors='replace')
        receipt = log.count('controlArray.vehicles_control_info_size() = 2,')
        assert receipt == len(sent)
        report.update(packets_with_two_ids=receipt, requested=sent[0]['sent'], removal_confirmed=False)
        times = (8000, 8100, 9000, 9050, 9100, 9500, 11000)
        if mode == 'static':
            objects = [r['static']['77'] for r in raw]
            assert [o[0] for o in objects] == stamps
            assert all(o[1:] == objects[0][1:] for o in objects)
            archived_id = (1 << 30) + 77
            seen = [t for t, f in frames.items() if any(
                o['id'] == archived_id and o['kind'] == 'static' for o in f['objects'])]
            assert seen == stamps[1:]
            report.update(static_id=77, configured_start_t=2, configured_end_t=7,
                          present_frames=len(objects), native_time_values=sorted({r['native_time'] for r in raw}),
                          static_t_lon_lat_heading_type_length_width_height={
                              t: points[t]['static']['77'] for t in (0, 2000, 7000, 9050, 11000)},
                          sdk_static_id=archived_id, sdk_seen_frames=len(seen), sdk_first_ms=int(seen[0]))
    report['cars_lon_lat_heading_speed'] = {t: points[t]['cars'] for t in times}
    return report


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('需要启用断言检查')
    print(json.dumps(dict(rejected_by_s=rejection(), script=inspect(sys.argv[1], 'script'),
                          manual=inspect(sys.argv[2], 'traffic'), static=inspect(sys.argv[3], 'static')),
                     indent=2, ensure_ascii=False))
