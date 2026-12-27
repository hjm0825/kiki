"""对照 S 事件和 P1 原始几何函数，定位区方向只作输入预检。"""
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory

from adapter.scene_events import inside
from formal import PLAN,approved,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from formal_recovery_reference import switch
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def rectangle(a,b,y=370.,half=3.):
    return [[a,y-half],[b,y-half],[b,y+half],[a,y+half],[a,y-half]]


def probe(queries):
    repo = ROOT.parent/'算法/P1/src'
    src = ROOT/'runs/tad-sim/modules/P1_Planning/source/src'
    geo = src/'geo_lib'
    main = Path(__file__).with_name('formal_polygon_probe.cpp')
    files = [geo/'src/geo_ulti.cpp',src/'move_base/src/move_base.cpp']+sorted((geo/'include/geo_lib').glob('*.h'))
    require(all(p.read_bytes()==(repo/p.relative_to(src)).read_bytes() for p in files),'P1 随包与本地源码差异')
    with TemporaryDirectory() as folder:
        path = Path(folder)/'probe'
        subprocess.run(['g++','-std=c++17','-O0','-I',geo/'include',main,geo/'src/geo_ulti.cpp','-o',path],
                       check=True,timeout=90)
        lines = []
        for x,y,ring in queries:
            require(len(ring)==5 and ring[0]==ring[-1],'须显式闭环')
            lines.append(' '.join(map(str,[x,y]+[a for p in ring for a in p])))
        output = subprocess.run([path],input='\n'.join(lines)+'\n',text=True,capture_output=True,
                                check=True,timeout=15).stdout.splitlines()
    require(len(output)==len(queries) and set(output)<={'0','1'},'几何查询输出')
    return [x=='1' for x in output],{str(p.relative_to(src)):digest_file(p) for p in files}


def check(closed,previous):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    older = json.loads(previous.read_bytes())
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (ROOT.parent/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS and older['plan']==PLAN,'旧档身份')
    a = next(x['points'] for x in older['projected'] if x['id']=='s_23')
    require(a==rectangle(180.,210.,425.,6.5),'A 区投影')
    rings = dict(old=rectangle(180.,210.),west=rectangle(150.,180.),east=rectangle(210.,250.))
    samples = [(x,370.,key,ring) for x in (160.,179.95,180.,180.05,195.,209.95,210.,210.05,240.)
               for key,ring in rings.items()]
    pilots = []
    for v in older['pilot']:
        root = ROOT.parent/PILOT/'runs'
        token = v['token']
        require(digest(reviews[token])==v['review_digest'] and
                not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑未关闭')
        run = read_run(root,token)
        require(run.locked and run.status=='complete' and v['manifest']==digest_file(run.path/'manifest.json'),
                '清单不符')
        t = v['marks']['entered']
        points = []
        for ms in sorted({t-50,t,*[x['sent_ms'] for x in v['sends']]}):
            f = run.at(ms,observed=True)
            require(f['status']=='ok' and not f['gaps'] and f['sample_ms']==ms,'旧档帧缺失')
            pose = f['frame']
            points.append(dict(ms=ms,index=len(samples)))
            samples.append((pose['x'],pose['y'],'A',a))
        pilots.append(dict(slot=v['slot'],token=token,points=points,callbacks=v['callbacks']))
    values,files = probe([(x,y,ring) for x,y,key,ring in samples])
    answer = [dict(x=x,y=y,area=key,s=inside((x,y),ring[:-1]),p1=ok)
              for (x,y,key,ring),ok in zip(samples,values,strict=True)]
    points = {}
    for item in answer:
        if item['area']!='A':
            points.setdefault(item['x'],{})[item['area']]=item
    edges = []
    for x,tests in points.items():
        s = tests['west']['s'] or tests['east']['s']
        p1 = tests['west']['p1'] or tests['east']['p1']
        v = switch(x)
        require(s!=v['inside'] and tests['old']['s']==v['inside'],'原 GPS 区方向或双区对照变化')
        edges.append(dict(**v,old_gps=tests['old']['s'],old_gps_p1=tests['old']['p1'],
                          outer_gps=s,outer_gps_p1=p1))
    for pilot in pilots:
        for e in pilot['points']:
            e.update(answer[e.pop('index')])
            require(e['s']==e['p1'],'旧档后轴的多边形结果有差异')
    records = []
    for i,r in enumerate(rows):
        if r['clause']!='Q27.1':
            continue
        p = r['params']
        edge = p['edge']
        x = {'入区':180.,'离区':210.,'区内起步':195.}[edge]
        nearby = [v for v in edges if abs(v['x']-x)<.06]
        require(nearby[-1]['desired']==p['target_source'],'目标来源')
        records.append(dict(cid=digest(r),positions=[3*i+j for j in (1,2,3)],edge=edge,points=nearby,
                            mode=p.get('mode'),correct_initial_mode=p.get('correct_initial_mode'),receipt=None))
    require(len(records)==6 and len(pilots)==3,'覆盖')
    return dict(plan=PLAN,records=records,source=closed.name,formal_executed=0,previous=digest_file(previous),
                source_files=files,edges=edges,pilot=pilots,
                scope='同一组坐标的几何对照，未执行二进制回调。两段室外区域未用于正式地图，未验证切换或定位质量。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2))
