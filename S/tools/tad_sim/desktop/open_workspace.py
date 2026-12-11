"""Open the T100 simulator or bring this project's existing window forward."""

from pathlib import Path
import os
import subprocess

# The bundled Electron exposes an X11 window, including under XWayland.
if os.environ.get('DISPLAY'):
    os.environ.setdefault('GDK_BACKEND', 'x11')

import gi

gi.require_version('Wnck', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkX11', '3.0')
from gi.repository import Gdk, GdkX11, Wnck


ROOT = Path(__file__).resolve().parents[3]


def activate_window():
    screen = Wnck.Screen.get_default()
    root_window = Gdk.get_default_root_window()
    if screen is None or not isinstance(root_window, GdkX11.X11Window):
        return False
    executable = ROOT / 'runs/tad-sim/desktop/application/tadsim'
    screen.force_update()
    for window in reversed(screen.get_windows_stacked()):
        if window.is_skip_tasklist():
            continue
        try:
            if Path(f'/proc/{window.get_pid()}/exe').readlink() != executable:
                continue
        except OSError:
            continue
        timestamp = GdkX11.x11_get_server_time(root_window)
        workspace = window.get_workspace()
        if workspace:
            workspace.activate(timestamp)
        if window.is_minimized():
            window.unminimize(timestamp)
        window.activate(timestamp)
        Gdk.flush()
        return True
    return False


if __name__ == '__main__' and not activate_window():
    log_dir = ROOT / 'runs/tad-sim'
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / 'desktop-launch.log'
    with log.open('a') as output:
        result = subprocess.run([ROOT / 'start.sh'], cwd=ROOT,
                                stdout=output, stderr=subprocess.STDOUT)
    if result.returncode and not activate_window():
        subprocess.run(['zenity', '--error', '--title=TAD SIM',
                        '--text=启动未完成，请查看日志：' + str(log)], check=False)
