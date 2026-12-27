from copy import deepcopy
import json
import pytest

from formal_archive_inputs import restore
from formal_scene_readback import identity
from formal import digest
from probes.formal_s03_archive_check import workspace,archive
from release_store import fingerprint
from test_formal_s03_scene import DOCS,rows


def test_sealed_inputs(tmp_path,rows):
    cfg = json.loads((DOCS/'formal/preflight.json').read_bytes())
    src = tmp_path/'source'
    directory = src/'native-profile/data/scenario/Catalogs'
    directory.mkdir(parents=True)
    cfg['simulation']['catalogs_sha256'] = fingerprint(directory)
    state = tmp_path/'local'
    api,site = workspace(state,src,cfg)
    row = rows[211]
    pair,snap,binding,info = archive(api,site,row,cfg)
    actual = json.loads(json.dumps(dict(snap,**pair)))
    opened,scene = restore(state,actual,binding)
    m = dict(snapshot=actual,binding=binding,mode='formal',formal=info,campaign=dict(cid=digest(row)))
    assert identity(m,row,site=opened,scene=scene)==info
    pair2,_,_,_ = archive(api,site,rows[212],cfg)
    for fields in [dict(scene_digest=pair['native_scene_digest']),pair2,
                   dict(native_scene_digest='a'*64),dict(barriers=[]),dict(goal_pose=[240,370,1])]:
        with pytest.raises(ValueError):
            restore(state,dict(actual,**fields),binding)
    for key in ['control','planning']:
        bad = deepcopy(binding)
        bad[key]['values'].clear()
        with pytest.raises(ValueError):
            restore(state,actual,bad)
    scene.traffic_path.write_bytes(b'<traffic/>')
    with pytest.raises(ValueError,match='快照资源已改变'):
        restore(state,actual,binding)
