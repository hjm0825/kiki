"""Inert planning package for the desktop comparison test, never for navigation."""
import json
from pathlib import Path
import shutil
import tempfile

from module_package import pack
from module_parameters import GP_RULES


def build(window):
    if window.parent != Path('/tmp') or not window.name.startswith('s-window-'):
        raise ValueError('仅限独立桌面测试副本')
    root = window/'S'
    installed = root/'runs/tad-sim/modules/P1_Planning/install/share'
    if not installed.is_dir() or installed.resolve() != installed:
        raise ValueError('需要隔离模块副本')
    with tempfile.TemporaryDirectory(dir=window) as tmp:
        source = Path(tmp)/'source'
        prefix = Path(tmp)/'install'
        source.mkdir()
        share = prefix/'share/p31_planning'
        (share/'launch').mkdir(parents=True)
        (share/'launch/planning.launch.py').write_text("raise RuntimeError('仅供界面测试')\n")
        (share/'package.xml').write_text('<package><name>p31_planning</name><version>3.1.0</version></package>')
        (share/'config').mkdir()
        (share/'config/planning.yaml').write_text('d_line: 3.5\n')
        meta = dict(name='P31_Planning', kind='planning', interface='t100-ros-v1',
                    algorithm_version='P3.1.0', launch_file='planning.launch.py',
                    launch_package='p31_planning', description='不可运行的桌面对照样本',
                    plugins=['仅供界面验证'], parameters={
                        'route_planner_node/route_planner.d_line': dict(value=3.5, rule=GP_RULES['route_planner.d_line'])})
        for target in (source, share):
            (target/'release.json').write_text(json.dumps(meta))
        for item in installed.glob('*/*/*'):
            if item.suffix in ('.msg', '.srv', '.action'):
                dest = prefix/'share'/item.relative_to(installed)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(item, dest)
        (prefix/'local_setup.bash').touch()
        for cmd in ('route_map_server/route_map_server', 'route_planner/route_planner_node',
                    'move_base/move_base', 'local_path_planner/local_path_planner',
                    'local_decision/local_decision_node'):
            dst = prefix/'lib'/cmd
            dst.parent.mkdir(parents=True)
            dst.touch(mode=0o755)
        return pack(source, prefix, root/'packages/module-bundles')


if __name__ == '__main__':
    print(build(Path.cwd().resolve()))
