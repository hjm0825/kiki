"""不打开实际仿真服务。所有缺证、漂移和伪造用例只作用于临时文件。"""
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

import formal_gate as gate


ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def docs(tmp_path):
    for file in ('formal/rules.json','formal/thresholds-approval.json',
                 'pilot/thresholds-review.md','pilot/thresholds-review-data.json',
                 'pilot/thresholds-draft.json'):
        dest = tmp_path/file
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT/gate.DOCS/file,dest)
    return tmp_path


@pytest.mark.parametrize('change',['approval','pilot','draft','metric','tolerance'])
def test_actual_rules(docs,change):
    rules = gate._rules(docs)
    assert len(rules['metrics'])==33
    if change=='draft':
        (docs/'pilot/thresholds-review.md').write_text('修改后的稿件')
    elif change in ('approval','pilot'):
        src = docs/'formal/thresholds-approval.json'
        auth = json.loads(src.read_bytes())
        if change=='approval':
            auth['approved'] = False
        else:
            auth['pilot'] = '另一批'
        src.write_text(json.dumps(auth))
    else:
        src = docs/'formal/rules.json'
        data = json.loads(src.read_bytes())
        if change=='metric':
            del data['metrics']['arrival_error']
        else:
            data['metrics']['jerk']['tolerance'] += 1
        src.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        gate._rules(docs)


@pytest.mark.parametrize('directory', ['tad-sim','s-q18-tohmrtp7/tad-sim','s-q28-da05gwkj/tad-sim',
                                       's-q11-abc/S/runs/tad-sim','s-q11-abcdefgh/tad-sim'])
def test_protected_originals(tmp_path,directory):
    state = tmp_path/'S/runs'/directory
    state.mkdir(parents=True)
    with pytest.raises(ValueError):
        gate.configure(state,tmp_path)
    assert not (state/gate.SOURCE).exists()


def test_formal_directory(tmp_path):
    root = tmp_path/'S/runs/s-q11-a4_c8f9z'
    state = root/'S/runs/tad-sim'
    state.mkdir(parents=True)
    with pytest.raises(ValueError):
        gate.configure(state,tmp_path)
    (root/'before.json').write_text('{}')
    table = state/'batches.sqlite'
    table.touch()
    with pytest.raises(ValueError):
        gate.configure(state,tmp_path)
    table.unlink()
    gate.configure(state,tmp_path)
    assert gate._source(state)==tmp_path
    with pytest.raises(FileExistsError):
        gate.configure(state,tmp_path)


def test_stamp_includes_sources_and_guarded_cache(tmp_path,monkeypatch):
    state = tmp_path/'isolated'
    repo = tmp_path/'reference'
    for parent in (repo/gate.PILOT,repo/gate.FIRST):
        for name in ('runs','maps','sites','scene-snapshots','campaign-evidence'):
            (parent/name).mkdir(parents=True)
    (repo/gate.PILOT/'batches.sqlite').touch()
    docs = repo/gate.DOCS
    (docs/'pilot/reviews').mkdir(parents=True)
    for key in ('pilot/archive.json','pilot/plan.json','pilot/thresholds-draft.json',
                'pilot/thresholds-review.md','pilot/thresholds-review-data.json',
                'conditions/plan.json.gz','formal/rules.json','formal/thresholds-approval.json'):
        (docs/key).parent.mkdir(exist_ok=True)
        (docs/key).touch()
    state.mkdir()
    gate.configure(state,repo)
    calls = []
    monkeypatch.setattr(gate,'_rules',lambda d:dict(pilot='fixture',metrics={'jerk':10}))
    monkeypatch.setattr(gate,'_trials',lambda *a:27)
    monkeypatch.setattr(gate,'_platform',calls.append)
    monkeypatch.setattr(gate,'_cache',{})
    first = gate.review(state)
    first['metrics']['jerk'] = 60
    assert gate.review(state)['metrics']['jerk']==10
    assert calls==[repo/gate.FIRST]
    gate.check_stamp(state,first['evidence'])
    with pytest.raises(ValueError):
        gate.check_stamp(state,'伪造的摘要')
    (repo/gate.PILOT/'runs/manifest.json').write_text('{}')
    with pytest.raises(ValueError):
        gate.check_stamp(state,first['evidence'])
    with pytest.raises(ValueError):
        gate.review(state)


def test_reports_cannot_substitute_for_trigger_frames():
    row = dict(category='S09',params=dict(duration_s=.1))
    report = dict(triggered=True,frames=dict(dispatch=50,interrupted=100,recovered=200,last=300))
    samples = {50:dict(task_start_ms=50),100:dict(observation=dict(state='interrupted')),
               150:dict(observation=dict(state='interrupted')),
               200:dict(observation=dict(recovered_delivery_ms=200))}
    def at(ms,observed):
        return dict(status='ok',sample_ms=ms,gaps={},frame=dict(samples[ms],sdk_ms=ms))
    run = SimpleNamespace(manifest=dict(last_ms=300),at=at)
    gate._trigger(run,report,row)
    samples[150]['observation']['state'] = 'empty'
    with pytest.raises(ValueError,match='触发证据'):
        gate._trigger(run,report,row)
    with pytest.raises(ValueError):
        gate._trigger(run,dict(report,triggered=False),row)
