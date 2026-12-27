"""Q28-R1 末段投影与逐帧输入。返回待发送内容，不伪造 ROS 发布、算法接收或运行结果。"""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from adapter.editable_world import ego_box, object_id
from adapter.scene_events import location_input
from adapter.traffic_map import project as traffic_project, side_observation
from business_map import canonical
from formal import digest, require
from formal_dock import TOPIC, expected
from formal_multi import nearest
from formal_native_inputs import frozen_car
from formal_permit_conflict import Conflict, GLOBAL
from formal_scene import MAP
from formal_side_observation import rename
from release_store import digest_file


LOCATION = ('/pose', '/chassis/odom', '/locate_type', '/tf')
PERSON = object_id(dict(id=25, kind='pedestrian'))
ALT_PERSON = object_id(dict(id=26, kind='pedestrian'))


def _slab(edge):
    return edge + [[x, y+1.] for x, y in reversed(edge)]


def _overlay(doc, elements, clause):
    """按 S 的业务类型形成 P1 地图输入。物理月台、行驶区域与道路标签必须区分。"""
    features = doc['features']
    ids = {f['properties']['id'] for f in features}
    expected = []
    for key, item in elements.items():
        kind = item['kind']
        if kind not in ('dock', 'obs_check', 'location'):
            continue
        category = 'platform' if kind == 'dock' else kind
        ident = 'S_' + category + '_' + key
        require(ident not in ids, '投影元素重复 ' + ident)
        ids.add(ident)
        attrs = dict(id=ident, name=category, category=category, type=11 if kind == 'location' else 1)
        points = list(item['points'])
        if kind == 'dock':
            road, = [f for f in features if f['properties']['id'] == item['road']]
            tags = road['properties'].get('selfDefine', {})
            require(road['geometry']['type'] == 'LineString' and 'scene' not in tags, '月台道路标签冲突')
            if clause == 'Q24.1':
                points = [[180., 367.], [210., 367.], [210., 373.], [180., 373.]]
                attrs['id'] = 'S_platform_A'
                require(attrs['id'] not in ids, '月台 A 区重复')
            else:
                road['properties']['selfDefine'] = dict(tags, scene='platform')
                expected.append(dict(id=item['road'], scene='platform'))
                points = _slab(points)
            attrs.update(height=1., safety_distance=0., stage=0)
        elif kind == 'obs_check':
            attrs['selfDefine'] = dict(side=item['mode'], extent_m=str(item['distance']),
                actor='pedestrian', speed_mps=str(item['speed']), hold_s='0')
        else:
            require(item.get('mode') == 'gps', '定位区类型')
        points.append(points[0])
        features.append(dict(type='Feature', properties=attrs, geometry=dict(type='Polygon', coordinates=[points])))
        expected.append(dict(id=attrs['id'], name=category, category=category, type=attrs['type'],
                             points=points, other=attrs.get('selfDefine', {})))
    return expected


def project(row, source, run, elements):
    """在新的运行目录生成副本，沿用 traffic_map.compare 的回读格式。"""
    from representative_business import inputs
    source, run = Path(source), Path(run)
    require(digest_file(source) == MAP and digest(elements) == digest(inputs(row)['draft'].get('added', {})),
            '投影地图或业务元素与冻结条件不同')
    if not elements:
        return source, None
    # 不在真实运行目录产生只有 Traffic 的中间文件。
    with TemporaryDirectory(dir=run) as tmp:
        path, traffic = traffic_project(source, Path(tmp), elements)
        doc = json.loads(path.read_bytes())
    expected = (traffic or []) + _overlay(doc, elements, row['clause'])
    require(expected and len(expected) == len({v['id'] for v in expected}), '未投影业务或投影冲突')
    path = run / 'traffic-map.json'
    with path.open('xb') as out:
        out.write(canonical(doc))
    return path, sorted(expected, key=lambda v: v['id'])


def _measure(item, shape, pose):
    edge = item['points']
    body = ego_box(pose, shape)
    # 折线月台由两个凸四边形组成，不能将整个多边形当作凸包。
    sides = [nearest(body, list(map(tuple, _slab([a, b])))) for a, b in zip(edge, edge[1:])]
    distance = min(v['distance_m'] for v in sides)
    faces = {k for v in sides if v['distance_m']-distance < 1.e-8 for k in v['faces']}
    along = max(x for x, y in body) >= edge[0][0] and min(x for x, y in body) <= edge[-1][0]
    contact = distance == 0.
    exact = item['mode'] == 'exact' and along
    return dict(measured_m=distance, faces=sorted(faces), parallel=along, contact=contact,
                source='S模拟精确输入' if exact else 'S轮廓复算', side='左',
                input_m=item['distance'] if exact else distance)


class Runtime:
    """每次独立初始化。step 在世界更新后使用实际姿态；sample 只处理交付副本。"""

    def __init__(self, row):
        from representative_business import inputs, blockers
        require(not blockers(row), '缺少实际故障执行入口')
        self.clause = row['clause']
        self.cid = digest(row)
        self.elements = inputs(row)['draft'].get('added', {})
        self.shape = frozen_car()['envelope_m']
        self.conflict = Conflict(row) if self.clause == 'Q23.8' else None
        if self.clause=='Q26.8':
            from representative_freeze import Stop,CID
            require(self.cid==CID and row['params']['freeze_clock'],'非仿真暂停条件')
            self.pause=Stop()
        self.next_ms = 0
        self.switch=None
        if self.clause in ('Q27.1','Q27.2'):
            from representative_localization import Input
            self.switch=Input(self.clause,self.cid)
        if self.clause=='Q27.9':
            from representative_old_plan import Script
            self.old_plan=Script(self.cid)
        if self.clause=='Q27.8':
            from representative_emergency import CID,Button
            require(self.cid==CID and row['params']['simulated_event']=='实体急停'
                    and row['params']['action']=='普通继续','急停按键条件或恢复操作错配')
            self.button=Button()
        self.fault_ms = self.seen_ms = self.last_sample = self.occupied_since = None

    def location(self, ms, pose):
        """在 _truth 发布前调用，保留运动真值、底盘车速、时钟和租约。"""
        require(type(ms) is int and ms == self.next_ms and math.isfinite(pose.x), '定位时钟或姿态')
        if self.switch:
            return self.switch.sample(ms,pose)
        value = location_input(self.elements, pose)
        if self.clause == 'Q27.5' and self.fault_ms is None and pose.x >= 190.:
            self.fault_ms = ms
        gap = self.clause == 'Q27.5' and self.fault_ms is not None and ms-self.fault_ms < 5000
        return dict(input=None if gap else value, suppressed=list(LOCATION) if gap else [], start_ms=self.fault_ms)

    def step(self, ms, pose, *, world=None):
        require(type(ms) is int and ms == self.next_ms
                and all(math.isfinite(getattr(pose, k)) for k in ('x', 'y', 'yaw')), '业务采样时钟或姿态')
        if world is not None:
            require(world['ms'] == ms and not world['manual_triggers'] and not world['event_overrides']
                    and all(not v['error'] and v['origin'] in ('event', 'scene') for v in world['results']),
                    '世界回读时刻、事件错误或手动操作')
        result = dict(ms=ms, cid=self.cid)
        if self.clause=='Q26.8':
            result['freeze_due_ms']=self.pause.step(ms,pose,world)
        if self.conflict is not None:
            require(world is not None, '缺少许可发送与访问记录')
            if self.conflict.count < len(self.conflict.schedule):
                value = self.conflict.step(ms, world['permits'])
            else:
                require(not world['permits']['sends'], '区域许可重复发送')
                value = None
            # 区域消息由 Owner 发送，不能重复发送。这里只补 /up_control。
            result['global_permit'] = value if value and value['topic'] == GLOBAL else None
        if self.clause.startswith('Q24.'):
            data = _measure(self.elements['q24_dock'], self.shape, pose)
            if self.clause == 'Q24.6' and self.fault_ms is None and pose.x >= 190.:
                self.fault_ms = ms
            if self.fault_ms is not None:
                data.update(input_m=None, interrupted_ms=self.fault_ms)
            if self.clause == 'Q24.1':
                data.update(area='A', inside=180. <= pose.x < 210. and 367. <= pose.y < 373., road_tag=None)
            data.update(topic=TOPIC, direction='仅左侧' if self.clause == 'Q24.5' else '全方向',
                        expected_mps=expected(data['input_m']) if data['input_m'] is not None else None)
            result['dock'] = data
        if self.clause.startswith('Q25.'):
            require(world is not None, '缺少侧方目标真值')
            agents = world['entities']
            require(not agents or len(agents) == 1 and agents[0]['id'] == PERSON
                    and agents[0]['source'] == 'S' and agents[0]['script_id'] == 25
                    and agents[0]['kind'] == 'pedestrian', '侧方世界对象发生变化')
            view = side_observation(self.elements['q25_area'], pose, self.shape, agents)
            if not view['occupied']:
                self.occupied_since = None
            elif self.occupied_since is None:
                self.occupied_since = ms
            result['side'] = dict(view, occupied_since_ms=self.occupied_since,
                                  contact=bool(world['ego_contacts']),
                                  occupied_ms=ms-self.occupied_since if self.occupied_since is not None else 0)
        if self.clause.startswith('Q27.'):
            result['location'] = self.location(ms, pose)
        if self.clause=='Q27.8':
            result['emergency']=self.button.step(ms,pose)
        if self.clause=='Q27.9':
            result['old_plan']=self.old_plan.step(ms,pose)
        self.next_ms += 50
        return result

    def sample(self, ms, sample):
        """Sensor.step 后、检测报文与预测构造前使用。保留原始 sample 与换号对照。"""
        require(self.clause == 'Q25.7' and type(ms) is int and ms == self.next_ms-50
                and ms == (0 if self.last_sample is None else self.last_sample+50), '非换号条件或样本时序')
        require(sample is not None and sample.ms == ms, '换号样本缺失或延迟')
        ids = [v['id'] for v in sample.objects]
        require(ids in ([], [PERSON]), '非预期感知目标')
        self.last_sample = ms
        if ids:
            if self.seen_ms is None:
                self.seen_ms = ms
            else:
                return rename(sample, PERSON, ALT_PERSON)
        return sample
