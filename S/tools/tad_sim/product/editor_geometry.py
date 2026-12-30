"""Check TAD 1.0's legacy planner mirror and native multi-ego Save As geometry."""
from hashlib import sha256
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET

from ego_geometry import expected, require_equal, scene_geometry, validate_scene
from .contract import ensure
from .editor_egos import groups
from .engineering_release import plain


def mirror(doc, vehicles):
    """The old writer omits group only on the redundant single-ego mirror."""
    aliases = doc.findall('planner/ego')
    if not aliases:
        return
    ensure(len(aliases) == 1 and aliases[0].get('name') == 'T100', '原生单车字段不是唯一的 T100')
    node, = aliases
    key = node.get('group')
    if key is None:
        ensure(len(vehicles) > 1, '单主车必须明确标注编号')
    else:
        ensure(key in vehicles, '主车清单与原生单车字段不符')
    routes = doc.findall('planner/route')
    if key is not None and not routes:
        return
    ensure(len(routes) == 1, '主车兼容字段缺少唯一路线')
    matches = [info for info in doc.findall('planner/egolist/egoinfo')
               if info.find('route').get('id') == routes[0].get('id')]
    ensure(len(matches) == 1 and matches[0].find('route').attrib == routes[0].attrib,
           '主车兼容字段与清单的路线不符')
    info, = matches
    primary = info.find('ego')
    ensure(primary.get('group') in vehicles and
           (key is None or key == primary.get('group')) and
           node.attrib == {k:v for k,v in primary.attrib.items() if k != 'group' or key is not None},
           '主车兼容字段与清单不符')


def verify_geometry(tree, target, *, repair=False):
    """Check each T100 separately with the original single-car geometry rules."""
    vehicles = groups(tree)
    ensure(len(vehicles) > 1, '请单独核对单车场景')
    mirror(tree, vehicles)
    corrected = []
    for info in tree.findall('planner/egolist/egoinfo'):
        single = ET.fromstring('<simulation><planner><egolist/></planner></simulation>')
        single.find('planner/egolist').append(info)
        status = scene_geometry(single, target)['status']
        if repair and status in ('absent', 'center_as_size'):
            scene_geometry(single, target, fix=True)
            corrected.append(info.find('ego').get('group'))
        validate_scene(single, target)
    return corrected


def finish_geometry(scenes, spec, scene_id, revision):
    """Only for a newly created SIM whose copy ticket and all saved rows still match."""
    row = scenes._row(scene_id)
    name, path, root = row
    ensure(root == scenes.userdata/'data/scenario' and plain(path) == root/'scene'/(name+'.sim')
           and path.stat().st_nlink == 1, '仅可修正用户目录中的独立新副本')
    target = expected(spec)
    catalog = plain(root/'Catalogs/Vehicles/default.xosc')
    models = ET.parse(catalog).findall(".//Vehicle[@name='T100']/BoundingBox")
    ensure(len(models) == 1, '车型目录缺少唯一的 T100 包围盒')
    model, = models
    tags = {'boundingBoxCenter':'Center','dimensions':'Dimensions'}
    ensure(all(len(model.findall(tag)) == 1 for tag in tags.values()), '请核对 T100 车型目录')
    require_equal({key:model.find(tag).attrib for key,tag in tags.items()},target,'编辑器车型目录')
    raw = path.read_bytes()
    ensure(sha256(raw).hexdigest() == revision, '另存后场景已变化')
    root_node = ET.fromstring(raw, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True)))
    corrected = verify_geometry(root_node, target, repair=True)
    if corrected:
        data = ET.tostring(root_node, encoding='utf-8', xml_declaration=True)
        verify_geometry(ET.fromstring(data), target)
        _publish(scenes,scene_id,row,raw,data)
    verify_geometry(ET.parse(path), target)
    return dict(revision=sha256(path.read_bytes()).hexdigest(), corrected_groups=corrected)


def _publish(scenes, scene_id, row, raw, data):
    _, path, _ = row
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_bytes(data)
        ensure(temp.read_bytes() == data and scenes._row(scene_id) == row and
               plain(path).stat().st_nlink == 1 and path.read_bytes() == raw, '另存期间场景已变化')
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)
    ensure(path.read_bytes() == data, '副本几何写回未核实')


def finish_single_mirror(scenes, scene_id, revision):
    """Complete only a new native copy. Never infer an ID when opening or dispatching."""
    row = scenes._row(scene_id)
    name, path, root = row
    ensure(root == scenes.userdata/'data/scenario' and plain(path) == root/'scene'/(name+'.sim')
           and path.stat().st_nlink == 1, '需要独立新建的用户场景')
    raw = path.read_bytes()
    ensure(sha256(raw).hexdigest() == revision, '另存后场景已变化')
    tree = ET.fromstring(raw, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True)))
    aliases = tree.findall('planner/ego')
    if not aliases:
        return revision
    vehicles = groups(tree)
    ensure(len(tree.findall('planner')) == len(tree.findall('planner/egolist')) == len(aliases) == 1
           and len(vehicles) == 1, '单车另存的主车登记不唯一')
    alias, = aliases
    if alias.get('group') is not None:
        mirror(tree,vehicles)
        return revision
    # Serialize the canonical ID only if the redundant mirror is an exact
    # copy of the sole registered car and its route, apart from that ID.
    routes = tree.findall('planner/route')
    ensure(len(routes) == 1 and list(vehicles) == ['Ego_001'] and
           alias.get('name') == 'T100' and alias.get('type') == 'car',
           '缺少原生单车 T100 · Ego_001 的兼容字段或路线')
    alias.set('group','Ego_001')
    mirror(tree,vehicles)
    data = ET.tostring(tree,encoding='utf-8',xml_declaration=True)
    saved = ET.fromstring(data)
    ensure(groups(saved) == vehicles, '单车清单已变')
    mirror(saved,vehicles)
    _publish(scenes,scene_id,row,raw,data)
    return sha256(data).hexdigest()
