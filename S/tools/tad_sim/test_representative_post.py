"""同一锁定录制比对历史监测原件，确认禁借专属场地不能与综合场互换。"""
from copy import deepcopy
import pytest

from formal import BATCH
from formal_scene import BUNDLE
import formal_stop
from history import read_run
from probes.representative_post import STOP_ENV, timings, verify_environment
from representative import SOURCE, EVIDENCE, read


def example():
    replay = read(SOURCE/'verified/replay-103.json')
    run = read_run(SOURCE/'S/runs/tad-sim/runs',replay['token'])
    return replay,run


def test_environment_specific_to_bundle():
    _,run = example()
    root = SOURCE/'S'
    migration = read(EVIDENCE/'log-migration.json')
    m=deepcopy(run.manifest)
    assert verify_environment(root,migration,m)==migration['environment']
    m['campaign']['cid']=formal_stop.CID
    m['formal']['strict_stop']=True
    with pytest.raises(ValueError):
        verify_environment(root,migration,m)
    m['snapshot']['bundle_id']=formal_stop.HASHES[0]
    with pytest.raises(ValueError):
        verify_environment(root,migration,m)
    m['snapshot']['environment_sha256']=STOP_ENV
    assert verify_environment(root,migration,m)==STOP_ENV
    for key,v in (('bundle_id',BUNDLE),('environment_sha256','wrong')):
        with pytest.raises(ValueError):
            verify_environment(root,migration,dict(m,snapshot=dict(m['snapshot'],**{key:v})))
    with pytest.raises(ValueError):
        verify_environment(root,dict(migration,environment='unexpected'),m)


def test_original_timing_reproduced():
    replay,run = example()
    assert run.manifest['campaign']['batch']==BATCH
    pressure,native = [read(SOURCE/k/f"103-{replay['token']}.json") for k in ('pressure','native-waits')]
    log = read(EVIDENCE/'log-receipt-103.json')
    assert timings(run,dict(log,platform=replay['platform']),native,pressure)==read(SOURCE/'timing/103.json')
