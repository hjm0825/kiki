import json
from pathlib import Path
import sqlite3
import subprocess
from threading import RLock
from xml.etree import ElementTree as ET

import pytest
import yaml

from control import Control
from desktop.launch import geometry_patches
from editor_scenes import EditorScenes
from ego_geometry import expected, scene_geometry, sdk_geometry, validate_scene

ROOT = Path(__file__).resolve().parents[2]
SPEC = yaml.safe_load((ROOT / 'vehicle/t100.yaml').read_text())
BOX = expected(SPEC)


def fixture():
    xml = ET.parse(ROOT / 'tools/tad_sim/desktop/scenes/横车穿行.sim')
    scene_geometry(xml, BOX, fix=True)
    dims = xml.find('.//dimensions')
    dims.attrib.update(height='0.47428', length='0.00493607', width='1.2385')
    return xml


@pytest.fixture
def local(tmp_path):
    control = Control.__new__(Control)
    control.vehicle = ROOT / 'vehicle/t100.yaml'
    control.lock = RLock()
    control.geometry_saves = {}
    control.scenes = EditorScenes(tmp_path, tmp_path / 'archive')
    sysdir = tmp_path / 'sys/scenario'
    sysdir.mkdir(parents=True)
    data = tmp_path / 'data/scenario'
    folder = data / 'scene'
    folder.mkdir(parents=True)
    catalog = data / 'Catalogs/Vehicles/default.xosc'
    catalog.parent.mkdir(parents=True)
    models = ET.fromstring('<root><Vehicle name="T100"><BoundingBox/></Vehicle></root>')
    for tag, key in [('Center', 'boundingBoxCenter'), ('Dimensions', 'dimensions')]:
        ET.SubElement(models.find('.//BoundingBox'), tag, {k: str(v) for k, v in BOX[key].items()})
    ET.ElementTree(models).write(catalog)
    index = sysdir / 'simu_scene.sqlite'
    with sqlite3.connect(index) as db:
        db.execute('create table scenes(id integer primary key,name text,path text,type text)')
        fixture().write(folder/'old.sim')
        db.execute("insert into scenes values(1,'old',?,'sim')", (str(folder/'old.sim'),))
    return control, folder, index


def test_saved_copy(local):
    control, folder, index = local
    original = (folder/'old.sim').read_bytes()
    inspect = control.scene_geometry(dict(id=1))
    assert inspect['status'] == 'center_as_size' and len(inspect['differences']) == 3
    with pytest.raises(ValueError, match='原件'):
        control.scene_geometry(dict(action='begin', id=1, name='old'))
    with pytest.raises(ValueError, match='已存在'):
        control.scene_geometry(dict(action='begin', id=-1, name='old'))
    ticket = control.scene_geometry(dict(action='begin', id=-1, name='copy'))
    (folder/'copy.sim').write_bytes(original)
    with sqlite3.connect(index) as db:
        db.execute("insert into scenes values(2,'copy',?,'sim')", (str(folder/'copy.sim'),))
    assert control.scene_geometry(dict(action='finish', id=2, **ticket))['corrected']
    validate_scene(ET.parse(folder/'copy.sim'), BOX)
    assert (folder/'old.sim').read_bytes() == original
    with pytest.raises(ValueError, match='过期'):
        control.scene_geometry(dict(action='finish', id=1, **ticket))
    with pytest.raises(ValueError, match='已变化'):
        control.scenes.geometry(2, SPEC, saved_revision=inspect['revision'])


@pytest.mark.parametrize('tag,key,value', [('boundingBoxCenter', 'x', '2.58744'),
                                           ('dimensions', 'length', 'nan'),
                                           ('dimensions', 'height', '-1')])
def test_unrecognized_mismatch_blocked(tag, key, value):
    doc = fixture()
    doc.find('.//'+tag).set(key, value)
    with pytest.raises(ValueError, match=key):
        scene_geometry(doc, BOX, fix=True)
    with pytest.raises(ValueError, match=key):
        validate_scene(doc, BOX)


def test_sdk_mismatch():
    # v1.0.0 field 1 (front), reference type 2, no dimensions.
    with pytest.raises(ValueError, match='length'):
        sdk_geometry([dict(protobuf_hex='0a020802')], SPEC)
    with pytest.raises(ValueError, match='后轴'):
        sdk_geometry([dict(protobuf_hex='0a020801')], SPEC)
    with pytest.raises(ValueError, match='无法解析'):
        sdk_geometry([dict(protobuf_hex='0a')], SPEC)


def test_native_patches(tmp_path):
    app = ROOT / 'vendor/tadsim-1.0.0/opt/tadsim/resources/app'
    bundle, = (app / 'build/electron/assets').glob('index-*.js')
    text = bundle.read_text()
    for old, new in geometry_patches():
        assert text.count(old) == 1
        text = text.replace(old, new)
    assert 'Pt.id??Pt.sceneid' in text
    target = tmp_path/'patched.mjs'
    target.write_text(text)
    subprocess.run(['node', '--check', target], check=True)
