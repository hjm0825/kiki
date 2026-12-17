"""Read an untouched P1 map.json together with S-only road associations and presentation data."""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import tempfile


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'地图字段重复 {key}')
            result[key] = value
        return result
    data = json.loads(raw, object_pairs_hook=unique)
    canonical(data)  # Reject NaN and Infinity even in unrecognised metadata.
    return data


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def xyz(point, ident):
    if not isinstance(point, list) or len(point) not in (2, 3) or not all(map(number, point)):
        raise ValueError(f'{ident} 坐标异常')
    return point[:2] + [point[2] if len(point) == 3 else 0.0]


def lanes(props):
    width = props.get('lanewidth')
    counts = [props.get(k) for k in ('leftlanenum', 'rightlanenum')]
    if not number(width) or width <= 0 or not all(type(n) is int and n >= 0 for n in counts):
        return None
    return [(n+.5)*width for n in counts]


def boundary(props, options, issues):
    projected = lanes(props)
    if projected is None:
        issues.append('缺少有效的单车道宽度或左右附加车道数')
    # Each station is [fraction along source, left width, right width] in metres.
    # Explicit boundaries override rendering only. A contradiction blocks acceptance.
    if 'boundary' in props and 'boundary' in options and props['boundary'] != options['boundary']:
        issues.append('补充边界与源图显式边界不同')
    profile = props.get('boundary', options.get('boundary'))
    if profile is None:
        return dict(source='projected' if projected else 'missing', projected=projected,
                    stations=[[0., *projected], [1., *projected]] if projected else [])
    if (not isinstance(profile, list) or len(profile) < 2 or
            not all(isinstance(row, list) and len(row) == 3 and all(map(number, row)) and
                    min(row[1:]) >= 0 and sum(row[1:]) > 0 for row in profile) or
            profile[0][0] != 0 or profile[-1][0] != 1 or
            any(a[0] >= b[0] for a, b in zip(profile, profile[1:]))):
        raise ValueError(f"{props['id']} 显式边界须从 0 到 1 严格递增，左右宽度非负")
    if projected and any(not math.isclose(x, y, abs_tol=1e-8, rel_tol=0.)
                         for row in profile for x, y in zip(projected, row[1:])):
        issues.append('显式边界与 GP 车道投影不一致')
    return dict(source='explicit', stations=profile, projected=projected)


def permissions(props, options, issues):
    raw = props.get('direct')
    if type(raw) is not int or not 100 <= raw <= 115:
        issues.append('方向编码无效')
        directions = [0, 0]
    else:
        directions = [(0, 2, 3, 5)[i] for i in divmod(raw - 100, 4)]
    result = {}
    rules = options.get('permissions', {})
    if not isinstance(rules, dict) or rules.keys() - {'forward', 'reverse'}:
        raise ValueError(f"{props['id']} 路权必须区分正向和反向")
    for direction, code in zip(('forward', 'reverse'), directions):
        flags = rules.get(direction, {})
        keys = ('borrow_left', 'borrow_right', 'cross_left', 'cross_right')
        if not isinstance(flags, dict) or flags.keys()-set(keys) or any(type(f) is not bool for f in flags.values()):
            raise ValueError(f"{props['id']} {direction} 路权声明无效")
        if not code and any(flags.values()):
            issues.append(f'{direction} 无行驶方向却声明跨线或借道')
        result[direction] = dict(code=code, **{k: bool(code and flags.get(k)) for k in keys})
    return result


class BusinessMap:
    def __init__(self, raw, supplement=None):
        if not isinstance(raw, bytes):
            raise TypeError('需保留地图原始字节')
        self.raw = raw
        self.document = data = parse(raw)
        if not isinstance(data, dict) or data.get('type') != 'FeatureCollection' or not isinstance(data.get('features'), list):
            raise ValueError('业务地图必须为 FeatureCollection')
        self.supplement = extra = deepcopy({} if supplement is None else supplement)
        if not isinstance(extra, dict) or extra.keys() - {'references', 'buildings', 'materials', 'origin', 'elements'}:
            raise ValueError('未知仿真补充配置')
        if 'elements' in extra:
            from business_elements import fields
            fields(extra['elements'])
        refs = extra.get('references', {})
        if not isinstance(refs, dict):
            raise ValueError('参考线配置格式错误')
        self.source_sha256 = sha(raw)
        self.supplement_sha256 = sha(canonical(extra))
        self.identity = sha(canonical([self.source_sha256, self.supplement_sha256]))
        self.nodes, self.edges, self.other, self.issues = {}, {}, {}, {}
        self.surfaces = {}
        seen = set()
        for feature in data['features']:
            if (not isinstance(feature, dict) or feature.get('type') != 'Feature'
                    or not isinstance(feature.get('properties'), dict) or not isinstance(feature.get('geometry'), dict)):
                raise ValueError('地图要素缺少属性或几何')
            props, geom = feature['properties'], feature['geometry']
            key = props.get('id')
            if not isinstance(key, str) or not key.strip() or key in seen:
                raise ValueError(f'要素编号空缺或重复 {key}')
            seen.add(key)
            kind = geom.get('type')
            if kind == 'Point':
                self.nodes[key] = xyz(geom.get('coordinates'), key)
            elif kind == 'Polygon' or (kind in ('LineString', 'MultiPoint') and
                                       props.get('linetype') in ('boundary', 'zone')):
                self.other[key] = feature
            elif kind in ('LineString', 'MultiPoint') and props.get('linetype', 'normal') == 'normal':
                self.edges[key] = feature
            else:
                raise ValueError(f'{key} 未识别的几何或线类型 {kind}')
        if not self.edges:
            raise ValueError('未找到业务道路')
        stale = refs.keys() - self.edges.keys()
        if stale:
            raise ValueError('补充配置引用不存在的参考线 '+', '.join(sorted(stale)))
        self.references = {}
        for key, feature in self.edges.items():
            self._reference(key, feature, refs.get(key, {}))
        self._buildings(extra.get('buildings', []))

    @classmethod
    def read(cls, source, supplement=None):
        return cls(Path(source).read_bytes(), supplement)

    def _reference(self, key, feature, opt):
        if not isinstance(opt, dict) or opt.keys()-{'surface', 'level', 'boundary', 'markings', 'curbs',
                                                 'material', 'permissions', 'junction'}:
            raise ValueError(f'{key} 补充属性无效')
        props, geom = feature['properties'], feature['geometry']
        if not isinstance(geom.get('coordinates'), list) or len(geom['coordinates']) < 2:
            raise ValueError(f'{key} 缺少端点')
        coords = [xyz(pt, key) for pt in geom['coordinates']]
        issues = []
        start, end = props.get('startid'), props.get('endid')
        for label, node, point in [('起点', start, coords[0]), ('终点', end, coords[-1])]:
            if not isinstance(node, str) or node not in self.nodes:
                issues.append(f'{label}引用失效 {node}')
            elif math.dist(self.nodes[node], point) > .001:
                issues.append(f'{label}坐标与节点不符 {node}')
        if math.dist(coords[0][:2], coords[-1][:2]) == 0:
            issues.append('平面端点重合')
        if not number(props.get('maxspeed')) or props['maxspeed'] <= 0:
            issues.append('缺少有效限速')
        if geom['type'] == 'LineString' and len(coords) != 2:
            issues.append('GP 直线只按首尾节点投影，需要拆分折线')
        heights = [point[2] for point in coords]
        height = [min(heights), max(heights)]
        if any(heights):
            issues.append('P1 地图服务将高程归零，不能据此验证跨层通行')
        level = opt.get('level', props.get('level'))
        surface = opt.get('surface', props.get('surface_id'))
        if level is not None and type(level) not in (str, int):
            raise ValueError(f'{key} 层号格式错误')
        if surface is not None and (not isinstance(surface, str) or not surface.strip()):
            raise ValueError(f'{key} 物理道路编号无效')
        # Never union by proximity. A surface is a set of strips, not a convex hull.
        # Keep unresolved ownership in a namespace separate from confirmed surfaces.
        group = ('surface', surface) if surface else ('unassigned', key)
        owner = self.surfaces.setdefault(group, dict(level=level, height=height, references=[]))
        if owner['level'] != level or owner['height'] != height:
            raise ValueError(f'{key} 与物理道路 {surface} 跨层或高程不一致')
        owner['references'].append(key)
        width = boundary(props, opt, issues)
        access = permissions(props, opt, issues)
        markings=opt.get('markings',[])
        if not isinstance(markings,list) or any(mark not in ('none','solid','broken','solid solid',
                'solid broken','broken solid','broken broken') for mark in markings):
            raise ValueError(f'{key} 标线格式错误')
        if width['projected'] and len(markings)>1+props['leftlanenum']+props['rightlanenum']:
            issues.append('标线数量超过车道数')
        if 'junction' in opt and (not isinstance(opt['junction'], str) or not opt['junction']):
            raise ValueError(f'{key} 路口编号无效')
        self.references[key] = dict(id=key, geometry=geom['type'], points=coords, start=start, end=end,
                                    junction=opt.get('junction'),
                                    direction=props.get('direct'), maxspeed=props.get('maxspeed'),
                                    obstype=props.get('obstype'), surface=surface, level=level, height=height,
                                    width=width, permissions=access, markings=opt.get('markings', []),
                                    curbs=opt.get('curbs', []), material=opt.get('material'))
        if issues:
            self.issues[key] = issues

    def _buildings(self, buildings):
        if not isinstance(buildings, list):
            raise ValueError('建筑应为列表')
        seen = set()
        for b in buildings:
            if (not isinstance(b, dict) or not isinstance(b.get('id'), str) or not b['id']
                    or b['id'] in seen or type(b.get('solid')) is not bool
                    or not isinstance(b.get('outline'), list) or len(b['outline']) < 3):
                raise ValueError('建筑缺少唯一编号、轮廓或实体属性')
            seen.add(b['id'])
            for point in b['outline']:
                xyz(point, b['id'])
            if b['solid']:
                self.issues['building/'+b['id']] = ['实体建筑待核对世界碰撞与规划输入']

    def require_route(self, route):
        if not route:
            raise ValueError('未指定待核对路线')
        affected = {key: self.issues[key] for key in self.issues if key in route or key.startswith('building/')}
        for key in route:
            if key not in self.references:
                affected[key] = ['未知路段']
        if affected:
            raise ValueError(canonical(affected).decode())

    def archive(self, directory):
        root = Path(directory)
        root.mkdir(parents=True, exist_ok=True)
        target = root/self.identity
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=root) as base:
                pending = Path(base)/'pending'
                pending.mkdir()
                (pending/'map.json').write_bytes(self.raw)
                (pending/'simulation.json').write_bytes(canonical(self.supplement))
                try:
                    pending.rename(target)
                except OSError:
                    if not target.is_dir():
                        raise
        return self.restore(target)

    @classmethod
    def restore(cls, directory):
        directory = Path(directory)
        loaded = cls.read(directory/'map.json', parse((directory/'simulation.json').read_bytes()))
        if loaded.identity != directory.name:
            raise ValueError('源地图或仿真补充配置摘要已变化')
        return loaded
