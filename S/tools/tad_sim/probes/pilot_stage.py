"""在全新隔离目录复现 Q28 试跑。退出后用 --check 单独核对原库保护。"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from isolated import protected, ROOT, stage
from pilot import selected

SOURCE=ROOT.parent/'openspec/changes/adapt-s-for-p1-baseline/evidence/conditions/plan.json.gz'


def replay_copy(work,token):
    if not re.fullmatch('[0-9a-f]{32}',token):
        raise ValueError('试跑运行号格式无效')
    src=ROOT/'runs/s-q28-da05gwkj/tad-sim'
    dst=work/'runs/tad-sim'
    run=src/'runs'/token
    m=json.loads((run/'manifest.json').read_bytes())
    if m['request_id']!=token or m['mode']!='pilot' or m['recording']!='locked':
        raise ValueError('只允许本轮已锁定的试跑记录')
    for key in ('maps','sites','scene-snapshots'):
        shutil.copytree(src/key,dst/key,symlinks=True)
    shutil.copytree(run,dst/'runs'/token,symlinks=True)


def create(retest=None,replay=None):
    before=protected()
    if before['services']:
        raise RuntimeError('本机仍有仿真服务')
    selected(SOURCE)
    out=Path(tempfile.mkdtemp(prefix='s-q28-',dir='/tmp'))
    print(out,flush=True)
    (out/'before.json').write_text(json.dumps(before,ensure_ascii=False))
    work=stage(out)
    src=ROOT/'runs/s-q18-tohmrtp7/tad-sim'
    if retest:
        retest=retest.resolve()
        if (retest.parent!=Path('/tmp') or not retest.name.startswith('s-q28-') or
                (retest/'after.json').read_bytes()!=(retest/'before.json').read_bytes()):
            raise RuntimeError('只允许已退出并验明原库的独立试跑副本')
        src=retest/'S/runs/tad-sim'
        for name in ('batches.sqlite','ego-config.sqlite'):
            if (src/(name+'-wal')).exists():
                raise RuntimeError('原始台账未关闭')
            shutil.copy2(src/name,work/'runs/tad-sim'/name)
        shutil.copytree(src/'map-workspace',work/'runs/tad-sim/map-workspace')
        shutil.copy2(retest/'plan.json',out/'original-plan.json')
        shutil.copy2(retest/'progress.jsonl',out/'original-progress.jsonl')
    if replay:
        replay_copy(work,replay)
    else:
        for key in ['maps','runs','scene-snapshots','sites','campaign-evidence']:
            shutil.copytree(src/key,work/'runs/tad-sim'/key,symlinks=True)
        shutil.copy2(SOURCE,work/'runs/tad-sim/pilot-source.gz')
    launcher=(ROOT/'start.sh').read_text()
    line='"$python" tools/tad_sim/control.py'
    if launcher.count(line)!=1:
        raise RuntimeError('启动脚本已变化')
    probe='PYTHONPATH="$root/tools/tad_sim:$PYTHONPATH" "$python" tools/tad_sim/probes/pilot_server.py'
    (work/'start.sh').write_text(launcher if replay else launcher.replace(line,probe))
    (work/'start.sh').chmod(0o755)
    os.chdir(out)
    os.environ.pop('PYTHONPATH',None)
    os.environ.update(HOME=str(out/'home'),XDG_RUNTIME_DIR=str(out/'runtime'),TMPDIR=str(out/'tmp'),
                      ROS_LOG_DIR=str(out/'ros'),ROS_DOMAIN_ID='71',ROS_LOCALHOST_ONLY='1',
                      PYTHONDONTWRITEBYTECODE='1')
    with (out/'desktop.log').open('xb') as log:
        os.dup2(log.fileno(),1)
        os.dup2(log.fileno(),2)
    os.execv('./S/start.sh',['./S/start.sh','--debug-port','8791'])


def check(out):
    before=json.loads((out/'before.json').read_bytes())
    after=protected()
    if before!=after or after['services']:
        raise RuntimeError('原库指纹或运行服务已变化')
    with (out/'after.json').open('x') as f:
        json.dump(after,f,ensure_ascii=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    actions=parser.add_mutually_exclusive_group()
    actions.add_argument('--check',type=Path)
    actions.add_argument('--retest',type=Path)
    actions.add_argument('--replay',metavar='RUN_ID')
    args=parser.parse_args()
    if args.check:
        check(args.check)
    else:
        create(args.retest,args.replay)
