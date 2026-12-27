"""Q24.2–3 候选输入，精确模拟值和整车到有限月台的真实几何分开。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import ego_box
from formal import PLAN,digest,require
from formal_dock import TOPIC,clearance,expected,geometry
from formal_native_inputs import frozen_car
from formal_scene import _source

ROAD = 'pilot_straight'
AREA = 'S_platform_q24_dock'


@lru_cache(maxsize=1)
def conditions(path,version):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'月台计划摘要')
    found = frozenset(digest(r) for r in json.loads(raw)['conditions']
                      if r['category']=='S06' and r['clause'] in ('Q24.2','Q24.3'))
    require(len(found)==22,'精确及平行通过条件')
    return found


class DockInput:
    def __init__(self,row):
        path = _source()
        stat = path.stat()
        require(digest(row) in conditions(path,(stat.st_dev,stat.st_ino,stat.st_size,stat.st_ctime_ns)),
                '未冻结的月台输入条件')
        self.shape = frozen_car()['envelope_m']
        self.layout = geometry(row,self.shape)
        self.side = self.layout['side']
        self.exact = row['clause']=='Q24.2'
        self.edge = self.layout['edge']
        self.nominal = self.layout['nominal_m']
        sign = 1 if self.side=='左' else -1
        self.slab = self.edge+[[x,y+sign] for x,y in reversed(self.edge)]
        self.next_ms = 0

    def draft(self):
        dock = dict(kind='dock',road=ROAD,mode='exact' if self.exact else 'geometry',
                    points=[p[:] for p in self.edge],distance=self.nominal)
        return dict(added=dict(q24_dock=dock))

    def project(self,site):
        from formal_scene import BUNDLE
        require(site.bundle.identity==BUNDLE and ROAD not in site.audit['issues'],'月台地图身份')
        doc = json.loads(site.bundle.effective_path.read_bytes())
        features = doc['features']
        require(not any(f['properties']['id']==AREA for f in features),'月台编号冲突')
        road, = [f for f in features if f['properties']['id']==ROAD]
        require(road['geometry']['type']=='LineString','月台道路类型')
        tags = road['properties'].setdefault('selfDefine',{})
        require(tags.setdefault('scene','platform')=='platform','月台道路标签冲突')
        points = [p[:] for p in self.slab+[self.slab[0]]]
        props = dict(id=AREA,name='platform',type=1,category='platform',height=1.,safety_distance=0.,stage=0)
        features.append(dict(type='Feature',properties=props,geometry=dict(type='Polygon',coordinates=[points])))
        return doc,[dict(id=AREA,name='platform',type=1,category='platform',points=points,other={}),
                    dict(id=ROAD,scene='platform')]

    def step(self,ms,pose):
        require(type(ms) is int and ms==self.next_ms and all(math.isfinite(getattr(pose,k)) for k in ('x','y','yaw')),
                '月台采样时钟或位姿')
        poly = ego_box(pose,self.shape)
        measured = convex_polygons_distance(poly,self.slab)
        require(measured>0,'车身触碰月台，不能继续提供正净距')
        info = clearance(pose,self.shape,self.side,self.edge)
        require(abs(measured-info['distance_m'])<1e-8,'有限边缘和月台外廓测距不符')
        exact = self.exact and info['parallel']
        value = self.nominal if exact else measured
        self.next_ms += 50
        return dict(sent_ms=ms,topic=TOPIC,side=self.side,kind='platform',
                    source='S模拟精确输入' if exact else 'S轮廓复算',parallel=info['parallel'],
                    measured_m=measured,input_m=value,faces=info['faces'],expected_mps=expected(value))
