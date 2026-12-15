"""S03 在首次装载失败时直接读取地图，不触发同进程换图。"""
from pathlib import Path
import json
import hashlib
import sys
import probe as p

case = sys.argv[1]
data = {'empty':'', 'missing_features':'{"name":"bad"}', 'invalid_json':'{'}[case]
try:
    p.boot(data)
    graph = p.wait(p.maps.call_async(p.GetRouteMap.Request())).routemap
    assert not (graph.nodes or graph.edges or graph.areas)
    topics = p.received['/json_route_map']
    before = len(topics)
    assert p.spin(3, lambda:len(topics)>before)
    assert topics[-1]==graph
    p.request(case)
    assert p.rows[-1]['fault']==3001 and not p.rows[-1]['edges']
    health = [h for h in p.received['/diagnostics/module_health'] if h.module_id=='map_server']
    p.record('initial',counts=[len(graph.nodes),len(graph.edges),len(graph.areas)],
             sha256=hashlib.sha256(json.dumps(p.message_to_ordereddict(graph),sort_keys=True).encode()).hexdigest(),
             topic_equals_service=True, mb_loads=(p.log/'move_base.log').read_text(errors='replace').count(
                 '[move_base]: move_base:got route map'),
             diagnostics=[[h.health,[i.code for i in h.issues if i.active]] for h in health])
finally:
    p.finish()
(Path(__file__).parent/('cold-'+case+'.json')).write_text(json.dumps(p.rows,indent=2)+'\n')
