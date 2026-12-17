"""Read the same approach, two junction movements and a width change from both engines."""
import json
import shutil
import uuid

from business_map import BusinessMap, canonical
from city_map import NORMAL_EDGE
from road_export import export
from site_map import SiteMap


def fixture():
    nodes = dict(a=[0,0],b=[100,0],c=[115,0],d=[115,15],e=[150,0],f=[115,60],g=[0,40],h=[50,40])
    features = [dict(type='Feature',properties=dict(id=k,name=k,yaw=0.),
                     geometry=dict(type='Point',coordinates=pt)) for k,pt in nodes.items()]
    for name, start, end in [('approach','a','b'),('through','b','c'),('left','b','d'),
                             ('exit','c','e'),('north','d','f'),('taper','g','h')]:
        inner = [[108.28427,0],[115,6.71573]] if name=='left' else []
        left = int(name=='approach')
        props = dict(NORMAL_EDGE, id=name,name=name,startid=start,endid=end,
                     lanewidth=3.,leftlanenum=left,roadwidth=3.*(1+left))
        features.append(dict(type='Feature',properties=props,geometry=dict(
            type='MultiPoint' if inner else 'LineString',coordinates=[nodes[start],*inner,nodes[end]])))
    extra = dict(references=dict(through=dict(junction='fork'), left=dict(junction='fork'),
                                 taper=dict(boundary=[[0.,1.5,1.5],[1.,2.5,2.5]])))
    return BusinessMap(canonical(dict(type='FeatureCollection',features=features)), extra)


def probe(control, app, edited=False, calibration=None):
    from straight import hadmap, read_map, scene_copy
    from timing import wait_until
    out = control.root.parent
    model = calibration or (BusinessMap.read(out/'map.json',json.loads((out/'simulation.json').read_bytes()))
             if edited else fixture())
    xml, report = export(model)
    path = out/'source.xodr'
    path.write_bytes(xml)
    (out/'audit.json').write_bytes(canonical(report))
    (out/'map.json').write_bytes(model.raw)
    read_map(out/'map.json',out/'gp.json',31)
    result = hadmap(app, out, path, links=True)
    counts = {k:len(v.get('array',[])) for k,v in result.items() if isinstance(v,dict)}
    site = SiteMap.publish(control.state, model)
    data = control.state/'desktop/userdata/data/scenario'
    shutil.copyfile(site.bundle.xodr_path, data/'hadmap'/site.name)
    scene_copy(control, site, site.name, goal_x=35 if edited else 90)
    args = dict(scene_id=3, ego='Ego_001', defaults_revision=0)
    control.scene_config(dict(args, action='create', request_id='new', revision=0))
    token = uuid.uuid4().hex
    control.prepare_v2(dict(mode='manual', request_id=token, scene_id=3, revision=1))
    job = control.sessions[token]
    assert job.manifest['snapshot']['bundle_id'] == site.bundle.identity
    assert control.config(site.bundle.identity)['native_map'] == site.name
    control.start(dict(token=token))
    try:
        wait_until(control, job, 5500)
    finally:
        control.stop(dict(token=token))
    if job.error:
        raise RuntimeError(job.error)
    run = control.runs/token
    sdk = json.loads((run/'sdk-execution.json').read_bytes())
    actual = json.loads((run/'map-readback.json').read_bytes())
    assert not actual['differences'] and sdk['task_start_ms'] is not None
    lines = [line.split('got route map')[-1] for line in (run/'native-planning.log').read_text(
        errors='replace').splitlines() if '[route_planner_node]' in line and 'got route map' in line]
    assert lines, '缺 GP 回执'
    assert control.replay_map(site.bundle.identity).name == site.name
    city = control.prepare(dict(scene_id=2,record=False))
    assert control.sessions[city['token']].manifest['snapshot']['bundle_id'] == control.city.bundle.identity
    control.release(city)
    return dict(counts=counts, token=token, bundle=site.bundle.identity, source=model.identity, steps=sdk['steps'],
                task_ms=sdk['task_start_ms'],gp=lines,switched_back=True)
