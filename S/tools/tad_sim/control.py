"""Local TAD Sim desktop API for task preparation and recorded comparisons."""

import argparse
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
from replay_map import ReplayMap, CITY_NAME, archive_map, install_replay_maps
from city_map import CityMap
from editor_scenes import EditorScenes
from module_registry import ModuleRegistry, set_ego_scheme
from native_scene import materialize, scene_task, traffic_inputs, timed_inputs
from release_store import registered, verify, digest_file, fingerprint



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
        self.cancelled = {}
        self.lock = threading.RLock()
        self.active_token = None
        self.play_error = None
        purge_session_scratch(state)

        self.scenes = EditorScenes(state/'desktop/userdata', state/'scene-snapshots')
        self.vehicle = root/'vehicle/t100.yaml'
        self.map_source = root/'vendor/tadsim-1.0.0/opt/tadsim/resources/app/scenario/hadmap/sim_map_downtown_001.xodr'
        self.city = CityMap.open(self.map_source, state/'maps')
        self.road_cache = {}
        self.replay_maps = {self.city.bundle.identity: ReplayMap(
            CITY_NAME, self.city.manifest['crs'], (self.city.bundle.origin_x, self.city.bundle.origin_y))}
        service = self.map_source.parents[2]/'service'
        self.engine_hashes = {name:digest_file(service/name) for name in
                              ('traffic/txSimTraffic','txsim-local-service','local_service.config.in')}

    def replay_map(self, bundle_id):
        if bundle_id not in self.replay_maps:
            view, _ = archive_map(self.root, bundle_id)
            self.replay_maps[bundle_id] = view
        return self.replay_maps[bundle_id]

    def config(self, bundle_id=None, include_roads=True):
        city = self.city
        bundle_id = bundle_id or city.bundle.identity
        is_city = bundle_id == city.bundle.identity
        if not is_city and not re.fullmatch('[0-9a-f]{64}', bundle_id):
            raise ValueError('地图标识无效')
        if include_roads and bundle_id not in self.road_cache:
            if is_city:
                path = city.bundle.effective_path
            else:
                path = self.root/'maps/imports'/('et3-'+bundle_id)/'effective.json'
            roads = {}
            for feature in json.loads(path.read_bytes())['features']:
                geo, props = feature['geometry'], feature['properties']
                if geo['type'] not in ('LineString', 'MultiPoint'):
                    continue
                points = [p[:2] for p in geo['coordinates']]
                if geo['type'] == 'MultiPoint':
                    points = _sample_bezier(points, resolution=0.3)
                key = props.get('xodr_lane', props['id'])
                if key in roads and roads[key]['points'][-1] == points[0]:
                    roads[key]['points'].extend(points[1:])
                else:
                    roads[key] = dict(points=points,width=props['lanewidth'])
            self.road_cache[bundle_id] = list(roads.values())
        entries = registered(self.state/'modules')
        return dict(**self.selected_pair(),schemes=self.modules.list_schemes(),versions=[v for v in entries if v['id'].startswith('P')],
                    controls=[c for c in entries if c['id'].startswith('C')],
                    map_name='腾讯城区' if is_city else '园区单向环道', bundle_id=bundle_id,
                    native_map=self.replay_map(bundle_id).name,
                    roads=self.road_cache[bundle_id] if include_roads else [], step_ms=50)

    def selected_pair(self):
        return self.modules.selected()

    def activate_scheme(self, body):
        with self.lock:
            if self.active_token:
                raise ValueError('请先结束当前运行')
            return self.modules.activate(body)

    def resources(self):
        files = [Path(__file__).with_name(n) for n in
                 ('module.py','native_scene.py','control_module.py','worker.py')]
        files.extend(sorted((self.root/'adapter').glob('*.py')))
        world = hashlib.sha256(json.dumps([(f.name,digest_file(f)) for f in files]).encode())
        catalogs = self.state/'native-profile/data/scenario/Catalogs'
        release = json.loads((self.root/'release.json').read_bytes())
        return dict(simulation_release=release['id'], catalogs_sha256=fingerprint(catalogs), bundle_id=self.city.bundle.identity, map_sha256=self.city.bundle.map_sha256,
                    xodr_sha256=self.city.bundle.xodr_sha256, model_sha256=digest_file(self.vehicle),
                    environment_sha256=world.hexdigest(), native_engines=self.engine_hashes, simulator=release['simulator'], step_ms=50,
                    **self.city.snapshot_fields)

    def initialize_scenes(self, body):
        self.scenes.seed_examples()
        install_replay_maps(self.root, self.state)
        return dict(ok=True)

    def rename_scene(self, body):
        return self.scenes.rename(body.get('id'), body.get('new_name'))

    def prepare(self, body):
        token = request_token(body.get('request_id', body.get('token', uuid.uuid4().hex)))
        if type(body.get('record', False)) is not bool:
            raise ValueError('无效录制开关')
        job = Session(token, self.state/'sessions'/token)
        with self.lock:
            self.cancelled = {k:v for k,v in self.cancelled.items() if time.monotonic()-v < 180}
            if token in self.cancelled or token in self.sessions or (self.runs/token).exists():
                raise ValueError('该运行请求已提交或已取消')
            job.directory.mkdir(parents=True, exist_ok=False)
            (job.directory/'.live-session').touch()
            self.sessions[token] = job
        try:
            self._prepare(job, body)
            with self.lock:
                if job.cancelled:
                    raise ValueError('导航加载已取消')
                job.phase = 'ready'
            return dict(token=token, scenario_path=job.path)
        except Exception:
            with self.lock:
                job.phase = 'failed'
                self.sessions.pop(token, None)
                shutil.rmtree(job.directory)
                job.completed.set()
            raise

    def _prepare(self, job, body):
        old = None
        baseline_id = body.get('baseline_id')
        if baseline_id:
            old = read_run(self.runs, baseline_id)
            snapshot = old.manifest['snapshot']
            if not snapshot.get('scene_digest') or not old.manifest.get('control'):
                raise ValueError('旧录制缺少城区场景快照或独立控制版本，可回看已有帧')
            if old.status != 'complete' or not old.manifest.get('events_complete'):
                raise ValueError('基线尚未完成，无法恢复全部输入')
            for key, value in self.resources().items():
                if snapshot.get(key) != value:
                    raise ValueError('重跑条件缺失或已改变：' + key)
            scene = self.scenes.restore(snapshot['scene_digest'])
        else:
            scenes = self.scenes if body.get('record') else EditorScenes(self.scenes.userdata, job.directory/'inputs')
            scene = scenes.capture(body.get('scene_id'))
            if digest_file(scene.map_path) != self.city.bundle.xodr_sha256:
                raise ValueError(f'{scene.name} 引用的地图与腾讯城区规划路网不匹配')
            task = scene_task(scene, self.city, yaml.safe_load(self.vehicle.read_text()),
                              goal_wgs84=body.get('goal_wgs84'))
            snapshot = dict(self.resources(), **task, scene_digest=scene.digest, scene_name=scene.name,
                            map_name='腾讯城区', scene_id=scene.scene_id, **traffic_inputs(scene))
        timed_inputs(snapshot, 50)
        selected = (dict(selected_version=old.manifest['version']['id'],
                         selected_control=old.manifest['control']['id']) if old else self.selected_pair())
        version = verify(self.state/'modules', body.get('version') or selected.get('selected_version'))
        control = verify(self.state/'modules', body.get('control') or selected.get('selected_control'))
        if not version['id'].startswith('P') or not control['id'].startswith('C') or any(
                version[key] != control[key] for key in ('interface','protocol_sha256')):
            raise ValueError('主车规划和控制模块不兼容')
        scheme_id = body.get('scheme_id')
        if scheme_id is None and version['id']==selected.get('selected_version') and control['id']==selected.get('selected_control'):
            scheme_id = old.manifest.get('scheme_id') if old else selected.get('selected_scheme_id')
        scheme = self.modules.resolve(scheme_id, version['id'], control['id'])
        if old:
            for current, saved in ((version, old.manifest['version']), (control, old.manifest['control'])):
                if current['id'] == saved['id'] and current != saved:
                    raise ValueError(f"重跑所需的原注册内容已改变：{saved['id']}")
        job.manifest = dict(snapshot=snapshot, version=version, control=control, step_ms=50,
                            scheme_id=scheme['id'], scheme_name=scheme['name'], record=body.get('record') is True,
                            baseline_id=baseline_id, request_id=job.token, created_utc=datetime.now(timezone.utc).isoformat())
        if job.cancelled:
            raise ValueError('导航加载已取消')
        job.path = str(materialize(scene, job.directory, job.manifest, self.state/'native-profile'))

    def start(self, body):
        token = request_token(body.get('token'))
        with self.lock:
            job = self.sessions.get(token)
            if not job or job.cancelled or job.phase != 'ready':
                raise ValueError('请求尚未准备好或已取消')
            if self.active_token:
                raise ValueError('请先结束当前运行')
            with sqlite3.connect(self.state/'native-profile/data/service.sqlite') as db:
                set_ego_scheme(db, job.manifest['scheme_id'])
            self.play_error = None
            self.active_token = token
            job.phase = 'loading'
            threading.Thread(target=self._drive, args=(job,), daemon=True).start()
        return dict(code=0, token=token)

    def diagnostics_for(self, job):
        from runtime_diagnostics import RuntimeDiagnostics
        return RuntimeDiagnostics(self.state, self.coordinator, job.manifest)

    def _drive(self, job):
        try:
            if job.cancelled:
                return
            try:
                job.diagnostics = self.diagnostics_for(job)
                job.diagnostics.start()
            except Exception as exc:
                job.diagnostics_error = f'模块诊断初始化失败：{exc}'
            if job.cancelled:
                return
            self.command('run', dict(scenarioPath=job.path, pauseOnStart=True), timeout=SETUP_HTTP_TIMEOUT_S)
            while not job.cancelled:
                with self.lock:
                    if job.cancelled:
                        break
                    job.resume_ended.clear()
                    job.resumed.clear()
                    job.phase = 'running'
                try:
                    self.command('resume', {})
                finally:
                    job.resume_ended.set()
                with self.lock:
                    if job.cancelled or job.phase not in ('pausing','paused','continuing'):
                        break
                job.resumed.wait()
            if job.cancelled:
                self._stop_native(job)
        except (OSError, ValueError, RuntimeError) as e:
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
                except Exception as exc:
                    job.diagnostics_error = f'模块诊断关闭失败：{exc}'
            # A delayed stop from this job must finish before a new job may load.
            with job.interrupt_lock, self.lock:
                last = self.latest(job)
                if last.get('status') == 'complete':
                    job.phase, job.error = 'complete', ''
                elif job.cancelled or (last.get('status') == 'interrupted' and not job.error):
                    job.phase = 'interrupted'
                else:
                    job.phase = 'failed'
                    job.error = job.error or '原生调度已结束，未收到任务完成状态'
                self.play_error = job.error or None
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
            if self.active_token != token or job.phase != 'paused':
                raise ValueError('只能继续已暂停的导航')
            job.phase = 'continuing'
            job.resumed.set()
        return dict(token=token, phase='running')

    def stop(self, body):
        token = request_token(body.get('token'))
        with self.lock:
            job = self.sessions.get(token)
            self.cancelled[token] = time.monotonic()
            if job is None or job.completed.is_set():
                return dict(token=token, code=0)
            phase = job.cancel_phase or job.phase
            job.cancel_phase = phase
            job.cancelled = True
            job.resumed.set()
            if phase == 'ready':
                job.phase = 'interrupted'
                job.completed.set()
            elif phase != 'preparing':
                job.phase = 'stopping'
        if phase in ('loading','running','pausing','paused','continuing','stopping'):
            try:
                self._stop_native(job, loading=phase == 'loading')
            except (ValueError, OSError):
                pass   # Setup may have just crossed into running; the drive loop rechecks cancellation.
        if not job.completed.wait(100):
            raise ValueError('协调器尚未确认停止，稍后可重试')
        return dict(token=token, code=0)

    def release(self, body):
        token = request_token(body.get('token'))
        self.stop(body)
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
                packet['native'] = self.replay_map(job.manifest['snapshot']['bundle_id']).frame(packet)
            record = dict(job.manifest, run_id=token, status=latest.get('status', 'recording'),
                          outcome=latest.get('outcome', {}), frame_count=latest.get('count', 0),
                          first_ms=0 if packet else None, last_ms=packet['sample_ms'] if packet else None)
            return dict(phase=phase, record=record if latest else None, packet=packet, error=job.error or None)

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
        if path == '/api/compare':
            from history import compare_runs
            baseline = self.recorded_run(query['baseline'][0])
            candidate = self.recorded_run(query['candidate'][0])
            repeats = [read_run(self.runs, r['run_id']) for r in list_runs(self.runs)
                       if r.get('baseline_id') == baseline.run_id and r['version'] == baseline.manifest['version']]
            return compare_runs(baseline, candidate, repeats)
        match = re.fullmatch(r'/api/runs/([\w.-]+)(/frame)?', path)
        if match:
            run = self.recorded_run(match[1])
            if not match[2]:
                return run.summary()
            stamp = query['sim_ms'][0]
            result = run.at(None if stamp == 'latest' else float(stamp))
            result.update(run_status=run.status, outcome=run.outcome)
            if query.get('native') == ['1']:
                result['native'] = self.replay_map(run.manifest['snapshot']['bundle_id']).frame(result)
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
            method = {'/api/prepare': self.server.control.prepare,
                      '/api/runs/delete': self.server.control.delete_recording,
                      '/api/modules/scan': self.server.control.modules.scan,
                      '/api/modules/import': self.server.control.modules.install,
                      '/api/schemes/save': self.server.control.modules.save,
                      '/api/schemes/activate': self.server.control.activate_scheme,
                      '/api/scenes/initialize': self.server.control.initialize_scenes,
                      '/api/scenes/rename': self.server.control.rename_scene,
                      '/api/pause': self.server.control.pause,
                      '/api/resume': self.server.control.resume,
                      '/api/release': self.server.control.release,
                      '/api/stop': self.server.control.stop,
                      '/api/start': self.server.control.start}[self.path]
            self.reply(200, method(body))
        except (TypeError, KeyError, ValueError, OSError, RuntimeError, sqlite3.Error, ParseError) as error:
            self.reply(400, dict(error=str(error)))


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', type=Path, default=root / 'runs/tad-sim')
    parser.add_argument('--data', required=True, type=Path)
    parser.add_argument('--coordinator', default='http://127.0.0.1:8302')
    parser.add_argument('--port', type=int, default=8786)
    args = parser.parse_args()
    with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
        server.control = Control(root, args.state.resolve(), args.data.resolve(), args.coordinator)
        server.serve_forever()
