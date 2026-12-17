"""城区横车脚本与临时静物对照。试验的平移动作仅限同一直线、相同朝向。"""
import json
import math
from pathlib import Path
import time
from xml.etree import ElementTree as ET

from adapter.adapter_core import convex_polygons_distance, oriented_box_corners
from barrier import OUT, IDENT, ROS_ID, private


def polygon(item):
    return oriented_box_corners(item['x'], item['y'], item['yaw'], item['length']/2, item['width']/2)


def contacts(actors):
    contacts = []
    for obj in actors:
        if obj['id'] != ROS_ID:
            continue
        for other in actors:
            if other['kind'] == 'vehicle' and not convex_polygons_distance(polygon(obj), polygon(other)):
                contacts.append(dict(vehicle=other['id'], static=obj['id'], vehicle_xy=[other['x'], other['y']],
                                     static_xy=[obj['x'], obj['y']]))
    return contacts


def act(actions, ms, live):
    cmd = actions.get(str(ms))
    if not cmd:
        return None
    prev = json.loads((OUT / 'ego' / str(ms-50)).read_bytes())
    if prev['ms'] != ms-50:
        raise RuntimeError('试验主车帧不连续')
    action = cmd['op']
    if action == 'remove':
        del live[IDENT]
        return action
    if action not in ('add', 'move') or (IDENT in live) != (action == 'move'):
        raise ValueError('不支持的试验指令或路障状态')
    swept = polygon(cmd['swept'])
    # 试验专用保守包络，后轴前后各取 1.8 m、左右各取 0.72 m。
    ego = oriented_box_corners(prev['x'], prev['y'], prev['yaw'], 1.8, .72)
    others = [polygon(ego_item) for ego_item in prev['actors'] if ego_item['id'] != ROS_ID]
    if any(not convex_polygons_distance(swept, poly) for poly in [ego, *others]):
        return 'rejected_overlap'
    live[IDENT] = cmd['object']
    return action


def commands(control):
    from native_scene import native_pose, grid_yaw
    traffic = control.state / 'desktop/userdata/data/scenario/scene/横车穿行_traffic.xml'
    route = ET.parse(traffic).find("routes/route[@id='1']")
    lon, lat = map(float, route.get('start').split(',')[:2])
    x, y = control.city.xy(lon, lat)
    yaw = grid_yaw(control.city, lon, lat, 4.8803)

    def center(distance):
        return (x + distance*math.cos(yaw), y + distance*math.sin(yaw))

    def place(op, distance, previous):
        u, v, h = native_pose(control.city, *center(distance), yaw)
        cx, cy = center((distance + previous)/2)
        return dict(op=op, object=dict(id=IDENT, x=u, y=v, heading=h, length=1., width=2.,
                                       height=1., type=-1),
                    swept=dict(x=cx, y=cy, yaw=yaw, length=1.+abs(distance-previous), width=2.))

    return {2000: place('add', 11, 11), 3000: place('move', 1, 11),
            5000: place('move', 7, 11), 12500: dict(op='remove')}


def probe(control, mode):
    from timing import archived
    private()
    (OUT / 'ego').mkdir()
    token = control.prepare({'scene_id': 2, 'record': True})['token']
    job = control.sessions[token]
    cfg = dict(token=token, actions=commands(control) if mode == 'mixed' else {})
    (OUT / 'barrier.json').write_text(json.dumps(cfg))
    job.manifest['snapshot']['probe_only'] = cfg
    Path(job.path).with_suffix('.t100.json').write_text(json.dumps(job.manifest, ensure_ascii=False))
    control.start(dict(token=token))
    try:
        deadline = time.monotonic() + 130
        while not job.completed.wait(.15):
            sample = (control.latest(job).get('packet') or {}).get('sample_ms', -1)
            if sample >= 14000 or time.monotonic() > deadline:
                break
    finally:
        control.stop(dict(token=token))
    if job.error:
        raise RuntimeError(job.error)
    frames = archived(control.runs / token)
    assert max(frames) >= 14000
    return dict(run_id=token, steps=len(frames), events=[(r['ms'], r['event']) for r in
                map(json.loads, (OUT / 'owner.jsonl').read_text().splitlines()) if r['event']],
                script_collision_frames=sum(bool(f['script_contacts']) for f in frames.values()),
                ego_collision=any(f['collision'] for f in frames.values()))
