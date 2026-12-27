"""Q21.15 一侧实体缺口与单墙漏检。只核实离线输入，不替代规划端的接收证据。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math

from adapter.editable_world import object_id
from formal import PLAN, digest, require
from formal_narrow import ORIGIN, inputs as solid, walls, verify_profile
from formal_scene import _source


@lru_cache(maxsize=1)
def _identity(path, stamp):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'侧墙缺口冻结清单')
    ids = frozenset(digest(r) for r in json.loads(raw)['conditions']
                    if r['category']=='S03' and r['clause']=='Q21.15')
    require(len(ids)==20,'真实缺口及漏检范围')
    return ids


def matches(row):
    p = _source()
    st = p.stat()
    return digest(row) in _identity(p,(st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size))


def inputs(row):
    require(matches(row),'非冻结 Q21.15 条件')
    p = row['params']
    require(p['preset_narrow'] is False and p['side'] in ('左','右') and
            [p[k] for k in ('entry_m','exit_m','width_m','road_length_m','road_width_m',
                            'start_m','goal_m','ego_offset_m','ego_yaw_deg')]==[40,80,2,100,6,10,90,0,0],
            '单侧缺口道路或初态')
    if row['cases']==['S03-11']:
        require(p['hole_center_m']==60 and p['hole_length_m'] in (.5,1,2,3,5),'真实缺口位置和长度')
        return solid(row)
    n = p['drop_frames']
    require(row['cases']==['S03-12'] and p['continuous_walls'] is True and p['hz']==20 and
            n in (1,2,5,10,20) and math.isclose(p['drop_s'],n/20),'单侧漏检参数')
    profile = [(40.,80.,2.,2.)]
    entries = walls(profile)
    verify_profile(profile,entries)
    ox,oy = ORIGIN
    wall, = [e['command'] for e in entries if (e['command']['y']>oy)==(p['side']=='左')]
    cmd = dict(op='perception',ego='Ego_001',action='perturb',target_id=object_id(wall),
               frames=n,values=dict(miss_rate=1.))
    event = dict(condition=dict(type='line',points=[[ox+50,oy-3],[ox+50,oy+3]]),
                 actions=dict(drop=dict(command=cmd)))
    return dict(barriers=entries,draft=dict(events=dict(q21_wall=event)))


def quantities(data, obs, t, oy):
    """核对消息内实际对象和预测。点云、占用和未知格按车身坐标左正右负分列。"""
    require(data.get('sample')==data.get('delivered')==t and not data.get('expired') and
            {'objects','grid','cloud'}<=data.keys() and obs['capture']['ms']==t and
            data['pose']['y']==oy and data['pose']['yaw']==0.,'需要新鲜的直行居中感知')
    grid = data['grid']
    require((grid['width'],grid['height'])==(600,400) and abs(grid['resolution']-.05)<1.e-7 and
            math.dist(grid['origin'],(-5.,-10.,0.))<1.e-7,'参考栅格规格')
    groups = {k:dict(ids=[],prediction=0,cloud=0,occupied=0,unknown=0) for k in ('左','右')}
    objects = data['objects']
    require(len(objects)==len({o['id'] for o in objects}) and
            [o['id'] for o in objects]==obs['capture']['ids'] and len(objects)==len(obs['objects']),
            '感知编号、数量或顺序')
    for o,source in zip(objects,obs['objects']):
        require(o['kind']==source['kind']=='static' and o['id']==source['id']
                and all(math.isclose(o[k],source[k],rel_tol=0,abs_tol=1.e-6)
                        for k in ('x','y','length','width','yaw'))
                and len(o['prediction'])==101 and all(pt==[o['x'],o['y']] for pt in o['prediction']),
                '静态墙体 CDR 几何或预测')
        group = groups['左' if o['y']>oy else '右']
        group['ids'].append(o['id'])
        group['prediction'] += len(o['prediction'])
    for x,y in data['cloud']:
        require(-5.00001<=x<=25.00001 and .99999<=abs(y)<=3.00001,'点云不在视域或墙体范围')
        groups['左' if y>0 else '右']['cloud'] += 1
    split = grid['width']*200
    last = 0
    for a,b,v in grid['spans']:
        require(last<=a<b<=2*split and v in (-1,100),'栅格区间非法或重叠')
        key = 'occupied' if v==100 else 'unknown'
        groups['左'][key] += max(0,b-max(a,split))
        groups['右'][key] += max(0,min(b,split)-a)
        last = b
    for label,field in (('occupied','occupied'),('unknown','unknown'),('cloud','cloud_points')):
        require(sum(g[label] for g in groups.values())==obs[field],'点云或栅格总数与录制不一致')
    return groups


def channel_signature(data, side):
    sign = 1 if side=='左' else -1
    grid = data['grid']
    middle = grid['width']*grid['height']//2
    start,stop = (middle,2*middle) if sign>0 else (0,middle)
    return digest(dict(objects=[r for r in data['objects'] if sign*(r['y']-ORIGIN[1])>0],
                       cloud=[pt for pt in data['cloud'] if pt[1]*sign>0],
                       grid=[(max(a,start),min(b,stop),value) for a,b,value in grid['spans']
                             if min(b,stop)>max(a,start)]))


def check_side(groups, side, missed):
    for key,g in groups.items():
        values = [len(g['ids']),g['prediction'],g['cloud'],g['occupied']]
        if key==side and missed:
            require(not any(values) and g['unknown']>0,'漏检侧存在残留或误报空闲')
        else:
            require(min(values)>0 and g['prediction']==101*len(g['ids']),'应可见侧丢失、异常或未预测')
