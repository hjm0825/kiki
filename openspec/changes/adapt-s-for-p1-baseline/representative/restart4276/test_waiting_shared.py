"""待接入审计须同时核对两次迁移原件。"""
from copy import deepcopy

import pytest
import representative_transition as transition
import waiting_audit as waiting


def test_actual_legacy_and_new_projection():
    waiting.verify_change(waiting.read(waiting.HERE/'waiting-audit.json'),waiting.read(waiting.CURRENT))
    waiting.verify_deployed()
    waiting.verify_shared_deployed()
    before,after,delta=waiting.shared_change()
    assert waiting.listener_change()[1]==before and before!=after and set(delta)=={'tad_ros_runtime.py'}


def test_refuse_unrelated_runtime_change(monkeypatch):
    real=transition.environments
    def alter(root):
        env,data=real(root)
        if root==waiting.ROOT/'S':
            data=dict(data)
            data['recording.py']='f'*64
        return env,data
    monkeypatch.setattr(transition,'environments',alter)
    with pytest.raises(ValueError,match='4276.*运行环境'):
        waiting.shared_change()


@pytest.mark.parametrize('field,wrong',[('source',waiting.LISTENER_BASE),('count',561),('complete',564),('scenes',[]),
                                         ('old_environment',{}),('new_environment',{}),('changed',{})])
def test_mutated_receipt(monkeypatch,field,wrong):
    payload=deepcopy(waiting.read(waiting.EVIDENCE/f'migration-R1-{waiting.SHARED_BASE}.json'))
    payload[field]=wrong
    monkeypatch.setattr(waiting,'read',lambda p:payload)
    with pytest.raises(ValueError,match='切段凭证'):
        waiting.verify_shared_deployed()
    monkeypatch.setattr(transition,'require_pinned',lambda p:p)
    with pytest.raises(ValueError,match='4276.*正式迁移凭证'):
        waiting.verify_shared_deployed()
