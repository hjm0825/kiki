"""Project the frozen business layer into the input consumed by move_base."""
import json


DISTANCE_TOPIC = '/environment/static_obs/distance'


def dock_input(item, state, shape):
    """Q24.2 仅并行段发送精确分档值。实测几何独立保留，离开后继续真实测距。"""
    from .adapter_core import convex_polygons_distance, _point_segment_distance
    from .editable_world import ego_box
    body = ego_box(state, shape)
    a, b = item['points']
    slab = [a,b,[b[0],b[1]+1.],[a[0],a[1]+1.]]
    distance = convex_polygons_distance(body,slab)
    xs = [p[0] for p in body]
    parallel = max(xs)>=a[0] and min(xs)<=b[0]
    # 前后角同距时保留两处，端点投影在车身边上时保留边名。
    names = ('右后','右前','左前','左后')
    nearest = [name for p,name in zip(body,names)
               if abs(_point_segment_distance(p,a,b)-distance)<1e-8]
    return dict(kind='platform', side='左', source='S模拟精确输入' if parallel else 'S轮廓复算',
                parallel=parallel, measured_m=distance, nearest=nearest or ['侧边或端面'],
                input_m=item['distance'] if parallel else distance)


def side_observation(area, state, shape, traffic):
    """Q25.4 只复算 S 真值，不代发交叉放行、停车或限速命令。"""
    from .adapter_core import convex_polygons_distance, map_to_base
    from .editable_world import ego_box, box
    from .scene_events import inside
    target = next((t for t in traffic if t['kind']=='pedestrian' and t.get('source')=='S'
                   and t.get('script_id')==25),None)
    active = inside((state.x,state.y),area['points'])
    extent = area['distance']
    end, start = shape['front'], -shape['rear']
    y = shape['left']
    result = dict(kind='obs_check', source='S真值复算', active=active, occupied=False,
                  base_polygon=[[start,y],[end,y],[end,y+extent],[start,y+extent]],
                  rule_limit_mps=area['speed'], release_delay_ms=0, target=None,
                  measured_m=None, algorithm_ack=None)
    if target is not None:
        corners = box(target)
        d = convex_polygons_distance(ego_box(state,shape),corners)
        local = [map_to_base(pt,state) for pt in corners]
        # 保留原始实测值。等号只容忍浮点计算误差，不把侧偏修正为标称距离。
        alongside = min(p[0] for p in local)<=end and max(p[0] for p in local)>=start
        result.update(target=target['id'], measured_m=d, alongside=alongside,
                      occupied=active and alongside and min(p[1] for p in local)>=y and d<=extent+1e-9)
    return result


def _pilot_projection(features, ids, enabled):
    """只在专项试跑的运行副本写入业务标识，原图和基础道路几何保持不变。"""
    expected = []
    for key, kind, category, code in (('q24_dock','dock','platform',1),
                                      ('q25_area','obs_check','obs_check',1),
                                      ('q27_gps','location','location',11)):
        item = enabled.get(key)
        if not item or item['kind'] != kind:
            continue
        ring = list(item['points'])
        ident = 'S_'+category+'_'+key
        props = dict(id=ident, name=category, type=code, category=category)
        if ident in ids:
            raise ValueError('场景业务区域编号冲突 '+ident)
        ids.add(ident)
        if kind == 'dock':
            # 只有道路 limit.other.scene 会进 P1 的月台分支，区域另录。
            edges = [f['properties'] for f in features if f['properties']['id']==item['road']
                     and f['geometry']['type']=='LineString']
            if len(edges)!=1 or item['mode']!='exact':
                raise ValueError('月台缺少试跑直道或精确距离')
            tags = edges[0].setdefault('selfDefine', {})
            if tags.setdefault('scene','platform') != 'platform':
                raise ValueError('月台与已有道路场景冲突')
            expected.append(dict(id=item['road'], scene='platform'))
            ring += [[x,y+1.] for x,y in reversed(item['points'])]
            props.update(height=1., safety_distance=0., stage=0)
        elif kind == 'obs_check':
            props['selfDefine'] = dict(side=item['mode'], extent_m=str(item['distance']),
                                       actor='pedestrian', speed_mps=str(item['speed']), hold_s='0')
        elif item.get('mode')!='gps':
            raise ValueError('定位区类型不符')
        if ring[-1] != ring[0]:
            ring.append(ring[0])
        features.append(dict(type='Feature', properties=props,
                             geometry=dict(type='Polygon', coordinates=[ring])))
        expected.append(dict(id=ident, name=category, type=code, category=category,
                             points=ring, other=props.get('selfDefine',{})))
    return expected


def project(source, run, elements, *, pilot=False):
    enabled = {k: v for k, v in elements.items() if v.get('enabled', True)}
    traffic = any(v['kind'] == 'traffic' for v in enabled.values())
    if not traffic and not (pilot and enabled.keys() & {'q24_dock','q25_area','q27_gps'}):
        return source, None
    doc = json.loads(source.read_bytes())
    features = doc['features']
    ids = {f['properties']['id'] for f in features}
    expected = _pilot_projection(features, ids, enabled) if pilot else []
    for key, item in enabled.items():
        kind = item['kind']
        if kind == 'traffic':
            ident = 's_' + str(item['zone'])
            ring = list(item['points'])
            if ring[-1] != ring[0]:
                ring.append(ring[0])
            properties = dict(id=ident, name='traffic', type=0)
            geometry = dict(type='Polygon', coordinates=[ring])
        elif kind == 'stop' and traffic:
            ident = 'S_stop_' + key
            properties = dict(id=ident, name='stop', yaw=0.)
            geometry = dict(type='Point', coordinates=item['points'][0])
        else:
            continue
        if ident in ids:
            raise ValueError('场景业务元素与路网编号冲突 ' + ident)
        ids.add(ident)
        features.append(dict(type='Feature', properties=properties, geometry=geometry))
    path = run / 'traffic-map.json'
    path.write_text(json.dumps(doc, allow_nan=False, ensure_ascii=False))
    # Include existing features in both checks. move_base sees all of them.
    for f in features:
        p, g = f['properties'], f['geometry']
        if g['type'] == 'Polygon' and p.get('name') == 'traffic':
            expected.append(dict(id=p['id'], name='traffic', type=p['type'],
                                 points=[pt[:2] for pt in g['coordinates'][0]]))
        elif g['type'] == 'Point' and p.get('name') == 'stop':
            expected.append(dict(id=p['id'], name='stop', points=[g['coordinates'][:2]]))
    return path, sorted(expected, key=lambda v: v['id'])


def compare(msg, expected, graph, diff):
    if expected is None:
        return
    actual = [dict(id=a.id, name=a.name, type=a.type, points=[[p.x, p.y] for p in a.points])
              for a in msg.areas if a.name == 'traffic']
    actual.extend(dict(id=n.id, name=n.name, points=[[n.point.x, n.point.y]])
                  for n in msg.nodes if n.name == 'stop')
    areas = {r['id'] for r in expected if 'category' in r}
    roads = {r['id'] for r in expected if 'scene' in r}
    if areas:
        actual.extend(dict(id=a.id, name=a.name, type=a.type, category=a.category,
                           points=[[p.x,p.y] for p in a.points], other={k.key:k.value for k in a.other})
                      for a in msg.areas if a.id in areas)
    if roads:
        actual.extend(dict(id=e.id, scene=tag.value)
                      for e in msg.edges if e.id in roads for tag in e.limit.other if tag.key=='scene')
    graph['traffic'] = sorted(actual, key=lambda v: v['id'])
    if graph['traffic'] != expected:
        diff['traffic'] = dict(expected=expected, actual=graph['traffic'])
