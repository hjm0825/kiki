"""在私有网络、IPC 和进程空间运行本地 TAD Sim 探测。"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import socket
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[3]
STATE = ROOT / 'runs/tad-sim'
APP = ROOT / 'vendor/tadsim-1.0.0/opt/tadsim/resources/app'
URL = 'http://127.0.0.1:8302'
CITY = 'sim_map_downtown_001.xodr'


def fingerprint(path):
    """比较相对路径、类型和内容，跳过易变的时间戳。"""
    digest = hashlib.sha256()
    if not path.exists():
        raise FileNotFoundError(path)
    for part in sorted(path.rglob('*')) if path.is_dir() else [path]:
        digest.update(str(part.relative_to(path)).encode() + b'\0')
        if part.is_symlink():
            digest.update(b'link' + os.readlink(part).encode())
        elif part.is_file():
            file_digest = hashlib.sha256()
            with part.open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    file_digest.update(block)
            digest.update(b'file' + file_digest.digest())
        else:
            digest.update(b'dir')
    return digest.hexdigest()


def protected():
    targets = [STATE / name for name in ('modules', 'native-profile', 'runs', 'scene-snapshots',
                                          'desktop/userdata/data/scenario/scene')]
    targets += [ROOT / 'packages/module-bundles', APP / 'scenario/hadmap' / CITY,
                ROOT / 'tools/tad_sim/desktop/scenes']
    services = {}
    for exe in Path('/proc').glob('[0-9]*/exe'):
        try:
            binary = exe.readlink()
            if binary.name in ('txsim-local-service', 'txSimTraffic', 'txSimService'):
                services[exe.parent.name] = str(binary)
        except OSError:
            continue
    return {'files': {str(path.relative_to(ROOT)): fingerprint(path) for path in targets},
            'services': services}


def stage(out):
    work = out / 'S'
    work.mkdir()
    for name in ('tools', 'adapter', 'maps', 'vehicle', 'vendor/tad-python-sdk-1.0.0',
                 'runs/tad-sim/modules/P1_Planning', 'runs/tad-sim/modules/C1_Control'):
        shutil.copytree(ROOT / name, work / name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    shutil.copyfile(ROOT / 'release.json', work / 'release.json')
    for name in ('venv', 'vendor/tadsim-1.0.0'):
        (work / name).symlink_to(ROOT / name, target_is_directory=True)
    for name in ('runtime', 'home', 'ros', 'tmp'):
        (out / name).mkdir(mode=0o700)
    return work


def seed():
    # 使用发行版的场景文件和独立索引，避免原库中保存的绝对路径。
    userdata = STATE / 'desktop/userdata'
    index = userdata / 'sys/scenario/simu_scene.sqlite'
    index.parent.mkdir(parents=True)
    data = userdata / 'data/scenario'
    shutil.copytree(ROOT / 'tools/tad_sim/desktop/scenes', data / 'scene')
    (data / 'hadmap').mkdir()
    shutil.copyfile(APP / 'scenario/hadmap' / CITY, data / 'hadmap' / CITY)
    with sqlite3.connect(index) as db:
        db.execute('create table scenes(id integer primary key,name text,path text,type text)')
        for i, name in enumerate(('路口转弯', '横车穿行'), 1):
            db.execute('insert into scenes values(?,?,?,?)',
                       (i, name, str(data / 'scene' / (name + '.sim')), 'sim'))


def inside(mode):
    if (ROOT.parent / 'runtime' != Path(os.environ['XDG_RUNTIME_DIR']) or
            ROOT != Path.cwd() or os.getpid() != 1 or (STATE / 'native-profile').exists() or
            socket.if_nameindex() != [(1, 'lo')]):
        raise RuntimeError('拒绝使用现有运行目录或非隔离环境')
    from profile import configure
    from control import Control

    profile = STATE / 'native-profile'
    configure(ROOT, APP, profile)
    config_file = profile / 'sys/local_service.config'
    config = json.loads(config_file.read_bytes())
    traffic = next(item for item in config['configs'] if item['name'] == 'Traffic')
    traffic['binArgs'].append('--tx_log_dir=' + str(profile / 'log'))
    if mode in ('barrier', 'mixed', 'mixed_base'):
        from barrier import register
        register(config)
    if mode in ('traffic', 'script', 'clock', 'static'):
        from world import register
        register(ROOT, config, mode)
    config_file.write_text(json.dumps(config, ensure_ascii=False))
    seed()
    service = APP / 'service'
    if mode == 'clock':
        from timing import configure_weather
        configure_weather(service, config, STATE)
        config_file.write_text(json.dumps(config, ensure_ascii=False))
    with (ROOT.parent / 'coordinator.log').open('wb') as log:
        child = subprocess.Popen([service / 'txsim-local-service', '--root=' + str(profile),
                                  '--endpoint=127.0.0.1:8302', '--logdir=' + str(profile / 'log')],
                                 env=dict(os.environ, LD_LIBRARY_PATH=str(service / 'simdeps')),
                                 stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                if child.poll() is not None:
                    raise RuntimeError('协调器提前停止')
                try:
                    with urlopen(URL + '/api/play/poll', timeout=1) as reply:
                        status = reply.status
                    break
                except OSError:
                    time.sleep(.2)
            else:
                raise RuntimeError('协调器启动超时')
            control = Control(ROOT, STATE, profile / 'data/scenario', URL)
            result = {'poll': status, 'selection': control.selected_pair(),
                      'domain': os.environ['ROS_DOMAIN_ID'], 'interfaces': socket.if_nameindex()}
            if mode == 'smoke':
                token = control.prepare({'scene_id': 2, 'record': False})['token']
                result['prepared'] = control.sessions[token].phase
                control.release({'token': token})
                if any(control.runs.iterdir()) or result['prepared'] != 'ready':
                    raise RuntimeError('无录制准备流程异常')
            elif mode in ('roads','editing'):
                from roads_probe import probe
                result[mode] = probe(control, APP, edited=mode=='editing')
            elif mode in ('paused','temporary'):
                from paused import probe
                result[mode]=probe(control,temporary=mode=='temporary')
            elif mode in ('permits','expired'):
                from version_probe import probe
                result[mode]=probe(control,permits=mode)
            elif mode in ('observation','faults'):
                from version_probe import probe
                result[mode]=probe(control,observation=mode)
            elif mode=='weather_dynamic':
                from weather_probe import dynamic
                result[mode]=dynamic(control)
            elif mode in ('weather','weather_ramp'):
                from weather_probe import probe
                result[mode]=probe(control,mode=='weather_ramp')
            elif mode=='event_clock':
                from version_probe import probe
                result[mode]=probe(control,events=True)
            elif mode=='start_pose':
                from start_probe import probe
                result[mode]=probe(control)
            elif mode == 'permission':
                from permission_probe import probe
                result[mode] = probe(control,APP)
            elif mode == 'yard':
                from yard_probe import probe
                result[mode] = probe(control,APP)
            elif mode == 'map_versions':
                from version_probe import probe
                result[mode] = probe(control)
            elif mode == 'production_world':
                from production_world import probe
                result[mode] = probe(control)
            elif mode == 'tuning':
                from tuning_probe import probe
                subprocess.run(['bash','-ec','source /opt/ros/humble/setup.bash; '
                                'exec venv/bin/python tools/tad_sim/probes/ros_tuning.py'], check=True)
                result['ros_fixture'] = json.loads((ROOT.parent/'ros-tuning.json').read_bytes())
                result[mode] = probe(control)
            elif mode == 'binding':
                from binding_probe import probe
                result[mode] = probe(control)
            elif mode == 'straight':
                from straight import probe
                result['straight'] = probe(control, APP)
            elif mode in ('traffic', 'script', 'static'):
                from world import probe
                result[mode] = probe(control, mode)
            elif mode == 'clock':
                from timing import probe
                result[mode] = probe(control)
            elif mode == 'navigation':
                from timing import navigation
                result[mode] = navigation(control)
            elif mode == 'geometry':
                from geometry_probe import probe
                result[mode] = probe(control, APP)
            elif mode == 'barrier':
                from barrier import probe
                result[mode] = probe(control)
            elif mode in ('mixed', 'mixed_base'):
                from mixed import probe
                result[mode] = probe(control, mode)
        finally:
            child.terminate()
            child.wait(timeout=15)
    result['service_stopped'] = child.poll() is not None
    return result


def run(mode):
    out = Path(tempfile.mkdtemp(prefix='s-probe-', dir='/tmp'))
    print(out, flush=True)
    before = protected()
    (out / 'before.json').write_text(json.dumps(before, ensure_ascii=False))
    work = stage(out)
    if mode=='editing':
        evidence=ROOT.parent/'openspec/changes/adapt-s-for-p1-baseline/evidence/editor'
        for name in ('map.json','simulation.json'):
            shutil.copyfile(evidence/name,out/name)
    env = dict(PATH='/usr/local/bin:/usr/bin:/bin', HOME=str(out / 'home'), LANG='C.UTF-8',
               XDG_RUNTIME_DIR=str(out / 'runtime'), TMPDIR=str(out / 'tmp'),
               ROS_DOMAIN_ID='30', ROS_LOCALHOST_ONLY='1',
               ROS_LOG_DIR=str(out / 'ros'), PYTHONDONTWRITEBYTECODE='1',
               PYTHONPATH=os.pathsep.join(map(str, [work / 'maps', work, work / 'tools/tad_sim'])),
               TADSIM=str(work / APP.relative_to(ROOT)))
    try:
        subprocess.run(['unshare', '--user', '--map-root-user', '--net', '--ipc', '--pid',
                        '--fork', '--kill-child', '--mount-proc', 'bash', '-ec',
                        'ip link set lo up; exec venv/bin/python -u tools/tad_sim/probes/isolated.py --inside "$1"',
                        'probe', mode], check=True, env=env, cwd=work, timeout=420)
    finally:
        after = protected()
        (out / 'after.json').write_text(json.dumps(after, ensure_ascii=False))
        if before != after:
            raise RuntimeError('原服务或受保护数据发生变化，检查 before.json 与 after.json')
    result = json.loads((out / 'result.json').read_text())
    print(json.dumps(dict(result, protected=before, unchanged=True), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['smoke', 'straight', 'traffic', 'script', 'static','observation','faults','weather',
                                         'clock','weather_dynamic','weather_ramp', 'navigation', 'barrier', 'mixed', 'mixed_base', 'geometry', 'binding','tuning',
                                         'roads','editing','production_world','map_versions','yard','permission','start_pose','event_clock','permits','expired','paused','temporary'])
    parser.add_argument('--inside', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.inside:
        (ROOT.parent / 'result.json').write_text(json.dumps(inside(args.mode), ensure_ascii=False))
    else:
        # 两个试验若同时运行，彼此的临时服务也会出现在宿主机进程快照中。
        with Path(__file__).open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            run(args.mode)
