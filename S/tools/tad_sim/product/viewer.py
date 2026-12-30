"""Launch the installed TAD Sim desktop in an isolated process, network and user profile."""

import argparse
import fcntl
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading

from desktop.launch import install_ego_catalog
from P2.tools.viewer import BrowseHandler, ReadServer, child, display
from P2.adapters.simulation.runner import APP, URL, coordinator
from P2.adapters.simulation.scenarios import PROJECT, S

from .contract import ensure
from .service import Product, catalog_for
from .live_timing import LiveHandler, LiveTiming


def open_window(args):
    work = args.inside.resolve()
    ensure(os.getpid() == 1 and os.geteuid() != 0 and work == Path.home().parent and
           work.name.startswith('p2-workbench-') and work.stat().st_uid == os.geteuid()
           and work.stat().st_mode & 0o077 == 0, '需要独立且私有的桌面目录')
    source = args.source.resolve(strict=True) if args.source else None
    if args.interactive:
        from .live import Build, LiveCatalog
        build = Build.resolve(args.build, args.development_control)
        catalog, historical = LiveCatalog(work, build, preflight=args.verify=='preflight'), False
        profile_context = catalog.editor_profile()
    else:
        catalog, historical = catalog_for(source)
        if args.build:
            from .live import Build
            catalog.editor_build = Build.resolve(args.build, args.development_control)
        if args.diagnose:
            from .diagnose import diagnose
            catalog = diagnose(catalog)
        profile_context = coordinator(work)
        if not historical and not args.diagnose:
            from .archive import closed
            catalog=closed(catalog)
        for _ in catalog.rows():
            pass
    if source:
        for p in (source/'sites').glob('*'):
            if p.is_dir() and not p.is_symlink() and re.fullmatch('[0-9a-f]{64}', p.name):
                shutil.copytree(p, work/'sites'/p.name)
    handler = LiveHandler if args.interactive else BrowseHandler
    with display(work, args.xvfb), profile_context, ReadServer(('127.0.0.1', 8786), handler) as server:
        if args.interactive:
            server.live_timing = LiveTiming()
        profile = work/'native-profile'
        adapter = Product
        if args.verify in ('dual-modules','release-modules','reloaded-modules'):
            from .dual_scene import DualEditor
            adapter = DualEditor
        service = adapter(S, work, profile/'data/scenario', URL)
        service.configure(catalog, historical, args.interactive)
        if source is not None or args.verify not in (None,'reloaded-modules'):
            service.reload_requests = None
        server.control = service
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            user = work/'desktop/userdata'
            for owner in ('sys', 'data'):
                shutil.copytree(profile/owner/'scenario/Catalogs', user/owner/'scenario/Catalogs')
            install_ego_catalog(user, profile)
            command = [S/'venv/bin/python', '-B', '-u', '-m', 'product.launch', '--profile', profile]
            if historical:
                command.append('--historical')
            if args.verify:
                command.extend(['--debug-port', '8791'])
            with child(command, work/'desktop.log') as process:
                if args.verify:
                    from .verify import verify
                    verify(work, service, process, args.verify, args.exercise_slot, args.index_slot)
                else:
                    raise SystemExit(process.wait())
        finally:
            server.shutdown()
            if args.interactive:
                try:
                    catalog.close()
                finally:
                    server.live_timing.save(work)


def main():
    parser = argparse.ArgumentParser(description='S 原生桌面 · P2.0.0。独立编辑副本与实录只读复核，默认禁止运行操作。')
    parser.add_argument('source', nargs='?', type=Path, help='本机 S/runs/p2-product-… 批次。MVP 仅供历史回看。')
    parser.add_argument('--interactive', action='store_true', help='仅为已接入的 P2 仿真适配器开放经校验的操作')
    parser.add_argument('--diagnose', action='store_true', help='只读复算已结束的 P2 工程录制，不写入批次或计入验收')
    parser.add_argument('--build', type=Path, help='P2.0.0 独立仿真构建目录，绝对路径')
    parser.add_argument('--development-control', type=Path, help='独立仿真控制接口，绝对路径')
    parser.add_argument('--verify', choices=['smoke','all','editor','author','modules','dual-modules','layout','incidents','receipts','layers','tracks','evidence','gaps','index','comparison','lp-report','module-evidence','runtime','perception','motion','speed','follow','sequence','queue','obstruction','restart','live','preflight','drive','world','operator','pedestrian','moving-world','destination','release-modules','reloaded-modules','edited-controller'],
                        help='独立屏幕核验。reloaded-modules 将独立启动原包并读取 ROS 参数，不发车。仅显式 drive、world、operator、pedestrian、moving-world、destination 和 edited-controller 模式会派发工程任务')
    parser.add_argument('--index-slot', type=int, action='append', help='仅用于 index、comparison、lp-report 和 module-evidence。可重复指定原始位置，comparison 首个位置须有真实同窗')
    parser.add_argument('--exercise-slot', type=int, help='仅用于单个本机交互工程验证，须明确一个来源位置')
    parser.add_argument('--xvfb', type=Path, help='用于 --verify 的本机 Xvfb 可执行文件')
    parser.add_argument('--output', type=Path, default=S/'runs', help='已有的工作目录，每次新建私有子目录')
    parser.add_argument('--inside', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    ensure((args.verify in ('index','comparison','lp-report','module-evidence'))==bool(args.index_slot),
           'index、comparison、lp-report 和 module-evidence 须指定 --index-slot，其他模式不使用此选项')
    if args.index_slot:
        ensure(args.source and not args.interactive and not args.diagnose and
               len(set(args.index_slot))==len(args.index_slot) and all(1<=i<=4026 for i in args.index_slot),
               '索引点验必须指定唯一位置和已结束的真实批次')
    if args.verify in ('comparison','lp-report'):
        ensure(re.fullmatch('p2-product-batch-[a-z0-9_]+', args.source.resolve(strict=True).name),
               '同窗与局部规划点验仅支持正式批次')
    if args.verify in ('runtime','perception','motion','speed','follow','sequence','queue','obstruction','restart'):
        ensure(args.source and args.diagnose and not args.interactive,
               '运行组合、感知、运动曲线、速度暂停、跟车、故障占道和前车起步点验只读取已结束的工程录制，须指定 --diagnose')
    if args.verify == 'gaps':
        ensure(args.source and not args.interactive and not args.diagnose,'缺口点验仅支持已结束的真实批次')
    if args.verify in ('incidents','receipts','layers','tracks','evidence'):
        ensure(args.source and not args.interactive and (args.verify not in ('incidents','evidence') or args.diagnose),
               '故障和操作回执核对须指定已归档的工程录制。故障复算请另加 --diagnose')
    if args.diagnose:
        from .diagnose import available
        ensure(not args.interactive and args.source and available(args.source.resolve(strict=True)),
               '工程复算只接受本项目现有的 P2 工程录制目录')
    ensure(bool(args.xvfb) == bool(args.verify), '自动核验仅使用 --xvfb 指定的独立虚拟屏幕')
    ensure((args.verify in ('drive','world','operator','pedestrian','moving-world','destination','edited-controller')) == (args.exercise_slot is not None) and
           (args.exercise_slot is None or 1 <= args.exercise_slot <= 4026), '交互测试必须明确唯一原始位置')
    if args.verify=='edited-controller':
        ensure(args.exercise_slot == 1, '编辑器实装点验只支持独立的工程位置 1')
    if args.verify=='destination':
        ensure(args.exercise_slot in (1,4,271),'工程选点核验请用直道位置 1、4 或 271')
    if args.verify=='operator':
        from .operator_exercise import DRILLS
        ensure(args.exercise_slot in DRILLS,'人工处置演练仅支持 3733、3734、3919、3925 和 3976')
    if args.interactive:
        from .live import Build
        ensure(not args.source and args.verify in (None, 'preflight', 'drive', 'world','operator','pedestrian','moving-world','destination','edited-controller'),
               '操作入口只能创建独立工程批次，不能选择既有录制或正式验收批次')
        Build.resolve(args.build, args.development_control)
    elif args.verify in ('release-modules','reloaded-modules') or args.build or args.development_control:
        from .engineering_release import RECORD
        from .live import Build
        ensure(args.verify in (None,'release-modules','reloaded-modules') and not args.source and not args.diagnose,
               '只读工作台只接受独立的模块编辑或工程包点验')
        editor_build = Build.resolve(args.build, args.development_control)
        ensure((editor_build.folder/RECORD).is_file(), '需要已核实的独立工程包构建')
    else:
        ensure(not (args.build or args.development_control) and args.verify not in ('preflight','drive','world','operator','pedestrian','moving-world','destination','edited-controller'),
               '检查或派发工程任务需要明确指定 --interactive 及两个工程构建目录')
    ensure(args.verify not in ('author','editor','modules','dual-modules') or not args.source, '编辑器核验不能传入历史目录')
    if args.inside:
        open_window(args)
        return
    source = args.source.resolve(strict=True) if args.source else None
    if source:
        ensure(source.parent == S/'runs' and source.is_dir() and
               re.fullmatch('p2-(mvp|probe|product)-[a-zA-Z0-9_-]+', source.name), '请选择 S/runs 下独立合规的录制批次')
    output = args.output.resolve(strict=True)
    ensure(output.is_dir() and (not source or not output.is_relative_to(source)), '输出目录必须独立于录制批次')
    lock_path = S/'runs/.p2-performance.lock'
    with lock_path.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('正在进行独占性能采集，暂不能启动桌面')
        work = Path(tempfile.mkdtemp(prefix='p2-workbench-', dir=output))
        print('WORKBENCH', work, flush=True)
        for name in ('home', 'tmp', 'ros', 'runtime'):
            (work/name).mkdir(mode=0o700)
        env = dict(PATH='/usr/local/bin:/usr/bin:/bin', HOME=str(work/'home'), LANG='C.UTF-8',
                   TMPDIR=str(work/'tmp'), ROS_LOG_DIR=str(work/'ros'), XDG_RUNTIME_DIR=str(work/'runtime'),
                   TADSIM=str(APP), PYTHONDONTWRITEBYTECODE='1', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1',
                   PYTHONPATH=os.pathsep.join(map(str, [PROJECT, S/'maps', S, S/'tools/tad_sim'])))
        if not args.xvfb:
            env.update(DISPLAY=os.environ.get('DISPLAY', ''),
                       XAUTHORITY=os.environ.get('XAUTHORITY', str(Path.home()/'.Xauthority')))
        cmd = ['unshare', '--user', '--map-current-user', '--keep-caps', '--net', '--ipc', '--pid',
               '--fork', '--kill-child', '--mount-proc', 'bash', '-ec', 'ip link set lo up; exec "$@"',
               'product', str(S/'venv/bin/python'), '-B', '-u', '-m', 'product.viewer',
               '--inside', str(work)]
        if source:
            cmd.append(str(source))
        if args.diagnose:
            cmd.append('--diagnose')
        if args.verify:
            cmd.extend(['--verify', args.verify, '--xvfb', str(args.xvfb.resolve(strict=True))])
        if args.interactive:
            cmd.append('--interactive')
        if args.build:
            cmd.extend(['--build',str(args.build),
                        '--development-control',str(args.development_control)])
        for position in args.index_slot or ():
            cmd.extend(['--index-slot',str(position)])
        if args.exercise_slot is not None:
            cmd.extend(['--exercise-slot', str(args.exercise_slot)])
        raise SystemExit(subprocess.call(cmd, env=env, cwd=PROJECT))


if __name__ == '__main__':
    main()
