"""离线用 S03 的冻结墙和腾讯桌面实际几何类验证回放，不启动仿真。"""
from pathlib import Path
import json
import subprocess
import representative_s03 as s03
from representative_walls import entity, program
from replay_map import ReplayMap


def check_renderer():
    cases = s03.conditions()
    replay = ReplayMap('offline', 'EPSG:3857', (0., 0.))
    packs = {}
    for slot in (1066, 1246, 1426, 1429):
        walls = program(cases[slot])['formal_walls']['walls']
        frame = dict(x=160., y=370., yaw=0., objects=[entity(z) for z in walls])
        packs[slot] = replay.frame(dict(frame=frame, actual_path=[]))['objects']
    script = Path(__file__).with_name('check_mesh.mjs')
    subprocess.run(['node', script], input=json.dumps(packs), text=True, timeout=60, check=True)


if __name__ == '__main__':
    check_renderer()
