"""A new native .sim for --verify dual-modules. Never alter a bundled or saved scene."""
from contextlib import closing
from copy import deepcopy
import math
import os
from pathlib import Path
import sqlite3
from xml.etree import ElementTree as ET

import yaml

from ego_geometry import expected
from release_store import FROZEN, digest_file, verify
from .contract import ensure
from .editor_egos import groups
from .service import Empty, Product


NAME = '双主车配置核验'
FIRST, SECOND = 'Ego_001', 'Ego_002'
MISSING = 'P1_Planning'
ROUTES = {FIRST:'0', SECOND:'1'}


def build(examples, vehicle):
    """Reuse two separate road anchors. The crossing vehicle becomes a second T100 at rest."""
    origin = ET.parse(examples/'横车穿行.sim').getroot()
    cross = ET.parse(examples/'横车穿行_traffic.xml').getroot()
    routes = cross.find('routes')
    ensure(groups(origin) == {FIRST:'0'} and [r.get('id') for r in routes] == ['0','1'],
           '原生示例的路线或主车已变化')
    traffic = ET.parse(examples/'路口转弯_traffic.xml').getroot()
    ensure(not traffic.findall('vehicles/vehicle') and not traffic.findall('scene_event/event'),
           '第二份示例已有交通事件')
    traffic.find('routes')[:] = [deepcopy(r) for r in routes]
    origin.find('traffic').text = NAME + '_traffic.xml'
    origin.find('info').text = '两辆 T100 的独立配置检查。仅编辑，不发车。'
    entries = origin.find('planner/egolist')
    first, = list(entries)
    ensure(first.find('route').attrib == routes[0].attrib, '第一条路线已变化')
    for index,(tag,fields) in enumerate(expected(vehicle).items(),1):
        ensure(first.find(tag) is None, '示例已有包围盒，请复查')
        first.insert(index,ET.Element(tag,{key:str(value) for key,value in fields.items()}))
    other = deepcopy(first)
    other.find('ego').set('group',SECOND)
    other.find('route').attrib = dict(routes[1].attrib)
    start, end = routes[1].get('start'), routes[1].get('end')
    ensure(start != routes[0].get('start') and start != end, '主车起点重合或路线无效')
    x,y,_ = map(float,start.split(','))
    u,v,_ = map(float,end.split(','))
    other.find('theta').text = str(math.atan2(v-y, (u-x)*math.cos(math.radians(y))))
    other.find('InputPath').set('points',start+';'+end)
    entries.append(other)
    ensure(groups(origin) == ROUTES,'双主车原生配置生成失败')
    def xml(root):
        ET.indent(root)
        return ET.tostring(root,encoding='utf-8',xml_declaration=True)
    return {NAME+'_traffic.xml':xml(traffic), NAME+'.sim':xml(origin)}


def private(service):
    work = service.state
    ensure(work.resolve(strict=True) == work and work.name.startswith('p2-workbench-')
           and work.stat().st_uid == os.geteuid() and not work.stat().st_mode & 0o077
           and work == Path.home().parent and isinstance(service.catalog,Empty)
           and not service.historical and not service.actions.supported and not service.sessions
           and not service.active_token and service.modules.store == work/'modules'
           and service.scenes.userdata == work/'desktop/userdata',
           '只允许无操作通道的私有编辑器副本')
    return work


class DualEditor(Product):
    """Registered only for the isolated editor inspection, before native scenarioList refresh."""
    def initialize_scenes(self, body):
        work = private(self)
        with self.lock:
            result = super().initialize_scenes(body)
            folder = work/'desktop/userdata/data/scenario/scene'
            database = work/'desktop/userdata/sys/scenario/simu_scene.sqlite'
            ensure(folder.resolve(strict=True) == folder and database.resolve(strict=True) == database,
                   '场景文件或索引不在私有目录')
            files = build(self.root/'tools/tad_sim/desktop/scenes',yaml.safe_load(self.vehicle.read_text()))
            path = folder/(NAME+'.sim')
            with closing(sqlite3.connect(database,timeout=10)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                previous = db.execute('SELECT id,path FROM scenes WHERE name=? OR path=?',
                                      (NAME,str(path))).fetchall()
                if previous:
                    ensure(previous == [(getattr(self,'dual_scene',None),str(path))] and
                           all((folder/f).resolve() == folder/f and (folder/f).read_bytes() == blob
                               for f,blob in files.items()),'私有双车场景已变化，停止覆盖')
                    return result
                for f,blob in files.items():
                    with (folder/f).open('xb') as out:
                        out.write(blob)
                doc = ET.fromstring(files[path.name])
                row = db.execute("INSERT INTO scenes(name,map,path,info,label,sets,content,type,traffictype) "
                                 "VALUES(?,?,?,?, '', ',1,', '', 'sim', '')",
                                 (NAME,Path(doc.findtext('mapfile')).name,str(path),doc.findtext('info')))
                db.execute("UPDATE scenesets SET content=rtrim(coalesce(content,','),',')||','||?||',' WHERE id=1",
                           (row.lastrowid,))
                self.dual_scene = row.lastrowid
            return result


def package_hashes(service):
    result = {}
    for name in (MISSING,'C1_Control'):
        archive = service.root/'packages/module-bundles'/(name+'.tadmod')
        result[name] = digest_file(archive)
        ensure(result[name] == FROZEN[name]['archive'] and
               verify(service.modules.store,name) == FROZEN[name]['registration'],
               '原包或私有安装摘要不符 · '+name)
    return result


def isolate_planning(service):
    """Keep the entire first installation for review. Do not change source or registry."""
    work = private(service)
    store = work/'modules'
    before = store/MISSING
    ensure(before.resolve(strict=True) == before and before.is_dir()
           and verify(store,MISSING) == FROZEN[MISSING]['registration'], '仅能移动已复核的私有安装')
    reserve = work/'dual-original'
    reserve.mkdir(mode=0o700)
    before.rename(reserve/MISSING)
    ensure(not before.exists() and verify(reserve,MISSING) == FROZEN[MISSING]['registration'],
           '私有缺包条件未建立')
