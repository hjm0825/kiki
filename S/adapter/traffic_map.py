"""Project the frozen business layer into the input consumed by move_base."""
import json


def project(source, run, elements):
    enabled = {k: v for k, v in elements.items() if v.get('enabled', True)}
    if not any(v['kind'] == 'traffic' for v in enabled.values()):
        return source, None
    doc = json.loads(source.read_bytes())
    features = doc['features']
    ids = {f['properties']['id'] for f in features}
    for key, item in enabled.items():
        kind = item['kind']
        if kind == 'traffic':
            ident = 's_' + str(item['zone'])
            ring = list(item['points'])
            if ring[-1] != ring[0]:
                ring.append(ring[0])
            properties = dict(id=ident, name='traffic', type=0)
            geometry = dict(type='Polygon', coordinates=[ring])
        elif kind == 'stop':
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
    expected = []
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
    graph['traffic'] = sorted(actual, key=lambda v: v['id'])
    if graph['traffic'] != expected:
        diff['traffic'] = dict(expected=expected, actual=graph['traffic'])
