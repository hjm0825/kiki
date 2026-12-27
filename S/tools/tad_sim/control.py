"""Local TAD Sim desktop API for task preparation and recorded comparisons."""

import argparse
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import shutil
import sqlite3
import time
import yaml
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.etree.ElementTree import ParseError

from legacy_map import _sample_bezier
from coordinator_commands import NativeCommandRejected, play_command, SETUP_HTTP_TIMEOUT_S
from history import delete_run, list_runs, read_run
import retention
import view_messages
from live_session import recording_policy
from replay_map import ReplayMap, CITY_NAME, archive_map, install_replay_maps, site_view
from site_map import SiteMap, matches_id
from map_store import MapStore
from city_map import CityMap
from editor_scenes import EditorScenes
from ego_config import EgoConfig, legacy_versions
from module_parameters import parameters, tuning_allowed, tuning_target
from module_binding import bind, bind_config, check_prepared, check_receipts, digest
from module_registry import ModuleRegistry, set_ego_scheme
from native_scene import materialize, scene_task, traffic_inputs, timed_inputs
from release_store import registered, verify, digest_file, fingerprint, identity



@dataclass
class Session:
    token: str
    directory: Path
    phase: str = 'preparing'
    manifest: dict = field(default_factory=dict)
    path: str = ''
    error: str = ''
    cancelled: bool = False
    cancel_phase: str = ''
    completed: threading.Event = field(default_factory=threading.Event)
    resumed: threading.Event = field(default_factory=threading.Event)
    resume_ended: threading.Event = field(default_factory=threading.Event)
    transition: threading.Lock = field(default_factory=threading.Lock)
    interrupt_lock: threading.Lock = field(default_factory=threading.Lock)
    stop_ack: bool = False
    diagnostics: object = None
    diagnostics_error: str = ''
    binding: dict = field(default_factory=dict)
    prepare_digest: str = ''
    prepared_reply: dict = field(default_factory=dict)
    prepared: threading.Event = field(default_factory=threading.Event)
    action_receipts: dict = field(default_factory=dict)
    previews: dict = field(default_factory=dict)
    saved_tuning: list = field(default_factory=list)
    step_error: str = ''
    step_ended: bool = False
    sdk_members: dict = field(default_factory=dict)


def request_token(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{32}', value):
        raise ValueError('无效的运行标识')
    return value

def purge_session_scratch(state):
    # The launcher has exclusive ownership of this profile before constructing Control.
    for marker in (state/'sessions').glob('*/.live-session'):
        if re.fullmatch('[0-9a-f]{32}', marker.parent.name) and not marker.parent.is_symlink():
            shutil.rmtree(marker.parent)


class Control:
    def __init__(self, root, state, data, coordinator):
        self.root, self.state, self.data = root, state, data
        self.coordinator = coordinator
        self.modules = ModuleRegistry(root, state)
        self.runs = state / 'runs'
        self.runs.mkdir(parents=True, exist_ok=True)
        self.sessions = {}
        self.geometry_saves = {}
        self.cancelled = {}
        self.lock = threading.RLock()
        self.active_token = None
        self.play_error = None
        purge_session_scratch(state)

        self.scenes = EditorScenes(state/'desktop/userdata', state/'scene-snapshots')
        self.vehicle = root/'vehicle/t100.yaml'
        self.egos = EgoConfig(state/'ego-config.sqlite', self.parameter_set, self.scenes._row,
                              lambda name: legacy_versions(self.modules, name))
        self.map_source = root/'vendor/tadsim-1.0.0/opt/tadsim/resources/app/scenario/hadmap/sim_map_downtown_001.xodr'
        self.city = CityMap.open(self.map_source, state/'maps')
        self.map_store = MapStore(state)
        if (self.map_store.root/'pending-scenes').exists():
            with self.map_store.transaction():
                pass
        self.road_cache = {}
        self.replay_maps = {self.city.bundle.identity: ReplayMap(
            CITY_NAME, self.city.manifest['crs'], (self.city.bundle.origin_x, self.city.bundle.origin_y))}
        service = self.map_source.parents[2]/'service'
        self.engine_hashes = {name:digest_file(service/name) for name in
                              ('traffic/txSimTraffic','txsim-local-service','local_service.config.in','envpb/libenvpb.so')}

    def replay_map(self, bundle_id):
        if bundle_id not in self.replay_maps:
            if matches_id(bundle_id) and (self.state/'sites'/bundle_id).is_dir():
                view = site_view(SiteMap.load(self.state, bundle_id))
            else:
                view, _ = archive_map(self.root, bundle_id)
            self.replay_maps[bundle_id] = view
        return self.replay_maps[bundle_id]

    def config(self, bundle_id=None, include_roads=True):
        city = self.city
        bundle_id = bundle_id or city.bundle.identity
        is_city = bundle_id == city.bundle.identity
        if not is_city and not re.fullmatch('[0-9a-f]{64}', bundle_id):
            raise ValueError('地图标识无效')
        site = SiteMap.load(self.state, bundle_id) if not is_city and (self.state/'sites'/bundle_id).is_dir() else None
        if include_roads and bundle_id not in self.road_cache:
            if site:
                path = site.bundle.effective_path
            elif is_city:
                path = city.bundle.effective_path
            else:
                path = self.root/'maps/imports'/('et3-'+bundle_id)/'effective.json'
            roads = {}
            for feature in json.loads(path.read_bytes())['features']:
                geo, props = feature['geometry'], feature['properties']
                if geo['type'] not in ('LineString', 'MultiPoint'):
                    continue
                if site and props['id'] not in site.source.references:
                    continue
                points = [p[:2] for p in geo['coordinates']]
                if geo['type'] == 'MultiPoint':
                    points = _sample_bezier(points, resolution=0.3)
                key = props['id'] if site else props.get('xodr_lane', props['id'])
                if key in roads and roads[key]['points'][-1] == points[0]:
                    roads[key]['points'].extend(points[1:])
                else:
                    roads[key] = dict(points=points,width=props['lanewidth'])
                    if site:
                        ref = site.source.references[key]
                        roads[key].update(id=key, boundary=ref['width'], surface=ref['surface'],
                                          level=ref['level'], permissions=ref['permissions'])
            self.road_cache[bundle_id] = list(roads.values())
        entries = registered(self.state/'modules')
        return dict(**self.selected_pair(),schemes=self.modules.list_schemes(),versions=[v for v in entries if v['id'].startswith('P')],
                    controls=[c for c in entries if c['id'].startswith('C')],
                    map_name='腾讯城区' if is_city else site.name if site else '园区单向环道', bundle_id=bundle_id,
                    native_map=self.replay_map(bundle_id).name,
                    roads=self.road_cache[bundle_id] if include_roads else [], step_ms=50)

    def parameter_set(self, version):
        return parameters(self.modules.store, self.vehicle, version)

    def module_config(self, body):
        action = body.get('action', 'read')
        if action == 'list':
            return dict(versions=[identity(item) for item in registered(self.modules.store)],
                        **self.egos.request({}, global_edit=True))
        if action == 'describe':
            entry = self.parameter_set(body['version'])
            item = entry.identity
            meta = json.loads((self.modules.store/item['registration']/'install/share'/
                               item['launch_package']/'release.json').read_bytes())
            return dict(**entry.describe(), plugins=meta.get('plugins', []),
                        notes=meta.get('description', meta.get('notes', '')))
        if action == 'compare':
            source = self.parameter_set(body['source'])
            target = self.parameter_set(body['version'])
            return target.compare(source)
        return self.egos.request(body, global_edit=True)

    def map_config(self,body):
        if body.get('action') in ('new_scene','upgrade'):
            with self.lock:
                if self.active_token:
                    raise ValueError('请先结束当前运行再创建或更新场景')
                rows=self.map_store.request(dict(action='history',map_id=body['map_id']))['versions']
                published=[v for v in rows if v['bundle_id']]
                if not published:
                    raise ValueError('请先发布地图')
                target=body.get('target',published[0]['revision'])
                site=next((v for v in published if v['revision']==target),None)
                if not site:
                    raise ValueError('指定地图版本未发布')
                install_replay_maps(self.root,self.state,[SiteMap.load(self.state,site['bundle_id'])])
                if body['action']=='new_scene':
                    # Initialise the schema before the editor attaches the ego database.
                    with self.egos.transaction():
                        pass
                    return self.map_store.request(body, create_ego=self.egos.create_attached)
                return self.map_store.request(body)
        return self.map_store.request(body)

    def scene_config(self, body):
        if body.get('action') in ('elements','check_elements','save_elements'):
            from business_elements import request
            return request(self.map_store,self.city,body,self.scenes.event_actors)
        if body.get('ego') != 'Ego_001':
            raise ValueError('当前运行场景只支持 T100 主车 Ego_001')
        if body.get('action')=='convert_barriers':
            from world_actions import convert
            recording=self.recorded_run(body['run_id'])
            if recording.status=='recording':
                raise ValueError('请在运行结束后选择人工操作')
            if recording.manifest['snapshot']['scene_id']!=body['scene_id']:
                raise ValueError('录制不属于该场景')
            return dict(barriers=convert(recording,body['events']))
        if body.get('action') == 'check_navigation':
            return self.check_navigation(body)
        return self.egos.request(body)

    def save_tuning(self, job, body, frame, t):
        if set(body) != {'request_id','scene_epoch','save_tuning','revision','defaults_revision'}:
            raise ValueError('保存调参须指定原申请和配置修订')
        binding = job.binding
        revision = job.saved_tuning[-1]['revision'] if job.saved_tuning else binding['revision']
        if type(body['revision']) is not int or body['revision'] != revision:
            raise ValueError('主车配置修订已变化')
        item = next((v for v in frame['tuning']['latest'] if v['event'] == body['save_tuning']), None)
        if (not item or item['status'] not in ('next_start','effective')
                or item['scene_epoch'] != body['scene_epoch'] or item['token'] != job.token):
            raise ValueError('只能保存本次已确认的参数或下次发车的待选值')
        change = item['tune']
        _, value = tuning_target(binding, change)
        request = dict(action='save', scene_id=binding['scene_id'], ego=binding['ego'],
                       revision=revision, defaults_revision=body['defaults_revision'],
                       request_id=digest([job.token, body['request_id']]),
                       changes={change['role']: dict(values={change['key']:value})})
        reply = dict(token=job.token, scene_epoch=body['scene_epoch'], event=body['request_id'],
                     source_event=item['event'], scope='scene', status='saved', saved_ms=t,
                     scene_id=binding['scene_id'], ego=binding['ego'], tune=change)
        result = self.egos.request(request, tuning_receipt=reply)
        reply['revision'] = result['revision']
        job.saved_tuning.append(reply)
        return reply

    def world_action(self, token, body):
        from world_actions import enqueue
        from coordinator_commands import advance_paused,step_count
        with self.lock:
            job=self.sessions.get(request_token(token))
        if not job:
            raise ValueError('当前会话已结束')
        ident=body.get('request_id')
        if not isinstance(ident,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,100}',ident):
            raise ValueError('无效操作编号')
        raw=json.dumps(body,sort_keys=True,allow_nan=False)
        with job.transition:
            with self.lock:
                if (self.active_token!=token or job.cancelled or not job.binding
                        or job.phase not in ('running','paused') or job.manifest.get('baseline_id')):
                    raise ValueError('当前会话不能执行人工操作')
                if job.manifest.get('formal'):
                    raise ValueError('正式采集只允许已绑定的规定干预')
                if job.manifest.get('pilot'):
                    raise ValueError('试跑仅允许预定事件')
                if job.manifest.get('q18') and (body.keys()-{'request_id','scene_epoch','steps','duration_ms','at_ms'}
                        or not {'steps','duration_ms'}.intersection(body)):
                    raise ValueError('首测禁止临时干预，仅允许冻结和步进')
                if ident in job.action_receipts:
                    original,reply=job.action_receipts[ident]
                    if original!=raw:
                        raise ValueError('操作编号已用于其他请求')
                    return reply
                if job.step_error:
                    raise ValueError(job.step_error)
                latest=self.latest(job)
                if latest.get('status')!='recording' or not latest.get('packet'):
                    raise ValueError('需要完整的当前世界帧')
                frame=latest['packet']['frame']
                world=frame['world']
                if (world['token']!=token or type(body.get('scene_epoch')) is not int
                        or body['scene_epoch']!=world['epoch']):
                    raise ValueError('状态与当前会话或代次不一致')
                t=int(latest['packet']['sample_ms'])
                if 'steps' not in body and 'duration_ms' not in body:
                    if (job.phase=='paused' and (type(body.get('frozen_ms')) is not int or body['frozen_ms']!=t)
                            or job.phase!='paused' and 'frozen_ms' in body):
                        raise ValueError('冻结帧已变化，请重新预览')
                    if 'undo' in body and (job.phase!='paused' or not isinstance(body['undo'],str)
                                           or body['undo'] not in job.previews):
                        raise ValueError('只能撤销本次冻结尚未执行的修改')
                    if 'navigation' in body:
                        nav=frame.get('navigation',{})
                        if (not nav.get('active') or body.get('task')!=nav.get('task') or
                                any('navigation' in v for v in job.previews.values())):
                            raise ValueError('导航任务未激活、已切换或有待执行的暂停操作')
                    if 'event_edit' in body and job.phase!='paused':
                        raise ValueError('须先冻结世界再修改未触发事件')
                    if 'tune' in body or 'save_tuning' in body:
                        if not tuning_allowed(job.manifest):
                            raise ValueError('基线、批量或非手动运行已锁定调参')
                        if not frame.get('tuning',{}).get('ready'):
                            raise ValueError('请等待模块启动参数核验')
                        if 'save_tuning' in body:
                            reply=self.save_tuning(job,{k:v for k,v in body.items() if k!='frozen_ms'},frame,t)
                            job.action_receipts[ident]=(raw,reply)
                            return reply
                        tuning_target(job.binding,body['tune'])
                    reply=enqueue(job,{k:v for k,v in body.items() if k!='frozen_ms'},t,world['epoch'],world)
                    if 'undo' in body:
                        del job.previews[body['undo']]
                        reply['status']='withdrawn'
                    elif job.phase=='paused':
                        job.previews[ident]=body
                        reply['status']='preview'
                    job.action_receipts[ident]=(raw,reply)
                    return reply
                count=step_count(body)
                if job.phase!='paused' or type(body.get('at_ms')) is not int or body['at_ms']!=t:
                    raise ValueError('须从当前冻结帧步进')
                job.phase='stepping'
            try:
                with job.interrupt_lock:
                    result=advance_paused(self,job,latest,count)
            except Exception as exc:
                with self.lock:
                    job.step_error='步进未确认，停止后重新初始化。'+str(exc)
                    if not job.cancelled:
                        job.phase='paused'
                raise
            with self.lock:
                job.previews.clear()
                if not job.cancelled:
                    job.phase=result['phase']
                    if job.phase=='ended':
                        job.step_ended=True
                        job.resumed.set()
                reply=dict(token=token,event=ident,scene_epoch=world['epoch'],**result)
                job.action_receipts[ident]=(raw,reply)
                return reply

    def selected_pair(self):
        return self.modules.selected()

    def activate_scheme(self, body):
        with self.lock:
            if self.active_token:
                raise ValueError('请先结束当前运行')
            return self.modules.activate(body)

    def resources(self, site=None):
        site = site or self.city
        files = [Path(__file__).with_name(n) for n in
                 ('module.py','native_scene.py','ego_geometry.py','control_module.py','worker.py',
                  'module_binding.py','module_parameters.py','ego_config.py','world_actions.py','rerun.py','first_cases.py')]
        if site is not self.city:
            from pilot import BUNDLE
            if site.bundle.identity==BUNDLE:
                files.extend(self.root/'tools/tad_sim'/name for name in
                             ('pilot.py','pilot_business.py','pilot_events.py','batch_runtime.py'))
                files.append(self.root/'maps/pilot_yard.py')
        files.extend(sorted((self.root/'adapter').glob('*.py')))
        files.extend(self.root/'maps'/name for name in ('start_area.py','business_elements.py'))
        world = hashlib.sha256(json.dumps([(f.name,digest_file(f)) for f in files]).encode())
        catalogs = self.state/'native-profile/data/scenario/Catalogs'
        release = json.loads((self.root/'release.json').read_bytes())
        return dict(simulation_release=release['id'], catalogs_sha256=fingerprint(catalogs), bundle_id=site.bundle.identity, map_sha256=site.bundle.map_sha256,
                    xodr_sha256=site.bundle.xodr_sha256, model_sha256=digest_file(self.vehicle),
                    environment_sha256=world.hexdigest(), native_engines=self.engine_hashes, simulator=release['simulator'], step_ms=50,
                    **site.snapshot_fields)

    def initialize_scenes(self, body):
        self.scenes.seed_examples()
        sites = [SiteMap.load(self.state, p.name) for p in (self.state/'sites').glob('*') if matches_id(p.name)]
        install_replay_maps(self.root, self.state, sites)
        return dict(ok=True)

    def rename_scene(self, body):
        return self.scenes.rename(body.get('id'), body.get('new_name'))

    def scene_geometry(self, body):
        with self.lock:
            spec = yaml.safe_load(self.vehicle.read_text())
            op, key = body.get('action', 'inspect'), body.get('id')
            if op == 'inspect':
                return self.scenes.geometry(key, spec)
            now = time.monotonic()
            self.geometry_saves = {k: v for k, v in self.geometry_saves.items() if v[0] > now}
            if op == 'begin':
                name = body.get('name')
                if type(key) is not int or not isinstance(name, str) or not name:
                    raise ValueError('保存场景需要编号和名称')
                if key > 0:
                    before = self.scenes.geometry(key, spec)
                    if before['status'] in ('center_as_size', 'mismatch'):
                        raise ValueError('原件尺寸异常，请另存修正副本')
                    if self.scenes._row(key)[0] != name:
                        raise ValueError('场景名称已变化，请重新打开')
                else:
                    self.scenes.require_new_name(name)
                ticket = uuid.uuid4().hex
                self.geometry_saves[ticket] = (now + 180, key, name)
                return dict(ticket=ticket)
            if op != 'finish' or not isinstance(body.get('ticket'), str):
                raise ValueError('未知的场景保存操作')
            save = self.geometry_saves.pop(body['ticket'], None)
            if not save or (save[1] > 0 and save[1] != key) or self.scenes._row(key)[0] != save[2]:
                raise ValueError('场景保存标识不一致或已过期')
            saved = self.scenes.geometry(key, spec)
            if saved['status'] == 'other':
                return saved
            result=self.scenes.geometry(key, spec, saved_revision=saved['revision'])
            if hasattr(self,'map_store'):
                from map_scenes import after_save
                after_save(self.map_store,self.scenes,key)
            return result

    def _scene_snapshot(self, scene, binding, goal, summary=None, *, pilot_row=None, formal_row=None):
        from xml.etree import ElementTree as ET
        if binding:
            for node in ET.parse(scene.scenario_path).findall('planner//ego'):
                if node.get('group', 'Ego_001') != 'Ego_001' or node.get('name') != 'T100':
                    raise ValueError('场景主车声明与 T100 · Ego_001 不一致，请核对主车配置')
        site = self.city
        if scene.map_path.name.startswith('site_'):
            if not binding:
                raise ValueError('业务地图需要固定主车配置和新版准备入口')
            site = SiteMap.for_scene(self.state, scene.map_path)
        elif digest_file(scene.map_path) != self.city.bundle.xodr_sha256:
            raise ValueError(f'{scene.name} 引用的地图与腾讯城区规划路网不匹配')
        if summary is not None:
            summary.update(map_name='腾讯城区' if site is self.city else site.name,
                           bundle=site.bundle.identity)
        from first_cases import NAMES, native_site
        case=next((k for k,name in NAMES.items() if scene.name==name and site is not self.city),None)
        geometry=native_site(site,scene) if case else site
        if pilot_row is not None:
            import pilot
            geometry=pilot.native_site(site,scene,pilot_row)
        if formal_row is not None:
            import formal_scene
            geometry=formal_scene.native_site(site,scene,formal_row)
        task = scene_task(scene, geometry, yaml.safe_load(self.vehicle.read_text()),
                          goal_wgs84=goal)
        snapshot = dict(self.resources(site), **task, scene_digest=scene.digest, scene_name=scene.name,
                        map_name='腾讯城区' if site is self.city else site.name,
                        scene_id=scene.scene_id, **traffic_inputs(scene))
        if summary is not None:
            active = {i for obj in snapshot['scene_objects'] for i in obj['event_ids']}
            summary['traffic_events'] = len(active)
        if hasattr(self,'map_store'):
            from representative_cases import frozen_business
            config=frozen_business(self.map_store,scene.scene_id,site,snapshot['scene_objects'],formal_row)
            if config and not binding:
                raise ValueError('业务场景需要新版准备入口')
            snapshot.update(config)
        if binding:
            from adapter.editable_world import schedule,STATIC
            snapshot['barriers']=schedule(binding.get('barriers',[]))
            from start_area import initial_barriers
            initial=initial_barriers(snapshot)
            if initial:
                from start_area import check_actors,footprint
                from adapter.editable_world import box
                shape=yaml.safe_load(self.vehicle.read_text())['envelope_m']
                check_actors(footprint(snapshot['start_pose'],shape),initial)
                for n,obj in enumerate(initial):
                    check_actors(box(obj),initial[:n])
            native={obj['id'] for obj in snapshot['scene_objects']}
            if any(STATIC+item['command']['id'] in native for item in snapshot['barriers']):
                raise ValueError('路障与原生静物编号冲突')
        if pilot_row is not None:
            pilot.validate(snapshot,binding,pilot_row)
        if formal_row is not None:
            if formal_row['category']=='S03':
                walls=formal_scene.inputs(formal_row).get('s03_walls')
                if walls:
                    snapshot['s03_walls']=walls
            formal_scene.validate(snapshot,binding,formal_row)
        if case:
            import first_cases
            snapshot['first_case']=case
            first_cases.validate(snapshot,binding)
            if summary is not None:
                front=yaml.safe_load(self.vehicle.read_text())['envelope_m']['front']
                summary.update(first_cases.summary(snapshot,binding,front))
        return snapshot

    def check_navigation(self, body):
        """Read saved inputs without creating a job, snapshot, scheme or migration."""
        from business_elements import InvalidDraft
        from adapter.weather import factory
        from xml.etree import ElementTree as ET
        i = body['scene_id']
        result = self.egos.request(dict(scene_id=i, ego='Ego_001'), preview_legacy=body.get('legacy', ''))
        cfg = result['config']
        revision = result['revision'] or 1
        issues = [dict(target=k, error=v) for k,v in result['blockers'].items()]
        if issues and cfg.get('legacy_error'):
            issues.insert(0,dict(target='ego', error=cfg['legacy_error']))
        summary = dict(ego='Ego_001', selected=cfg['selected'], mode=cfg['observation']['mode'],
                       weather=cfg['weather']['initial'], barriers=len(cfg.get('barriers', [])))
        binding = None
        if not issues:
            try:
                binding = bind_config(self, i, revision, result)
            except (KeyError, OSError, ValueError) as exc:
                issues.append(dict(target='ego', error=str(exc)))
        reply = dict(scene_id=i, revision=revision, summary=summary, issues=issues)
        try:
            scene = self.scenes.capture(i, preview=True)
            summary['name'] = scene.name
            env = (ET.parse(scene.scenario_path).findtext('environment') or '').strip()
            if env and not cfg['weather']['override_file']:
                summary.update(weather=None, environment=env)
                from editor_scenes import _relative
                path = scene.root / _relative(scene.root, scene.scenario_path.parent / env)
                envs = ET.parse(path).findall('Catalog/Environment')
                initial = [e for e in envs if e.find(
                    "ParameterDeclarations/ParameterDeclaration[@name='TimeStamp'][@value='0']") is not None]
                if len(initial) == 1:
                    weather = initial[0].find('Weather')
                    if weather is not None:
                        summary['native_initial'] = dict(cloud=weather.get('cloudState'),
                            precipitation=weather.find('Precipitation').get('precipitationType')
                            if weather.find('Precipitation') is not None else None,
                            visibility=weather.find('Fog').get('visualRange') if weather.find('Fog') is not None else None)
                if cfg['weather'] != factory():
                    issues.append(dict(target='ego', error='已有原生天气，请确认是否覆盖运行副本'))
            snapshot = self._scene_snapshot(scene, binding or cfg, body.get('goal_wgs84'), summary)
            timed_inputs(snapshot, 50)
            business = snapshot.get('business', {})
            if not issues and body.get('goal_wgs84') is not None:
                reply['checked_digest'] = digest([binding, snapshot])
        except InvalidDraft as exc:
            business = exc.info
            for item in business['issues']:
                name = item['object']
                event = name.startswith('event/')
                issues.append(dict(target='events' if event else 'elements',
                                   key=name[6:] if event else name, error=item['error']))
        except (KeyError, OSError, ValueError, ParseError) as exc:
            issues.append(dict(target='scene', error=str(exc)))
            return reply
        summary['business_revision'] = business.get('revision', 0)
        events = business.get('draft', {}).get('events', {})
        summary['enabled'] = sum(e.get('enabled', True) for e in events.values())
        return reply

    def rerun_check(self, body):
        from rerun import inspect
        if body.keys()-{'baseline_id','changes'}:
            raise ValueError('重跑检查只接受原录制和差异')
        return inspect(self,body['baseline_id'],body.get('changes',{}))[0]

    def prepare_v2(self, body):
        rerunning='baseline_id' in body
        source={'baseline_id','changes'} if rerunning else {'scene_id','revision','goal_wgs84'}
        if body.keys() - source - {'request_id', 'mode', 'recording', 'checked_digest'}:
            raise ValueError('存在不支持的准备参数')
        token = request_token(body.get('request_id'))
        policy = recording_policy(body)
        if body['mode'] not in ('manual','platform_check'):
            raise ValueError('批量和正式基线须经批次准入，禁止直接发车')
        signature = digest(body)
        with self.lock:
            old = self.sessions.get(token)
            if old:
                if old.prepare_digest != signature:
                    raise ValueError('准备请求编号冲突')
        if old:
            return self._prepared_response(old)
        if rerunning:
            from rerun import checked
            if body['mode']!='manual':
                raise ValueError('日常重跑不能作为平台或正式采集')
            scene,snapshot,binding,plan=checked(self,body)
            return self.prepare(dict(body,record=policy!='off',recording=policy,
                                     version=binding['planning']['identity']['registration'],
                                     control=binding['control']['identity']['registration'],
                                     restored=(scene,snapshot,plan)),binding=binding,signature=signature)
        binding = bind(self, body['scene_id'], body['revision'])
        if body['mode']=='platform_check' and any(
                not binding[r]['identity']['frozen'] or binding[r]['overrides'] for r in ('planning','control')):
            raise ValueError('平台检查要求冻结 P1/C1 及原始参数')
        return self.prepare(dict(request_id=token, mode=body['mode'], scene_id=body['scene_id'], goal_wgs84=body.get('goal_wgs84'),
                                 record=policy!='off', recording=policy, checked_digest=body.get('checked_digest'),
                                 version=binding['planning']['identity']['registration'],
                                 control=binding['control']['identity']['registration']),
                            binding=binding, signature=signature)

    def _prepared_response(self, job):
        job.prepared.wait()
        with self.lock:
            if (self.sessions.get(job.token) is not job or job.cancelled or job.completed.is_set()
                    or not job.prepared_reply):
                raise ValueError('准备请求已取消、失败或过期')
            return job.prepared_reply

    def _reserve_token(self, token):
        with closing(sqlite3.connect(self.state/'requests.sqlite')) as db,db:
            db.execute('CREATE TABLE IF NOT EXISTS used(token TEXT PRIMARY KEY)')
            return db.execute('INSERT OR IGNORE INTO used VALUES(?)',(token,)).rowcount

    def prepare(self, body, *, binding=None, signature=''):
        if not binding and body.keys() & {'recording','revision','mode','binding','batch_id','baseline'}:
            raise ValueError('旧准备入口不接受新版运行配置')
        token = request_token(body.get('request_id', body.get('token', uuid.uuid4().hex)))
        if type(body.get('record', False)) is not bool:
            raise ValueError('无效录制开关')
        job = Session(token, self.state/'sessions'/token, binding=binding or {}, prepare_digest=signature)
        with self.lock:
            self.cancelled = {k:v for k,v in self.cancelled.items() if time.monotonic()-v < 180}
            pending = self.sessions.get(token)
            if pending:
                if not binding or pending.prepare_digest!=signature:
                    raise ValueError('该运行请求已提交或已取消')
            else:
                if token in self.cancelled or (self.runs/token).exists():
                    raise ValueError('该运行请求已提交或已取消')
                # A released off-mode run has no archive to guard against token reuse.
                if not self._reserve_token(token):
                    raise ValueError('该运行请求已提交或已取消')
                job.directory.mkdir(parents=True, exist_ok=False)
                (job.directory/'.live-session').touch()
                self.sessions[token] = job
        if pending:
            return self._prepared_response(pending)
        try:
            self._prepare(job, body)
            with self.lock:
                if job.cancelled:
                    raise ValueError('导航加载已取消')
                job.phase = 'ready'
                job.prepared_reply = dict(token=token, scenario_path=job.path)
                if binding:
                    job.prepared_reply.update(phase='ready',recording=body['recording'],
                                              snapshot_digest=job.manifest['snapshot']['scene_digest'],
                                              manifest_digest=digest(job.manifest),binding=binding)
                return job.prepared_reply
        except Exception:
            with self.lock:
                job.phase = 'failed'
                self.sessions.pop(token, None)
                shutil.rmtree(job.directory)
                job.completed.set()
            raise
        finally:
            job.prepared.set()

    def _prepare(self, job, body):
        old = None
        baseline_id = body.get('baseline_id')
        if baseline_id and job.binding:
            scene,snapshot,plan=body['restored']
        elif baseline_id:
            old = read_run(self.runs, baseline_id)
            if old.manifest.get('binding'):
                raise ValueError('固定配置录制须从新版重跑入口检查')
            snapshot = old.manifest['snapshot']
            if not snapshot.get('scene_digest') or not old.manifest.get('control'):
                raise ValueError('旧录制缺少城区场景快照或独立控制版本，可回看已有帧')
            if old.status != 'complete' or not old.manifest.get('events_complete'):
                raise ValueError('基线尚未完成，无法恢复全部输入')
            if old.schema==2 and old.audit()['gaps']:
                raise ValueError('录制不完整，无法恢复全部输入')
            for key, value in self.resources().items():
                if snapshot.get(key) != value:
                    raise ValueError('重跑条件缺失或已改变：' + key)
            scene = self.scenes.restore(snapshot['scene_digest'])
        else:
            if not job.binding and hasattr(self, 'egos') and self.egos.path.exists():
                if self.scene_config(dict(scene_id=body.get('scene_id'), ego='Ego_001'))['revision']:
                    raise ValueError('场景已固定算法配置，请使用新版准备入口')
            scenes = self.scenes if body.get('record') else EditorScenes(self.scenes.userdata, job.directory/'inputs')
            if job.binding:
                scenes=EditorScenes(self.scenes.userdata,job.directory/'native-inputs')
            scene = scenes.capture(body.get('scene_id'))
            pilot_args={'pilot_row':body['pilot_row']} if body.get('mode')=='pilot' else {}
            if body.get('mode')=='formal':
                pilot_args={'formal_row':body['formal_row']}
            snapshot = self._scene_snapshot(scene, job.binding, body.get('goal_wgs84'), **pilot_args)
            if body.get('checked_digest') is not None and body['checked_digest'] != digest([job.binding, snapshot]):
                raise ValueError('场景、地图或配置与导航确认时不一致，请重新检查')
        timed_inputs(snapshot, 50)
        selected = {} if job.binding else (dict(selected_version=old.manifest['version']['id'],
                         selected_control=old.manifest['control']['id']) if old else self.selected_pair())
        version = verify(self.state/'modules', body.get('version') or selected.get('selected_version'))
        control = verify(self.state/'modules', body.get('control') or selected.get('selected_control'))
        if not version['id'].startswith('P') or not control['id'].startswith('C') or any(
                version[key] != control[key] for key in ('interface','protocol_sha256')):
            raise ValueError('主车规划和控制模块不兼容')
        scheme_id = body.get('scheme_id')
        if not job.binding and scheme_id is None and version['id']==selected.get('selected_version') and control['id']==selected.get('selected_control'):
            scheme_id = old.manifest.get('scheme_id') if old else selected.get('selected_scheme_id')
        scheme = self.modules.resolve(scheme_id, version['id'], control['id'])
        if old:
            for current, saved in ((version, old.manifest['version']), (control, old.manifest['control'])):
                if current['id'] == saved['id'] and current != saved:
                    raise ValueError(f"重跑所需的原注册内容已改变：{saved['id']}")
        job.manifest = dict(snapshot=snapshot, version=version, control=control, step_ms=50,
                            scheme_id=scheme['id'], scheme_name=scheme['name'], record=body.get('record') is True,
                            baseline_id=baseline_id, request_id=job.token, created_utc=datetime.now(timezone.utc).isoformat())
        if job.binding:
            job.manifest['binding'] = job.binding
            job.manifest['recording'] = body['recording']
            job.manifest['mode'] = body.get('mode')
            if snapshot.get('first_case'):
                from first_cases import run_config
                job.manifest['q18']=run_config(job.manifest)
            elif body.get('mode')=='platform_check':
                raise ValueError('平台首测仅允许已核验的 A/B/C 预设')
            if body.get('campaign'):
                job.manifest['campaign'] = body['campaign']
            if body.get('mode')=='pilot':
                from pilot import verify_run
                job.manifest['pilot'],_=verify_run(self.state,job.manifest)
            if body.get('mode')=='formal':
                from formal import verify_run
                job.manifest['formal'],_=verify_run(self.state,job.manifest)
            archive=self.scenes if job.manifest['record'] else EditorScenes(self.scenes.userdata,job.directory/'inputs')
            if baseline_id:
                job.manifest['rerun']=plan
                scene=archive.reseal(scene,snapshot,job.binding)
            else:
                scene=archive.seal(scene,snapshot,job.binding)
            snapshot.update(native_scene_digest=snapshot['scene_digest'],scene_digest=scene.digest)
        if job.cancelled:
            raise ValueError('导航加载已取消')
        job.path = str(materialize(scene, job.directory, job.manifest, self.state/'native-profile'))

    def native_session(self, body):
        """The official player drives setup and playback itself, with the same member checks."""
        token = request_token(body['token'])
        with self.lock:
            job = self.sessions.get(token)
            if not job or not job.binding or job.cancelled:
                raise ValueError('原生播放会话已失效')
            if body['action'] == 'claim' and job.phase == 'ready' and not self.active_token:
                check_prepared(self, job)
                self.modules.claim(job.manifest)
                self.active_token = token
                job.phase = 'native_loading'
            elif self.active_token == token and body['action'] == 'confirm' and job.phase == 'native_loading':
                self.modules.check_owner(token)
                check_receipts(job)
                job.phase = 'native_ready'
            elif self.active_token != token or (body.get('action'), job.phase) not in (
                    ('claim', 'native_loading'), ('confirm', 'native_ready')):
                raise ValueError('原生播放加载顺序错误或已有运行')
            return dict(token=token, phase=job.phase)

    def start(self, body):
        token = request_token(body.get('token'))
        with self.lock:
            job = self.sessions.get(token)
            if not job or job.cancelled or job.phase != 'ready':
                raise ValueError('请求尚未准备好或已取消')
            if self.active_token:
                raise ValueError('请先结束当前运行')
            if getattr(self,'dispatching',None) and not job.manifest.get('campaign'):
                raise ValueError('请先等待本批分派结束')
            if job.binding:
                check_prepared(self, job)
                self.modules.claim(job.manifest)
            else:
                with sqlite3.connect(self.state/'native-profile/data/service.sqlite') as db:
                    db.execute('BEGIN IMMEDIATE')
                    ModuleRegistry.require_idle(db)
                    set_ego_scheme(db, job.manifest['scheme_id'])
            self.play_error = None
            self.active_token = token
            job.phase = 'loading'
            try:
                threading.Thread(target=self._drive, args=(job,), daemon=True).start()
            except RuntimeError:
                self.active_token = None
                job.phase = 'failed'
                job.completed.set()
                if job.binding:
                    self.modules.check_owner(job.token, restore=True)
                raise
        return dict(code=0, token=token)

    def diagnostics_for(self, job):
        from runtime_diagnostics import RuntimeDiagnostics
        return RuntimeDiagnostics(self.state, self.coordinator, job.manifest)

    def _drive(self, job):
        marker = None
        try:
            if job.cancelled:
                return
            if job.manifest.get('recording') in ('auto','locked'):
                marker = retention.begin(self.runs,job.token)
            try:
                job.diagnostics = self.diagnostics_for(job)
                job.diagnostics.start()
            except Exception as exc:
                job.diagnostics_error = f'模块诊断初始化失败：{exc}'
            if job.cancelled:
                return
            self.command('run', dict(scenarioPath=job.path, pauseOnStart=True), timeout=SETUP_HTTP_TIMEOUT_S)
            if job.binding and not job.cancelled:
                self.modules.check_owner(job.token)
                receipts = check_receipts(job)
                job.sdk_members = {role:r['identity'] for role,r in receipts.items()}
                folder = self.runs if job.manifest['record'] else job.directory/'work'
                (folder/job.token/'sdk-members.json').write_text(json.dumps(receipts))
            while not job.cancelled:
                with self.lock:
                    if job.cancelled:
                        break
                    job.resume_ended.clear()
                    job.resumed.clear()
                    job.phase = 'running'
                try:
                    self.command('resume', {})
                except BaseException:
                    with self.lock:
                        if not job.cancelled:
                            job.phase='failed'
                        job.resume_ended.set()
                    raise
                with self.lock:
                    job.resume_ended.set()
                    if job.cancelled or job.phase not in ('pausing','paused','continuing'):
                        break
                job.resumed.wait()
                if job.step_ended:
                    break
            if job.cancelled:
                self._stop_native(job)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as e:
            if not job.cancelled:
                job.error = str(e)
            # A failed reset can leave other successfully reset modules alive with an
            # open archive. UnSetup makes the coordinator stop its modules for this job.
            if not isinstance(e, NativeCommandRejected):
                try:
                    self._stop_native(job)
                except (ValueError, OSError) as cleanup:
                    job.error = f'{job.error or e}；原生场景清理失败：{cleanup}'
        finally:
            if job.diagnostics is not None:
                try:
                    job.diagnostics.close()
                    job.diagnostics_error = getattr(job.diagnostics,'error','') or job.diagnostics_error
                except Exception as exc:
                    job.diagnostics_error = f'模块诊断关闭失败：{exc}'
            # A delayed stop from this job must finish before a new job may load.
            with job.interrupt_lock, self.lock:
                try:
                    last = self.latest(job)
                    if not isinstance(last,dict):
                        raise ValueError('实况末帧格式无效')
                except (OSError,ValueError) as exc:
                    last = {}
                    job.diagnostics_error = f'读取实况末帧失败：{exc}'
                if job.manifest.get('mode')=='formal' and job.error:
                    job.phase = 'failed'
                elif last.get('status') == 'complete':
                    job.phase, job.error = 'complete', ''
                elif job.cancelled or (last.get('status') == 'interrupted' and not job.error):
                    job.phase = 'interrupted'
                else:
                    job.phase = 'failed'
                    job.error = job.error or '原生调度已结束，未收到任务完成状态'
                if job.binding:
                    try:
                        self.modules.check_owner(job.token, restore=True)
                    except (OSError, ValueError, sqlite3.Error) as exc:
                        job.phase = 'failed'
                        job.error = (job.error+' 调度恢复失败，禁止继续发车。'+str(exc)).strip()
                if marker:
                    try:
                        retention.end(marker,self.runs/job.token,job.error or job.diagnostics_error)
                        retention.clean(self.runs)
                    except Exception as exc:
                        job.diagnostics_error = f'录制留存检查失败：{exc}'
                self.play_error = job.error or job.diagnostics_error or None
                self.active_token = None
                job.completed.set()

    def _stop_native(self, job, loading=False):
        with job.interrupt_lock:
            with self.lock:
                if self.active_token != job.token or job.stop_ack:
                    return
            self.command('terminate_setup' if loading else 'stop', {}, timeout=20)
            if not loading:
                job.stop_ack = True

    def pause(self, body):
        token = request_token(body.get('token'))
        job = self.sessions[token]
        with job.transition:
            try:
                with job.interrupt_lock:
                    with self.lock:
                        if self.active_token != token or job.phase not in ('running','paused'):
                            raise ValueError('导航尚未运行')
                        if job.phase == 'paused':
                            return dict(phase='paused', token=token)
                        job.phase = 'pausing'
                    self.command('pause', {}, timeout=20)
                if not job.resume_ended.wait(20):
                    raise ValueError('协调器未确认暂停')
            except (ValueError, OSError):
                with self.lock:
                    if job.phase == 'pausing':
                        job.phase = 'running'
                        job.resumed.set()
                raise
            with self.lock:
                if job.phase != 'pausing':
                    raise ValueError('导航在暂停期间已结束')
                job.phase = 'paused'
        return dict(phase='paused', token=token)

    def resume(self, body):
        token = request_token(body.get('token'))
        with self.lock:
            job = self.sessions[token]
        with job.transition, self.lock:
            if self.active_token != token or job.phase != 'paused':
                raise ValueError('只能继续已暂停的导航')
            if job.step_error:
                raise ValueError(job.step_error)
            job.previews.clear()
            job.phase = 'continuing'
            job.resumed.set()
        return dict(token=token, phase='running')

    def stop(self, body, *, releasing=False):
        token = request_token(body.get('token'))
        with self.lock:
            job = self.sessions.get(token)
            self.cancelled[token] = time.monotonic()
            if job is None:
                self._reserve_token(token)
            if job is None or job.completed.is_set():
                return dict(token=token, code=0)
            phase = job.cancel_phase or job.phase
            if (not releasing and body.get('manual') is True and not job.cancelled
                    and self.active_token==token and not (job.error or job.step_error or job.diagnostics_error)
                    and phase in ('running','paused','pausing','continuing','stepping')
                    and job.manifest.get('q18') and job.manifest.get('mode')=='platform_check'):
                from adapter.q18_timing import stop_receipt
                from history import _save
                try:
                    latest=self.latest(job)
                    if latest.get('status')=='recording':
                        packet=latest.get('packet') or {}
                        receipt=stop_receipt(job.manifest,packet.get('frame'))
                        if receipt:
                            _save(job.directory/'q18-stop.json',receipt)
                except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:
                    # 取证失败不能阻止原生停止。无回执时 SDK 仍按中断收尾。
                    job.diagnostics_error=f'手动首测停止回执缺失：{exc}'
            job.cancel_phase = phase
            job.cancelled = True
            job.resumed.set()
            if phase in ('native_loading', 'native_ready') and self.active_token == token:
                try:
                    self.modules.check_owner(token, restore=True)
                finally:
                    self.active_token = None
                    job.phase = 'interrupted'
                    job.completed.set()
            elif phase == 'ready':
                job.phase = 'interrupted'
                job.completed.set()
            elif phase != 'preparing':
                job.phase = 'stopping'
        if phase in ('loading','running','pausing','paused','stepping','continuing','stopping'):
            try:
                self._stop_native(job, loading=phase == 'loading')
            except (ValueError, OSError):
                pass   # Setup may have just crossed into running; the drive loop rechecks cancellation.
        if not job.completed.wait(100):
            raise ValueError('协调器尚未确认停止，稍后可重试')
        return dict(token=token, code=0)

    def release(self, body):
        token = request_token(body.get('token'))
        self.stop(body,releasing=True)
        with self.lock:
            job = self.sessions.pop(token, None)
            if job and job.directory.exists():
                shutil.rmtree(job.directory)
        return dict(token=token, code=0)

    @staticmethod
    def latest(job):
        try:
            return json.loads((job.directory/'latest.json').read_bytes())
        except FileNotFoundError:
            return {}

    def live(self, token):
        with self.lock:
            job = self.sessions[token]
            latest = self.latest(job)
            packet = latest.get('packet')
            phase = job.phase
            phase = {'ready':'loading','preparing':'loading','pausing':'running','continuing':'paused'}.get(phase, phase)
            if packet:
                view = self.replay_map(job.manifest['snapshot']['bundle_id'])
                packet['native'] = view.frame(packet)
                view_messages.project(packet,job.manifest,view)
            record = dict(job.manifest, run_id=token, status=latest.get('status', 'recording'),
                          locked=job.manifest.get('recording')=='locked', sdk_members=job.sdk_members,
                          outcome=latest.get('outcome', {}), frame_count=latest.get('count', 0),
                          first_ms=0 if packet else None, last_ms=packet['sample_ms'] if packet else None)
            if latest and job.manifest.get('recording') in ('auto','locked') and (self.runs/token/'manifest.json').exists():
                record.update(retention.state(read_run(self.runs,token)))
            return dict(phase=phase, record=record if latest else None, packet=packet, error=job.error or None,
                        interventions=latest.get('interventions',[]),
                        previews=list(job.previews.values()),saved_tuning=list(job.saved_tuning),step_error=job.step_error)

    def command(self, name, payload, timeout=None):
        play_command(self.coordinator, name, payload, timeout)

    def recorded_run(self, ident):
        if not isinstance(ident, str) or not re.fullmatch('[0-9a-f]{32}', ident):
            return read_run(self.runs, ident)
        if (self.runs / ident).is_dir():
            return read_run(self.runs, ident)
        work = self.state / 'sessions' / ident / 'work'
        if (work / ident / 'manifest.json').is_file():
            return read_run(work, ident)
        raise ValueError('找不到所选录制或基线，可能已删除')

    def delete_recording(self, body):
        return delete_run(self.runs, body.get('run_id'))

    def get(self, path, query):
        diagnostics = re.fullmatch(r'/api/live/([0-9a-f]{32})/diagnostics', path)
        if diagnostics:
            job = self.sessions[diagnostics[1]]
            warning = job.diagnostics_error
            if job.diagnostics and not warning:
                try:
                    report = job.diagnostics.snapshot()
                    if report.get('error'):
                        report = dict(report, messages=[*report['messages'], dict(error=report['error'])])
                    return report
                except Exception as exc:
                    warning = f'模块诊断读取失败：{exc}'
            return dict(modules=[], messages=[dict(error=warning)] if warning else [])
        live = re.fullmatch(r'/api/live/([0-9a-f]{32})', path)
        if live:
            return self.live(live[1])
        if path == '/api/config':
            return self.config(query.get('bundle_id',[None])[0], query.get('roads') != ['0'])
        if path == '/api/runs':
            return dict(runs=list_runs(self.runs), error=self.play_error)
        if path == '/api/v2/retention':
            return retention.settings(self.runs)
        if path == '/api/v2/compare':
            from comparison import review
            return review(self.recorded_run(query['baseline'][0]),self.recorded_run(query['candidate'][0]),query)
        if path == '/api/compare':
            from history import compare_runs
            baseline = self.recorded_run(query['baseline'][0])
            candidate = self.recorded_run(query['candidate'][0])
            repeats = [read_run(self.runs, r['run_id']) for r in list_runs(self.runs)
                       if r.get('baseline_id') == baseline.run_id and r['version'] == baseline.manifest['version']]
            return compare_runs(baseline, candidate, repeats)
        evidence = re.fullmatch(r'/api/v2/runs/([\w-]+)', path)
        if evidence:
            run = self.recorded_run(evidence[1])
            if query.get('markers') == ['1']:
                from runtime_diagnostics import replay_markers
                return dict(markers=replay_markers(run))
            if query.get('analysis') == ['1']:
                from runtime_diagnostics import analysis_page
                return analysis_page(run,int(query['start'][0]),int(query['end'][0]))
            if 'channel' in query:
                return run.channel(query['channel'][0],float(query['start'][0]),float(query['end'][0]))
            return dict(run=run.listing(),events=run.events,evidence=run.audit())
        match = re.fullmatch(r'/api/runs/([\w.-]+)(/frame)?', path)
        if match:
            run = self.recorded_run(match[1])
            if not match[2]:
                return run.summary()
            stamp = query['sim_ms'][0]
            result = run.at(None if stamp == 'latest' else float(stamp), observed=query.get('native') == ['1'])
            result.update(run_status=run.status, outcome=run.outcome)
            if query.get('native') == ['1']:
                view = self.replay_map(run.manifest['snapshot']['bundle_id'])
                result['native'] = view.frame(result)
                view_messages.project(result,run.manifest,view,run)
            return result
        raise KeyError(path)


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, obj):
        raw = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        if self.headers.get('Origin') == 'null':
            self.send_header('Access-Control-Allow-Origin', 'null')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self.reply(200, {})

    def do_GET(self):
        parsed = urlsplit(self.path)
        try:
            self.reply(200, self.server.control.get(parsed.path, parse_qs(parsed.query)))
        except (KeyError, FileNotFoundError) as error:
            self.reply(404, dict(error=str(error)))
        except (ValueError, OSError, sqlite3.Error) as error:
            self.reply(400, dict(error=str(error)))

    def do_POST(self):
        try:
            if self.headers.get_content_type() != 'application/json':
                raise ValueError('仅接收 JSON 场景请求')
            length = int(self.headers.get('Content-Length', -1))
            if not 0 < length <= 65536:
                raise ValueError('无效请求长度')
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError('请求必须为 JSON 对象')
            action=re.fullmatch(r'/api/v2/sessions/([0-9a-f]{32})/actions',self.path)
            if action:
                self.reply(200,self.server.control.world_action(action[1],body))
                return
            from batch_api import request as batch_request
            method = {'/api/prepare': self.server.control.prepare,
                      '/api/v2/batches': lambda data: batch_request(self.server.control,data),
                      '/api/v2/retention': lambda data: retention.change(self.server.control.runs,data),
                      '/api/v2/prepare': self.server.control.prepare_v2,
                      '/api/v2/rerun/check': self.server.control.rerun_check,
                      '/api/v2/native': self.server.control.native_session,
                      '/api/v2/modules': self.server.control.module_config,
                      '/api/v2/maps': self.server.control.map_config,
                      '/api/v2/scenes': self.server.control.scene_config,
                      '/api/runs/delete': self.server.control.delete_recording,
                      '/api/modules/scan': self.server.control.modules.scan,
                      '/api/modules/import': self.server.control.modules.install,
                      '/api/schemes/save': self.server.control.modules.save,
                      '/api/schemes/activate': self.server.control.activate_scheme,
                      '/api/scenes/initialize': self.server.control.initialize_scenes,
                      '/api/scenes/rename': self.server.control.rename_scene,
                      '/api/scenes/geometry': self.server.control.scene_geometry,
                      '/api/pause': self.server.control.pause,
                      '/api/resume': self.server.control.resume,
                      '/api/release': self.server.control.release,
                      '/api/stop': self.server.control.stop,
                      '/api/start': self.server.control.start}[self.path]
            from config_transfer import ROUTES,transfer
            if self.path in ROUTES and body.get('action') in ('config_part','config_apply'):
                self.reply(200,transfer(self.server.control.map_store,self.path,body,method))
            else:
                self.reply(200,method(body))
        except (TypeError, KeyError, ValueError, OSError, RuntimeError, sqlite3.Error, ParseError) as error:
            self.reply(400, dict(error=str(error)))


class DesktopServer(ThreadingHTTPServer):
    next_check = 0

    def service_actions(self):
        # A desktop can stay open past the expiry date without another drive.
        if time.monotonic() < self.next_check or self.control.active_token:
            return
        self.next_check = time.monotonic()+3600
        try:
            retention.clean(self.control.runs)
        except (OSError,sqlite3.Error,ValueError,TypeError) as exc:
            self.control.play_error = f'录制留存检查失败：{exc}'


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', type=Path, default=root / 'runs/tad-sim')
    parser.add_argument('--data', required=True, type=Path)
    parser.add_argument('--coordinator', default='http://127.0.0.1:8302')
    parser.add_argument('--port', type=int, default=8786)
    args = parser.parse_args()
    with DesktopServer(('127.0.0.1', args.port), Handler) as server:
        server.control = Control(root, args.state.resolve(), args.data.resolve(), args.coordinator)
        server.serve_forever()
