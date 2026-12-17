"""Prepare an isolated native scenario and translate TAD traffic truth to ROS inputs."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
from xml.etree import ElementTree as ET
from pyproj import Geod
from ego_geometry import expected, scene_geometry, validate_scene

_GEODESIC = Geod(ellps='WGS84')

def grid_yaw(city, lon, lat, enu):
    """Convert a TAD true-east azimuth to the projected ROS map heading."""
    x,y = city.xy(lon,lat)
    ahead_lon,ahead_lat,_ = _GEODESIC.fwd(lon,lat,90.-math.degrees(enu),1.)
    fx,fy = city.xy(ahead_lon,ahead_lat)
    return math.atan2(fy-y,fx-x)


def native_pose(city, x, y, yaw):
    """Use the same WGS84 forward-point bearing as ReplayMap.pose."""
    here = city.wgs84(x,y)
    ahead = city.wgs84(x+math.cos(yaw), y+math.sin(yaw))
    bearing,_,_ = _GEODESIC.inv(*here,*ahead)
    return (*here, math.remainder(math.radians(90.-bearing),math.tau))


def lonlat(value):
    parts = [float(n) for n in value.split(',')]
    if len(parts) < 2 or not all(math.isfinite(n) for n in parts):
        raise ValueError('场景包含无效的地理坐标')
    return parts[:2]


def apply_navigation_goal(planner, goal_wgs84):
    """Apply the confirmed 2D goal to both Tencent planner representations."""
    if not isinstance(goal_wgs84, (list, tuple)) or len(goal_wgs84) != 2 or not all(
            type(n) in (int, float) and math.isfinite(n) for n in goal_wgs84):
        raise ValueError('导航目标必须是有效的经纬度')
    lon, lat = goal_wgs84
    if abs(lon) > 180 or abs(lat) > 90:
        raise ValueError('导航目标超出有效经纬度范围')
    for ego in [planner, *planner.findall('egolist/egoinfo')]:
        route = ego.find('route')
        if route is None:
            continue
        previous = route.get('end', '').strip()
        if previous and lonlat(previous) == [lon, lat]:
            continue
        destination = f'{lon:.15g},{lat:.15g},0'
        route.set('end', destination)
        path = ego.find('InputPath')
        if path is not None:
            points = [pt for pt in path.get('points', '').split(';') if pt.strip()]
            if not points:
                points.append(route.get('start', ''))
            if len(points) > 1 and previous:
                points[-1] = destination
            else:
                points.append(destination)
            path.set('points', ';'.join(points))


def scene_task(scene, city, vehicle, goal_wgs84=None):
    doc = ET.parse(scene.scenario_path)
    planner = doc.find('planner')
    if planner is None or len(planner.findall('egolist/egoinfo')) > 1:
        raise ValueError('请选择只有一个主车任务的城区场景')
    if goal_wgs84 is not None:
        apply_navigation_goal(planner, goal_wgs84)
    ego = planner.find('egolist/egoinfo')
    if ego is None:
        ego = planner
    geometry = None
    if 'dimensions' in vehicle:
        geometry = expected(vehicle)
        # Bundled legacy examples omitted both fields. Supply them in the private copy only.
        if scene_geometry(doc, geometry)['status'] != 'absent':
            validate_scene(doc, geometry)
    route = ego.find('route')
    if route is None or route.get('type') != 'start_end':
        raise ValueError('主车缺少可执行的起终点路线')
    start_geo = lonlat(route.attrib['start'])
    yaw = grid_yaw(city,*start_geo,float(ego.findtext('theta', '0')))
    start = city.xy(*start_geo)
    if not route.get('end'):
        raise ValueError('请先在地图上选择并确认导航目标')
    goal_geo = lonlat(route.attrib['end'])
    goal = city.xy(*goal_geo)
    if 'envelope_m' in vehicle:
        from start_area import assess
        assess(city,(*start,yaw),vehicle['envelope_m'])
    else:
        city.road_pose(*start)
    initial_speed = float(ego.findtext('start_v', '0'))
    if not 0 <= initial_speed <= vehicle['kinematics']['maximum_speed_mps']:
        raise ValueError(f'场景起步速度 {initial_speed} m/s 超出 T100 模型范围')
    if ego.find('ControlPath') is not None or ego.findtext('trajectory_enabled', 'false').lower() == 'true':
        raise ValueError(f'{scene.name} 的主车使用预设控制轨迹，请在编辑器中改为规划导航任务')
    path = ego.find('InputPath')
    waypoints = [city.xy(*lonlat(v)) for v in path.attrib['points'].split(';') if v] if path is not None else []
    if waypoints and (math.dist(waypoints[0], start) > .2 or math.dist(waypoints[-1], goal) > .2):
        raise ValueError('任务路径两端与主车路线不一致')
    via=waypoints[1:-1]
    return dict(ego_geometry=geometry, start_pose=[*start, yaw], goal_pose=city.road_pose(*goal), goal_wgs84=goal_geo,
                waypoints=[city.road_pose(*pt) for pt in via], start_speed=initial_speed,
                coincident_goal_waypoints=[i for i,p in enumerate(via) if tuple(p)==tuple(goal)])


def traffic_inputs(scene):
    """Keep native IDs, placement, route and trigger definitions with the run."""
    doc = ET.parse(scene.traffic_path)
    routes = {n.get('id'): n.attrib for n in doc.findall('routes/route')}
    events = {n.get('id'): n.attrib for n in doc.findall('scene_event/event')}
    triggers = {'time_trigger', 'ttc_trigger', 'reach_position', 'reach_abs_position',
                'reach_abs_lane', 'distance_trigger', 'velocity_trigger',
                'timeheadway_trigger', 'element_state', 'ego_attach_laneid_custom'}
    actors = []
    for tag, kind, offset in [('vehicles/vehicle', 'vehicle', 0),
                              ('obstacles/obstacle', 'static', 1 << 30),
                              ('pedestrians/pedestrian', 'pedestrian', 2 << 30)]:
        for actor in doc.findall(tag):
            native_id = int(actor.attrib['id'])
            route_id = actor.get('routeID')
            if route_id not in routes:
                raise ValueError(f'{scene.name} 的对象 {native_id} 引用了缺失路线 {route_id}')
            behavior = actor.get('behavior', '')
            if kind == 'vehicle' and behavior not in ('', 'UserDefine', 'TrajectoryFollow',
                                                       'TrafficVehicle', 'TrafficVehicleArterial'):
                raise ValueError(f'{scene.name} 的车辆 {native_id} 行为无法执行：{behavior}')
            event_ids = [i.strip() for i in actor.get('eventId', '').split(',') if i.strip()]
            for eid in event_ids:
                if eid not in events:
                    raise ValueError(f'{scene.name} 的对象 {native_id} 引用了缺失事件 {eid}')
                event = events[eid]
                conditions = [v for k, v in event.items() if re.fullmatch(r'type[0-9]*', k)]
                actions = re.findall(r'(?<![A-Za-z])type:([^,}]+)', event.get('action', ''))
                if not conditions or any(c not in triggers for c in conditions):
                    raise ValueError(f'{scene.name} 的事件 {eid} 包含未知触发条件：{conditions}')
                if not actions or any(a not in ('velocity', 'acc', 'merge', 'lateralDistance') for a in actions):
                    raise ValueError(f'{scene.name} 的事件 {eid} 包含未知动作：{actions}')
            actors.append(dict(id=offset + abs(native_id), native_id=native_id, kind=kind,
                               source=actor.attrib, route=routes[route_id], event_ids=event_ids))
    data = doc.find('data')
    raw_seed = data.get('randomseed') if data is not None else None
    seed = int(raw_seed or 0)
    return dict(scene_objects=actors, traffic_events=list(events.values()),
                traffic_random_seed=seed if seed > 0 else 55, traffic_settings=doc.getroot().attrib)


def timed_inputs(snapshot, step_ms):
    """Index the native scene's absolute simulation-time conditions by SDK tick."""
    indexed = {}
    for event in snapshot['traffic_events']:
        if event.get('conditionNumber', '1') != '1' or event.get('type1') != 'time_trigger':
            continue
        condition = dict(pair.split(':', 1) for pair in event['condition1'].split(','))
        time_ms = float(condition['trigger_time']) * 1000
        if not math.isfinite(time_ms) or time_ms < 0:
            raise ValueError(f"事件 {event['id']} 的仿真时刻无效")
        op = condition.get('equation_op', 'gte')
        step = math.ceil(time_ms / step_ms)
        if op == 'gt':
            step = math.floor(time_ms / step_ms) + 1
        elif op == 'eq' and abs(step * step_ms - time_ms) > 1e-6:
            continue
        elif op not in ('gte', 'eq'):
            continue
        for actor in snapshot['scene_objects']:
            if event['id'] in actor['event_ids']:
                indexed.setdefault(step * step_ms, []).append((actor['id'], event))
    return indexed


def loaded_inputs(path):
    root=path.parent.parent.resolve()
    doc=ET.parse(path)
    paths=[path,root/'revision.json']
    for key in ('traffic','mapfile','environment','sensor','grading'):
        ref=(doc.findtext(key) or '').strip()
        if ref:
            paths.append(path.parent/ref)
    return {str(p.resolve().relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def materialize(scene, destination, manifest, profile=None):
    # Tencent v1 resolves both catalog trees relative to data/scenario/scene.
    root = scene.root
    work = destination/'data/scenario'
    shutil.copytree(root, work)
    src = work/scene.scenario_path.relative_to(root)
    path = work/'scene'/src.name
    doc = ET.parse(src)
    if src != path:
        for key in ('traffic', 'mapfile', 'environment', 'sensor', 'grading'):
            elem = doc.find(key)
            if elem is not None and elem.text:
                elem.text = os.path.relpath(src.parent/elem.text.strip(), path.parent)
    if profile is not None:
        for owner in ('data', 'sys'):
            for folder in ('Catalogs', 'sensors'):
                source = profile/owner/'scenario'/folder
                target = destination/owner/'scenario'/folder
                if source.is_dir() and not target.exists():
                    shutil.copytree(source, target)
    planner = doc.find('planner')
    weather = manifest.get('binding',{}).get('weather')
    if weather:
        from adapter.weather import factory,write_native
        original = (doc.findtext('environment') or '').strip()
        if original and not weather['override_file']:
            if weather != factory():
                raise ValueError('场景已有原生天气文件，请在场景天气中勾选仅覆盖运行副本并保存')
            manifest['weather_source'] = 'original'
        else:
            if original:
                manifest['original_weather'] = dict(file=original,sha256=hashlib.sha256(
                    (path.parent/original).read_bytes()).hexdigest())
            ref = doc.find('environment')
            if ref is None:
                ref = ET.SubElement(doc.getroot(),'environment')
            ref.text = 's-weather.xml'
            index = 0
            while (path.parent/ref.text).exists():
                index += 1
                ref.text = f's-weather-{index}.xml'
            write_native(path.parent/ref.text, weather)
            manifest['weather_source'] = 'generated'
    goal = manifest['snapshot'].get('goal_wgs84')
    geometry = manifest['snapshot'].get('ego_geometry')
    if geometry:
        if scene_geometry(doc, geometry)['status'] == 'absent':
            scene_geometry(doc, geometry, fix=True)
        validate_scene(doc, geometry)
    if goal is not None:
        apply_navigation_goal(planner, goal)
    planner.set('type', 'car')
    planner.set('name', 'T100')
    for node in planner.iter('ego'):
        node.attrib.update(type='car', name='T100', group='Ego_001')
    doc.write(path, encoding='utf-8', xml_declaration=True)
    if 'native_scene_digest' in manifest['snapshot']:
        manifest['loaded_inputs']=loaded_inputs(path)
        if manifest['loaded_inputs']['revision.json']!=manifest['snapshot']['scene_digest']:
            raise ValueError('加载副本与已冻结场景不一致')
    path.with_suffix('.t100.json').write_text(json.dumps(manifest, ensure_ascii=False))
    return path


class VehicleCenters:
    """Match native traffic cars to the exact vehicle catalogs available during reset."""

    def __init__(self, scenario, scene_objects):
        self.names = {o['native_id']: o['source'].get('vehicleType') for o in scene_objects
                      if o['kind'] == 'vehicle'}
        self.models = {}
        self.resolved = {}
        for owner in ('sys', 'data'):
            path = scenario.parents[3]/owner/'scenario/Catalogs/Vehicles/VehicleCatalog.xosc'
            for model in ET.parse(path).iter('Vehicle'):
                model_id = model.find("Properties/Property[@name='model_id']")
                if model_id is None:
                    continue
                box = model.find('BoundingBox')
                shape = tuple(float(box.find('Dimensions').attrib[k]) for k in ('length','width','height'))
                offset = float(box.find('Center').attrib['x'])
                record = (model.attrib['name'], shape, offset)
                self.models.setdefault(int(model_id.get('value')), set()).add(record)

    def offset(self, item):
        shape = (item.length, item.width, item.height)
        key = (item.id, item.type, shape)
        if key not in self.resolved:
            name = self.names.get(item.id)
            offsets = {offset for model, dims, offset in self.models.get(item.type, ())
                       if (not name or model == name) and max(abs(a-b) for a,b in zip(dims,shape)) < .002}
            if len(offsets) != 1:
                raise ValueError(f'原生车辆 {item.id} 的型号或尺寸与本次车辆目录不匹配：{name}, type={item.type}, {shape}')
            self.resolved[key] = offsets.pop()
        return self.resolved[key]


def traffic_objects(message, city, centers):
    result = []
    for kind, objects, base in [('vehicle', message.cars, 0),
                                ('static', message.staticObstacles, 1 << 30),
                                ('pedestrian', message.dynamicObstacles, 2 << 30)]:
        for item in objects:
            native_id = int(item.id)
            if abs(native_id) >= 1 << 30 or (native_id < 0 and kind != 'pedestrian'):
                raise ValueError(f'交通对象标识超出 ROS 消息范围：{native_id}')
            anchor = city.xy(item.x, item.y)
            # v1 publishes a traffic car's raw rear-axle anchor. Its internal footprint
            # uses Catalog_Rear2Center_North (BoundingBox/Center.x) along ENU heading.
            # Other TRAFFIC lists use their reported object position directly.
            offset = centers.offset(item) if kind == 'vehicle' else 0.
            azimuth = 90. - math.degrees(item.heading)
            lon, lat, _ = _GEODESIC.fwd(item.x, item.y, azimuth, offset)
            x, y = city.xy(lon, lat)
            result.append(dict(id=base + abs(native_id), native_id=native_id, kind=kind,
                               native_type=item.type, native_lon=item.x, native_lat=item.y,
                               native_yaw=item.heading, anchor_x=anchor[0], anchor_y=anchor[1],
                               center_offset_m=offset, x=x, y=y, yaw=grid_yaw(city,lon,lat,item.heading),
                               length=item.length, width=item.width,
                               height=item.height, speed=getattr(item, 'v', 0.0)))
    if len({o['id'] for o in result}) != len(result):
        raise ValueError('原生交通消息存在重复对象')
    return result
