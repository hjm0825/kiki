"""Q27.4、.5 缓存过期边界。只调用随包 LD 输入和算法，不启动 ROS。"""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from formal import approved,digest,PLAN,require
from formal_scene import VALUES
from probes.isolated import ROOT
from release_store import digest_file


def invoke(durations):
    src = ROOT/'runs/tad-sim/modules/P1_Planning/source/src/local_decision'
    repo = ROOT.parent/'算法/P1/src/local_decision'
    adapter = src/'src/dynamic_decision_ros_adapter.cpp'
    units = [src/'src'/name for name in ('dynamic_decision.cpp','dynamic_decision_interface.cpp')]
    files = [adapter,*units,*sorted((src/'include/local_decision').glob('*.hpp'))]
    require(all(f.read_bytes()==(repo/f.relative_to(src)).read_bytes() for f in files),'随包 LD 与本地源码差异')
    s = adapter.read_text()
    start = s.index('bool InputFresh(')
    body = s[start:s.index('\n}',start)+2]
    require(s.count('bool InputFresh(')==1 and 'InputFresh(raw.perception_received, perception_received_at_, now,' in s,
            '感知时间判定来源')
    ros = Path('/opt/ros/humble')
    main = Path(__file__).with_name('formal_ld_stream.cpp')
    with TemporaryDirectory() as folder:
        exe = Path(folder)/'probe'
        (exe.parent/'input_fresh.inc').write_text(body)
        args = ['g++','-std=c++17','-O0','-I',folder,'-I',src/'include']
        args.extend('-I'+str(d) for d in sorted((ros/'include').iterdir()) if d.is_dir())
        env = dict(os.environ,LD_LIBRARY_PATH=str(ros/'lib'))
        subprocess.run([*args,main,*units,'-L',ros/'lib','-lrclcpp','-o',exe],check=True,timeout=120,env=env)
        output = subprocess.run([exe],input=''.join(f'{d}\n' for d in durations),text=True,stdout=subprocess.PIPE,
                                check=True,timeout=20,env=env).stdout.splitlines()
    return output,{str(f.relative_to(src)):digest_file(f) for f in files}


def inspect(duration,lines):
    require(len(lines)==131,'缺帧')
    changes = []
    stale = 0
    for i,line in enumerate(lines):
        t = i*50
        gap = t>=500 and (duration<0 or t<500+duration)
        age = t-450 if gap else 0
        occupied = t<500 or gap
        valid = age<=500
        state = ('static_obstacle_stop' if occupied else 'no_target') if valid else 'perception_stale'
        expected = [duration,t,age,int(occupied),int(valid),int(valid),state]
        require(line.split()==list(map(str,expected)),f'LD 时序 {expected} 实得 {line}')
        if not changes or changes[-1]['state']!=state:
            changes.append(dict(ms=t,state=state))
        stale += int(not valid)
    return dict(duration_ms=None if duration<0 else duration,changes=changes,stale_frames=stale,
                frames=len(lines),trace_digest=digest(lines))


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows,_,config,_ = approved(closed/'S/runs/tad-sim')
    values = config['modules']['planning']['values']
    prefix = 'local_decision_node/dynamic_decision.'
    require(digest(values)==VALUES['planning'] and values[prefix+'enabled'] is True
            and values[prefix+'input_timeout.perception']==.5,'LD 开关与门限')
    cases = {}
    for i,r in enumerate(rows):
        p = r['params']
        if (r['clause']=='Q27.4' and p['fault']=='感知缺帧') or (r['clause']=='Q27.5' and p['stream']=='感知'):
            ms = -1 if p.get('until_manual') else round(p['duration_s']*1000)
            require(ms not in cases,'重复时长')
            cases[ms] = dict(cid=digest(r),positions=[3*i+j for j in (1,2,3)])
    require(set(cases)=={100,500,1000,2000,5000,-1},'断流范围')
    output,files = invoke([0,*cases])
    require(len(output)==131*7,'LD 输出长度')
    return dict(plan=PLAN,source=closed.name,files=files,formal_executed=0,
                control=inspect(0,output[:131]),
                records=[dict(**v,**inspect(ms,output[i*131:(i+1)*131])) for i,(ms,v) in enumerate(cases.items(),1)],
                scope='LD 近静障合成输入，500 ms 起暂停更新，恢复时给空帧。持续组观察至 6500 ms。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
