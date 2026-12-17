"""Reconcile the native road and lane-link tables with the actual P1 service and GP log."""
import json
import math
from pathlib import Path
import re
import sys


def check(out):
    load = lambda path: json.loads(path.read_bytes())
    result = load(out/'result.json')['roads']
    run = out/'S/runs/tad-sim/runs'/result['token']
    assert load(out/'before.json') == load(out/'after.json')
    assert result['steps'] and result['switched_back']
    report = load(out/'audit.json')
    assert set(report['issues']) == {'taper'}
    world = load(out/'hadmap.json')
    service = load(run/'route-map-service.json')
    topic = load(run/'map-readback.json')
    assert not service['differences'] and not topic['differences'] and service['graph'] == topic['graph']
    assert topic['bundle_id'] == result['bundle']
    mapping = report['mapping']
    graph = service['graph']
    gp = [s for s in (run/'native-planning.log').read_text(errors='replace').splitlines()
          if '[route_planner_node]' in s and re.search('got route map : 8 nodes 6 edges 0 areas', s)]
    assert gp and len(graph['edges']) == 6 and len(graph['nodes']) == 8
    rows = {}
    boundary = {b['id']: b['array'] for b in world['getalllaneboundarydata']['array']}
    road = {r['roadid']: r for r in world['getallroaddata']['array']}
    links = world['getalllanelinkdata']['array']
    for edge in graph['edges']:
        key = edge['id']
        ref = mapping[key]
        rid, lane = ref['road'], ref['lane']
        src, dest = [graph['nodes'][edge[k]][:2] for k in ('start','end')]
        if ref['junction'] > 0:
            before, after = [mapping[ref[d][0]] for d in ('predecessor','successor')]
            link, = [x for x in links if (x['frid'],x['fid'],x['trid'],x['tid'],x['junctionid']) ==
                     (before['road'],before['lane'],after['road'],after['lane'],ref['junction'])]
            center = link['array']
            observed = dict(link=link['id'], start=before['road'], end=after['road'],
                            width=None, speed=None)
        else:
            assert rid in road
            lanes = sorted((x for x in world['getalllanedata']['array'] if x['rid']==rid),
                           key=lambda x:-x['id'])
            assert len(lanes) == edge['left']+edge['right']+1
            match, = [x for x in lanes if x['id'] == lane]
            center = match['array']
            outer = [boundary[lanes[0]['lbid']],boundary[lanes[-1]['rbid']]]
            widths = [[round(math.hypot(side[i]['x']-p[0],side[i]['y']-p[1]),3) for side in outer]
                      for i,p in [(0,src),(-1,dest)]]
            expected = [[4.5,1.5],[4.5,1.5]] if key=='approach' else [[1.5,1.5],[1.5,1.5]]
            if key=='taper':
                expected[-1] = [2.5,2.5]
            assert all(abs(a-b)<.005 for u,v in zip(widths,expected) for a,b in zip(u,v)), widths
            observed = dict(road=rid, lane=lane, width=widths, speed_field_sl=match['sl'])
        error = max(math.dist([sample['x'],sample['y']],pt) for sample,pt in
                    [(center[0],src),(center[-1],dest)])
        assert error < .005
        rows[key] = dict(native=observed, service=edge, endpoint_error_m=error,
                         issues=report['issues'].get(key,[]))
    return dict(run_id=result['token'], bundle=result['bundle'], steps=result['steps'],
                switched_back=True, planner_log=gp, graph_matches_topic=True, roads=rows)


if __name__ == '__main__':
    print(json.dumps(check(Path(sys.argv[1])), indent=2, ensure_ascii=False))
