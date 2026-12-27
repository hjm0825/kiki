from types import SimpleNamespace as Obj

import pytest

from formal import digest
from formal_passage_trace import recorded,trace
from probes.formal_sealed_check import legacy_record,receipt


def test_never_bypass_catalog():
    with pytest.raises(ValueError,match='台账'):
        trace(Obj(manifest=dict(mode='formal')), {})
    with pytest.raises(ValueError,match='归档'):
        recorded(Obj(), 'abc', {})


def old(tmp_path):
    m = dict(run_id='a',campaign=dict(slot=7),binding={},snapshot=dict(native_scene_digest='b'),
             formal=dict(scene_binding='seal',roads=['static']))
    run = Obj(path=tmp_path,manifest=m,run_id='a')
    entry = dict(manifest=digest(m),origin='old')
    history = {'a':legacy_record(m,entry)}
    assert receipt(run,{},entry,history)=='早期锁定'
    return run,entry,history


@pytest.mark.parametrize('field',['slot','source','manifest_sha256','original_seal','old_checked','token'])
def test_legacy_wrong(field,tmp_path):
    run,entry,history = old(tmp_path)
    history['a'][field]=None
    with pytest.raises(ValueError):
        receipt(run,{},entry,history)


@pytest.mark.parametrize('mixed',['marker','queue','result','road','unknown'])
def test_no_inferred_completion(mixed,tmp_path):
    run,entry,history = old(tmp_path)
    result = {}
    if mixed=='marker':
        (tmp_path/'formal-finished.json').touch()
    elif mixed=='queue':
        run.manifest['write_queue']={}
    elif mixed=='result':
        result['completion']={}
    elif mixed=='road':
        run.manifest['formal']['roads']=['pilot_straight']
    else:
        history.clear()
    with pytest.raises(ValueError):
        receipt(run,result,entry,history)
