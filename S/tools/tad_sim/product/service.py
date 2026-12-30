"""Private native S desktop data source. No legacy start, prepare, delete, or scheme selection."""

import math
from pathlib import Path
import re
import sys

from config_transfer import ROUTES, transfer
from control import Control
from P2.tools.viewer import Review
from P2.tools.catalog import Catalog as Historical, read
from P2.adapters.simulation.scenarios import PROJECT, S

from . import channels, conditions, ledger, yard
from .contract import Actions, ensure, stamp, token
from .live_window import HumanViews
from .editor_modules import ModuleEditor


class Empty:
    def __init__(self, reason):
        self.reason = reason

    def rows(self, *, use_assessment=True):
        return ()

    def get(self, ident):
        raise ValueError(self.reason)


def catalog_for(source):
    if source is None:
        return Empty('未选录制目录。请用 S/p2-product.sh 后接本机批次路径。'), False
    source = Path(source).resolve(strict=True)
    ensure(source.is_dir() and source.parent == S/'runs', '仅支持本机 S/runs 下独立批次')
    if re.fullmatch('p2-(mvp|probe)-[a-z0-9_]+', source.name):
        return Historical(source), True
    ensure(re.fullmatch('p2-product-[a-zA-Z0-9_-]+', source.name), '不支持该批次目录')
    simulator = PROJECT/'算法/P2/P2.0.0/adapters/simulation'
    if not (simulator/'p2_product/catalog.py').is_file():
        return Empty('正式版录制目录适配器未接入，不能核验本批次。'), False
    sys.path.insert(0, str(simulator))
    # Read-only product cases import their approved scope on ordinary replay as well.
    product_tools = str(simulator.parents[1]/'tools')
    if product_tools not in sys.path:
        sys.path.append(product_tools)
    from p2_product.catalog import Catalog
    return Catalog(source), False


def points_of(raw):
    ensure(isinstance(raw, list) and raw, '缺少正式路线坐标')
    points = []
    for pair in raw:
        ensure(isinstance(pair, (list, tuple)) and len(pair) >= 2 and
               all(type(n) in (int, float) and math.isfinite(n) for n in pair[:2]), '路线坐标无效')
        points.append(list(pair[:2]))
    return points


def route_of(run, raw, t, catalog=None):
    gp = raw.get('gp') or {}
    product = (raw.get('product') or {}).get('gp') or {}
    if gp.get('ok') is not True:
        return None
    if gp.get('points'):
        points = points_of(gp['points'])
        source = gp.get('source_ms', product.get('source_ms'))
    else:
        path = run.path/'route.json'
        if not path.is_file():
            return None
        reply = read(path)['reply']
        route = reply.get('route')
        context = raw.get('context') or {}
        if route and route.get('header', {}).get('context') != context:
            reader = getattr(getattr(catalog, 'inner', catalog), 'committed_route', None)
            route = reader(run, context, t) if reader else None
        if not route:
            return None
        header = route.get('header') or {}
        if not raw.get('context') or header.get('context') != raw['context']:
            return None
        rev = gp.get('route_rev')
        if rev is not None and header['context'].get('route') != rev:
            return None
        points = points_of([[s['pose']['x'], s['pose']['y']] for s in route['samples']])
        source = header.get('stamp_ms')
    if not stamp(source) or source > t:
        return None
    return dict(points=points, observed=source)


class Product(ModuleEditor, Review):
    def configure(self, catalog, historical, interactive):
        self.configure_modules(catalog, historical, interactive)
        self.drawings = {}
        self.catalog = catalog
        self.historical = historical
        self.reload_requests = set() if isinstance(catalog,Empty) and not historical and not interactive else None
        self.human_views = HumanViews()
        self.actions = Actions(catalog, interactive and not historical,
                               lambda: self.live_product(for_action=True), self.human_views)

    def replay_map(self, bundle_id):
        view = super().replay_map(bundle_id)
        if getattr(self, "historical", True):
            return view
        from .wall_view import ProductMap
        return ProductMap(view)

    def config(self, bundle_id=None, include_roads=True):
        cfg = Control.config(self, bundle_id, include_roads)
        cfg['p2_mvp' if self.historical else 'p2_product'] = True
        cfg['product_ui'] = dict(historical=self.historical, actions=self.actions.supported,
                                 module_binding=bool(self.engineering and 'check' in self.actions.supported),
                                 recording_modes=self.actions.recording_modes,
                                 scene_binding=getattr(self.catalog,'scene_binding',False) is True,
                                 issue=getattr(self.catalog, 'reason', None))
        return cfg

    @staticmethod
    def checked_frame(run, ident, packet):
        """Shared binding checks for rendered frames and the one-shot action clock."""
        f = packet['frame']
        raw, tick = f.get('p2') or {}, packet['sample_ms']
        snapshot = run.manifest['snapshot']
        meta, context = snapshot['p2_product'], raw.get('context') or {}
        ensure(raw.get('case_id') == meta['case_id'] and ident == context.get('task') == run.run_id
               and (not meta.get('ego') or context.get('ego') == meta.get('ego'))
               and type(tick) in (int, float) and stamp(f.get('sim_ms')) and f['sim_ms'] == tick, '正式录制的场景、车辆、时刻或运行号不符')
        packet['sample_ms'] = tick = int(tick)
        return snapshot, raw, context, tick

    def live_product(self, *, for_action=False):
        empty = dict(run=None, packet=None)
        if self.historical or isinstance(self.catalog, Empty):
            return empty
        active = self.catalog.state/'active.json'
        ident = read(active).get('token') if active.exists() else None
        if not token(ident):
            return empty
        run = self.recorded_run(ident)
        if run.status != 'recording':
            return empty
        if for_action:
            # Authenticate the same latest committed sample, without constructing
            # map geometry and curves that will not be shown or sent to C1.
            packet = run.at(None)
            if packet.get('frame') and read(active).get('token') == ident:
                self.checked_frame(run, ident, packet)
                if hasattr(self.catalog, 'attach_world'):
                    packet = self.catalog.attach_world(ident, packet)
                return dict(run=dict(status=run.status, run_id=run.run_id), packet=packet)
            return empty
        packet = self.packet(ident, 'latest')
        if packet.get('frame') and read(active).get('token') == ident:
            if hasattr(self.catalog, 'attach_world'):
                packet = self.catalog.attach_world(ident, packet)
            return dict(run=run.listing(), packet=packet)
        return empty

    def packet(self, ident, position):
        if self.historical:
            return super().packet(ident, position)
        ensure(token(ident), '请求运行号无效')
        packet = Control.get(self, '/api/runs/'+ident+'/frame', {'native':['1'], 'sim_ms':[str(position)]})
        f = packet.get('frame')
        if not f:
            return packet
        run = self.recorded_run(ident)
        snapshot, raw, context, tick = self.checked_frame(run, ident, packet)
        if position != 'latest':
            ensure(float(position) == tick, '没有所选时刻的实录')
        route = route_of(run, raw, tick, self.catalog)
        if route:
            packet['layers']['gp'] = route
            packet['native']['gp'] = self.replay_map(snapshot['bundle_id']).points(route['points'])
        from .sensor_layers import attach
        attach(self.catalog, run, packet)
        step = run.manifest['step_ms']
        if f.get('jerk') is None and stamp(step) and 0 < step <= tick and f.get('acceleration') is not None:
            before = run.at(tick-step)
            prev = before.get('frame')
            if (prev and not before['gaps'] and not packet.get('gaps') and prev.get('sim_ms') == tick-step
                    and (prev.get('p2') or {}).get('context') == context and prev.get('acceleration') is not None):
                f['jerk'] = (f['acceleration']-prev['acceleration'])*1000/step
                f['jerk_source'] = 'S 连续帧加速度差分复算'
        return packet

    def get(self, path, query):
        if path in ('/api/p2/module-evidence', '/api/p2/module-candidate'):
            proof = path == '/api/p2/module-evidence'
            key = 'run_id' if proof else 'token'
            ensure(not self.historical and set(query) == {key} and isinstance(query[key], list)
                   and len(query[key]) == 1 and token(query[key][0]), '模块依据需要唯一的实录或扫码候选')
            from .module_evidence import loaded
            ident = query[key][0]
            return loaded(self.catalog, ident) if proof else self.module_candidate(ident)
        if path == '/api/p2/restart-review':
            ensure(not self.historical and getattr(self.catalog, 'diagnostics', False) is True
                   and set(query)=={'run_id'} and isinstance(query['run_id'],list)
                   and len(query['run_id'])==1 and token(query['run_id'][0]),
                   '前车起步核验需要唯一工程实录与 --diagnose')
            from .restart_review import read_restart
            return read_restart(self.catalog,query['run_id'][0])
        if path == '/api/p2/drive-review':
            ensure(not self.historical and getattr(self.catalog, 'diagnostics', False) is True
                   and set(query)=={'run_id'} and isinstance(query['run_id'],list)
                   and len(query['run_id'])==1 and token(query['run_id'][0]),
                   '故障占道核验需要唯一工程实录与 --diagnose')
            from .drive_review import read_drive
            return read_drive(self.catalog,query['run_id'][0])
        if path == '/api/p2/queue-review':
            ensure(not self.historical and getattr(self.catalog, 'diagnostics', False) is True
                   and set(query)=={'run_id'} and isinstance(query['run_id'],list)
                   and len(query['run_id'])==1 and token(query['run_id'][0]),
                   '停因与路权核验需要唯一工程实录与 --diagnose')
            from .queue_review import read_queue
            return read_queue(self.catalog,query['run_id'][0])
        if path == '/api/p2/sequence-review':
            ensure(not self.historical and getattr(self.catalog, 'diagnostics', False) is True
                   and set(query)=={'run_id'} and isinstance(query['run_id'],list)
                   and len(query['run_id'])==1 and token(query['run_id'][0]),
                   '逐帧核验需要唯一跟车工程实录与 --diagnose')
            from .sequence_review import read_sequence
            return read_sequence(self.catalog,query['run_id'][0])
        if path == '/api/p2/follow-review':
            ensure(not self.historical and getattr(self.catalog, 'diagnostics', False) is True
                   and set(query) == {'run_id'} and isinstance(query['run_id'], list)
                   and len(query['run_id']) == 1 and token(query['run_id'][0]),
                   '变速跟车复核需要唯一工程录制与 --diagnose')
            from .follow_review import read_follow
            return read_follow(self.catalog, query['run_id'][0])
        if path == '/api/p2/lp-report':
            ensure(not self.historical and not isinstance(self.catalog, Empty)
                   and set(query) == {'run_id'} and isinstance(query['run_id'], list)
                   and len(query['run_id']) == 1 and token(query['run_id'][0]),
                   '局部规划明细需要唯一且完整的 P2 运行号')
            from .lp_report import read_report
            return read_report(self.catalog, query['run_id'][0])
        if path == '/api/p2/window':
            ensure(not self.historical and not isinstance(self.catalog, Empty)
                   and not getattr(self.catalog, 'diagnostics', False)
                   and set(query) == {'run_id'} and len(query['run_id']) == 1 and token(query['run_id'][0]),
                   '仅可从正式批次选择唯一运行号进行同窗观测')
            from .common_window import read_window
            return read_window(self.catalog, query['run_id'][0])
        if path == '/api/p2/goal-road':
            args=query.get('slot',())
            ensure(not self.historical and 'check' in self.actions.supported and
                   set(query)=={'slot'} and len(args)==1 and re.fullmatch('[1-9][0-9]{0,3}',args[0]) and
                   1<=int(args[0])<=4026,'请选择独立工程条件的唯一位置')
            from p2_product import cases
            from p2_product.cases.destination import layout
            return layout(cases.compile_case(int(args[0])))
        if path == '/api/p2/conditions':
            positions = query.get('slot')
            if positions:
                ensure(len(positions)==1 and positions[0].isdecimal() and 1 <= int(positions[0]) <= 4026,
                       '位置超出批准范围')
                slot = int(positions[0])
                return conditions.resolve(dict(slot=slot,rep=conditions.plan()[0]['slots'][slot-1]['rep']))
            return conditions.index()
        if path == '/api/p2/site':
            from control import SiteMap
            bundle = query['bundle_id'][0]
            ensure(re.fullmatch('[0-9a-f]{64}',bundle) and (self.state/'sites'/bundle).is_dir(),
                   '未提供可核对的业务地图')
            with self.lock:
                if bundle not in self.drawings:
                    layer = yard.site_layer(SiteMap.load(self.state,bundle))
                    ensure(layer['bundle_id'] == bundle, '园区地图快照身份不一致')
                    self.drawings[bundle] = layer
                return self.drawings[bundle]
        if path == '/api/runs' and not self.historical:
            rows = ledger.scoped_rows(self.catalog)
            return dict(runs=list(ledger.playlist(rows)),
                        error=self.play_error, readonly=True)
        if path == '/api/p2/report':
            if self.historical:
                data = super().get(path, query)
                data['title'] = '历史实录 · '+data['title']+' · 不计入 P2.0.0'
                return data
            rows = ledger.assessment(ledger.scoped_rows(self.catalog, report=True))
            probe = ('start' in self.actions.supported or
                     getattr(self.catalog, 'freeze', {}).get('acceptance') is False or
                     any(r.get('engineering') is True for r in rows))
            title = 'P2.0.0 · 工程诊断，不计正式验收' if probe else 'P2.0.0 · 专项报告'
            if getattr(self.catalog, 'diagnostics', False):
                title = 'P2.0.0 · 工程实录复算，不计正式验收'
            return dict(title=title, runs=rows, engineering=probe, issue=getattr(self.catalog, 'reason', None))
        if path == '/api/p2/live':
            live = self.live_product()
            if any(name in self.actions.supported for name in (
                    'pause', 'resume', 'cancel', 'freeze', 'confirm', 'reset', 'reroute_accept', 'reroute_reject')):
                self.human_views.offer(live)
            if 'start' in self.actions.supported and hasattr(self.catalog, 'dispatch_status'):
                live['dispatch'] = self.catalog.dispatch_status()
            return live
        if path == '/api/p2/receipt':
            ensure(not self.historical and 'start' in self.actions.supported and
                   callable(getattr(self.catalog, 'receipt', None)) and
                   set(query) == {'run_id', 'request_id'} and
                   all(len(values) == 1 and token(values[0]) for values in query.values()),
                   '此入口没有本次操作回执')
            return dict(receipt=self.catalog.receipt(query['run_id'][0], query['request_id'][0]))
        if not self.historical and hasattr(self.catalog,'replay_index'):
            if (m := re.fullmatch('/api/runs/([a-f0-9]{32})',path)):
                return self.catalog.replay_index(m[1])[0]
            if (m := re.fullmatch('/api/v2/runs/([a-f0-9]{32})',path)) and query.get('markers') == ['1']:
                return self.catalog.replay_index(m[1])[1]
        if path == '/api/v2/compare':
            ensure(not self.historical, '历史单条录制不提供正式闭环对比')
            a, b = query['baseline'][0], query['candidate'][0]
            ensure(token(a) and token(b), '缺少基线与候选编号')
            return channels.compare(self.recorded_run(a), self.recorded_run(b), query)
        if not self.historical and (m := re.fullmatch('/api/v2/runs/([a-f0-9]{32})', path)):
            if query.get('markers') == ['1']:
                return channels.markers(self.recorded_run(m[1]))
            if query.get('analysis') == ['1']:
                return channels.analysis(self.recorded_run(m[1]), int(query['start'][0]), int(query['end'][0]))
        return super().get(path, query)

    def _scene_snapshot(self, scene, binding, goal, summary=None, **kwargs):
        snapshot = super()._scene_snapshot(scene, binding, goal, summary, **kwargs)
        if summary is not None and goal is not None:
            pose = snapshot.get('goal_pose')
            if isinstance(pose,(list,tuple)) and len(pose) == 3 and all(
                    type(x) in (int,float) and math.isfinite(x) for x in pose):
                summary['pose'] = dict(zip(('x','y','yaw'),pose))
        return snapshot

    def check_navigation(self, body):
        result = super().check_navigation(body)
        summary = result['summary']
        if body.get('goal_wgs84') is not None and not result['issues']:
            if not summary.get('pose'):
                result['issues'].append(dict(target='scene',error='未得到原生地图坐标及航向，请重新选点'))
            else:
                result['pose'] = summary['pose']
        return result

    def scene_config(self, body):
        changes = body.get('changes')
        sensor = changes.get('observation') if isinstance(changes, dict) else None
        if isinstance(sensor, dict) and 'from_model_default' in sensor:
            ensure(body.get('action') in ('preview','save') and
                   set(sensor)=={'from_model_default'} and sensor['from_model_default'] is True,
                   '恢复车型感知默认值不能同时修改感知字段')
            defaults = self.egos.request(dict(action='read'), global_edit=True)
            ensure(type(body.get('defaults_revision')) is int and
                   body['defaults_revision']==defaults['revision'], '默认配置已变化，请重新检查')
            # The normal save transaction checks this revision again before
            # persisting, including when another editor changes the defaults.
            body = dict(body, changes=dict(changes, observation=defaults['config']['observation']))
        # Each draft is indexed by the native scene and selected ego, never the vehicle model.
        if (body.get('ego', 'Ego_001') != 'Ego_001' and
                body.get('action', 'read') in ('read', 'create', 'copy', 'save', 'preview', 'restore', 'migrate')):
            from .editor_egos import require_saved
            require_saved(self.egos.lookup, body['scene_id'], body['ego'])
            if body.get('action') == 'copy':
                require_saved(self.egos.lookup, body['source_id'], body['ego'])
            return self.egos.request(body)
        return super().scene_config(body)

    def browse(self, path, body):
        if path == '/api/p2/frozen-load':
            from .frozen_load import load
            return load(self,body)
        if path == '/api/v2/modules' and body == {'action':'list'} and getattr(self,'reload_requests',None) is not None:
            return dict(self.module_config(body),frozen_readback=True)
        if path == '/api/p2/action':
            if body.get('action') in ('check','start'):
                from .contract import request
                request(body)
                conditions.resolve(body['payload'])
            return self.actions.call(body)
        methods = {'/api/v2/scenes': self.scene_config, '/api/v2/maps': self.map_config,
                   '/api/v2/modules': self.module_config, '/api/scenes/geometry': self.scene_geometry,
                   '/api/scenes/rename': self.rename_scene, '/api/modules/scan': self.module_scan,
                   '/api/modules/import': self.module_import, '/api/p2/module-profile': self.module_reference}
        if path in methods:
            if path in ROUTES and body.get('action') in ('config_part', 'config_apply'):
                return transfer(self.map_store, path, body, methods[path])
            return methods[path](body)
        return super().browse(path, body)
