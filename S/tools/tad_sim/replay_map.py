"""Map recorded ROS coordinates into the Tencent player's geographic frame."""
import json
import re
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from pyproj import Transformer
from native_scene import native_pose
from release_store import digest_file

RING_NAME = 't100_ring.xodr'
RING_BUNDLE = '84e8f2ac282387589c9a879e9ca715fed6c11f252477e46780ac7b2ba0807f7d'
CITY_NAME = 'sim_map_downtown_001.xodr'


class ReplayMap:
    def __init__(self, name, projection, origin):
        self.name = name
        self.to_geo = Transformer.from_crs(projection, 'EPSG:4326', always_xy=True)
        self.origin = origin

    def points(self, coords):
        if not coords:
            return []
        lon, lat = self.to_geo.transform([pt[0] - self.origin[0] for pt in coords],
                                         [pt[1] - self.origin[1] for pt in coords], errcheck=True)
        return list(zip(lon, lat))

    def wgs84(self, x, y):
        return self.to_geo.transform(x - self.origin[0], y - self.origin[1], errcheck=True)

    def frame(self, sample):
        frame = sample['frame']
        native = dict(map=self.name, ego=None, objects=[], trajectory=[],
                      actual_path=self.points(sample['actual_path']))
        if frame is None:
            return native
        native['ego'] = native_pose(self, frame['x'], frame['y'], frame['yaw'])
        native['trajectory'] = self.points(frame.get('trajectory') or [])
        for obj in frame.get('objects', []):
            lon, lat, yaw = native_pose(self, obj['x'], obj['y'], obj.get('yaw', 0))
            record=dict(obj, lon=lon, lat=lat, yaw_enu=yaw, native_model_id=obj.get('native_type'))
            if 'analytic_wall' in obj:
                from representative_s03_geometry import mesh
                parts=mesh(obj['analytic_wall'])
                coords=self.points([point for part in parts for point in part])
                if len(coords)!=4*len(parts):
                    raise ValueError('回放墙体分块不完整')
                record['wall_faces']=[coords[i:i+4] for i in range(0,len(coords),4)]
            native['objects'].append(record)
        return native


def archive_map(root, bundle_id):
    if not isinstance(bundle_id, str) or not re.fullmatch('[0-9a-f]{64}', bundle_id):
        raise ValueError('无效的历史地图编号')
    directory = root / 'maps/imports' / ('et3-' + bundle_id)
    manifest = json.loads((directory / 'map_manifest.json').read_bytes())
    road = directory / 'roads.xodr'
    if manifest['bundle_id'] != bundle_id or digest_file(road) != manifest['xodr_sha256']:
        raise ValueError('园区历史地图校验失败')
    header = ET.parse(road).find('header')
    crs = header.findtext('geoReference')
    # The archived generator writes ROS minus origin into the OpenDRIVE geometry.
    # Tencent v1 offsets those local points by west/south before applying the CRS.
    transform = manifest['transform']
    origin = (transform['origin_x'] - float(header.attrib['west']),
              transform['origin_y'] - float(header.attrib['south']))
    name = RING_NAME if bundle_id == RING_BUNDLE else 't100_' + bundle_id + '.xodr'
    return ReplayMap(name, crs, origin), road


def site_view(site):
    return ReplayMap(site.name, site.manifest['crs'], (site.bundle.origin_x, site.bundle.origin_y))


def install_replay_maps(root, state, sites=()):
    """Register archived maps with the map service used by the native player."""
    base = 'http://127.0.0.1:9000'
    with urlopen(base + '/hadmaplist', timeout=10) as response:
        names = {m['name'] for m in json.load(response)['data']}
    with tempfile.TemporaryDirectory(dir=state) as scratch:
        pending = []
        pairs = [archive_map(root, manifest.parent.name[4:]) for manifest in
                 sorted((root / 'maps/imports').glob('et3-*/map_manifest.json'))]
        pairs.extend((site_view(site), site.bundle.xodr_path) for site in sites)
        for view, original in pairs:
            if view.name in names:
                matches = [state / 'desktop/userdata' / owner / 'scenario/hadmap' / view.name
                           for owner in ('data', 'sys')]
                if any(p.is_file() and digest_file(p) == digest_file(original) for p in matches):
                    continue
                raise ValueError(f'历史地图 {view.name} 与原生地图目录中的文件不一致')
            (Path(scratch) / view.name).write_bytes(original.read_bytes())
            pending.append(dict(name=view.name, replaceFlag=False))
        if pending:
            payload = dict(type='files', dir=scratch, sources=pending)
            request = Request(base + '/hadmaps/upload', data=json.dumps(payload).encode(),
                              headers={'Content-Type': 'application/json'})
            with urlopen(request, timeout=60) as response:
                result = json.load(response)
            if result.get('code') != 0:
                raise ValueError(f'原生地图服务无法登记历史地图：{result}')
