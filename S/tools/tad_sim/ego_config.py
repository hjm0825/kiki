"""Scene-local ego choices, independent of the mutable TAD vehicle catalogue."""
import contextlib
import hashlib
import json
import re
import sqlite3
from copy import deepcopy

from release_store import identity, verify
from adapter import sensor_config, weather

ROLES = ('planning', 'control')
INITIAL = dict(planning='P1.0.0', control='C1.0.0')


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':'))


def legacy_versions(registry, name):
    from module_registry import scheme_members
    with registry.connection() as db:
        rows = db.execute('SELECT modules FROM module_scheme WHERE name=?', (name,)).fetchall()
    if len(rows) != 1 or not (pair := scheme_members(rows[0][0])):
        raise ValueError(f'旧组合「{name}」缺失、重名或成员有歧义，请分别选择规划和控制')
    result = {}
    for role, registration in zip(ROLES, pair):
        resolved = identity(verify(registry.store, registration))
        if not resolved['version'] or resolved['role'] != role:
            raise ValueError(f'{role} 无法还原 {registration} 的完整版本')
        result[role] = resolved['version']
    return result


def scene_key(scene_id, ego):
    if type(scene_id) is not int or scene_id < 1 or not isinstance(ego, str) or not re.fullmatch(r'Ego_[0-9]{3}', ego):
        raise ValueError('请指定场景和主车编号')
    return f'{scene_id}/{ego}'


class EgoConfig:
    def __init__(self, path, catalog, lookup, legacy):
        self.path, self.catalog, self.lookup, self.legacy = path, catalog, lookup, legacy

    @contextlib.contextmanager
    def transaction(self):
        with contextlib.closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS configs(k TEXT PRIMARY KEY, rev INTEGER, value TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, digest TEXT, reply TEXT)')
            yield db

    @staticmethod
    def read(db, key):
        row = db.execute('SELECT rev,value FROM configs WHERE k=?', (key,)).fetchone()
        if row:
            return row[0], json.loads(row[1])
        return 0, dict(selected=INITIAL.copy() if key == 'defaults' else {}, versions={})

    def create_attached(self, db, scene_id):
        """Same SQLite transaction as the business editor's native scene entry."""
        _, defaults = self.read(db, 'defaults')
        _, config = self.read(db, scene_key(scene_id, 'Ego_001'))
        config['observation'] = defaults.get('observation') or sensor_config.factory()
        self.edit(config, defaults, {r: dict(version=v) for r,v in defaults['selected'].items()})
        db.execute('INSERT INTO ego.configs VALUES (?,?,?)',
                   (scene_key(scene_id, 'Ego_001'), 1, encode(config)))

    def edit(self, config, defaults, changes, *, global_edit=False):
        if not isinstance(changes, dict) or changes.keys() - {*ROLES, 'observation','weather'}:
            raise ValueError('未知主车模块类别')
        for role, patch in changes.items():
            if role == 'weather':
                if global_edit:
                    raise ValueError('天气仅能保存至场景')
                config[role] = weather.validate(patch)
                continue
            if role == 'observation':
                config[role] = sensor_config.validate(patch)
                continue
            if not isinstance(patch, dict) or patch.keys() - {'version', 'values', 'reset', 'inherit', 'select'}:
                raise ValueError(f'{role} 配置格式错误')
            version = patch.get('version', config['selected'].get(role))
            entry = self.catalog(version)
            if entry.identity['role'] != role:
                raise ValueError(f'{role} 与版本 {version} 不符')
            previous = config['versions'].get(config['selected'].get(role))
            current = config['versions'].get(version)
            if current and current['identity'] != entry.identity:
                raise ValueError(f'{version} 与保存的模块身份不符')
            base = None if global_edit else defaults['versions'].get(version)
            if base and base['identity'] != entry.identity:
                raise ValueError(f'{version} 的默认参数属于其他构建')
            initial = base['values'] if base else entry.values
            reset = patch.get('reset', False)
            if type(reset) is not bool or not isinstance(patch.get('values', {}), dict):
                raise ValueError('参数更新格式错误')
            values = deepcopy(initial if reset or not current else current['values'])
            if 'inherit' in patch:
                if not previous or global_edit:
                    raise ValueError('缺少可继承的场景版本')
                source = self.catalog(previous['identity']['version'])
                if source.identity != previous['identity']:
                    raise ValueError('继承来源身份已变化')
                values.update(entry.inherit(source, previous['values'], patch['inherit']))
            values.update(patch.get('values', {}))
            config['versions'][version] = dict(identity=entry.identity, values=entry.validate(values))
            if not global_edit and 'select' in patch or type(patch.get('select', True)) is not bool:
                raise ValueError('默认版本设置格式错误')
            if patch.get('select', True):
                config['selected'][role] = version

    def blockers(self, config):
        errors = {}
        for role in ROLES:
            version = config['selected'].get(role)
            if not version:
                errors[role] = '尚未选择具体版本'
                continue
            try:
                item = config['versions'][version]
                entry = self.catalog(version)
                if entry.identity != item['identity'] or entry.identity['role'] != role:
                    raise ValueError('模块身份不一致')
                entry.validate(item['values'])
            except (ValueError, KeyError, OSError) as exc:
                errors[role] = f'{version} · {exc}'
        if not errors:
            pair = [config['versions'][config['selected'][r]]['identity'] for r in ROLES]
            if any(pair[0][k] != pair[1][k] for k in ('protocol_sha256', 'interface')):
                errors['control'] = '规划与控制协议不兼容'
        return errors

    def request(self, body, *, global_edit=False, tuning_receipt=None, preview_legacy=None):
        action = body.get('action', 'read')
        if action not in (('read', 'save', 'preview') if global_edit else
                          ('read', 'create', 'copy', 'save', 'preview', 'batch', 'restore', 'migrate')):
            raise ValueError('未知配置操作')
        write = action not in ('read', 'preview', 'batch')
        key = 'defaults' if global_edit else scene_key(body['scene_id'], body['ego'])
        with self.transaction() as db:
            if write:
                rid = body.get('request_id')
                if not isinstance(rid, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', rid):
                    raise ValueError('缺少有效请求编号')
                digest = hashlib.sha256(encode([key, body]).encode()).hexdigest()
                old = db.execute('SELECT digest,reply FROM receipts WHERE id=?', (rid,)).fetchone()
                if old:
                    if digest != old[0]:
                        raise ValueError('同一请求编号对应不同内容')
                    return json.loads(old[1])
            if not global_edit:
                self.lookup(body['scene_id'])
            rev, config = self.read(db, key)
            default_rev, defaults = self.read(db, 'defaults')
            if not rev and not global_edit and action == 'read' and preview_legacy is not None:
                # Resolve the old controller without persisting a migration on cancel.
                action = 'migrate'
                body = dict(body, revision=0, defaults_revision=default_rev, legacy=preview_legacy)
            if 'observation' not in defaults:
                defaults['observation'] = sensor_config.factory()
            if action != 'read':
                if type(body.get('revision')) is not int or body['revision'] != rev:
                    raise ValueError('配置修订已变化，请重新加载')
                if not global_edit and (type(body.get('defaults_revision')) is not int or
                                        body['defaults_revision'] != default_rev):
                    raise ValueError('默认配置已变化，请重新检查')
            if action in ('create', 'copy', 'migrate') and rev:
                raise ValueError('此主车已有配置')
            if not global_edit and not rev and action in ('save', 'batch'):
                raise ValueError('请先创建或迁移主车配置')
            if action == 'copy':
                source = body['source_id']
                self.lookup(source)
                original_rev, config = self.read(db, scene_key(source, body['ego']))
                if not original_rev or type(body.get('source_revision')) is not int or original_rev != body['source_revision']:
                    raise ValueError('另存来源配置缺失或已变化')
            elif action == 'migrate':
                name = body['legacy']
                config['legacy'] = name
                try:
                    choices = self.legacy(name)
                    # Old combinations ran the package as shipped, before editable defaults.
                    self.edit(config, {'versions': {}}, {r: dict(version=choices[r]) for r in ROLES})
                except (OSError, ValueError, KeyError) as exc:
                    config.update(selected={}, versions={}, legacy_error=str(exc))
            elif action in ('create', 'restore') or (action == 'preview' and body.get('restore') is True):
                self.edit(config, defaults, {r: dict(version=v, reset=True) for r, v in defaults['selected'].items()})
            if (action in ('create', 'migrate', 'restore') or
                    action == 'preview' and body.get('restore') is True):
                config['observation'] = deepcopy(defaults['observation'])
            if 'observation' not in config:
                # Configs predating sensors use the shipped profile, never subsequent user edits.
                config['observation'] = sensor_config.factory()
            if not global_edit:
                config.setdefault('weather',weather.factory())
            if action in ('save', 'preview', 'batch'):
                self.edit(config, defaults, body['changes'], global_edit=global_edit)
            elif 'changes' in body:
                raise ValueError('此操作不接受参数覆盖')
            if 'barriers' in body:
                from adapter.editable_world import schedule
                if global_edit or action not in ('save','preview','create','copy'):
                    raise ValueError('仅场景可编辑路障事件')
                config['barriers']=schedule(body['barriers'])
            blockers = {} if global_edit else self.blockers(config)
            if action == 'batch' and blockers:
                raise ValueError(encode(blockers))
            if write:
                rev += 1
                db.execute('INSERT OR REPLACE INTO configs VALUES (?,?,?)', (key, rev, encode(config)))
            reply = dict(revision=rev, defaults_revision=rev if global_edit else default_rev,
                         config=config, blockers=blockers)
            if write:
                if tuning_receipt is not None:
                    db.execute('CREATE TABLE IF NOT EXISTS tuning_saves(id TEXT PRIMARY KEY, receipt TEXT)')
                    db.execute('INSERT INTO tuning_saves VALUES (?,?)',
                               (rid, encode(dict(tuning_receipt, revision=rev))))
                db.execute('INSERT INTO receipts VALUES (?,?,?)', (rid, digest, encode(reply)))
            return reply
