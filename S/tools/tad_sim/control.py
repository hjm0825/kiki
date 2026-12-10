"""Local TAD Sim desktop API for task preparation and recorded comparisons."""

import argparse
import hashlib
import json
import sqlite3
import yaml
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from xml.etree.ElementTree import ParseError

from legacy_map import _sample_bezier
from history import list_runs, read_run
from replay_map import ReplayMap, CITY_NAME, archive_map, install_replay_maps
from city_map import CityMap
from editor_scenes import EditorScenes
from native_scene import materialize, scene_task, traffic_inputs, timed_inputs
from release_store import registered, verify, digest_file, fingerprint



class Control:
    def __init__(self, root, state, data, coordinator):
        self.root, self.state, self.data = root, state, data
        self.coordinator = coordinator
        self.runs = state / 'runs'
        self.runs.mkdir(parents=True, exist_ok=True)
        self.pending = {}
        self.lock = threading.Lock()
        self.play_thread = None
        self.active_token = None
        self.play_error = None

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
        return dict(**self.selected_pair(),versions=[v for v in entries if v['id'].startswith('P')],
                    controls=[c for c in entries if c['id'].startswith('C')],
                    map_name='腾讯城区' if is_city else '园区单向环道', bundle_id=bundle_id,
                    native_map=self.replay_map(bundle_id).name,
                    roads=self.road_cache[bundle_id] if include_roads else [], step_ms=50)

    def selected_pair(self):
        selection = {}
        db_path = self.state/'native-profile/data/service.sqlite'
        if db_path.is_file():
            with sqlite3.connect(db_path.as_uri()+'?mode=ro',uri=True) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='module_scheme'").fetchone():
                    row = db.execute("SELECT s.name FROM module_scheme s JOIN multiego_scheme m ON m.scheme_id=s.id WHERE m.name='Ego_001'").fetchone()
                    if row:
                        pair = re.fullmatch(r'(P[1-9][0-9]*_Planning) \+ (C[1-9][0-9]*_Control)',row[0])
                        if pair:
                            selection = dict(selected_version=pair[1],selected_control=pair[2])
        return selection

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
            scene = self.scenes.capture(body.get('scene_id'))
            if digest_file(scene.map_path) != self.city.bundle.xodr_sha256:
                raise ValueError(f'{scene.name} 引用的地图与腾讯城区规划路网不匹配')
            task = scene_task(scene,self.city,yaml.safe_load(self.vehicle.read_text()))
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
        if old:
            for current, saved in ((version, old.manifest['version']), (control, old.manifest['control'])):
                if current['id'] == saved['id'] and current != saved:
                    raise ValueError(f"重跑所需的原注册内容已改变：{saved['id']}")
        token = uuid.uuid4().hex
        manifest = dict(snapshot=snapshot, version=version, control=control, step_ms=50,
                        baseline_id=baseline_id, request_id=token)
        path = materialize(scene, self.state/'sessions'/token, manifest, self.state/'native-profile')
        with self.lock:
            self.pending[token] = (str(path), version['name'], control['name'])
        return dict(token=token, scenario_path=str(path))

    def start(self, body):
        with self.lock:
            token = body['token']
            path, planning, control = self.pending[token]
            if self.play_thread and self.play_thread.is_alive():
                raise ValueError('请先结束当前运行')
            with sqlite3.connect(self.state/'native-profile/data/service.sqlite') as db:
                row = db.execute('SELECT id FROM module_scheme WHERE name=?', (planning+' + '+control,)).fetchone()
                if not row:
                    raise ValueError('原生主车管理尚未登记这组规划与控制，请刷新注册表')
                db.execute('INSERT OR REPLACE INTO multiego_scheme VALUES (?,?,1)', ('Ego_001',row[0]))
                db.execute('INSERT OR REPLACE INTO multiego_scheme VALUES (?,?,0)', ('Scene',99999))
            self.play_error = None
            self.command('run', dict(scenarioPath=path, pauseOnStart=True), timeout=90)
            self.active_token = token
            self.play_thread = threading.Thread(target=self.resume, args=(token,), daemon=True)
            self.play_thread.start()
            del self.pending[token]
            return dict(code=0, token=token)

    def stop(self, body):
        with self.lock:
            if not self.active_token or self.active_token != body.get('token'):
                raise ValueError('停止请求与本次运行不一致')
            if self.play_thread.is_alive():
                self.command('stop', {}, timeout=45)
            return dict(code=0, token=self.active_token)

    def command(self, name, payload, timeout=None):
        req = Request(self.coordinator + '/api/play/' + name, data=json.dumps(payload).encode(),
                      headers={'Content-Type': 'application/json'})
        try:
            with urlopen(req, timeout=timeout) as response:
                result = json.load(response)
        except HTTPError as error:
            detail = error.read(4096).decode(errors='replace')
            raise ValueError(f'TAD Sim 调度失败 ({error.code}) {detail}') from error
        if result.get('code') not in (0, 100, 900):
            raise ValueError('TAD Sim 调度失败：' + str(result))

    def resume(self, token):
        try:
            self.command('resume', {})
        except (OSError, ValueError) as error:
            # v1.0 may close a long-lived HTTP request after the SDK has
            # successfully delivered Stop. Its durable final report wins.
            for path in self.runs.glob('*/manifest.json'):
                manifest = json.loads(path.read_text())
                if manifest.get('request_id') == token and manifest.get('status') == 'complete':
                    return
            self.play_error = str(error)

    def get(self, path, query):
        if path == '/api/config':
            return self.config(query.get('bundle_id',[None])[0], query.get('roads') != ['0'])
        if path == '/api/runs':
            return dict(runs=list_runs(self.runs), error=self.play_error)
        if path == '/api/compare':
            from history import compare_runs
            baseline = read_run(self.runs, query['baseline'][0])
            candidate = read_run(self.runs, query['candidate'][0])
            repeats = [read_run(self.runs, r['run_id']) for r in list_runs(self.runs)
                       if r.get('baseline_id') == baseline.run_id and r['version'] == baseline.manifest['version']]
            return compare_runs(baseline, candidate, repeats)
        match = re.fullmatch(r'/api/runs/([\w.-]+)(/frame)?', path)
        if match:
            run = read_run(self.runs, match[1])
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
                      '/api/scenes/initialize': self.server.control.initialize_scenes,
                      '/api/scenes/rename': self.server.control.rename_scene,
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
