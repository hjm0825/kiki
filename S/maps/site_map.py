"""Content-addressed business-map pairs used by preparation, SDK reset and replay."""
from pathlib import Path
import math
import re
import tempfile

from business_map import BusinessMap, canonical, parse, sha
from city_map import CityMap
from road_export import GENERATOR, export, sampled


def bounds(stations, fraction):
    for (a, left, right), (b, end_left, end_right) in zip(stations, stations[1:]):
        if a <= fraction <= b:
            t = (fraction-a)/(b-a)
            return left+t*(end_left-left), right+t*(end_right-right)
    raise ValueError('道路边界未覆盖指定位置')


def files(model):
    xml, report = export(model)
    audit = canonical(report)
    manifest = dict(generator=GENERATOR, generator_sha256=sha(Path(__file__).with_name('road_export.py').read_bytes()),
                    source_id=model.identity, map_sha256=model.source_sha256, config_sha256=model.supplement_sha256,
                    audit_sha256=sha(audit), xodr_sha256=sha(xml), crs=report['crs'], utm_offset=[0.,0.],
                    width_policy='explicit-or-gp-projection', local_only=report['local_only'])
    manifest['bundle_id'] = sha(canonical(manifest))
    return manifest, {'effective.json':model.raw, 'simulation.json':canonical(model.supplement),
                      'roads.xodr':xml, 'audit.json':audit, 'map_manifest.json':canonical(manifest)}


def matches_id(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value)


class SiteMap(CityMap):
    @classmethod
    def publish(cls, state, model):
        manifest, content = files(model)
        base = Path(state)/'sites'
        base.mkdir(parents=True, exist_ok=True)
        target = base/manifest['bundle_id']
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=base) as tmp:
                stage = Path(tmp)/'pending'
                stage.mkdir()
                for name, raw in content.items():
                    (stage/name).write_bytes(raw)
                try:
                    stage.rename(target)
                except OSError:
                    if not target.is_dir():
                        raise
        return cls.load(state, manifest['bundle_id'])

    @classmethod
    def load(cls, state, ident, native=None):
        if not matches_id(ident):
            raise ValueError('无效的场地地图编号')
        path = Path(state)/'sites'/ident
        manifest = parse((path/'map_manifest.json').read_bytes())
        if (manifest.get('bundle_id') != ident or sha(canonical({k:v for k,v in manifest.items()
                if k != 'bundle_id'})) != ident):
            raise ValueError('场地地图清单摘要失配')
        for name, key in [('effective.json','map_sha256'), ('simulation.json','config_sha256'),
                          ('roads.xodr','xodr_sha256'), ('audit.json','audit_sha256')]:
            if sha((path/name).read_bytes()) != manifest[key]:
                raise ValueError(f'场地地图文件摘要失配 {name}')
        result = cls(path, manifest)
        result.name = 'site_'+ident+'.xodr'
        if native is not None and sha(Path(native).read_bytes()) != manifest['xodr_sha256']:
            raise ValueError('原生场景引用的地图与已登记版本不一致')
        result.source = BusinessMap.read(path/'effective.json', parse((path/'simulation.json').read_bytes()))
        result.audit = parse((path/'audit.json').read_bytes())
        if result.source.identity != manifest['source_id'] or result.audit['crs'] != manifest['crs']:
            raise ValueError('业务地图身份或投影不一致')
        return result

    @classmethod
    def for_scene(cls, state, native):
        match = re.fullmatch(r'site_([0-9a-f]{64})\.xodr', Path(native).name)
        if not match:
            raise ValueError('原生场景地图尚未与业务路网配对')
        return cls.load(state, match[1], native)

    @property
    def snapshot_fields(self):
        return dict(map_kind='business', source_id=self.source.identity,
                    supplement_sha256=self.source.supplement_sha256, map_generator=self.manifest['generator'],
                    map_generator_sha256=self.manifest['generator_sha256'], projection=self.manifest['crs'],
                    map_issues=self.audit['issues'], connection_audit_sha256=self.manifest['audit_sha256'])

    def road_pose(self, x, y, yaw=None):
        if not math.isfinite(x) or not math.isfinite(y) or yaw is not None and not math.isfinite(yaw):
            raise ValueError('无效场地坐标或朝向')
        if self._segments is None:
            self._segments = []
            for key, ref in self.source.references.items():
                points = sampled(ref)
                at, total = 0., self.audit['mapping'][key]['length']
                for a,b in zip(points,points[1:]):
                    length = math.dist(a[:2], b[:2])
                    self._segments.append((key,a[0],a[1],(b[0]-a[0])/length,(b[1]-a[1])/length,length,at,total))
                    at += length
        candidates = []
        for key,ax,ay,dx,dy,length,at,total in self._segments:
            s = (x-ax)*dx + (y-ay)*dy
            if not -1e-7 <= s <= length+1e-7:
                continue
            ref = self.source.references[key]
            lateral = (y-ay)*dx-(x-ax)*dy
            left,right = bounds(ref['width']['stations'], max(0.,min(1.,(at+s)/total)))
            if -right <= lateral <= left:
                angle = math.atan2(dy,dx)
                error = abs(math.remainder(angle-yaw,math.tau)) if yaw is not None else 0.
                candidates.append((abs(lateral),error,key,angle))
        if not candidates:
            raise ValueError('落点位于场地道路范围外')
        _,_,edge,angle = min(candidates)
        if edge in self.audit['issues']:
            raise ValueError(edge+' · '+'，'.join(self.audit['issues'][edge]))
        return x,y,angle


def planner_graph(msg):
    return dict(nodes={n.id: [n.point.x,n.point.y,n.point.z] for n in msg.nodes},
                edges=[dict(id=e.id, start=e.start_id, end=e.end_id, width=e.limit.lanewidth,
                            roadwidth=e.roadwidth, left=e.limit.left_lanenum, right=e.limit.right_lanenum,
                            speed=e.limit.maxspeed, obstype=e.limit.obstype, direction=e.limit.direct,
                            points=[[pt.x,pt.y,pt.z] for pt in e.points] if e.type==1 else [])
                       for e in msg.edges])


def curve_error(reference, observed):
    """Maximum separation at equal fractions of length in both polylines."""
    def stations(path):
        arc = [0.]
        for a,b in zip(path,path[1:]):
            arc.append(arc[-1]+math.dist(a,b))
        if not arc[-1] or not math.isfinite(arc[-1]):
            raise ValueError('曲线采样无有效长度')
        return [s/arc[-1] for s in arc]

    def check(points, positions, path, other):
        j, maximum = 1, 0.
        for pt,t in zip(points,positions):
            while other[j]<t:
                j+=1
            span=other[j]-other[j-1]
            k=(t-other[j-1])/span if span else 0.
            sample=[a+(b-a)*k for a,b in zip(path[j-1],path[j])]
            maximum=max(maximum, math.dist(pt,sample))
        return maximum

    a,b=stations(reference),stations(observed)
    return max(check(reference,a,observed,b),check(observed,b,reference,a))


def graph_diff(model, result):
    edges = {edge['id']:edge for edge in result['edges']}
    diff = {}
    if len(edges) != len(result['edges']):
        diff['duplicate'] = ['路段编号重复']
    for key,ref in model.references.items():
        values = model.edges[key]['properties']
        expected = dict(start=ref['start'], end=ref['end'], width=values['lanewidth'],
                        left=values['leftlanenum'], right=values['rightlanenum'], speed=ref['maxspeed'],
                        obstype=ref['obstype'], direction=ref['direction'], roadwidth=values.get('roadwidth',0))
        errors = [field for field,v in expected.items() if edges.get(key,{}).get(field)!=v]
        if ref['geometry']=='MultiPoint':
            points=edges.get(key,{}).get('points',[])
            if len(points)<2 or curve_error(sampled(ref),points)>.01:
                errors.append('曲线采样缺失或偏差超过 1 cm')
        if errors:
            diff[key] = errors
    for key, point in model.nodes.items():
        if result['nodes'].get(key) != point:
            diff['point/'+key] = ['坐标或高程']
    for key in edges.keys()-model.edges.keys()-model.other.keys():
        diff[key] = ['意外新增路段']
    return diff
