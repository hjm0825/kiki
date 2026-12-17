"""临时路障试验。所有写入限制在本次隔离副本。"""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT.parent
TOPIC = 'S_PROBE_STATIC'
IDENT = 77
ROS_ID = (1 << 30) + IDENT


def private():
    if OUT / 'runtime' != Path(os.environ['XDG_RUNTIME_DIR']) or not (OUT / 'before.json').is_file():
        raise RuntimeError('仅允许在私有试验目录运行')


def register(config):
    private()
    planning = next(m for m in config['configs'] if m['name'] == 'P1_Planning')
    # 仅替换隔离副本的 SDK 入口，原调度器、算法安装目录和运行参数保持不变。
    launcher = ROOT / 'tools/tad_sim/run_module.sh'
    entry = launcher.with_name('probe_module.sh')
    script = launcher.read_text()
    assert script.count('module=module.py') == 1
    entry.write_text(script.replace('module=module.py', 'module=probes/barrier_ego.py'))
    planning['binArgs'][0] = str(entry)
    command = ('export LD_LIBRARY_PATH="$TADSIM/service/simdeps"; '
               'export PYTHONPATH="$1/vendor/tad-python-sdk-1.0.0:$1"; '
               'exec "$1/venv/bin/python" -u "$1/tools/tad_sim/probes/barrier.py" "${@:2}"')
    config['configs'].append(dict(planning, name='ProbeBarrier', category=1,
                                  binArgs=['-ec', command, 'probe', str(ROOT)]))
    config['scheme']['schemes'][-1]['modules'].append(dict(name='ProbeBarrier', priority=50))


class Hold:
    def __init__(self):
        self.started = False
        self.low = None
        self.previous = None

    def update(self, ms, x, speed):
        if not math.isfinite(speed) or not math.isfinite(x) or (
                self.previous is not None and ms != self.previous + 50):
            raise ValueError('试验主车帧不连续或无效')
        self.previous = ms
        self.started |= abs(speed) > .05
        if not self.started or not 23 <= x < 49 or abs(speed) > .05:
            self.low = None
        elif self.low is None:
            self.low = ms
        return self.low is not None and ms - self.low >= 6000


class Owner:
    def on_init(self, helper):
        helper.publish(TOPIC)

    def on_reset(self, helper):
        self.hold = Hold()
        self.live = {}
        self.cfg = json.loads((OUT / 'barrier.json').read_bytes())
        self.removed = False
        self.log = (OUT / 'owner.jsonl').open('x')

    def on_step(self, helper):
        ms = round(helper.timestamp())
        event = None
        if 'actions' in self.cfg:
            from mixed import act
            event = act(self.cfg['actions'], ms, self.live)
        elif ms == self.cfg['add_ms']:
            self.live[IDENT] = self.cfg['object']
            event = 'add'
        if 'actions' not in self.cfg and ms and not self.removed:
            # 上一步已落盘的主车真值，不读取当前步正在写的值。
            prev = json.loads((OUT / 'ego' / str(ms - 50)).read_bytes())
            if prev['ms'] != ms - 50 or prev['collision']:
                raise RuntimeError('主车状态无效或碰撞，停止试验')
            if self.hold.update(prev['ms'], prev['x'], prev['speed']):
                del self.live[IDENT]
                event = 'remove'
                self.removed = True
        packet = dict(token=self.cfg['token'], ms=ms, event=event,
                      low_ms=self.hold.low, entities=list(self.live.values()))
        payload = json.dumps(packet)
        print(payload, file=self.log, flush=True)
        helper.publish_message(TOPIC, payload.encode())

    def on_stop(self, helper):
        self.log.close()


def probe(control):
    from native_scene import native_pose
    from straight import install
    from timing import archived
    private()
    install(control)
    (OUT / 'ego').mkdir()
    token = control.prepare({'scene_id': 3, 'record': True})['token']
    job = control.sessions[token]
    lon, lat, heading = native_pose(control.city, 50., 1.5, 0.)
    obj = dict(id=IDENT, x=lon, y=lat, heading=heading, length=2., width=6., height=1., type=-1)
    cfg = dict(token=token, object=obj, add_ms=1000)
    (OUT / 'barrier.json').write_text(json.dumps(cfg))
    job.manifest['snapshot'].update(map_name='试验直道', probe_only=cfg)
    Path(job.path).with_suffix('.t100.json').write_text(json.dumps(job.manifest, ensure_ascii=False))
    command = ['bash', '-ec', """
        source /opt/ros/humble/setup.bash
        prefix="$PWD/runs/tad-sim/modules/P1_Planning/install"
        COLCON_CURRENT_PREFIX="$prefix" source "$prefix/local_setup.bash"
        exec /usr/bin/python3 -B tools/tad_sim/probes/barrier_observer.py
    """]
    with (OUT / 'observer.log').open('wb') as log:
        proc = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        try:
            control.start(dict(token=token))
            deadline = time.monotonic() + 260
            while not job.completed.wait(.2):
                sample = (control.latest(job).get('packet') or {}).get('sample_ms', -1)
                if sample >= 75000 or time.monotonic() > deadline or proc.poll() is not None:
                    break
                file = OUT / 'ego' / str(int(sample))
                if file.exists() and json.loads(file.read_bytes())['x'] > 56:
                    break
        finally:
            try:
                control.stop(dict(token=token))
            finally:
                (OUT / 'observer.stop').touch()
                if proc.wait(timeout=8):
                    raise RuntimeError('ROS 观察进程失败')
    if job.error:
        raise RuntimeError(job.error)
    frames = archived(control.runs / token)
    return dict(run_id=token, steps=len(frames), end=max(frames), end_x=frames[max(frames)]['x'],
                events=[(r['ms'], r['event']) for r in map(json.loads, (OUT / 'owner.jsonl').read_text().splitlines())
                        if r['event']])


if __name__ == '__main__':
    from txsim_module import SimModuleService
    private()
    parser = argparse.ArgumentParser()
    parser.add_argument('--ip_addr_port', default='')
    args = parser.parse_args()
    SimModuleService().serve('ProbeBarrier', Owner(), args.ip_addr_port)
