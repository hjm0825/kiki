import sqlite3

import pytest
from editor_scenes import EditorScenes


def test_renamed_scene_keeps_original_traffic_and_map(tmp_path):
    userdata = tmp_path / 'userdata'
    scene_root = userdata / 'data/scenario/scene'
    maps = scene_root.parent / 'hadmap'
    scene_root.mkdir(parents=True)
    maps.mkdir()
    (maps / 'city.xodr').write_bytes(b'<OpenDRIVE/>')
    original = scene_root / '横车穿行.sim'
    original.write_text('<simulation><mapfile>../hadmap/city.xodr</mapfile>'
                        '<traffic>横车.xml</traffic></simulation>')
    traffic = scene_root / '横车.xml'
    traffic.write_bytes(b'<traffic start="8"/>')
    index = userdata / 'sys/scenario/simu_scene.sqlite'
    index.parent.mkdir(parents=True)
    with sqlite3.connect(index) as db:
        db.execute('CREATE TABLE scenes (id INTEGER, name TEXT, path TEXT, type TEXT)')
        db.execute('INSERT INTO scenes VALUES (1,?,?,?)', ('横车穿行',str(original),'sim'))
    scenes = EditorScenes(userdata, tmp_path / 'archive')
    before = scenes.capture(1)
    project = original.with_suffix('.prj')
    project.write_text('<project><files><simulation>横车穿行.sim</simulation><traffic>横车.xml</traffic></files></project>')
    assert scenes.rename(1, '横车早发') == dict(ok=True, id=1, name='横车早发')
    assert not original.exists() and not project.exists()
    assert '横车早发.sim' in (scene_root / '横车早发.prj').read_text()
    traffic.write_bytes(b'<traffic start="4"/>')
    after = scenes.capture(1)
    restored = scenes.restore(before.digest)
    assert before.scene_id == after.scene_id and before.digest != after.digest
    assert restored.name == '横车穿行' and restored.traffic_path.read_bytes() == b'<traffic start="8"/>'
    assert after.name == '横车早发' and after.traffic_path.read_bytes() == b'<traffic start="4"/>'
    (scene_root / '同名.prj').write_bytes(b'existing project')
    with pytest.raises(ValueError, match='已存在'):
        scenes.rename(1, '同名')
    assert not (scene_root / '同名.sim').exists()
    assert (scene_root / '同名.prj').read_bytes() == b'existing project'
    assert scenes.capture(1).digest == after.digest
    after.map_path.write_bytes(b'changed')
    with pytest.raises(ValueError, match='已改变'):
        scenes.restore(after.digest)
    assert scenes.restore(before.digest).map_path.read_bytes() == b'<OpenDRIVE/>'
