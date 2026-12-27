"""Q26.8 隔离核实成功和障碍停车的计数优先级，不推断实际等待原因。"""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from formal import PLAN,approved,digest,require
from formal_scene import VALUES
from probes.isolated import ROOT
from release_store import digest_file

BASE = ROOT/'runs/tad-sim/modules/P1_Planning/source/src/move_base'
MOVE = BASE/'src/move_base.cpp'
HEADER = BASE/'include/move_base/move_base.h'


def verify(lines):
    records = []
    for text in lines:
        mode,n,count,elapsed,replan,why = text.split()
        records.append(dict(mode=int(mode),step=int(n),count=int(count),elapsed=int(elapsed),
                            replan=int(replan),reason=why))
    require(len(records)==24,'分支数或额外重规划')
    for m in range(4):
        group = [r for r in records if r['mode']==m]
        require([(r['step'],r['count'],r['elapsed'],r['replan']) for r in group]==[
            (1,0,0,0),(100,99,10,0),(101,100,10,0),(50000,49999,5000,0),(50001,-1,-1,1),(0,-1,-1,0)],
            '显示计数和重规划阈值')
        require([r['reason'] for r in group]==['obstacle_stop']*5+[['-','pause1','traffic_wait','pause1'][m]],
                '暂停、Traffic 与障碍停车优先级')
    return records


def invoke(values):
    for f in (MOVE,HEADER):
        require(f.read_bytes()==(ROOT.parent/'算法/P1/src/move_base'/f.relative_to(BASE)).read_bytes(),'随包源码变化')
    source = MOVE.read_text()
    header = HEADER.read_text()
    start = 'if (ctx.compute_velocity_command && ctx.setlimitok) {'
    end = '} else if (ctx.error_code == ErrorCode::ERROR_PATH_OR_LOCALIZATION)'
    require(source.count(start)==source.count(end)==1 and 'std::atomic<int> wait_count_{-1}' in header,
            '计数逻辑结构变化')
    i = header.index('enum class ErrorCode : int')
    with TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d/'error.inc').write_text(header[i:header.index('};',i)+2])
        (d/'branch.inc').write_text(source[source.index(start):source.index(end)]+'\n}\n}\n')
        exe = d/'wait'
        subprocess.run(['g++','-std=c++17','-I',d,Path(__file__).with_name('formal_wait_branch.cpp'),
                        '-o',exe],timeout=60,check=True)
        data = ' '.join(str(values['move_base/'+k]) for k in ('obs_time','pause_check_stop_speed'))
        out = subprocess.run([exe],input=data,text=True,timeout=15,capture_output=True,check=True)
    return verify(out.stdout.splitlines())


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows,_,cfg,_ = approved(closed/'S/runs/tad-sim')
    values = cfg['modules']['planning']['values']
    require(digest(values)==VALUES['planning'] and values['move_base/obs_time']==5000.,'实载门限变化')
    records = [dict(cid=digest(r),positions=[3*i+j for j in (1,2,3)],wait_reason=r['params']['wait_reason'])
               for i,r in enumerate(rows) if r['clause']=='Q26.8']
    require(len(records)==4,'等待对照范围')
    return dict(plan=PLAN,records=records,formal_executed=0,source=closed.name,parameters=digest(values),
        source_digest=digest_file(MOVE),header=digest_file(HEADER),counter=invoke(values),
        scope='模拟每次进入分支时的输入。未让时钟推进、未触发真实重规划或注入排队停因。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
