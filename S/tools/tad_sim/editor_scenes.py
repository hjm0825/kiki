"""Freeze an editor revision and its referenced inputs before TAD Sim reset."""

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from ego_geometry import expected, require_equal, scene_geometry, validate_scene


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _relative(root, path):
    path = path.resolve()
    if not path.is_relative_to(root):
        raise ValueError(f'场景资源超出场景目录：{path.name}')
    return path.relative_to(root)


def _canonical(document):
    return json.dumps(document, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')).encode()


@dataclass(frozen=True)
class CapturedScene:
    digest: str
    name: str
    scene_id: int
    root: Path
    scenario_path: Path
    map_path: Path
    traffic_path: Path
    configuration: dict = None


class EditorScenes:
    def __init__(self, userdata, archive_root):
        self.userdata = Path(userdata).resolve()
        self.archive = Path(archive_root).resolve()

    def seed_examples(self):
        """Register bundled examples once. Tencent's file importer rejects Han names."""
        from desktop.launch import install_ego_catalog

        folder = self.userdata / 'data/scenario/scene'
        db_path = self.userdata / 'sys/scenario/simu_scene.sqlite'
        if not db_path.is_file() or not folder.is_dir():
            raise ValueError('原生场景库尚未初始化')
        # On a clean first launch Tencent creates the editable catalog only
        # after Electron has started. Install the T100 mesh at that point too.
        install_ego_catalog(self.userdata, self.userdata.parents[1] / 'native-profile')
        examples = Path(__file__).resolve().parent / 'desktop/scenes'
        with sqlite3.connect(db_path, timeout=10) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS t100_examples (name TEXT PRIMARY KEY)')
            for source in sorted(examples.glob('*.sim')):
                name = source.stem
                if db.execute('SELECT 1 FROM t100_examples WHERE name=?', (name,)).fetchone():
                    continue
                if not db.execute('SELECT 1 FROM scenes WHERE name=?', (name,)).fetchone():
                    xml = ET.parse(source)
                    for part in (examples / xml.findtext('traffic'), source):
                        dest = folder / part.name
                        if not dest.exists():
                            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
                                tmp.write(part.read_bytes())
                            Path(tmp.name).replace(dest)
                    dest = folder / source.name
                    saved = ET.parse(dest)
                    row = db.execute("INSERT INTO scenes(name,map,path,info,label,sets,content,type,traffictype) "
                                     "VALUES(?,?,?,?, '', ',1,', '', 'sim', '')",
                                     (name, Path(saved.findtext('mapfile')).name, str(dest), saved.findtext('info') or ''))
                    db.execute("UPDATE scenesets SET content=rtrim(coalesce(content,','),',')||','||?||',' WHERE id=1",
                               (row.lastrowid,))
                db.execute('INSERT INTO t100_examples VALUES(?)', (name,))
        return {'ok': True}

    def _row(self, scene_id):
        if isinstance(scene_id, bool) or not isinstance(scene_id, int) or scene_id < 1:
            raise ValueError('无效的编辑器场景编号')
        db_path = self.userdata / 'sys/scenario/simu_scene.sqlite'
        if not db_path.is_file():
            raise ValueError('场景库尚未初始化，请先打开场景编辑器')
        with sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True) as db:
            row = db.execute('SELECT name, path, type FROM scenes WHERE id=?',
                             (scene_id,)).fetchone()
        if not row:
            raise ValueError(f'场景 {scene_id} 已被移除')
        name, path, kind = row
        source = Path(path).resolve()
        for owner in ('data', 'sys'):
            root = self.userdata / owner / 'scenario'
            if source.is_relative_to(root / 'scene') and source.is_file():
                if source.suffix.lower() != '.' + kind.lower():
                    raise ValueError(f'场景 {name} 的索引格式与文件不一致')
                return name, source, root
        raise ValueError(f'找不到场景 {name} 的原生文件')

    def event_actors(self, scene_id, site):
        """Read the saved native route anchors without opening or converting a scene."""
        from native_scene import lonlat, traffic_inputs
        from types import SimpleNamespace
        name, source, root = self._row(scene_id)
        if source.suffix.lower() == '.xosc':
            companion = source.with_name(source.stem + '_convert.sim')
            if not companion.is_file() or companion.stat().st_mtime_ns < source.stat().st_mtime_ns:
                raise ValueError('请先用原生编辑器打开场景并保存，再关联交通对象')
            source = root / _relative(root, companion)
        doc = ET.parse(source)
        route = doc.find('planner/egolist/egoinfo/route')
        if route is None:
            route = doc.find('planner/route')
        def anchor(route):
            return site.xy(*lonlat(route['start'])) if route.get('start') else None
        actors = [dict(id='ego', kind='ego', xy=anchor(route.attrib) if route is not None else None)]
        ref = (doc.findtext('traffic') or '').strip()
        if ref:
            path = root / _relative(root, source.parent/ref)
            objects = traffic_inputs(SimpleNamespace(name=name, traffic_path=path))['scene_objects']
            actors.extend(dict(id=o['id'], kind=o['kind'], native_id=o['native_id'], xy=anchor(o['route']))
                          for o in objects)
        return actors

    def require_new_name(self, name):
        db_path = self.userdata / 'sys/scenario/simu_scene.sqlite'
        with sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True) as db:
            if db.execute('SELECT 1 FROM scenes WHERE name=?', (name,)).fetchone():
                raise ValueError('场景已存在，请另存为不同名称')
        if (self.userdata/'data/scenario/scene'/(name+'.sim')).exists():
            raise ValueError('同名场景文件已存在')

    def geometry(self, scene_id, spec, *, saved_revision=None):
        name, source, root = self._row(scene_id)
        if source.suffix.lower() != '.sim':
            return dict(status='other', differences=[])
        raw = source.read_bytes()
        doc = ET.fromstring(raw)
        target = expected(spec)
        result = scene_geometry(doc, target)
        revision = _sha(raw)
        if saved_revision is None or result['status'] == 'other':
            return dict(result, name=name, revision=revision)
        if saved_revision != revision:
            raise ValueError('场景文件已变化，请重新打开')
        if root != self.userdata/'data/scenario' or source.parent != root/'scene':
            raise ValueError('系统场景须另存为用户场景')
        catalog = root/'Catalogs/Vehicles/default.xosc'
        model = ET.parse(catalog).find(".//Vehicle[@name='T100']/BoundingBox")
        if model is None:
            raise ValueError('场景车型目录缺少 T100')
        require_equal({name: dict(model.find(tag).attrib) if model.find(tag) is not None else {}
                       for name, tag in [('boundingBoxCenter', 'Center'), ('dimensions', 'Dimensions')]},
                      target, '编辑器车型目录')
        if result['status'] != 'valid':
            scene_geometry(doc, target, fix=True)
            validate_scene(doc, target)
            with tempfile.NamedTemporaryFile(dir=source.parent, delete=False) as temp:
                pending = Path(temp.name)
            try:
                ET.ElementTree(doc).write(pending, encoding='utf-8', xml_declaration=True)
                validate_scene(ET.parse(pending), target)
                if self._row(scene_id)[1] != source or source.read_bytes() != raw:
                    raise ValueError('场景保存期间已被更改')
                pending.replace(source)
            finally:
                pending.unlink(missing_ok=True)
        validate_scene(ET.parse(source), target)
        return dict(status='valid', corrected=result['status'] != 'valid', revision=_sha(source.read_bytes()))

    def rename(self, scene_id, new_name):
        if not isinstance(new_name, str) or not re.fullmatch(r'[^\W_][\w+().-]*', new_name):
            raise ValueError('场景名应以汉字、字母或数字开头，可包含加减号、下划线、点号和括号')
        folder = self.userdata / 'data/scenario/scene'
        index = self.userdata / 'sys/scenario/simu_scene.sqlite'
        if not index.is_file():
            raise ValueError('原生场景库尚未初始化')
        created = []
        with sqlite3.connect(index, timeout=10) as db:
            db.execute('BEGIN IMMEDIATE')
            old_name, source, _ = self._row(scene_id)
            if source.parent != folder:
                raise ValueError('请将厂家场景另存为用户场景后再改名')
            dest = folder / (new_name + source.suffix)
            if len(os.fsencode(dest.name)) > 255:
                raise ValueError('场景名过长')
            if old_name == new_name and source == dest:
                return dict(ok=True, id=scene_id, name=new_name)
            if db.execute('SELECT 1 FROM scenes WHERE id<>? AND (name=? OR path=?)',
                          (scene_id, new_name, str(dest))).fetchone():
                raise ValueError('场景库已存在同名场景：' + new_name)
            # Content and relative references stay intact. Link before committing the
            # index so concurrent readers always have a complete file at the indexed path.
            old_prj, new_prj = source.with_suffix('.prj'), dest.with_suffix('.prj')
            prj_before = None
            try:
                recovered = dest.is_file() and not dest.is_symlink() and dest.samefile(source)
                if not recovered:
                    try:
                        os.link(source, dest)
                    except FileExistsError as error:
                        raise ValueError('目标场景文件已存在：' + dest.name) from error
                    created.append(dest)
                if old_prj.is_file():
                    prj_before = old_prj.read_bytes()
                    project = ET.fromstring(prj_before)
                    for item in project.findall('./files/simulation'):
                        if item.text == source.name:
                            item.text = dest.name
                    content = ET.tostring(project, encoding='utf-8', xml_declaration=True)
                    if not (recovered and new_prj.is_file() and new_prj.read_bytes() == content):
                        with tempfile.NamedTemporaryFile(dir=folder) as tmp:
                            tmp.write(content)
                            tmp.flush()
                            try:
                                os.link(tmp.name, new_prj)
                            except FileExistsError as error:
                                raise ValueError('目标场景工程文件已存在：' + new_prj.name) from error
                        created.append(new_prj)
                db.execute('UPDATE scenes SET name=?,path=? WHERE id=?', (new_name,str(dest),scene_id))
                db.commit()
            except BaseException:
                for path in reversed(created):
                    path.unlink(missing_ok=True)
                raise
            db.execute('BEGIN IMMEDIATE')
            shared = db.execute('SELECT 1 FROM scenes WHERE path=?', (str(source),)).fetchone()
            if not shared:
                if source.exists() and dest.exists() and dest.samefile(source):
                    source.unlink()
                if prj_before is not None and old_prj.is_file() and old_prj.read_bytes() == prj_before:
                    old_prj.unlink()
        return dict(ok=True, id=scene_id, name=new_name)

    def capture(self, scene_id, *, preview=False):
        name, source, root = self._row(scene_id)
        sim = source
        before = source.read_bytes()
        observed_source = before
        if preview and source.suffix.lower() == '.xosc':
            sim = root / _relative(root, source.with_name(source.stem + '_convert.sim'))
            if not sim.is_file() or sim.stat().st_mtime_ns < source.stat().st_mtime_ns:
                raise ValueError('请重新打开场景，核对原生转换结果')
        elif source.suffix.lower() == '.xosc':
            # Opening the exact saved ID asks the editor's native parser to
            # regenerate the companion SIM and traffic files for this revision.
            req = Request('http://127.0.0.1:9000/openscene/v2',
                          data=_canonical({'id': scene_id}),
                          headers={'Content-Type': 'application/json'})
            with urlopen(req, timeout=60) as response:
                result = json.load(response)
            if not isinstance(result, dict) or not result.get('sim'):
                raise ValueError(f'原生场景服务无法转换 {name}')
            # Tencent v1 appends one LF when it opens an XOSC that has no
            # final newline. Archive the author's bytes and only allow that
            # exact normalisation during conversion.
            observed_source = source.read_bytes()
            if observed_source != before and (before.endswith(b'\n') or observed_source != before+b'\n'):
                raise ValueError(f'场景 {name} 在准备运行期间被修改，请重新发车')
            sim = source.with_name(source.stem + '_convert.sim')
            if not sim.is_file() or sim.stat().st_mtime_ns < source.stat().st_mtime_ns:
                raise ValueError(f'{name} 的原生场景转换尚未完成')
        if sim.suffix.lower() != '.sim':
            raise ValueError(f'无法执行场景格式 {source.suffix}')
        sim_bytes = sim.read_bytes()
        xml = ET.fromstring(sim_bytes)
        source_path = _relative(root, source)
        files = {source_path: before, _relative(root, sim): sim_bytes}
        project = sim.with_suffix('.prj')
        if project.is_file():
            files[_relative(root, project)] = project.read_bytes()
        refs = {}
        for key in ('traffic', 'mapfile', 'environment', 'sensor', 'grading'):
            reference = (xml.findtext(key) or '').strip()
            if not reference:
                if key in ('traffic', 'mapfile'):
                    raise ValueError(f'场景 {name} 缺少 {key}')
                continue
            relative = _relative(root, sim.parent / reference)
            try:
                files[relative] = (root / relative).read_bytes()
            except OSError as e:
                title = {'traffic':'交通文件', 'mapfile':'地图', 'environment':'环境文件',
                         'sensor':'传感器文件', 'grading':'评价文件'}[key]
                raise ValueError(f'场景「{name}」缺少或无法读取{title}：{relative}') from e
            refs[key] = str(relative)
        header = dict(scene_id=scene_id, name=name, scenario=str(_relative(root, sim)),
                      source=str(_relative(root, source)), refs=refs,
                      files={str(path): _sha(data) for path, data in files.items()})
        digest = _sha(_canonical(header))
        if self._row(scene_id) != (name, source, root) or any(
                (root / path).read_bytes() != (observed_source if path==source_path else data)
                for path, data in files.items()):
            raise ValueError(f'场景 {name} 在准备运行期间被修改，请重新发车')
        if preview:
            return CapturedScene(digest, name, scene_id, root, sim,
                                 root / refs['mapfile'], root / refs['traffic'])
        return self._publish(header,files,digest)

    def reseal(self,scene,snapshot,binding):
        """Republish the archived native inputs with an independently verified binding."""
        if not scene.configuration:
            raise ValueError('重跑缺少已绑定的原始快照')
        return self.seal(scene,snapshot,binding,rerun=True)

    def seal(self,scene,snapshot,binding,*,rerun=False):
        """Bind native files and normalized S inputs, independent of run token and wall time."""
        manifest=(scene.root/'revision.json').read_bytes()
        if _sha(manifest)!=scene.digest:
            raise ValueError('原生快照与当前场景不一致')
        header=json.loads(manifest)
        if rerun:
            if header.pop('configuration')['snapshot']!=snapshot:
                raise ValueError('原始快照不同')
        if (_sha(_canonical(header))!=snapshot['scene_digest'] or
                'configuration' in header or header['scene_id']!=binding['scene_id']
                or header['scene_id']!=snapshot['scene_id']):
            raise ValueError('场景与主车绑定标识不一致')
        header['configuration']=dict(schema=2,snapshot=snapshot,binding=binding)
        files={}
        for name,expected in header['files'].items():
            path=_relative(scene.root,scene.root/name)
            raw=(scene.root/path).read_bytes()
            if _sha(raw)!=expected:
                raise ValueError(f'冻结时原生资源已改变 {name}')
            files[path]=raw
        return self._publish(header,files,_sha(_canonical(header)))

    def _publish(self,header,files,digest):
        self.archive.mkdir(parents=True, exist_ok=True)
        target = self.archive / digest
        if not target.is_dir():
            with tempfile.TemporaryDirectory(dir=self.archive) as tmp:
                stage = Path(tmp) / 'revision'
                stage.mkdir()
                for path, data in files.items():
                    dest = stage / path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(data)
                (stage / 'revision.json').write_bytes(_canonical(header))
                try:
                    stage.rename(target)
                except OSError:
                    if not target.is_dir():
                        raise
        return self.restore(digest)

    def restore(self, digest):
        if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('无效场景快照编号')
        root = self.archive / digest
        try:
            manifest = (root / 'revision.json').read_bytes()
        except OSError as e:
            raise ValueError(f'缺少场景快照清单：{digest}/revision.json') from e
        if _sha(manifest) != digest:
            raise ValueError('场景快照清单已改变')
        header = json.loads(manifest)
        for name, expected in header['files'].items():
            path = root / _relative(root, root / name)
            try:
                content=path.read_bytes()
            except OSError as e:
                raise ValueError(f'场景「{header["name"]}」的快照缺少文件：{name}') from e
            if _sha(content) != expected:
                raise ValueError(f'场景「{header["name"]}」的快照资源已改变：{name}')
        config=header.get('configuration')
        if config is not None:
            native={k:v for k,v in header.items() if k!='configuration'}
            if config.get('schema')!=2 or config['snapshot']['scene_digest']!=_sha(_canonical(native)):
                raise ValueError('场景快照原生版本与 S 配置不匹配')
        return CapturedScene(digest, header['name'], header['scene_id'], root,
                             root / header['scenario'], root / header['refs']['mapfile'],
                             root / header['refs']['traffic'],config)
