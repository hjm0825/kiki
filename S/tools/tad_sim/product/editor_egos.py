"""Use the saved native group when a second T100 is edited. No dispatch support."""
import re
from xml.etree import ElementTree as ET

from .contract import ensure


def groups(doc):
    result = {}
    for info in doc.findall('planner/egolist/egoinfo'):
        vehicles, routes = info.findall('ego'), info.findall('route')
        ensure(len(vehicles) == len(routes) == 1, '主车或路线登记不唯一')
        group, route = vehicles[0].get('group'), routes[0].get('id')
        ensure(vehicles[0].get('name') == 'T100' and re.fullmatch(r'Ego_[0-9]{3}', group or '')
               and group not in result and route, '请核对场景中的 T100 主车编号、车型和路线')
        result[group] = route
    return result


def require_saved(lookup, scene_id, group):
    _, source, root = lookup(scene_id)
    if source.suffix.lower() == '.xosc':
        converted = source.with_name(source.stem + '_convert.sim')
        ensure(not converted.is_symlink() and converted.is_file()
               and converted.stat().st_mtime_ns >= source.stat().st_mtime_ns,
               '请用原生编辑器重新打开场景，核对转换后的主车编号')
        source = converted
    ensure(source.suffix.lower() == '.sim' and source.resolve(strict=True).is_relative_to(root),
           '请核对原生场景文件')
    try:
        saved = groups(ET.parse(source))
    except ET.ParseError as exc:
        raise ValueError('原生场景解析失败') from exc
    ensure(isinstance(group, str) and group in saved, '此场景未登记所选的 T100 主车')
