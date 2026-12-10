import json

import pytest

from release_store import publish, registered, verify


def test_import_isolated_by_release_identity(tmp_path):
    source, prefix, store = (tmp_path / n for n in ('code', 'prefix', 'registry'))
    source.mkdir()
    share = prefix / 'share/c1_control'
    (share / 'launch').mkdir(parents=True)
    (share / 'config').mkdir()
    node = prefix / 'lib/c1_control/tracker'
    node.parent.mkdir(parents=True)
    node.touch(mode=0o755)
    (share / 'launch/control.launch.py').touch()
    for package in ('carla_sim_msgs', 'ld_control_feedback_msgs', 'ld_decider_msgs',
                    'ld_planning_msgs', 'module_diagnostics', 'sta_common_msgs', 'sta_nav_msgs'):
        messages = prefix / 'share' / package / 'msg'
        messages.mkdir(parents=True)
        (messages / 'Example.msg').write_text('uint32 id')
    params = share / 'config/control.yaml'
    params.write_text('speed_kp: 0.55')
    (prefix / 'local_setup.bash').touch()
    metadata = json.dumps(dict(name='C1_Control', kind='control', interface='t100-ros-v1',
                               launch_package='c1_control', launch_file='control.launch.py'))
    (source / 'release.json').write_text(metadata)
    (share / 'release.json').write_text(metadata)
    first = publish(store, source, prefix, 'C1_Control')
    assert publish(store, source, prefix, 'C1_Control') == verify(store, 'C1_Control') == first
    with pytest.raises(ValueError, match='不匹配'):
        publish(store, source, prefix, 'C2_Control')
    params.write_text('speed_kp: 0.65')
    with pytest.raises(ValueError, match='新.*号'):
        publish(store, source, prefix, 'C1_Control')
    assert registered(store) == [first]
    (store / 'C1_Control/install/lib/c1_control/tracker').unlink()
    with pytest.raises(ValueError, match='缺少可执行程序'):
        verify(store, 'C1_Control')
