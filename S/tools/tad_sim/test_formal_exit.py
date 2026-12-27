import json
import pytest
from probes.formal_exit_check import nodes,probe,roster


@pytest.mark.parametrize('kind',['planning','control'])
def test_launcher(kind):
    ok = probe(kind,None)
    assert not ok['exception'] and ok['spin']==(kind=='planning')
    for rc in (0,1,-9):
        dead = probe(kind,rc)
        assert dead['exception'] and not dead['spin']
        if kind=='control':
            assert dead['receipt']['exit_code']==rc
        else:
            assert dead['receipt'] is None


@pytest.mark.parametrize('change',["respawn=True","on_exit=Shutdown()","**extra","condition=True"])
def test_node(change):
    assert nodes("Node(executable='tracker')")==['tracker']
    with pytest.raises(ValueError):
        nodes("Node(executable='tracker',"+change+")")


@pytest.mark.parametrize('change',[dict(pid=3),dict(entry='/other/tracker'),dict(entry='/modules/C1_Control/install/lib/other')])
def test_roster(tmp_path,change):
    reg = dict(registration='C1_Control',pid=3,command=['ros2','launch','c1_control','control.launch.py'])
    (tmp_path/'control-registration.json').write_text(json.dumps(reg))
    path = tmp_path/'control-processes.json'
    child = dict(pid=4,entry='/modules/C1_Control/install/lib/c1_control/tracker')
    path.write_text(json.dumps([child]))
    assert roster(tmp_path,'control',['tracker'])['children']=={'tracker':4}
    path.write_text(json.dumps([{**child,**change}]))
    with pytest.raises(ValueError):
        roster(tmp_path,'control',['tracker'])
