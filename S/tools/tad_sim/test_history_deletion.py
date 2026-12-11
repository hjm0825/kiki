import pytest

import history
from history import RunArchive, delete_run, list_runs, read_run


def test_deletion_recovery_preserves_candidates_and_shared_scene(tmp_path, monkeypatch):
    scene = tmp_path / 'scene-snapshots' / 'revision' / 'example.sim'
    scene.parent.mkdir(parents=True)
    scene.write_bytes(b'<simulation/>')
    runs = tmp_path / 'runs'
    params = dict(step_ms=50, snapshot=dict(scene_digest='revision'),
                  version=dict(id='P1_Planning'), control=dict(id='C1_Control'))
    frame = dict(sim_ms=0, x=3.0, y=0.0, speed=0.0, yaw=0.0)
    base = RunArchive(runs, params)
    base.append(frame)
    with pytest.raises(ValueError, match='写入'):
        delete_run(runs, base.run_id)
    base.finish({})
    candidate = RunArchive(runs, dict(params, baseline_id=base.run_id))
    candidate.append(dict(frame, x=6.0))
    candidate.finish({})
    other = RunArchive(runs, params)
    other.append(frame)
    other.finish({})
    with monkeypatch.context() as patch:
        def interrupted(path):
            (path / 'history.db').unlink()
            raise OSError('模拟删除中断')
        patch.setattr(history.shutil, 'rmtree', interrupted)
        with pytest.raises(OSError, match='删除中断'):
            delete_run(runs, base.run_id)
    remaining = {candidate.run_id, other.run_id}
    assert {r['run_id'] for r in list_runs(runs)} == remaining
    for _ in range(2):
        delete_run(runs, base.run_id)
        assert not (runs / base.run_id).exists()
        assert not (runs / ('.deleting-' + base.run_id)).exists()
        assert {r['run_id'] for r in list_runs(runs)} == remaining
        reopened = read_run(runs, candidate.run_id)
        assert reopened.manifest['baseline_id'] == base.run_id
        assert reopened.at(0)['frame']['x'] == 6.0
        assert read_run(runs, other.run_id).at(0)['frame']['x'] == 3.0
        assert scene.read_bytes() == b'<simulation/>'
