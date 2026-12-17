"""Versioned map workspace. A revision only becomes visible after the complete draft validates."""
import base64
import contextlib
import json
import re
import sqlite3
from pathlib import Path

from business_map import BusinessMap, canonical, parse, sha
from business_editor import apply, topology
from site_map import SiteMap, matches_id
from road_export import sampled


def key(value):
    if not isinstance(value,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,128}',value):
        raise ValueError('无效的地图或请求编号')
    return value


class MapStore:
    def __init__(self,state):
        self.state = Path(state)
        self.root = self.state/'map-workspace'
        self.versions = self.root/'versions'

    @contextlib.contextmanager
    def transaction(self,editor=False):
        self.root.mkdir(parents=True,exist_ok=True)
        with contextlib.closing(sqlite3.connect(self.root/'index.sqlite',timeout=20)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS versions(id,revision,source_id,name,bundle,PRIMARY KEY(id,revision));
                CREATE TABLE IF NOT EXISTS parts(upload,part INTEGER,data BLOB,PRIMARY KEY(upload,part));
                CREATE TABLE IF NOT EXISTS requests(id PRIMARY KEY,hash,reply);
                CREATE TABLE IF NOT EXISTS scene_maps(id INTEGER PRIMARY KEY,map_id,body);
                CREATE TABLE IF NOT EXISTS view_zones(scope PRIMARY KEY,revision INTEGER,body);
                CREATE TABLE IF NOT EXISTS view_members(scene INTEGER PRIMARY KEY,scope,zone);
                CREATE TABLE IF NOT EXISTS business_scenes(scene INTEGER PRIMARY KEY,revision,bundle,body);
            """)
            if editor:
                from map_scenes import attach
                attach(db,self.state)
            db.execute('BEGIN IMMEDIATE')
            from map_scenes import recover
            recover(self,db)
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally:
                if editor:
                    db.execute('BEGIN IMMEDIATE')
                    recover(self,db)

    @staticmethod
    def rows(db,ident):
        return [dict(revision=r,source_id=s,name=n,bundle_id=b)
                for r,s,n,b in db.execute('SELECT revision,source_id,name,bundle FROM versions '
                                           'WHERE id=? ORDER BY revision DESC',(ident,))]

    def model(self, row):
        if not matches_id(row['source_id']):
            raise ValueError('无效地图摘要')
        return BusinessMap.restore(self.versions/row['source_id'])

    @staticmethod
    def part(db, body):
        upload,part = key(body['upload']),body['part']
        if type(part) is not int or part<0 or body['revision']!=0:
            raise ValueError('无效分块编号')
        raw = base64.b64decode(body['data'],validate=True)
        if not raw or len(raw)>45000 or sha(raw)!=body['sha256']:
            raise ValueError('地图分块长度或摘要不符')
        upload=key(body.get('map_id',upload))+'/'+upload
        old=db.execute('SELECT data FROM parts WHERE upload=? AND part=?',(upload,part)).fetchone()
        if old and old[0]!=raw:
            raise ValueError('同编号分块内容冲突')
        if not old:
            db.execute('INSERT INTO parts VALUES(?,?,?)',(upload,part,raw))
        return dict(part=part,received=len(raw))

    @staticmethod
    def assemble(db,body):
        upload = key(body['map_id'])+'/'+key(body['upload'])
        rows = db.execute('SELECT part,data FROM parts WHERE upload=? ORDER BY part',(upload,)).fetchall()
        if (type(body['count']) is not int or not rows or len(rows)!=body['count']
                or any(n!=i for i,(n,_) in enumerate(rows))):
            raise ValueError('上传地图缺块')
        data = b''.join(r[1] for r in rows)
        if sha(data)!=body['sha256']:
            raise ValueError('地图整体摘要不符')
        db.execute('DELETE FROM parts WHERE upload=?',(upload,))
        return data

    def request(self, body, *, create_ego=None):
        op = body['action']
        scene_op=op in ('references','new_scene','preview_upgrade','upgrade','zones')
        with self.transaction(editor=scene_op) as db:
            if op=='zones':
                from view_zones import request
                return request(self,db,body)
            if op=='list':
                return dict(maps=[dict(map_id=i,**self.rows(db,i)[0]) for i, in
                                  db.execute('SELECT DISTINCT id FROM versions ORDER BY id')])
            if op=='yard_defaults':
                from yard import DEFAULTS
                return dict(parameters=DEFAULTS)
            ident = key(body.get('map_id', body.get('upload')))
            rows = self.rows(db,ident)
            if op=='check_elements':
                from business_elements import inspect
                if not rows or rows[0]['revision']!=body['revision']:
                    raise ValueError('地图已更新，请重新打开')
                return inspect(body['elements'],{},self.model(rows[0]).references)
            if op=='diff':
                from map_positions import differences
                versions={r['revision']:r for r in rows}
                return differences(self.model(versions[body['base']]),self.model(versions[body['revision']]))
            if scene_op:
                from map_scenes import scene_request
                if op=='references':
                    return scene_request(self,db,body,ident,rows)
            if op=='history':
                return dict(versions=rows)
            if op in ('read','export'):
                revision = body.get('revision',rows[0]['revision'] if rows else None)
                row = next((r for r in rows if r['revision']==revision),None)
                if not row:
                    raise ValueError('地图修订不存在')
                model = self.model(row)
                if op=='export':
                    return dict(data=base64.b64encode(model.raw).decode(),sha256=model.source_sha256,
                                supplement=model.supplement)
                refs = [dict(ref, path=sampled(ref) if ref['geometry']=='MultiPoint' else ref['points'],
                             properties=model.edges[k]['properties']) for k,ref in model.references.items()]
                return dict(**row,map_id=ident,roads=refs,nodes=model.nodes,simulation=model.supplement,
                            issues=model.issues,topology=topology(model),yard=model.document.get('s_yard'))
            rid = key(body['request_id'])
            signature = sha(canonical(body))
            old = db.execute('SELECT hash,reply FROM requests WHERE id=?',(rid,)).fetchone()
            if old:
                if old[0]!=signature:
                    raise ValueError('地图请求编号冲突')
                return json.loads(old[1])
            revision = body['revision']
            if type(revision) is not int or revision!=(rows[0]['revision'] if rows else 0):
                raise ValueError('地图已更新，请重新加载')
            if scene_op:
                result=scene_request(self,db,body,ident,rows)
                if op=='new_scene' and create_ego:
                    create_ego(db,result['scene_id'])
                if op=='preview_upgrade':
                    return result
            elif op=='part':
                result = self.part(db,body)
            elif op in ('import','yard','edit','revert','publish'):
                if op in ('import','yard'):
                    if rows:
                        raise ValueError('该地图已经存在，请创建独立副本')
                    name = body['name']
                    if not isinstance(name,str) or not name.strip():
                        raise ValueError('缺少地图名称')
                    if op=='yard':
                        from yard import generate
                        model=generate(**body['parameters'])
                    else:
                        model = BusinessMap(self.assemble(db,body),body.get('simulation'))
                else:
                    if not rows:
                        raise ValueError('请先导入地图')
                    name = rows[0]['name']
                    if op=='revert':
                        previous = next((r for r in rows if r['revision']==body['target']),None)
                        if not previous:
                            raise ValueError('无法恢复指定版本')
                        model = self.model(previous)
                    else:
                        model = self.model(rows[0])
                    if op=='edit':
                        model = apply(model,body['changes'])
                model.archive(self.versions)
                bundle = None
                if op=='publish':
                    from business_elements import inspect
                    issues=inspect(model.supplement.get('elements',{}),{},model.references)['issues']
                    if issues:
                        raise ValueError('地图业务元素待修复：'+'，'.join(e['object']+' '+e['error'] for e in issues))
                    if topology(model)['disconnected']:
                        raise ValueError('道路存在断路或孤立点，请先修复')
                    site = SiteMap.publish(self.state,model)
                    bundle = site.bundle.identity
                result = dict(map_id=ident,revision=revision+1,source_id=model.identity,bundle_id=bundle)
                db.execute('INSERT INTO versions VALUES(?,?,?,?,?)',(ident,revision+1,model.identity,name,bundle))
            else:
                raise ValueError('未知地图操作')
            db.execute('INSERT INTO requests VALUES(?,?,?)',(rid,signature,canonical(result)))
            return result
