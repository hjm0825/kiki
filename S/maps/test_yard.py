import math

import pytest

from business_editor import topology
from map_store import MapStore
from site_map import SiteMap
from test_business_editor import call
from yard import generate, series, DEFAULTS, JUNCTIONS


def test_yard_reopen(tmp_path):
    store=MapStore(tmp_path)
    assert call(store,'yard_defaults')['parameters']==DEFAULTS
    call(store,'yard',name='园区',parameters={'channel':1.8})
    saved=call(store,'publish',1)
    site=SiteMap.load(tmp_path,saved['bundle_id'])
    info=call(MapStore(tmp_path),'read',2)['yard']
    assert info==site.source.document['s_yard']
    assert info['parameters']==dict(DEFAULTS,channel=1.8)
    assert len({z['id'] for z in info['zones'] if z['road'] in site.source.references})==9
    assert set(info['junctions'])==set(JUNCTIONS)
    assert not topology(site.source)['disconnected']
    mapping=site.audit['mapping']
    outer=info['routes']['outer']
    for name,keys in info['routes'].items():
        if name!='outer':
            assert set(mapping[keys[0]]['predecessor']) & set(outer)
            assert set(mapping[keys[-1]]['successor']) & set(outer)
        else:
            keys=keys+[keys[0]]
        for a,b in zip(keys,keys[1:]):
            assert b in mapping[a]['successor'] and a in mapping[b]['predecessor']
    assert set(site.audit['issues'])=={'static','taper_in','taper_out'}
    with pytest.raises(ValueError,match='借道'):
        site.road_pose(155,330)
    assert site.road_pose(240,250)[0]==240


def test_yard_parameters():
    model=generate(straight=200.,lanes=3,lane_width=3.5,bend_degrees=60.,bend_radius=20.,
                   entrance=4.,channel=1.8,taper=19.,cross_degrees=60.,turn_radius=10.,
                   dock_offset=3.,dock_width=5.,door_width=2.,door_depth=8.)
    refs=model.references
    def length(key):
        return math.dist(refs[key]['points'][0],refs[key]['points'][-1])
    assert length('static')==200 and refs['static']['width']['projected']==[8.75,1.75]
    assert length('bend_0')==pytest.approx(20)
    assert length('ordinary_through')==pytest.approx(20*math.sqrt(3))
    assert length('warehouse_door')==8 and length('taper_in')==19
    assert refs['taper_in']['width']['stations']==[[0,2,2],[1,.9,.9]]
    assert refs['dock']['width']['projected']==[2.5,2.5]
    assert model.supplement['buildings'][0]['outline'][0][1]==143
    assert series(1.6,2.6,.1)==[i/10 for i in range(16,27)]
    with pytest.raises(ValueError):
        series(1.6,2.6,.3)
    for args in ({'lanes':1.5},{'door_depth':0},{'turn_radius':20,'cross_degrees':45}):
        with pytest.raises(ValueError):
            generate(**args)
