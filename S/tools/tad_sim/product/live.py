"""Interactive engineering sessions. Only the isolated runner dispatches a drive.

The browser never supplies paths, executables, an endpoint, or a command line.
The launcher is bound to one local build; each start creates a fresh state.
"""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import fcntl
import threading
import time

from . import conditions
from .contract import ACTIONS, EDITS, WORLD, ensure, request, response, token

PROJECT = Path(__file__).resolve().parents[4]
S = PROJECT / 'S'
PRODUCT = PROJECT / '算法/P2/P2.0.0'
SIM = PRODUCT / 'adapters/simulation'
PYTHON = S / 'venv/bin/python'
ENGINEERING = re.compile(r'p2-product-probe-[a-zA-Z0-9_-]+')
START_TIMEOUT = 75.


@dataclass(frozen=True)
class Build:
    folder: Path
    control: Path

    @classmethod
    def resolve(cls, folder, control):
        ensure(all(isinstance(p, Path) and p.is_absolute() and p.is_dir() for p in (folder, control)),
               '工程构建及仿真控制接口须使用两个已存在的本机绝对路径')
        obj = cls(folder.resolve(strict=True), control.resolve(strict=True))
        ensure(all(not p.is_relative_to(S/'runs') for p in (obj.folder, obj.control)),
               '不接受录制批次、历史配置或旧控制安装作为工程工作区')
        return obj

    @property
    def binary(self):
        return self.folder / 'adapters/simulation/p2_sim'

    def validate(self):
        """Require the local standalone CMake project and generated wire-v3 interfaces."""
        from p2_product.candidate import sha
        cache = self.folder / 'CMakeCache.txt'
        ensure(cache.is_file() and not cache.is_symlink(), '缺少独立 CMake 构建记录')
        settings = cache.read_text().splitlines()
        for line in ('CMAKE_PROJECT_NAME:STATIC=P2', 'P2_BUILD_SIMULATION:BOOL=ON',
                     'CMAKE_HOME_DIRECTORY:INTERNAL='+str(PRODUCT)):
            ensure(settings.count(line) == 1, '构建来源或仿真能力不匹配，请从 P2.0.0 单独构建')
        ensure(self.binary.is_file() and not self.binary.is_symlink() and
               self.binary.resolve().is_relative_to(self.folder) and os.access(self.binary, os.X_OK),
               '没有可用的 P2.0.0 仿真可执行文件')
        ensure((self.control/'local_setup.bash').is_file(), '缺少独立的 ROS 2 控制仿真接口')
        source = PRODUCT/'adapters/ros2'
        installed = self.control/'share/p2_control_interfaces'
        schema = [source/'srv/StepV3.srv'] + [source/'msg'/(k+'.msg') for k in
                  ('RunContext', 'BusinessHeader', 'Pose', 'Ego', 'Permission', 'TrajectoryColumns',
                   'Receipt', 'StopView')]
        for f in schema:
            g = installed / f.relative_to(source)
            ensure(f.is_file() and g.is_file() and sha(f) == sha(g),
                   '仿真控制接口与源码不符 · '+f.name)

    def command(self, slot):
        ensure(type(slot) is int and 1 <= slot <= 4026, '无效工程位置')
        return [str(PYTHON), '-B', '-u', '-m', 'p2_product.runner',
                '--interactive', '--build', str(self.folder), '--development-control', str(self.control),
                '--slots', str(slot)]


def bootstrap():
    """Use the working product adapters, never a legacy runtime or release."""
    paths = [SIM, PRODUCT/'tools', PRODUCT]
    sys.path[:0] = [str(p) for p in paths if str(p) not in sys.path]
    from p2_product import candidate
    ensure(candidate.ROOT == PRODUCT and candidate.PROJECT == PROJECT, '规划产品或项目来源错误')
    return os.pathsep.join(map(str, [*paths, PROJECT, S/'maps', S, S/'tools/tad_sim']))


def runtime_environment(work, paths):
    return dict(PATH='/usr/local/bin:/usr/bin:/bin', LANG='C.UTF-8', HOME=str(work/'home'),
                XDG_RUNTIME_DIR=str(work/'runtime'), TMPDIR=str(work/'tmp'), PYTHONPATH=paths,
                P2_PROJECT=str(PROJECT), PYTHONDONTWRITEBYTECODE='1', OMP_NUM_THREADS='1',
                OPENBLAS_NUM_THREADS='1', ROS_LOCALHOST_ONLY='1')


def check_parameters(body):
    ensure(request(body) in {'check', 'start'}, '发车操作不匹配')
    ensure(body['ego'] == 'Ego_001', '当前工程入口只支持一台 Ego_001')
    p = body['payload']
    ensure(p['record'] and p['config'].get('recording') == 'locked', '该工程入口必须完整录制并锁定')
    keys={'vehicle', 'planning', 'controller', 'recording'}
    manual=False
    if 'intervention' in p['config']:
        from p2_product.operator_input import PROFILE
        manual=p['config']['intervention']==PROFILE
    pos=conditions.resolve(p)
    if 'goal' in p:
        ensure(not manual and set(p['config'])==keys|{'goal_source'},
               '自选目标须绑定同次工程条件，不可混入人工处置或原场景草稿')
        from p2_product import cases
        from p2_product.cases.destination import layout, target
        road=layout(cases.compile_case(pos['slot']['slot']))
        ensure(p['config']['goal_source']==road['source_sha256'],'地图、输入或重复号已变化，请重新选点')
        pos['goal_profile']=target(road,p['goal'])
    elif 'module_profile' in p['config']:
        ref=p['config']['module_profile']
        ensure(set(p['config'])==keys|{'module_profile'} and p.get('slot')==1 and p['rep']==1 and
               type(ref) is dict and set(ref)=={'scene_id','revision','config_sha256'} and
               all(type(ref[k]) is int and ref[k]>0 for k in ('scene_id','revision')) and
               isinstance(ref['config_sha256'],str) and re.fullmatch('[0-9a-f]{64}',ref['config_sha256']),
               '工程实装仅支持原场景单车的已保存配置与独立位置 1')
        pos=dict(pos, editor_ref=ref)
    else:
        ensure(set(p['config'])==(keys|{'intervention'} if manual else keys),
               '当前仅接受已登记的专项和工程处置条件，目标与参数不得混入原始位置')
    return pos


def identity(case, build):
    from adapters.control.frozen import load
    from p2_product.candidate import files, sha, resources
    from p2_product.scenarios import digest, vehicle
    build.validate()
    sources = {str(f):sha(PRODUCT/f) for f in files(PRODUCT)}
    from p2_product import edited
    from p2_product.cases.wall_proof import preflight as wall_preflight
    wall_preflight(case,build.control)
    profile = case.get('module_profile')
    control = load(vehicle(),edited=edited.tracker_config(profile))[2]
    if profile is not None:
        ensure(profile['sources_sha256']==digest(sources) and profile['planner_sha256']==sha(build.binary)
               and profile['interfaces_sha256']==digest(resources(build.control)) and
               profile['control_sha256']==control['build_sha256'] and
               profile['parameter_sha256']==control['parameter_sha256'], '当前工程构建或控制包与主车保存值不符')
    return dict(case_sha256=case['case_sha256'], slot=case['slot'], cid=case['cid'],
                bundle_id=case['bundle_id'], program=sha(build.binary), sources=digest(sources),
                interfaces=digest(resources(build.control)), controller=digest(control))


def binding(catalog, expected):
    """Reject a different state, slot, build, controller or measurement campaign."""
    from p2_product.scenarios import digest
    data = catalog.freeze
    ensure(data.get('interactive') is True and data['acceptance'] is False and len(catalog.cases) == 1 and
           expected['slot'] in catalog.cases and data['step_ms'] == 50, '不是本次单场工程运行')
    case = catalog.cases[expected['slot']]
    versions = data['versions']
    plan = versions['planning']
    ensure(case.get('module_profile') == expected.get('module_profile') and
           case['supported'] is True and case['case_sha256'] == expected['case_sha256'] and
           case['bundle_id'] == expected['bundle_id'] and case['cid'] == expected['cid'] and
           plan['version'] == 'P2.0.0' and plan['interface'] == 'p2-simulation-v3' and
           plan['frozen'] is False and plan['build_sha256'] == expected['program'] and
           digest(versions['sources']) == plan['source_sha256'] == expected['sources'] and
           versions['interfaces_sha256'] == expected['interfaces'] and
           digest(versions['control']) == expected['controller'], '实收批次与发车检查不一致，拒绝连接操作通道')


def matching(body, value):
    checked = response(body, value)
    ensure(checked['source_ms'] % 50 == 0 and (
           checked['status'] == 'rejected' or checked['source_ms'] >= body['at_ms']),
           '操作回执时间错配，执行状态未知')
    return checked


def no_other_drive():
    # Advisory check only. The launcher takes its own non-blocking exclusive lock.
    with (S/'runs/.p2-mvp.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise ValueError('本机已有单实例采集或仿真，不能发车') from e


def started_state(line):
    ensure(line.startswith('STATE '), '未收到运行目录')
    raw = Path(line[6:].strip())
    ensure(raw.is_absolute() and not raw.is_symlink() and raw.is_dir() and
           raw.parent == S/'runs' and raw.resolve(strict=True) == raw and
           ENGINEERING.fullmatch(raw.name) and raw.stat().st_uid == os.geteuid() and
           not raw.stat().st_mode & 0o077, '返回的工程目录不可信')
    return raw


def result(body, status, reason, **details):
    return response(body, dict(action=body['action'], request_id=body['request_id'],
                    run_id=details.pop('run_id', body['run_id']), source_ms=0,
                    status=status, reason=reason, **details))


class LiveCatalog:
    """A UI session owns only the engineering drives it launched itself."""
    scene_binding = False
    recording_modes = ('locked',)

    def __init__(self, work, build, *, preflight=False):
        self.paths = bootstrap()
        from p2_product import interactive
        self.runtime = interactive
        self.work, self.build = work, build
        self.state = work
        self.preflight = preflight
        self.reason = ''
        self.lock = threading.Lock()
        self.activity = threading.Condition()
        self.bindings = {}
        self.pending = {}
        self.worlds = {}
        self.world = None
        self.issued = set()
        self.process = self.monitor = self.checked = self.current_id = None
        self.closed = False
        self.actions = ('check',) if preflight else ('check', 'start', *sorted(
            (set(interactive.ACTIONS) | WORLD).intersection(ACTIONS) - {'check','start','rerun'}))

    @contextmanager
    def editor_profile(self):
        """Initialize the private native registry. Hand off the sole coordinator on start."""
        from p2_product.runner import coordinator
        with ExitStack() as stack:
            self.registry = stack
            self.idle = stack.enter_context(coordinator(self.work))
            yield

    def _release_registry(self):
        self.registry.close()
        ensure(self.idle.poll() is not None, '桌面登记服务仍在运行，未派发仿真')

    def rows(self, *, use_assessment=True):
        with self.activity:
            active = tuple(self.bindings.values())
        for catalog in reversed(active):
            for row, listing in catalog.rows(use_assessment=use_assessment):
                yield dict(row, engineering=True, campaign=catalog.state.name), listing

    def get(self, ident):
        with self.activity:
            catalog = self.bindings.get(ident)
        ensure(catalog is not None, '不属于本工作台启动的独立仿真')
        return catalog.get(ident)

    def attach_world(self, ident, packet):
        # A fresh view only. The archived SDK packet and historical views are
        # immutable, even when the freeze acknowledgement is for the same tick.
        with self.activity:
            if 'freeze' not in self.actions or ident != self.current_id or ident not in self.worlds:
                return packet
            desk = self.worlds[ident]
        state = desk.snapshot(ident)
        f, ms = packet['frame'], packet['sample_ms']
        p = f['p2']
        w = f.get('world') or {}
        if (not state or packet.get('gaps') or packet.get('status') != 'ok' or
                w.get('token') != ident or w.get('ms') != ms or f.get('sdk_ms') != ms or
                w.get('epoch') != state['epoch'] or p['context'].get('epoch') != state['epoch'] or
                ms < state['source_ms'] or (state['frozen'] and ms != state['source_ms'])):
            state = dict(frozen=None, reason='未取得与本帧一致的世界回读')
        product = dict(p.get('product') or {}, freeze=state)
        return dict(packet, frame=dict(f, p2=dict(p, product=product)))

    def receipt(self, run_id, request_id):
        """Only this desk's exact run and request pair may resolve a pending operation."""
        with self.activity:
            ensure(token(run_id) and token(request_id) and request_id in self.pending,
                   '未找到本桌面的操作申请')
            state, body = self.pending[request_id]
            ensure(body['run_id'] == run_id and run_id in self.bindings and
                   state == self.bindings[run_id].state, '操作回执不属于该运行')
        if body['action'] in WORLD:
            value = self.worlds[run_id].receipt(run_id, body)
        else:
            value = self.runtime.receipt(state, request_id)
        return matching(body, value) if value is not None else None

    def dispatch_status(self):
        with self.activity:
            return dict(run_id=self.current_id, reason=self.reason, active=bool(
                        self.monitor and self.monitor.is_alive() and self.process.poll() is None))

    def _verify(self, body, *, origin=None):
        from p2_product import cases
        from replay_map import install_replay_maps
        pos = check_parameters(body)
        no_other_drive()
        profile = pos.get('goal_profile') or body['payload']['config'].get('intervention')
        case = cases.compile_case(pos['slot']['slot'], supplement=profile)
        if pos.get('editor_ref'):
            from p2_product import edited
            verify_profile = getattr(self, 'verified_profile', None)
            ensure(callable(verify_profile), '当前工程构建没有已核实的编辑器包')
            selected = verify_profile(pos['editor_ref'],case,origin=origin)
            case = cases.compile_case(1, supplement=edited.shape(selected), module_profile=selected)
        cases.verify(case)
        ensure(case['condition'] == pos['condition'] and case['cid'] == pos['slot']['cid']
               and case['rep'] == pos['slot']['rep'] and case['step_ms'] == 50,
               '地图条件、步长、编号或重复号不符')
        ensure(case['supported'] is True, '缺少场景能力 · '+'，'.join(case['reasons']))
        expected = identity(case, self.build)
        if 'module_profile' in case:
            expected.update(module_profile=case['module_profile'])
        if pos.get('goal_profile'):
            ensure(case['destination']['pose']==body['payload']['goal'],'选点与 GP 目标不匹配')
            expected.update(goal_profile=profile,destination=case['destination'])
        elif profile:
            expected.update(intervention=profile, operator_actions=case['operator_actions'])
        if body['action'] == 'check':
            install_replay_maps(S, self.work, [cases.materialize(case, self.work)])
        return expected

    def command(self, body):
        action = request(body)
        ensure(action in self.actions, '当前模式未接入该操作')
        with self.lock:
            ensure(not self.closed and body['request_id'] not in self.issued, '工作台已关闭或请求已派发')
            self.issued.add(body['request_id'])
            if action in ('check', 'start'):
                accepted, self.checked = self.checked, None
                if self.monitor and self.monitor.is_alive():
                    return result(body, 'rejected', '当前运行尚未结束或归档仍在进行')
                try:
                    origin = {} if action == 'start' and 'module_profile' in body['payload']['config'] else None
                    expected = self._verify(body) if origin is None else self._verify(body,origin=origin)
                except (OSError, KeyError, ValueError, RuntimeError) as exc:
                    return result(body, 'rejected', '发车检查失败 · '+str(exc), ready=False)
                signature = (body['ego'], json.dumps(body['payload'], sort_keys=True), expected)
                if action == 'check':
                    self.checked = signature
                    note='单 T100、工程构建、冻结 C1、地图及原始条件已核对，尚未发车'
                    if expected.get('module_profile'):
                        saved=expected['module_profile']
                        note=(f"已核对场景 {saved['scene_id']} · 修订 {saved['revision']} · "
                              f"C1 基础前视距离 {saved['parameters']['lookahead_base']:.2f} m · "
                              "独立工程录制，不计正式位置，尚未发车")
                    if expected.get('intervention'):
                        note='人工处置演练已核对，独立工程录制，不计正式位置'
                    if expected.get('goal_profile'):
                        g=expected['destination']['pose']
                        note=f"目标已核对 · ({g['x']:.3f}, {g['y']:.3f}) m · 独立工程录制，不计正式位置"
                    return result(body, 'applied', note,
                                  ready=True, binding=expected)
                if accepted != signature:
                    return result(body, 'rejected', '缺少本次检查或输入已改变，请重新检查')
                return self._start(body, expected) if origin is None else self._start(body, expected, origin=origin)
            with self.activity:
                ensure(self.monitor and self.monitor.is_alive() and self.current_id and
                       self.current_id == body['run_id'] and self.process.poll() is None,
                       '操作仅对本工作台的当前运行有效')
                state = self.bindings[self.current_id].state
                desk = self.worlds.get(self.current_id)
                if action in WORLD:
                    ensure(desk, '该任务由脚本独占协调器，未开放手动世界控制')
                    self.runtime.authorized(state, self.current_id)
                    if action in EDITS:
                        case, = self.bindings[self.current_id].cases.values()
                        ensure(not case.get('operator_actions') and not case.get('supplement'),
                               '手动处置演练和补充专项禁止临时行人请求')
                elif desk:
                    world = desk.snapshot(self.current_id)
                    ensure(world and world['frozen'] is False and body['at_ms'] >= world['source_ms'],
                           '当前世界冻结、尚无回读或命令已过期')
                self.pending[body['request_id']] = (state, body)
            if action in WORLD:
                return matching(body, desk.submit(body['run_id'], body))
            # The UI polls the same request ID. Never wait on a brake event under the lock.
            return matching(body, self.runtime.submit(state, body))

    def _start(self, body, expected, *, origin=None):
        ensure(not self.preflight, '检查模式不发车')
        # Bind the only possible executable and its arguments before creating the worker.
        ensure(('module_profile' in expected) == bool(origin), '发车请求缺少或混入主车来源原件')
        cmd = self.build.command(expected['slot'])
        supplement=expected.get('goal_profile') or expected.get('intervention')
        if expected.get('module_profile'):
            from p2_product import edited
            saved=expected['module_profile']
            supplement=edited.shape(saved)
            cmd.extend(['--module-profile',json.dumps(saved,sort_keys=True,separators=(',',':'),
                                                      ensure_ascii=False,allow_nan=False)])
        if supplement:
            cmd.extend(['--supplement',supplement])
        log = self.work/('dispatch-'+body['request_id']+'.log')
        self._release_registry()
        from p2_product.world_channel import WorldDesk
        desk, runner = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        try:
            with runner, log.open('xb', buffering=0) as output:
                proc = subprocess.Popen(cmd, cwd=PROJECT, env=runtime_environment(self.work, self.paths),
                                        stdin=runner, stdout=output, stderr=subprocess.STDOUT)
        except BaseException:
            desk.close()
            raise
        self.world = WorldDesk(desk)
        self.reason = ''
        self.process = proc
        self.current_id = None
        self.monitor = threading.Thread(target=self._watch, args=(proc, log, expected, origin, body['request_id']),
                                        name='p2-engineering-drive', daemon=False)
        self.monitor.start()
        with self.activity:
            self.activity.wait_for(lambda: self.current_id or self.reason, timeout=START_TIMEOUT)
            if self.current_id:
                return result(body, 'accepted', '已核对本次派发和实际运行号，等待实况',
                              run_id=self.current_id, campaign=self.state.name, binding=expected)
            if self.reason and proc.poll() is not None and not (self.state/'dispatch.jsonl').exists():
                return result(body, 'rejected', self.reason)
            raise ValueError((self.reason or '等待本次调度超时')+'，结果待核，严禁重复派发。详见 '+log.name)

    def _watch(self, proc, log, expected, origin, request_id):
        from p2_product.catalog import Catalog
        folder = catalog = handoff = None
        error = ''
        try:
            deadline = time.monotonic() + START_TIMEOUT
            while not catalog and time.monotonic() < deadline:
                if not folder:
                    with log.open('rb') as file:
                        for line in file:
                            if line.startswith(b'STATE ') and line.endswith(b'\n'):
                                folder = started_state(line.decode())
                                break
                if folder and origin is not None and handoff is None:
                    # No world messages can be sent until the dispatch is bound below.
                    from p2_product.editor_channel import grant
                    handoff = grant(self.world.peer, folder.name, expected, request_id, origin,
                                    timeout=min(60., deadline-time.monotonic()))
                if folder and (folder/'dispatch.jsonl').is_file():
                    raw = (folder/'dispatch.jsonl').read_bytes()
                    if raw.endswith(b'\n'):
                        candidate = Catalog(folder)
                        binding(candidate, expected)
                        dispatched = candidate.dispatched()
                        ident = dispatched.get(expected['slot'])
                        ensure(token(ident) and len(dispatched) == 1, '本次运行号或派发数量不符')
                        if handoff is not None:
                            from p2_product.editor_origin import receipt
                            ensure(handoff['run_id'] == ident and
                                   receipt(candidate.freeze['module_origin']) == handoff,
                                   '运行号或工作台来源原件与本次交接不符')
                        with self.activity:
                            ensure(ident not in self.bindings, '出现重复运行号')
                            self.bindings[ident] = catalog = candidate
                            case = candidate.cases[expected['slot']]
                            if not (case['clause'] == 'Q26.8' and
                                    case['condition']['params'].get('freeze_clock') is True):
                                self.worlds[ident] = self.world
                            self.state, self.current_id = folder, ident
                            self.activity.notify_all()
                        break
                if proc.poll() is not None:
                    break
                time.sleep(.05)
            if not catalog:
                error = '尚未取得经过核验的单场工程派发 · '+log.name
        except (ValueError, OSError, KeyError, RuntimeError, TypeError) as exc:
            error = '本次运行绑定失败 · '+str(exc)
        finally:
            if error:
                if origin is not None and handoff is None:
                    self.world.close()
                with self.activity:
                    self.reason = error
                    self.activity.notify_all()
            status = proc.wait()
            self.world.close()
            with self.activity:
                if status:
                    self.reason = (error or '工程运行或收尾异常')+' · 退出码 '+str(status)+' · '+log.name
                self.activity.notify_all()

    def close(self):
        # Closing the renderer does not authorize killing or deleting an active recording.
        with self.lock:
            self.closed = True
            if self.world:
                # With no desktop, keep a running recording. A frozen one
                # must be interrupted explicitly and must never auto-resume.
                self.world.close()
            monitor = self.monitor
        if monitor and monitor.is_alive():
            print('等待本工作台已派发的工程运行结束并保留归档', flush=True)
            monitor.join()
