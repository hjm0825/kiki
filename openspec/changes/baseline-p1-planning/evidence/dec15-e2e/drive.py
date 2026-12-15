"""独立 TAD 实例，按交付程序的 Control 入口执行固定场景。"""
import json
import os
import shutil
import sqlite3
import subprocess
import time
import sys
from pathlib import Path
from urllib.request import urlopen

from control import Control
from history import _measure, read_run

root = Path.cwd()
state = root / 'runs/tad-sim'
profile = state / 'native-profile'
here = Path(__file__).resolve().parent
app = Path(os.environ['TADSIM'])
service = app / 'service'
coordinator = 'http://127.0.0.1:8302'


def seed():
    library = state/'desktop/userdata'
    index = library/'sys/scenario/simu_scene.sqlite'
    index.parent.mkdir(parents=True)
    example = library/'data/scenario'
    shutil.copytree(root/'tools/tad_sim/desktop/scenes', example/'scene')
    (example/'hadmap').mkdir()
    shutil.copyfile(app/'scenario/hadmap/sim_map_downtown_001.xodr',
                    example/'hadmap/sim_map_downtown_001.xodr')
    with sqlite3.connect(index) as db:
        db.execute('create table scenes(id integer primary key,name text,path text,type text)')
        for i, name in enumerate(('路口转弯', '横车穿行'), start=1):
            db.execute('insert into scenes values(?,?,?,?)',
                       (i, name, str(example/'scene'/(name+'.sim')), 'sim'))


def run(control, scene, baseline):
    body = dict(scene_id=int(scene[0]), record=True, version='P1_Planning',
                control='C1_Control', baseline_id=baseline)
    token = control.prepare(body)['token']
    print('start', scene, token, time.monotonic())
    job = control.sessions[token]
    cmd = ['bash', '-ec', '''
        source /opt/ros/humble/setup.bash
        prefix="$PWD/runs/tad-sim/modules/P1_Planning/install"
        COLCON_CURRENT_PREFIX="$prefix" source "$prefix/local_setup.bash"
        exec /usr/bin/python3 -u "$@"''', 'observer', str(here/'observe.py'),
        str(job.directory), scene]
    observer = subprocess.Popen(cmd)
    paused = False
    try:
        control.start(dict(token=token))
        deadline = time.monotonic() + 360
        next_print = 0
        while not job.completed.wait(.2):
            if time.monotonic() > deadline:
                print('timeout')
                control.stop(dict(token=token))
                break
            latest = control.latest(job)
            frame = (latest.get('packet') or {}).get('frame', {})
            stamp = frame.get('sim_ms', -1)
            if stamp >= next_print:
                print('step', stamp, frame['speed'], frame['control']['reason'])
                next_print = stamp+10000
            if scene.endswith('pause') and not paused and frame.get('speed', 0) > .55:
                control.pause(dict(token=token))
                start = time.monotonic()
                sample = control.latest(job)['packet']['sample_ms']
                time.sleep(2.5)
                end = control.latest(job)['packet']['sample_ms']
                (job.directory/'pause.json').write_text(json.dumps(
                    dict(wall=[start,time.monotonic()], sdk_ms=[sample,end])))
                control.resume(dict(token=token))
                paused = True
        print('done', token, job.phase, job.error, time.monotonic())
        if job.phase == 'complete':
            print(_measure(read_run(control.runs, token)))
            return token
    finally:
        if not job.completed.is_set():
            control.stop(dict(token=token))
        (job.directory/'observer.stop').touch()
        if observer.wait(timeout=10):
            raise RuntimeError('ROS 观测进程失败')


def main():
    # 腾讯旧版 ZMQ 另用文件系统套接字，网络命名空间本身无法隔离它。
    runtime = root.parent/'runtime'
    if (not runtime.is_dir() or runtime.is_symlink() or
            os.environ.get('XDG_RUNTIME_DIR') != str(runtime) or
            (runtime/'tadsim-service.sock').exists()):
        raise RuntimeError('请用 run.sh 创建独立套接字目录')
    seed()
    with open('tx.log', 'wb') as logs:
        child = subprocess.Popen([str(service/'txsim-local-service'), '--root='+str(profile),
            '--endpoint=127.0.0.1:8302', '--logdir='+str(profile/'log')],
            env=dict(os.environ, LD_LIBRARY_PATH=str(service/'simdeps')),
            stdout=logs, stderr=subprocess.STDOUT)
        try:
            for _ in range(80):
                if child.poll() is not None:
                    raise RuntimeError('独立协调器启动失败')
                try:
                    with urlopen(coordinator+'/api/play/poll', timeout=1):
                        break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError('独立协调器未就绪')
            control = Control(root, state, profile/'data/scenario', coordinator)
            ids = {}
            for scene in sys.argv[1:] or ['1','1','2','2','1pause']:
                token = run(control, scene, ids.get(scene[0]))
                if token:
                    ids.setdefault(scene[0], token)
                elif not ids:
                    raise RuntimeError('首轮失败，请检查日志')
        finally:
            child.terminate()
            child.wait(timeout=10)


if __name__ == '__main__':
    main()
