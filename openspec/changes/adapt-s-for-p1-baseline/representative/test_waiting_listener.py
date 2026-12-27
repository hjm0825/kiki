"""离线待接入复算与正式迁移凭证互不替代。"""
from copy import deepcopy

import pytest
import representative_transition as transition
import waiting_audit as waiting


def test_listener_requires_exact_original_and_candidate(monkeypatch):
    real=transition.environments
    def altered(root):
        env,index=real(root)
        index=dict(index)
        index['recording.py']='0'*64
        return env,index
    monkeypatch.setattr(transition,'environments',altered)
    with pytest.raises(ValueError,match='运行环境'):
        waiting.listener_change()


def test_pending_projection_does_not_prove_migration(monkeypatch):
    old,new,delta=waiting.listener_change()
    expected=dict(source=waiting.LISTENER_BASE,count=541,scenes=[None]*102,
                  old_environment=old,new_environment=new,changed=delta)
    payload=deepcopy(expected)
    monkeypatch.setattr(waiting,'read',lambda p:payload)
    with pytest.raises(ValueError,match='切段凭证'):
        waiting.verify_deployed()
    monkeypatch.setattr(transition,'require_pinned',lambda p:p)
    waiting.verify_deployed()
    for field,wrong in [('source','prior'),('count',540),('scenes',[]),('old_environment',new),
                        ('new_environment',old),('changed',{'tad_ros_runtime.py':delta['tad_ros_runtime.py']})]:
        payload=dict(expected,**{field:wrong})
        with pytest.raises(ValueError,match='正式迁移凭证'):
            waiting.verify_deployed()
