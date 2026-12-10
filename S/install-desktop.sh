#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
desktop=$(xdg-user-dir DESKTOP)
python3 - "$root" "$desktop" <<'PY'
from pathlib import Path
import os
import tempfile
import sys
root, desktop = map(Path, sys.argv[1:])
entry = root/'tools/tad_sim/desktop/open_workspace.py'
icon = root/'vendor/tadsim-1.0.0/usr/share/icons/hicolor/256x256/apps/tadsim.png'
if not entry.is_file() or not icon.is_file():
    raise SystemExit('桌面入口或 TAD Sim 图标缺失，请先运行 S/setup.sh')
def argument(path):
    escaped = str(path).replace('\\', '\\\\').replace('"','\\"').replace('$','\\$').replace(chr(96),'\\'+chr(96)).replace('%','%%')
    return '"' + escaped + '"'
text = '\n'.join(('[Desktop Entry]', 'Version=1.0', 'Type=Application', 'Name=T100 仿真',
    'Comment=打开城区场景编辑、导航录制和闭环对比',
    'Exec=/usr/bin/systemd-run --user --quiet --collect /usr/bin/python3 '+argument(entry),
    'Path='+str(root), 'Icon='+str(icon), 'Terminal=false', 'StartupNotify=true',
    'StartupWMClass=tadsim', 'Categories=Development;', ''))
desktop.mkdir(parents=True, exist_ok=True)
target = desktop/'T100 仿真.desktop'
with tempfile.NamedTemporaryFile(mode='w', dir=desktop, delete=False) as tmp:
    tmp.write(text)
    os.chmod(tmp.name, 0o755)
os.replace(tmp.name, target)
print(target)
PY
gio set "$desktop/T100 仿真.desktop" metadata::trusted true
