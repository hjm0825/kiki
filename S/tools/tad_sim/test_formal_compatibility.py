from pathlib import Path

import pytest

import formal
from formal import digest
from probes.formal_compatibility_check import module_files,reconcile,source_files,version
from probes.isolated import ROOT


def test_repository_identity():
    assert version(ROOT)['implementation']==formal.implementation()


@pytest.mark.parametrize('bad',["'../other'","'formal'","'probes//a'","'other'+'x'","__import__('os')"])
def test_literal_only(bad):
    text = """def implementation():
    root=Path(__file__).parent
    sources=['formal','formal_gate','probes/formal_server']
    return digest({key:hashlib.sha256((root/(key+'.py')).read_bytes()).hexdigest() for key in sources})
"""
    assert source_files(text)==['formal','formal_gate','probes/formal_server']
    replaced = text.replace("sources=['formal',","sources=['formal',"+bad+",")
    assert text!=replaced
    with pytest.raises(ValueError):
        source_files(replaced)


def test_current_scan_rejects_unknown_exclusions():
    text=Path(formal.__file__).read_text()
    files=module_files(ROOT,text)
    assert 'adapter/tad_ros_runtime.py' in files and 'tools/tad_sim/probes/representative_run.py' not in files
    with pytest.raises(ValueError):
        module_files(ROOT,text.replace("file.name.startswith('test_')","file.name.startswith('formal_')"))


def test_bound_to_record():
    current = dict(implementation=formal.implementation(),environment='env')
    data = dict(snapshot=dict(environment_sha256='env',native_scene_digest='A',scene_digest='runtime'),
                binding=dict(revision=3))
    ref = dict(checked=[digest([data['binding'],dict(environment_sha256='env',scene_digest='A')])],
               implementation=current['implementation'])
    reconcile(ref,ref,data,current,current)
    for key,value in [('environment_sha256','changed'),('native_scene_digest','other')]:
        with pytest.raises(ValueError):
            reconcile(ref,ref,dict(data,snapshot=dict(data['snapshot'],**{key:value})),current,current)
    with pytest.raises(ValueError):
        reconcile(ref,ref,dict(data,binding=dict(revision=4)),current,current)
    with pytest.raises(ValueError):
        reconcile(ref,ref,data,current,dict(current,environment='env2'))
