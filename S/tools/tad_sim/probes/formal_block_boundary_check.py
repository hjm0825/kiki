"""S08 清障时钟，复核原清障后首个空观测，并在同一实测轨迹上对照边界。"""
from pathlib import Path
import json
import sys

from formal import PLAN,approved,digest,require
from formal_block_boundary import replay
from formal_blockage import DELAYS
from formal_gate import DOCS,PILOT,REVIEWS
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def check(closed,previous):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    old = json.loads(previous.read_bytes())
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (ROOT.parent/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS and old['plan']==PLAN and old['formal_executed']==0,'旧档身份')
    root = ROOT.parent/PILOT/'runs'
    source, = [e for e in old['pilot'] if e['slot']==24 and e['wait_ms']==10050]
    token = source['token']
    require(digest(reviews[token])==source['review_digest'] and
            not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑复核')
    run = read_run(root,token)
    require(run.locked and run.status=='complete' and digest_file(run.path/'manifest.json')==source['manifest']
            and run.manifest['pilot']['condition_sha256']==source['cid'],'试跑身份')
    marks = source['marks']
    series = []
    for frame in run.frames({'observation','world'}):
        t = frame['sim_ms']
        if t>marks['boundary']+100:
            break
        if t>=marks['stopped']:
            require(abs(frame['speed'])<=.05 and bool(frame['observation']['capture']['ids'])==
                    bool(frame['objects'])==(t<marks['removed']),'参考期间出现再起步或观测变化')
        series.append({k:frame[k] for k in ('sim_ms','sdk_ms','task_start_ms','collision','x','y','yaw','speed')})
    earlier = {x['cid']:x for x in old['cases']}
    records = []
    for i,row in enumerate(rows):
        if row['clause']!='Q26.2':
            continue
        ref = earlier[digest(row)]
        require(ref['positions']==[3*i+j for j in (1,2,3)] and ref['wait_ms']==row['params']['clear_after_ms'],
                '旧条件或时长')
        item = replay(row,series,run.manifest['binding']['observation'],marks,token)
        if ref['cid']==source['cid']:
            require(item['first_empty_after_ms']==marks['empty']==marks['removed']==marks['empty_wire'],'原空观测')
        records.append(dict(cid=ref['cid'],positions=ref['positions'],wait_ms=ref['wait_ms'],**item))
    require(tuple(x['wait_ms'] for x in records)==DELAYS,'条件缺失')
    return dict(plan=PLAN,source=closed.name,previous=digest_file(previous),records=records,formal_executed=0,
                pilot=token,series_digest=digest(series),frames=len(series),
                scope='使用 24 号实际后轴轨迹，未闭环，局部不可通行确认时间未知。两种计时起点为敏感性对照。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2))
