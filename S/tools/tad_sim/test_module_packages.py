"""Acceptance tests use the four locally built release attachments."""
import json
import shutil
import sqlite3
import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest

from module_package import ROOT, check_contract
from module_registry import ModuleRegistry
from release_store import fingerprint, module_metadata, verify

PACKAGES=ROOT/'packages/module-bundles'
NAMES=['C1_Control','C2_Control','P1_Planning','P2_Planning']


def test_atomic_scheme_activation_preserves_other_selections(tmp_path):
    registry = ModuleRegistry(ROOT, tmp_path)
    registry.database.parent.mkdir(parents=True)
    with sqlite3.connect(registry.database) as db:
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE module_scheme(id INTEGER PRIMARY KEY,name TEXT,modules TEXT);
            CREATE TABLE multiego_scheme(name TEXT PRIMARY KEY,scheme_id INTEGER,type INTEGER);
            INSERT INTO multiego_scheme VALUES ('Ego_001',1,1),('Ego_002',9,1),('Scene',99999,0);
        """)
        db.executemany('INSERT INTO module_scheme VALUES(?,?,?)',
                       [(1,'first','P1_Planning:50\nC1_Control:50'), (2,'second','P2_Planning:50\nC1_Control:50')])
        db.commit()
        db.execute('BEGIN')
        before = db.execute('SELECT * FROM multiego_scheme ORDER BY name').fetchall()
        assert registry.activate(dict(scheme_id=2,expected_id=1))['name'] == 'second'
        assert db.execute('SELECT * FROM multiego_scheme ORDER BY name').fetchall() == before
        db.rollback()
        after = [('Ego_001',2,1),('Ego_002',9,1),('Scene',99999,0)]
        assert db.execute('SELECT * FROM multiego_scheme ORDER BY name').fetchall() == after
        with pytest.raises(ValueError, match='已被切换'):
            registry.activate(dict(scheme_id=1,expected_id=1))
        db.execute("""CREATE TRIGGER reject_scene BEFORE INSERT ON multiego_scheme
                      WHEN NEW.name='Scene' BEGIN SELECT RAISE(ABORT,'scene write failed'); END""")
        with pytest.raises(sqlite3.IntegrityError, match='scene write failed'):
            registry.activate(dict(scheme_id=1,expected_id=2))
        assert db.execute('SELECT * FROM multiego_scheme ORDER BY name').fetchall() == after


def rewrite(src,dst,change):
    with ZipFile(src) as original, ZipFile(dst,'w') as updated:
        for member in original.infolist():
            data=original.read(member)
            if member.filename=='package.json':
                value=json.loads(data)
                value.update(change)
                data=json.dumps(value).encode()
            updated.writestr(member,data)


@pytest.mark.skipif(not all((PACKAGES/(n+'.tadmod')).is_file() for n in NAMES),
                    reason='先用作者工具生成四个发行模块包')
def test_release_import_and_named_schemes(tmp_path):
    state=tmp_path/'state'
    db_file=state/'native-profile/data/service.sqlite'
    db_file.parent.mkdir(parents=True)
    with sqlite3.connect(db_file) as db:
        db.executescript("""
          CREATE TABLE module_scheme(id INTEGER PRIMARY KEY,name TEXT UNIQUE,modules TEXT,active INTEGER,category TEXT);
          CREATE TABLE module_config(name TEXT PRIMARY KEY,exec_period INTEGER,response_time INTEGER,init_args TEXT,
            auto_launch INTEGER,dep_paths TEXT,so_path TEXT,bin_path TEXT,bin_args TEXT,cmd_timeout INTEGER,
            step_timeout INTEGER,category INTEGER,shadow_id INTEGER);
          CREATE TABLE multiego_scheme(name TEXT PRIMARY KEY,scheme_id INTEGER,type INTEGER);
        """)
    registry=ModuleRegistry(ROOT,state)
    folder=tmp_path/'uploads'
    folder.mkdir()
    for name in NAMES:
        (folder/(name+'.tadmod')).symlink_to(PACKAGES/(name+'.tadmod'))
    sample=folder/'C1_Control.tadmod'
    (folder/'源码目录').mkdir()
    (folder/'readme.txt').write_text('普通文件')
    (folder/'fake.tadmod').write_text('普通文件')
    (folder/'broken.tadmod').write_bytes(sample.read_bytes()[:800])
    rewrite(sample,folder/'bad-version.tadmod',{'format':'unsupported'})
    rewrite(sample,folder/'bad-platform.tadmod',{'platform':'unsupported'})
    rewrite(sample,folder/'bad-interface.tadmod',{'protocol_sha256':'0'*64})
    rewrite(sample,folder/'bad-content.tadmod',{'build_sha256':'0'*64})
    with ZipFile(sample) as archive, ZipFile(folder/'bad-machine.tadmod','w') as altered:
        changed=False
        for member in archive.infolist():
            raw=archive.read(member)
            if not changed and raw.startswith(b'\x7fELF'):
                raw=raw[:18]+(183).to_bytes(2,'little')+raw[20:]  # AArch64 object
                changed=True
            altered.writestr(member,raw)
        assert changed
    items=registry.scan({'directory':str(folder)})['packages']
    assert [i['name'] for i in items]==NAMES
    for item in items:
        assert registry.install(item)['module']['id']==item['name']
    first=registry.install(items[0])['module']
    assert first==verify(state/'modules',NAMES[0])
    # Package listing and import must use the same exact bytes.
    sample.unlink()
    shutil.copyfile(folder/'bad-content.tadmod',sample)
    with pytest.raises(ValueError,match='重新扫描'):
        registry.install(items[0])
    # A valid new archive claiming an existing module ID with a different source identity.
    rewrite(PACKAGES/'C1_Control.tadmod',sample,{'source_sha256':'c'*64})
    from module_package import install_package
    with pytest.raises(ValueError,match='新编号'):
        install_package(sample,state/'modules')
    assert verify(state/'modules',NAMES[0])==first
    values=dict(name='路口试验',planning='P2_Planning',control='C1_Control')
    one=registry.save(values)
    two=registry.save(dict(name='另一组合',planning='P1_Planning',control='C2_Control'))
    assert one['id']!=two['id']
    for bad in (values,dict(values,name='   '),dict(values,name='空槽',control=None),
                dict(values,name='重复角色',control='P1_Planning')):
        with pytest.raises(ValueError):
            registry.save(bad)
    again=ModuleRegistry(ROOT,state)
    assert again.resolve(one['id'],'P2_Planning','C1_Control')==one
    assert again.resolve(two['id'],'P1_Planning','C2_Control')==two
    preset=again.resolve(None,'P1_Planning','C1_Control')
    assert preset['name']=='P1_Planning + C1_Control'
    for name in NAMES:
        data=verify(state/'modules',name)
        prefix=state/'modules'/name/'install'
        assert not (prefix.parent/'source').exists()
        # Discover the real launch package and resolve its parameters from this
        # temporary installation, with no previously sourced project workspace.
        subprocess.run(['bash','-c',"""
          unset PYTHONPATH AMENT_PREFIX_PATH CMAKE_PREFIX_PATH COLCON_PREFIX_PATH LD_LIBRARY_PATH
          source /opt/ros/humble/setup.bash
          COLCON_CURRENT_PREFIX="$1" source "$1/local_setup.bash"
          test "$(ros2 pkg prefix "$2")" = "$1" && ros2 launch "$2" "$3" --show-args >/dev/null
        """,'--',str(prefix),data['launch_package'],data['launch_file']],check=True)
    with ZipFile(PACKAGES/'C1_Control.tadmod') as released:
        standard=json.loads(released.read('package.json'))
    for role in ('perception','localization'):
        check_contract(dict(standard,id=role+'_1',role=role,
                            inputs=[dict(name='sensor',interface='sensor-v1')],
                            outputs=[dict(name=role,interface=role+'-v1')]))
    # An earlier registered ROS release can have a self-consistent build but
    # use different message definitions from its prospective planning partner.
    directory=state/'modules/C2_Control'
    prefix=directory/'install'
    message=next((prefix/'share/carla_sim_msgs').glob('msg/*.msg'))
    message.write_bytes(message.read_bytes()+b'\n# prior interface revision\n')
    older=json.loads((directory/'import.json').read_text())
    older.update(module_metadata(None,prefix,'C2_Control'),build_sha256=fingerprint(prefix))
    (directory/'import.json').write_text(json.dumps(older))
    with pytest.raises(ValueError, match='兼容'):
        again.save(dict(name='不同协议',planning='P1_Planning',control='C2_Control'))
