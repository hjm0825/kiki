"""The desktop and the coordinator share module registrations and scheme IDs."""
import contextlib
import json
import re
import sqlite3
import tempfile
import threading
import uuid
from pathlib import Path

from module_package import install_package, unpack
from release_store import NAME, digest_file, registered, verify


def scheme_members(encoded):
    if not isinstance(encoded, str):
        return None
    names = [line.split(':',1)[0] for line in encoded.splitlines()]
    if len(names)!=2 or not all(NAME.fullmatch(n) for n in names):
        return None
    planning=[n for n in names if n.startswith('P')]
    control=[n for n in names if n.startswith('C')]
    return (planning[0],control[0]) if len(planning)==len(control)==1 else None


def scheme_list(db):
    result=[]
    for ident,name,modules in db.execute('SELECT id,name,modules FROM module_scheme ORDER BY id'):
        pair=scheme_members(modules)
        if pair:
            result.append(dict(id=ident,name=name,planning=pair[0],control=pair[1]))
    return result


def set_ego_scheme(db, scheme_id):
    # Both groups must become visible to Tencent's GetMultiEgoScheme together.
    db.executemany('INSERT OR REPLACE INTO multiego_scheme(name,scheme_id,type) VALUES (?,?,?)',
                   [('Ego_001', scheme_id, 1), ('Scene', 99999, 0)])


def compatible(planning, control):
    return (planning['kind']=='planning' and control['kind']=='control'
            and planning['interface']==control['interface'] and
            planning['protocol_sha256']==control['protocol_sha256'])


def create_scheme(db, name, planning, control):
    # ID 99999 belongs to Traffic. Existing native and custom IDs must survive restart.
    ids={r[0] for r in db.execute('SELECT id FROM module_scheme')}
    ident=next((n for n in range(1,99999) if n not in ids), None)
    if ident is None:
        raise ValueError('原生方案编号已用完')
    db.execute('INSERT INTO module_scheme(id,name,modules,active,category) VALUES(?,?,?,0,?)',
               (ident,name,planning+':50\n'+control+':50',''))
    return dict(id=ident,name=name,planning=planning,control=control)


class ModuleRegistry:
    def __init__(self, root, state):
        self.root=Path(root)
        self.store=Path(state)/'modules'
        self.database=Path(state)/'native-profile/data/service.sqlite'
        self.candidates={}
        self.lock=threading.Lock()

    @contextlib.contextmanager
    def connection(self):
        if not self.database.is_file():
            raise ValueError('原生主车服务尚未完成初始化')
        with contextlib.closing(sqlite3.connect(self.database,timeout=10)) as db, db:
            yield db

    def list_schemes(self):
        with self.connection() as db:
            return scheme_list(db)

    def selected(self):
        with self.connection() as db:
            row=db.execute("SELECT s.id,s.name,s.modules FROM module_scheme s JOIN multiego_scheme m ON m.scheme_id=s.id WHERE m.name='Ego_001'").fetchone()
            if row and (pair:=scheme_members(row[2])):
                return dict(selected_scheme_id=row[0],selected_scheme=row[1],
                            selected_version=pair[0],selected_control=pair[1])
        return {}

    def activate(self, body):
        ident = body.get('scheme_id')
        if type(ident) is not int or 'expected_id' not in body:
            raise ValueError('请选择已登记的模组')
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            self.require_idle(db)
            known = {s['id']:s for s in scheme_list(db)}
            if ident not in known:
                raise ValueError('模组不存在')
            row = db.execute("SELECT scheme_id FROM multiego_scheme WHERE name='Ego_001'").fetchone()
            current = row[0] if row and row[0] in known else None
            if current != body['expected_id'] and current != ident:
                raise ValueError('主车模组已被切换，请重新选择')
            set_ego_scheme(db, ident)
            return known[ident]

    @staticmethod
    def require_idle(db):
        # Persist the recovery record in the *same* transaction as the switch.
        db.execute('CREATE TABLE IF NOT EXISTS s_ego_owner(singleton INTEGER PRIMARY KEY CHECK(singleton=1), '
                   'token TEXT, previous TEXT, target TEXT)')
        if db.execute('SELECT 1 FROM s_ego_owner').fetchone():
            raise ValueError('存在运行或尚未恢复的调度选择，禁止切换或发车')

    @staticmethod
    def _groups(db):
        return [list(r) for r in db.execute(
            "SELECT name,scheme_id,type FROM multiego_scheme WHERE name IN ('Ego_001','Scene') ORDER BY name")]

    @staticmethod
    def _members(db, ident):
        row = db.execute('SELECT modules FROM module_scheme WHERE id=?', (ident,)).fetchone()
        if not row or not scheme_members(row[0]):
            raise ValueError('调度方案成员缺失或异常')
        return row[0]

    def claim(self, manifest):
        target = manifest['scheme_id']
        names = [manifest[k]['id'] for k in ('version', 'control')]
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            self.require_idle(db)
            encoded = self._members(db, target)
            if encoded != '\n'.join(n+':50' for n in names):
                raise ValueError('调度器实际成员或优先级与发车配置不同')
            for name, category in zip(names, (103, 104)):
                row = db.execute('SELECT bin_path,bin_args,category,exec_period,response_time,auto_launch '
                                 'FROM module_config WHERE name=?', (name,)).fetchone()
                if row != ('/bin/bash', str(self.root/'tools/tad_sim/run_module.sh')+'\n'+name, category, 50, 50, 1):
                    raise ValueError(f'{name} 的调度入口或周期不符')
            previous = self._groups(db)
            if len(previous) != 2 or previous[1] != ['Scene', 99999, 0] or previous[0][2] != 1:
                raise ValueError('无法确认原调度选择')
            original = dict(groups=previous, members=self._members(db, previous[0][1]))
            owned = {}
            if manifest.get('binding', {}).get('weather'):
                row = db.execute("SELECT exec_period,response_time,auto_launch,so_path,bin_path,init_args "
                                 "FROM module_config WHERE name='Enviroment'").fetchone()
                library = self.root/'vendor/tadsim-1.0.0/opt/tadsim/resources/app/service/envpb/libenvpb.so'
                if (not row or row[:3] != (50,50,1) or not row[3] or Path(row[3]).resolve()!=library.resolve()
                        or row[4] or row[5]):
                    raise ValueError('原生天气模块入口或周期不符')
                before, = db.execute('SELECT modules FROM module_scheme WHERE id=99999').fetchone()
                if 'Enviroment:50' not in before.splitlines() or 'Traffic:50' not in before.splitlines():
                    raise ValueError('原生场景模块与天气配置冲突')
                owned['scene'] = before
            set_ego_scheme(db, target)
            current = [['Ego_001', target, 1], ['Scene', 99999, 0]]
            if self._groups(db) != current:
                raise ValueError('未能切换调度选择')
            db.execute('INSERT INTO s_ego_owner VALUES(1,?,?,?)',
                       (manifest['request_id'], json.dumps(original),
                        json.dumps(dict(groups=current, members=encoded, **owned))))

    def check_owner(self, token, restore=False):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT previous,target FROM s_ego_owner WHERE token=?', (token,)).fetchone()
            if not row:
                raise ValueError('调度会话不一致')
            previous, target = map(json.loads, row)
            if self._groups(db) != target['groups']:
                raise ValueError('运行中调度选择被其他操作改变')
            if 'scene' in target:
                if db.execute('SELECT modules FROM module_scheme WHERE id=99999').fetchone() != (target['scene'],):
                    raise ValueError('运行中原生场景模块被其他操作改变')
            if not restore:
                if self._members(db, target['groups'][0][1]) != target['members']:
                    raise ValueError('加载期间调度成员已变化')
                return
            old = previous['groups'][0][1]
            if self._members(db, old) != previous['members']:
                raise ValueError('原调度成员已变化')
            set_ego_scheme(db, old)
            if self._groups(db) != previous['groups']:
                raise ValueError('未能恢复原调度选择')
            db.execute('DELETE FROM s_ego_owner WHERE token=?', (token,))

    def resolve(self, ident, planning, control):
        for scheme in self.list_schemes():
            if scheme['planning']!=planning or scheme['control']!=control:
                continue
            if (ident is not None and scheme['id']==ident) or (ident is None and scheme['name']==planning+' + '+control):
                return scheme
        # Older native profiles may have been created before the last P/C pair
        # was published. Restore its preset when a legacy scene or rerun asks for it.
        if ident is None:
            p,c=verify(self.store,planning),verify(self.store,control)
            if compatible(p,c):
                self.register_native(p)
                return next(s for s in self.list_schemes() if s['name']==planning+' + '+control)
        raise ValueError('模组不存在或所选成员与该模组不一致')

    def scan(self, body):
        directory=Path(body.get('directory') or self.root/'packages/module-bundles').expanduser().resolve()
        if not directory.is_dir():
            raise ValueError('请选择包含模块包的本地文件夹')
        items={}
        for file in sorted(directory.glob('*.tadmod')):
            if not file.is_file():
                continue
            try:
                with tempfile.TemporaryDirectory() as scratch:
                    checksum=digest_file(file)
                    _,record=unpack(file,Path(scratch))
                    target=self.store/record['id']
                    if target.exists() and verify(self.store,record['id'])!=record:
                        continue
            except (ValueError,KeyError,OSError,TypeError):
                continue
            key=uuid.uuid4().hex
            items[key]=(file,checksum,record)
        with self.lock:
            self.candidates=items
        return dict(directory=str(directory),packages=[
            dict(token=k,file=v[0].name,name=v[2]['name'],kind=v[2]['kind']) for k,v in items.items()])

    def install(self, body):
        with self.lock:
            candidate=self.candidates.get(body.get('token'))
        if candidate is None:
            raise ValueError('候选已失效，请重新扫描模块包')
        file,checksum,_=candidate
        data=install_package(file,self.store,checksum,self.register_native)
        return dict(module=data)

    def register_native(self, item):
        name=item['name']
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            existing=db.execute('SELECT bin_path,bin_args,category FROM module_config WHERE name=?',(name,)).fetchone()
            expected=('/bin/bash',str(self.root/'tools/tad_sim/run_module.sh')+'\n'+name,103 if item['kind']=='planning' else 104)
            if existing is not None and existing!=expected:
                raise ValueError('同名原生模块已绑定不同入口')
            if existing is None:
                db.execute("""INSERT INTO module_config(name,exec_period,response_time,init_args,auto_launch,dep_paths,so_path,
                           bin_path,bin_args,cmd_timeout,step_timeout,category,shadow_id)
                           VALUES(?,50,50,'',1,'','',?,?,120000,60000,?,0)""",(name,*expected))
            for other in registered(self.store):
                p,c=(item,other) if item['kind']=='planning' else (other,item)
                if not compatible(p,c):
                    continue
                preset=p['name']+' + '+c['name']
                current=db.execute('SELECT modules FROM module_scheme WHERE name=?',(preset,)).fetchone()
                if current is None:
                    create_scheme(db,preset,p['name'],c['name'])
                elif scheme_members(current[0])!=(p['name'],c['name']):
                    raise ValueError('同名原生方案已绑定不同成员')

    def save(self, body):
        name=body.get('name')
        if not isinstance(name,str) or not (name:=name.strip()) or len(name)>128 or any(ord(c)<32 for c in name):
            raise ValueError('请输入有效的模组名称（1–128 个字符）')
        if name=='TADSIM_GLOBAL' or re.fullmatch(r'P[0-9]+_Planning \+ C[0-9]+_Control',name):
            raise ValueError('该名称由预设方案使用')
        p=verify(self.store,body.get('planning'))
        c=verify(self.store,body.get('control'))
        if not compatible(p,c):
            raise ValueError('请选择一块规划和一块兼容控制')
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM module_scheme WHERE name=?',(name,)).fetchone():
                raise ValueError('已有同名模组，请更换名称')
            return create_scheme(db,name,p['id'],c['id'])
