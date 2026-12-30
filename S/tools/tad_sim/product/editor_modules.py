"""Engineering entry points for the P2 workbench's private per-ego editor."""
from release_store import FROZEN, identity

from . import editor_binding
from .contract import ensure
from .engineering_release import NAME, RECORD, VERSION
from .engineering_store import EngineeringEgos, EngineeringStore, NOTE


class ModuleEditor:
    """Extend the native store without adding a second launch or command channel."""
    engineering = None

    def configure_modules(self, catalog, historical, interactive):
        self.module_copies = {}
        build = getattr(catalog,'build',None) if interactive else getattr(catalog,'editor_build',None)
        if historical or not build or not (build.folder/RECORD).is_file():
            return
        from .live import bootstrap
        bootstrap()
        self.engineering = EngineeringStore(self.modules, build)
        current = self.egos
        self.egos = EngineeringEgos(current.path, self.parameter_set, current.lookup, current.legacy)
        if interactive:
            catalog.verified_profile = self.verified_profile

    def verified_profile(self, ref, case, *, origin=None):
        ensure(self.engineering and 'check' in self.actions.supported, '此工作台没有已核实的工程包')
        with self.lock:
            return editor_binding.verified_profile(self, ref, case, origin=origin)

    def module_reference(self, body):
        ensure(self.engineering and 'check' in self.actions.supported, '此入口不能绑定工程参数')
        with self.lock:
            return editor_binding.reference(self, body)

    def parameter_set(self, version):
        if version != VERSION:
            return super().parameter_set(version)
        ensure(self.engineering, '请指定独立 P2 工程构建并导入工程包')
        return self.engineering.parameters()

    def module_config(self, body):
        action = body.get('action')
        if action == 'describe' and body.get('version') == VERSION:
            entry = self.parameter_set(VERSION)
            return dict(**entry.describe(), plugins=entry.plugins, notes=NOTE)
        result = super().module_config(body)
        if action != 'list':
            return result
        ensure(not any(row.get('version') == VERSION for row in result['versions']),
               '旧式注册不得冒用 P2.0.0')
        if self.engineering:
            result['engineering'] = True
            result['module_binding'] = 'check' in self.actions.supported
            if self.engineering.root.exists():
                try:
                    result['versions'].append(self.engineering.parameters().identity)
                except (OSError, ValueError) as exc:
                    result['engineering_error'] = str(exc)
        return result

    def module_scan(self, body):
        if self.engineering:
            with self.lock:
                self.engineering.offer = None
                if body.get('engineering') is True:
                    ensure(set(body) == {'engineering'}, '工程包由启动时指定的本机构建提供')
                    with self.modules.lock:
                        self.modules.candidates.clear()
                    return self.engineering.scan()
                return self._scan_native(body)
        return self._scan_native(body)

    def _scan_native(self, body):
        ensure('engineering' not in body, '当前没有已核实的工程构建')
        result = self.modules.scan(body)
        with self.modules.lock:
            remove = {key for key,(_,_,info) in self.modules.candidates.items()
                      if info['id'] == NAME or info.get('algorithm_version') == VERSION}
            for key in remove:
                self.modules.candidates.pop(key)
            result['packages'] = [item for item in result['packages'] if item['token'] not in remove]
        return result

    def module_candidate(self, key):
        from .module_evidence import candidate
        if self.engineering:
            with self.lock:
                if self.engineering.offer is not None:
                    return self.engineering.selected(key)
        result = candidate(self.modules, key)
        ensure(result['identity']['version'] != VERSION, '旧式模块不得冒用新架构版本')
        return result

    def module_import(self, body):
        ensure(set(body) == {'token'}, '请先核对唯一的导入候选')
        if self.engineering:
            with self.lock:
                if self.engineering.offer is not None:
                    return self.engineering.install(body['token'])
        with self.modules.lock:
            row = self.modules.candidates.get(body['token'])
            ensure(row and identity(row[2])['version'] != VERSION and row[2]['id'] != NAME,
                   '候选已失效或旧式模块声称是新架构版本')
            resolved = identity(row[2])
            if resolved['frozen']:
                # install_package checks the selected bytes against this same scan hash.
                ensure(row[1] == FROZEN[row[2]['id']]['archive'], '原包摘要与冻结交付物不符')
        return self.modules.install(body)

    def scene_geometry(self, body):
        if self.historical:
            return super().scene_geometry(body)
        with self.lock:
            variant = 'module_copy' in body
            if variant or 'copy_from' in body:
                ensure(body.get('action') == 'begin' and type(body.get('id')) is int and body['id'] <= 0,
                       '另存时必须建立新场景')
                if variant:
                    ensure(self.engineering and 'copy_from' not in body, '更换版本另存需要独立工程包')
                    pending = editor_binding.copy_request(self.egos,body['module_copy'])
                else:
                    pending = editor_binding.ordinary_request(self.egos,body['copy_from'])
                reply = super().scene_geometry(body)
                self.module_copies = {k:v for k,v in self.module_copies.items() if k in self.geometry_saves}
                if pending:
                    self.module_copies[reply['ticket']] = pending
                    if not variant:
                        reply['copy_groups'] = sorted(k for k,(rev,_) in pending['original'].items() if rev)
                return reply
            ticket = body.get('ticket') if body.get('action') == 'finish' else None
            save = self.geometry_saves.get(ticket) if isinstance(ticket, str) else None
            pending = self.module_copies.pop(ticket,None) if save else None
            reply = super().scene_geometry(body)
            if save and save[1] <= 0 and reply['status'] == 'valid':
                from .editor_geometry import finish_single_mirror
                reply['revision'] = finish_single_mirror(self.scenes,body['id'],reply['revision'])
            if pending:
                ensure(reply['status'] in ('valid','other'), '新场景几何未核实')
                key = 'version_copy' if pending['body']['ego'] else 'group_copy'
                def geometry(revision):
                    import yaml
                    from .editor_geometry import finish_geometry
                    ensure(reply.get('revision') == revision, '保存后几何已变化，请核对副本')
                    result = finish_geometry(self.scenes, yaml.safe_load(self.vehicle.read_text()),
                                             body['id'], revision)
                    reply.update(result)
                    return result
                reply[key] = editor_binding.copy_finish(self.egos,pending,body['id'],
                    geometry=geometry if reply['status']=='other' else None)
            return reply
