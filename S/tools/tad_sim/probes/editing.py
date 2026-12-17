"""Desktop import source, also used as an independent reference for checking exports."""
from business_map import BusinessMap,canonical
from city_map import NORMAL_EDGE


def fixture():
    features=[dict(type='Feature',properties=dict(id=k,name=k,yaw=0.),
                   geometry=dict(type='Point',coordinates=p))
              for k,p in dict(a=[0,0],b=[40,0],c=[60,0],d=[90,30]).items()]
    for ident,start,end,points in [('road','a','b',[[0,0],[40,0]]),('bridge','b','c',[[40,0],[60,0]]),
                                    ('bend','c','d',[[60,0],[77,0],[90,13],[90,30]])]:
        props=dict(NORMAL_EDGE,id=ident,name=ident,startid=start,endid=end,lanewidth=4.,roadwidth=4.)
        features.append(dict(type='Feature',properties=props,geometry=dict(
            type='LineString' if len(points)==2 else 'MultiPoint',coordinates=points)))
    return BusinessMap(canonical(dict(type='FeatureCollection',features=features)))


def check(out):
    from business_map import parse,sha
    from site_map import graph_diff,curve_error
    from road_export import sampled
    from business_editor import topology
    result=parse((out/'result.json').read_bytes())['editing']
    run=out/'S/runs/tad-sim/runs'/result['token']
    model=BusinessMap.read(out/'map.json',parse((out/'simulation.json').read_bytes()))
    assert result['source']==model.identity and not topology(model)['disconnected']
    topic=parse((run/'map-readback.json').read_bytes())['graph']
    service=parse((run/'route-map-service.json').read_bytes())['graph']
    assert topic==service and not graph_diff(model,topic)
    assert (out/'before.json').read_bytes()==(out/'after.json').read_bytes()
    road=model.references['road']
    assert road['width']['projected']==[1.25,1.25] and road['maxspeed']==.8 and road['markings']==['broken']
    assert len(model.supplement['buildings'])==1
    ref=model.references['bend']
    assert ref['points'][1]!=fixture().references['bend']['points'][1]
    points=next(e['points'] for e in service['edges'] if e['id']=='bend')
    return dict(result,original=fixture().source_sha256,exported=sha(model.raw),protected_unchanged=True,
                topic_matches_service=True,edges=[{k:v for k,v in e.items() if k!='points'} for e in service['edges']],
                control=ref['points'][1],sample_count=len(points),maximum_separation_m=curve_error(sampled(ref),points))


if __name__=='__main__':
    import sys
    from pathlib import Path
    sys.stdout.buffer.write(fixture().raw if len(sys.argv)==1 else canonical(check(Path(sys.argv[1]))))
