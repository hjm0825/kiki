"""Exercise the existing S report with a real, dispatched but unrecorded or unstarted probe.

Run only in the isolated desktop namespace. Substitute the mouse-check callback,
never the desktop, catalog, HTTP responses, source directory or stored samples.
"""
import argparse
import fcntl
import subprocess
import tempfile
import json
import os
from pathlib import Path
from unittest.mock import patch

from P2.tests import native_review
from P2.tests.native_review import Window, q
from P2.tools.catalog import require
from P2.tools import viewer


def unavailable(work, catalog, process, mode):
    rows = list(catalog.rows())
    require(mode == 'all' and len(rows) == 1, '仅核对单个缺失位置')
    item, listing = rows[0]
    require(not listing and item['complete'] is False, '本检查只接受无完整录制的原记录')
    require(item['verdict'] == ('无完整录制' if item.get('run_id') else '未执行'),
            '须区分未执行与已派发无完整录制')
    require(item.get('reason'), '缺少原因')
    w = Window(work, process)
    try:
        w.wait("document.querySelector('#app')?.__vue_app__ && !!document.querySelector('#shortcut-play')")
        if not w.js('!!'+q('#t100-project-recordings')):
            w.click(q('#shortcut-play'))
        w.wait(q('#t100-project-recordings')+"?.textContent.includes('暂无录制')")
        w.click(q('#t100-p2-report'))
        w.wait('!!'+q('#t100-p2-dialog tbody tr'))
        w.click(q('#t100-p2-dialog tbody tr td:nth-child(3) details summary'))
        actual = w.js("""(()=>{
          const d=document.querySelector('#t100-p2-dialog'), rows=d.querySelectorAll('tbody tr')
          const r=rows[0], action=r.cells[3].querySelector('button')
          return {count:rows.length,summary:d.querySelector('nav span').textContent,
            label:r.cells[0].textContent,verdict:r.cells[1].textContent,
            reason:r.cells[2].title,run:action.dataset.p2Run||null,button:action.textContent,
            displayed:r.cells[2].firstChild.textContent,details:r.cells[2].querySelector('details').open,
            raw:JSON.parse(r.cells[2].querySelector('pre').textContent),
            disabled:action.disabled,record:r.querySelector('[data-recording]').dataset.recording,
            enabled:d.querySelectorAll('tbody button:not(:disabled)').length,
            playlist:document.querySelectorAll('#t100-project-recordings button[data-run-id]').length,
            player:!!document.querySelector('#t100-history')}
        })()""")
        require(actual['count'] == 1 and actual['summary'] == '共 1 条 · 可回放 0 条 · 无可用回放 1 条',
                '报告计数有误')
        require(item['case_id'] in actual['label'] and item['verdict'] in actual['verdict']
                and item['reason'] == actual['reason'] and item.get('run_id') == actual['run'],
                '原因或运行号与原件不符')
        require(actual['displayed'] == item['reason'] and actual['details'] and
                actual['raw']['complete'] is False and actual['raw']['run_id'] == item.get('run_id') and
                actual['raw'].get('recording_error') == item.get('recording_error') and
                actual['raw'].get('dispatch_error') == item.get('dispatch_error'),
                '不可播原因或折叠的原始报错与目录不符')
        require('Errno' not in actual['displayed'] and '/home/' not in actual['displayed'],
                '原始文件错误不能代替用户可读的原因')
        if item.get('dispatch_error'):
            lines = (catalog.state/'progress.log').read_text().splitlines()
            require(lines[-1] == actual['raw']['dispatch_error'], '显示的调度原因与原始日志不符')
        require(actual['record'] == 'missing' and actual['button'] == '不可回放' and actual['disabled']
                and actual['enabled'] == actual['playlist'] == 0 and not actual['player'],
                '出现不应存在的回放、定位或播放器')
        w.screenshot('unavailable')
        actual['source'] = catalog.state.name
        with (work/'unavailable.json').open('x') as f:
            json.dump(actual, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write('\n')
        print('UNAVAILABLE', work, actual['verdict'], actual['run'], flush=True)
    except BaseException:
        w.screenshot('unavailable-failed')
        raise
    finally:
        w.sock.close()


def launch(source, xvfb):
    """The same read-only viewer and namespace as S/p2-review.sh, with negative assertions."""
    from P2.tools.viewer import APP, PROJECT, S, display
    source = source.resolve(strict=True)
    require(source.parent == S/'runs' and source.name.startswith('p2-probe-'),
            '仅核对 S/runs 下的未执行或未录制探针')
    with (S/'runs/.p2-performance.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        work = Path(tempfile.mkdtemp(prefix='p2-review-', dir=S/'runs'))
        for name in ('home','tmp','ros','runtime'):
            (work/name).mkdir(mode=0o700)
        print('REVIEW', source.name, work, flush=True)
        with display(work, xvfb.resolve(strict=True)):
            env = dict(PATH='/usr/local/bin:/usr/bin:/bin', HOME=str(work/'home'), LANG='C.UTF-8',
                       TMPDIR=str(work/'tmp'), ROS_LOG_DIR=str(work/'ros'), XDG_RUNTIME_DIR=str(work/'runtime'),
                       TADSIM=str(APP), DISPLAY=os.environ['DISPLAY'], XAUTHORITY=os.environ['XAUTHORITY'],
                       PYTHONDONTWRITEBYTECODE='1', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1',
                       PYTHONPATH=os.pathsep.join(map(str, [PROJECT, S/'maps', S, S/'tools/tad_sim'])))
            cmd = ['unshare','--user','--map-current-user','--keep-caps','--net','--ipc','--pid','--fork',
                   '--kill-child','--mount-proc','bash','-ec','ip link set lo up; exec "$@"','review',
                   str(S/'venv/bin/python'),'-B','-u','-m','P2.tests.unavailable_review',
                   str(source),'--inside',str(work)]
            subprocess.run(cmd, cwd=PROJECT, env=env, check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--inside', type=Path)
    mode.add_argument('--xvfb', type=Path)
    args = parser.parse_args()
    if args.xvfb:
        launch(args.source, args.xvfb)
        raise SystemExit(0)
    args.verify, args.xvfb = 'all', None
    require(os.getpid()==1 and os.geteuid()!=0 and args.source.name.startswith('p2-probe-'),
            '需要独立只读的工程探针桌面')
    with patch.object(native_review, 'verify', unavailable):
        viewer.review(args)
