"""Build the T100 directed navigation graph from Tencent's bundled downtown OpenDRIVE."""
import argparse
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import tempfile
from xml.etree import ElementTree as ET

from pyproj import Transformer


GENERATOR = 'downtown-rht-v1'
WIDTH_POLICY = 'min_connected_lane_width_for_0.1m_connector'
# Maximum lateral chord error in the planning graph.
CHORD_ERROR_M = 0.035
# This is a rejection threshold for *explicit* links, never a search radius for new ones.
MAX_LINK_GAP_M = 0.5
NORMAL_EDGE = dict(direct=108, chassistype=20, linetype='normal', maxspeed=1.5,
                   minspeed=0, maxtheta=1, mintheta=-1, selftheta=0.5, slowdis=2,
                   followdis=0.4, obsvalue=200, obstype=0, plantype=0, controltype=0,
                   leftlanenum=0, rightlanenum=0, runtype=0, xytolerance=0.2, thtolerance=0.2)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


@dataclass(frozen=True)
class Bundle:
    identity: str
    effective_path: Path
    xodr_path: Path
    map_sha256: str
    xodr_sha256: str
    origin_x: float
    origin_y: float


def reference_points(road):
    """Sample local x/y and road-reference yaw. Straight lines need only their ends."""
    points = []
    for geom in road.findall('planView/geometry'):
        x, y, h, length = (float(geom.get(k)) for k in ('x', 'y', 'hdg', 'length'))
        if geom.find('line') is not None:
            points.extend([(x, y, h), (x + length*math.cos(h), y + length*math.sin(h), h)])
            continue
        poly = geom.find('paramPoly3')
        if poly is None or poly.get('pRange') != 'normalized':
            raise ValueError(f"道路 {road.get('id')} 包含未适配的 OpenDRIVE 几何")
        au, bu, cu, du, av, bv, cv, dv = (float(poly.get(k + axis)) for axis in 'UV' for k in 'abcd')
        n = max(4, math.ceil(length / 0.4))
        for i in range(n + 1):
            p = i / n
            u, v = au + p*(bu + p*(cu + p*du)), av + p*(bv + p*(cv + p*dv))
            dh = math.atan2(bv + p*(2*cv + 3*p*dv), bu + p*(2*cu + 3*p*du))
            points.append((x + math.cos(h)*u - math.sin(h)*v, y + math.sin(h)*u + math.cos(h)*v, h + dh))
    if len(points) < 2:
        raise ValueError(f"道路 {road.get('id')} 缺少几何")
    return points


def constant(records, station_key):
    if len(records) != 1 or any(float(records[0].get(k)) != 0 for k in ('b', 'c', 'd', station_key)):
        raise ValueError('城区转换器需要一个从原点起始的恒定宽度或偏移记录')
    return float(records[0].get('a'))


@dataclass
class Lane:
    road: str
    number: str
    junction: str
    points: list
    width: float
    speed: float
    previous: str
    following: str

    @property
    def key(self):
        return f'{self.junction}/{self.road}/{self.number}'


def read_lanes(road):
    sections = road.findall('lanes/laneSection')
    if len(sections) != 1 or sections[0].find('left/lane') is not None or float(sections[0].get('s')) != 0:
        raise ValueError('此转换器支持腾讯城区地图的单分段右侧通行车道')
    refs = reference_points(road)
    offsets = road.findall('lanes/laneOffset')
    lateral = constant(offsets, 's') if offsets else 0.0
    result = {}
    for elem in sorted(sections[0].findall('right/lane'), key=lambda l: abs(int(l.get('id')))):
        width = constant(elem.findall('width'), 'sOffset')
        delta = lateral - width/2
        lateral -= width
        if elem.get('type') != 'driving':
            continue
        if width <= 0:
            raise ValueError(f"道路 {road.get('id')} 包含非正车道宽度")
        coords = [(x - math.sin(h)*delta, y + math.cos(h)*delta) for x, y, h in refs]
        speed = elem.find('speed')
        speed_limit = float(speed.get('max')) if speed is not None else NORMAL_EDGE['maxspeed']
        link = {e.tag: e.get('id') for e in elem.findall('link/*')}
        lane = Lane(road.get('id'), elem.get('id'), road.get('junction'), coords, width,
                    min(speed_limit, NORMAL_EDGE['maxspeed']), link.get('predecessor'), link.get('successor'))
        result[lane.number] = lane
    return result


def point_to_chord(point, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    squared = dx*dx + dy*dy
    if squared == 0:
        return math.dist(point, a)
    t = min(1, max(0, ((point[0]-a[0])*dx + (point[1]-a[1])*dy)/squared))
    return math.hypot(point[0]-a[0]-t*dx, point[1]-a[1]-t*dy)


def simplify(points):
    """Keep curvature without treating intermediate LineString points as graph nodes implicitly."""
    keep = {0, len(points)-1}
    pending = [(0, len(points)-1)]
    while pending:
        lo, hi = pending.pop()
        if hi-lo < 2:
            continue
        err, index = max((point_to_chord(points[i], points[lo], points[hi]), i) for i in range(lo+1, hi))
        if err > CHORD_ERROR_M:
            keep.add(index)
            pending.extend([(lo, index), (index, hi)])
    return [points[i] for i in sorted(keep)]


class Graph:
    def __init__(self):
        self.nodes = {}
        self.edges = []

    def add(self, lane, points, source_node, target_node, width, width_source):
        path = simplify(points)
        if any(math.dist(a, b) < 1e-6 for a, b in zip(path, path[1:])):
            raise ValueError(f'零长度边 {lane.key}')
        node_ids = [source_node, *(f'{lane.key}@{i}' for i in range(1,len(path)-1)), target_node]
        for i, (a,b) in enumerate(zip(path, path[1:])):
            start, end = node_ids[i:i+2]
            yaw = math.atan2(b[1]-a[1], b[0]-a[0])
            for node, pos in ((start,a), (end,b)):
                if node not in self.nodes:
                    self.nodes[node] = dict(type='Feature', geometry=dict(type='Point', coordinates=pos),
                                            properties=dict(id=node, name=node, yaw=yaw))
            eid = f'{lane.key}:{i}'
            self.edges.append(dict(type='Feature', geometry=dict(type='LineString', coordinates=[a,b]),
                                   properties=dict(NORMAL_EDGE, id=eid, name=eid, startid=start, endid=end,
                                                   maxspeed=lane.speed, lanewidth=width, roadwidth=width,
                                                   xodr_lane=lane.key, source_width_m=lane.width, width_source=width_source)))

    def document(self):
        if len(self.nodes) >= 65534:
            raise ValueError('城区路网超过规划器索引上限')
        return dict(type='FeatureCollection', features=[*self.nodes.values(), *self.edges])


def build(xml, width_policy):
    roads = {}
    lanes = {}
    graph = Graph()
    for road in xml.findall('road'):
        key = road.get('junction'), road.get('id')
        if key in roads:
            if ET.tostring(roads[key]) == ET.tostring(road):
                continue
            raise ValueError(f'同一路口内道路编号重复 {key}')
        roads[key] = road
        lanes[key] = read_lanes(road)
        if key[0] == '-1':
            for lane in lanes[key].values():
                graph.add(lane, lane.points, lane.key+'@in', lane.key+'@out', lane.width, 'xodr')
    rejected, accepted = [], []
    added = set()
    for junction in xml.findall('junction'):
        for connection in junction.findall('connection'):
            jid, incoming, rid = junction.get('id'), connection.get('incomingRoad'), connection.get('connectingRoad')
            key = jid, rid
            cr = roads.get(key)
            pred = cr.find('link/predecessor') if cr is not None else None
            succ = cr.find('link/successor') if cr is not None else None
            for link in connection.findall('laneLink'):
                details = dict(junction=jid, incoming=incoming, connector=rid, **link.attrib)
                try:
                    if pred is None or succ is None:
                        raise ValueError('连接道路或其前后引用缺失')
                    outgoing = succ.get('elementId')
                    if (pred.get('elementType'), pred.get('elementId'), pred.get('contactPoint'),
                        succ.get('elementType'), succ.get('contactPoint'), connection.get('contactPoint')) != (
                        'road', incoming, 'end', 'road', 'start', 'start'):
                        raise ValueError('连接方向或引用冲突')
                    before = lanes.get(('-1', incoming), {}).get(link.get('from'))
                    if before is None:
                        raise ValueError('入口道路或车道缺失')
                    # Some SUMO-exported records identify the outgoing lane in "to".
                    # Require both an explicit junction entry and the connector lane's own links.
                    matched = [l for l in lanes[key].values() if l.previous == before.number
                               and link.get('to') in (l.number, l.following)]
                    if len(matched) != 1:
                        raise ValueError('连接车道匹配不唯一')
                    lane = matched[0]
                    after = lanes.get(('-1', outgoing), {}).get(lane.following)
                    if after is None:
                        raise ValueError('出口道路或车道缺失')
                    begin, end = before.points[-1], after.points[0]
                    gap = max(math.dist(begin,lane.points[0]), math.dist(end,lane.points[-1]))
                    if gap > MAX_LINK_GAP_M:
                        raise ValueError(f'显式引用的端点错位 {gap:.3f} m')
                    if lane.key in added:
                        raise ValueError('重复连接记录')
                    width, source = lane.width, 'xodr'
                    if width_policy == WIDTH_POLICY and math.isclose(width,0.1,abs_tol=1e-6):
                        width, source = min(before.width,after.width), WIDTH_POLICY
                    graph.add(lane, [begin, *lane.points[1:-1], end], before.key+'@out',
                              after.key+'@in', width, source)
                    accepted.append(dict(details, lane=lane.key, outgoing=outgoing, outgoing_lane=after.number,
                                         source_width_m=lane.width, simulation_width_m=width,
                                         width_source=source, endpoint_gap_m=round(gap,5)))
                    added.add(lane.key)
                except ValueError as error:
                    rejected.append(dict(details, error=str(error)))
    return graph.document(), dict(accepted=accepted, rejected=rejected)


class CityMap:
    def __init__(self, directory, manifest):
        self.directory = directory
        self.manifest = manifest
        self.bundle = Bundle(manifest['bundle_id'], directory/'effective.json', directory/'roads.xodr',
                             manifest['map_sha256'], manifest['xodr_sha256'],
                             -manifest['utm_offset'][0], -manifest['utm_offset'][1])
        self.to_geo = Transformer.from_crs(manifest['crs'], 'EPSG:4326', always_xy=True)
        self.from_geo = Transformer.from_crs('EPSG:4326', manifest['crs'], always_xy=True)
        self._segments = None

    @classmethod
    def open(cls, xodr_path, cache_dir, width_policy=WIDTH_POLICY):
        if width_policy not in ('xodr', WIDTH_POLICY):
            raise ValueError('未知连接宽度策略')
        data = Path(xodr_path).read_bytes()
        xodr_sha = digest(data)
        identity = digest(encoded([GENERATOR, width_policy, xodr_sha]))
        cache_dir = Path(cache_dir)
        directory = cache_dir / identity
        if not directory.exists():
            cache_dir.mkdir(parents=True,exist_ok=True)
            xml = ET.fromstring(data)
            header = xml.find('header')
            graph, audit = build(xml, width_policy)
            contents = encoded(graph)
            audit_bytes = encoded(audit)
            manifest = dict(generator=GENERATOR, bundle_id=identity, xodr_sha256=xodr_sha,
                            map_sha256=digest(contents), audit_sha256=digest(audit_bytes), crs=header.findtext('geoReference').strip(),
                            utm_offset=[float(header.get('west')),float(header.get('south'))],
                            width_policy=width_policy, valid_connections=len(audit['accepted']),
                            rejected_connections=len(audit['rejected']))
            with tempfile.TemporaryDirectory(dir=cache_dir) as temp:
                stage = Path(temp)/'bundle'
                stage.mkdir()
                for name, value in [('map_manifest.json',encoded(manifest)), ('effective.json',contents),
                                   ('roads.xodr',data), ('connections.json',audit_bytes)]:
                    (stage/name).write_bytes(value)
                try:
                    stage.rename(directory)
                except OSError:
                    if not directory.is_dir():
                        raise
        manifest = json.loads((directory/'map_manifest.json').read_bytes())
        if (manifest['bundle_id'],manifest['width_policy'],manifest['generator'],manifest['xodr_sha256']) != (identity,width_policy,GENERATOR,xodr_sha):
            raise ValueError('城区路网清单与生成参数不符')
        for name,key in [('effective.json','map_sha256'),('roads.xodr','xodr_sha256'),('connections.json','audit_sha256')]:
            if digest((directory/name).read_bytes()) != manifest[key]:
                raise ValueError(f'城区路网文件内容已变更：{name}')
        return cls(directory, manifest)

    def wgs84(self,x,y):
        return self.to_geo.transform(x-self.bundle.origin_x,y-self.bundle.origin_y,errcheck=True)

    def xy(self,longitude,latitude):
        x,y = self.from_geo.transform(longitude,latitude,errcheck=True)
        return x+self.bundle.origin_x, y+self.bundle.origin_y

    @property
    def snapshot_fields(self):
        return dict(city_map_generator=self.manifest['generator'], junction_width_policy=self.manifest['width_policy'],
                    connection_audit_sha256=self.manifest['audit_sha256'])

    def road_pose(self,x,y,yaw=None):
        if not all(math.isfinite(v) for v in (x,y)) or (yaw is not None and not math.isfinite(yaw)):
            raise ValueError('无效城区坐标或朝向')
        if self._segments is None:
            segments = []
            for f in json.loads(self.bundle.effective_path.read_bytes())['features']:
                if f['geometry']['type'] == 'LineString':
                    a,b = f['geometry']['coordinates']
                    dx,dy=b[0]-a[0],b[1]-a[1]
                    length = math.hypot(dx,dy)
                    p=f['properties']
                    segments.append((p.get('xodr_lane'),a[0],a[1],dx/length,dy/length,length,p['lanewidth']/2))
            self._segments=segments
        choices = []
        for _,ax,ay,dx,dy,length,half_width in self._segments:
            along=(x-ax)*dx+(y-ay)*dy
            lateral=abs((y-ay)*dx-(x-ax)*dy)
            if -1e-7 <= along <= length+1e-7 and lateral<=half_width:
                angle=math.atan2(dy,dx)
                error=abs(math.remainder(angle-yaw,math.tau)) if yaw is not None else 0
                if error<=math.pi/2:
                    choices.append((lateral,error,angle))
        if not choices:
            raise ValueError('城区落点或朝向与可通行车道不符')
        return x,y,min(choices)[2]


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('xodr', type=Path)
    parser.add_argument('cache', type=Path)
    parser.add_argument('--width-policy', choices=[WIDTH_POLICY,'xodr'], default=WIDTH_POLICY)
    args=parser.parse_args()
    result=CityMap.open(args.xodr,args.cache,args.width_policy)
    print(json.dumps(dict(directory=str(result.directory), **result.manifest), ensure_ascii=False, indent=2))
