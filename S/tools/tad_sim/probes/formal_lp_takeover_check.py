"""Q27.7 隔离检查 LP 等待函数的几何门限与连续次数，不生成任何接管选择。"""
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from formal import PLAN,approved,digest,require
from formal_scene import VALUES
from probes.isolated import ROOT
from release_store import digest_file

LP = ROOT/'runs/tad-sim/modules/P1_Planning/source/src/local_path_planner/src/local_path_planner.cpp'
NAMES = ['cte','yaw','speed','steer_deg','stable_cycles']


def cases():
    base = dict(x=0.,y=0.,yaw=0.,speed=0.,steer=0.,points=201,extended=0,invalid=0,glitch=0)
    return {name:dict(base,**patch) for name,patch in {
        'still':{},'moved':dict(x=7.5),'at_edge':dict(y=.4,yaw=.785,speed=-.05),
        'lateral':dict(x=7.5,y=.401),'between_points':dict(x=.025,y=.4),
        'turned':dict(yaw=-.786),'rolling':dict(speed=.051),'steering':dict(steer=15.),
        'invalid':dict(invalid=1),'interrupted':dict(glitch=5),'no_route':dict(points=0),
        'extension':dict(x=7.5,extended=100),'wrapped':dict(yaw=2*math.pi-.1)}.items()}


def verify(lines):
    results = {name:[] for name in cases()}
    for line in lines:
        key,t,held,count,cte,near,n,steer,pending = line.split()
        require(held==pending and held in ('0','1'),'等待状态')
        results[key].append(dict(step=int(t),held=held=='1',stable=int(count),cte=float(cte),
                                 near=int(near),size=int(n),last_steer=float(steer)))
    for key,seq in results.items():
        clear = 10 if key=='interrupted' else 5 if key in ('still','moved','at_edge','steering','wrapped') else None
        require([r['step'] for r in seq]==list(range(1,(clear or 11)+1)) and
                all(r['held']==(r['step']!=clear) for r in seq),'接管等待次数 '+key)
        for r in seq:
            t = r['step']
            count = 0 if not clear or t==clear else t%5
            require(r['stable']==count,'连续计数未清零')
            if not r['held']:
                require(r['near']==(150 if key=='moved' else 0) and r['size']==201 and
                        math.isclose(r['last_steer'],math.radians(cases()[key]['steer']),abs_tol=1e-12),
                        '静态路径恢复')
    return results


def invoke(settings):
    require(LP.read_bytes()==(ROOT.parent/'算法/P1/src/local_path_planner/src/local_path_planner.cpp').read_bytes(),
            'LP 源码变化')
    src = LP.read_text()
    fragments = []
    for prefix in ('double LocalPathPlanner::normalize2pi(', 'bool LocalPathPlanner::holdForAutoTakeover('):
        require(src.count(prefix)==1,'函数入口不唯一')
        i = src.index(prefix)
        fragments.append(src[i:src.index('\n}',i)+2])
    with TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d/'takeover.inc').write_text('\n'.join(fragments))
        exe = d/'takeover'
        subprocess.run(['g++','-std=c++17','-I',d,Path(__file__).with_name('formal_lp_takeover.cpp'),
                        '-o',exe],check=True,timeout=60)
        payload = ' '.join(str(settings[k]) for k in NAMES)+'\n'
        payload += ''.join(key+' '+' '.join(map(str,v.values()))+'\n' for key,v in cases().items())
        out = subprocess.run([exe],input=payload,text=True,capture_output=True,check=True,timeout=10)
    return verify(out.stdout.splitlines())


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows,_,cfg,_ = approved(closed/'S/runs/tad-sim')
    values = cfg['modules']['planning']['values']
    settings = {k:values['local_path_planner/control.auto_takeover_'+k] for k in NAMES}
    require(digest(values)==VALUES['planning'] and list(settings.values())==[.4,.785,.05,0.,5],'冻结参数')
    records = [dict(cid=digest(r),positions=[3*i+j for j in (1,2,3)],displaced=r['params']['displaced'],
                    choice=r['params']['choice'],choice_injected=False) for i,r in enumerate(rows) if r['clause']=='Q27.7']
    require(len(records)==6,'接管范围')
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,lp=digest_file(LP),
                settings=settings,inputs=cases(),samples=invoke(settings),
                scope='人工设为接管等待中，只调用等待函数，未执行手动切换、用户选择、重定位或实际控制。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
