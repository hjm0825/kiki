from copy import deepcopy
import gzip
import json

import pytest

from formal_permit_scene import validate,positions
from formal_permits import disposition
from formal_scene import _source
from map_scenes import scene_documents
from pilot_yard import generate
from probes.formal_permit_scene_check import private
from site_map import SiteMap


@pytest.fixture(scope='module')
def data(tmp_path_factory):
    rows = [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if r['category']=='S05']
    config = json.loads((_source().parents[1]/'formal/preflight.json').read_bytes())
    site = SiteMap.publish(tmp_path_factory.mktemp('traffic'),generate())
    return rows,config,site


def test_both_entries(tmp_path,data):
    rows,config,site = data
    counts = {'1':0,'2':0}
    for i,r in enumerate(rows,1):
        if disposition(r)!='单次访问':
            with pytest.raises(ValueError):
                positions(r)
            continue
        store,scene,snap,binding = private(tmp_path,site,r,config,i)
        meta = validate(store,site,scene,r,snap,binding)
        entry = r['params']['entry']
        counts[entry] += 1
        assert meta['roads']==['pilot_traffic' if entry=='1' else 'pilot_traffic2']
        y = 410.+10*int(entry)
        assert snap['start_pose'][1]==pytest.approx(y) and snap['goal_pose'][1]==pytest.approx(y)
    assert counts=={'1':10,'2':10}


def test_cannot_exchange_entry(tmp_path,data):
    rows,config,site = data
    first = rows[0]
    other = next(r for r in rows if r['params']['entry']=='2' and disposition(r)=='单次访问')
    store,scene,snap,binding = private(tmp_path,site,other,config,1)
    bad = deepcopy(snap)
    bad['business']['elements']['A']['entries']['entry2']='A1'
    with pytest.raises(ValueError,match='业务快照'):
        validate(store,site,scene,other,bad,binding)
    with pytest.raises(ValueError,match='goal_wgs84'):
        validate(store,site,scene,other,dict(snap,goal_wgs84=[0.,0.]),binding)
    docs = scene_documents(site,scene.name,positions(first),scene.traffic_path.name)
    docs[0].write(scene.scenario_path,encoding='utf-8')
    with pytest.raises(ValueError,match='原生入口'):
        validate(store,site,scene,other,snap,binding)
