"""复算历史试跑的指标和关键帧。不启动桌面或服务。"""
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from formal_passage_frames import replay
from formal_follow_review import compare,separation,timeline
from campaign_metrics import from_run
from history import read_run
from probes.formal_audit import timeline as delivery_timeline
from probes.formal_delivery import verify_metrics
from probes.isolated import ROOT
from release_store import digest_file


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows,_,_,rules,*_ = approved(closed/'S/runs/tad-sim')
    by_cid = {digest(r):r for r in rows}
    folder = ROOT.parent/DOCS
    root = ROOT.parent/PILOT/'runs'
    files = [folder/'formal'/n for n in ('follow-trace-pilot.json','follow-motion-pilot.json','follow-speed-pilot.json')]
    trace,motion,speed = [json.loads(p.read_bytes()) for p in files]
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (folder/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS and motion['trace']==digest_file(files[0]) and
            all(d['plan']==PLAN and d['formal_executed']==0 for d in (trace,motion,speed)),'试跑来源')
    records = []
    for item,mv,spd in zip(trace['records'],motion['records'],speed['records'],strict=True):
        token = item['token']
        require(token==mv['token']==spd['token'] and reviews[token]['slot']==item['slot']==mv['slot']==spd['slot']
                and item['manifest']==spd['manifest'] and item['cid']==mv['cid']==reviews[token]['config']['condition_sha256']
                and reviews[token]['audit']=='verified' and
                not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑未关闭或条件不符')
        run = read_run(root,token)
        require(run.locked and run.status=='complete' and run.manifest['mode']=='pilot' and
                digest_file(run.path/'manifest.json')==item['manifest'] and run.outcome['status']=='observed','试跑身份')
        bounds = separation(run.frames({'world'}),by_cid[item['cid']])
        metrics = compare(from_run(run),bounds,rules)
        require(abs(metrics['values']['clearance']['value']-item['min_gap_m'])<1e-8 and
                metrics['values']['jerk']['value']==mv['jerk_abs']['value'] and
                metrics['values']['jerk']['ms']==mv['jerk_abs']['ms'],'净距与加加速度实测')
        mapping = timeline(item,mv,spd,bounds,metrics)
        detail = dict(frames={k:v for k,v in mapping.items() if not k.startswith('metric.')})
        accel = metrics['values']['accel']['value']
        if accel is not None and 3<accel<=3+1e-12:
            detail.update(accel_roundoff_mps2=accel-3)
        view = dict(algorithm=None,metrics=metrics['values'],review=detail,outcome=run.outcome,
                    not_applicable=metrics['excluded'],verdicts=metrics['verdicts'],last_ms=run.manifest['last_ms'])
        verify_metrics(view,rules)
        actual = delivery_timeline(view,{})
        require(all(actual[k if k.startswith('metric.') else 'review.'+k]==v for k,v in mapping.items()),
                '交付时间轴漏帧')
        samples = replay(run,mapping)
        for point in mv['samples']:
            actual = samples[str(point['ms'])]
            require(actual['speed']==point['ego'] and actual['acceleration']==point['accel'] and
                    actual['target_speed']==point['target'],'规划与实速回放变化')
        records.append(dict(token=token,slot=item['slot'],condition=run.manifest['pilot']['condition_id'],
                            mapping=mapping,samples=samples,manifest=item['manifest'],bounds=bounds,**metrics))
    require([x['slot'] for x in records]==[10,11,12],'历史范围')
    return dict(plan=PLAN,rules=digest(rules),previous={p.name:digest_file(p) for p in files},records=records,
                formal_executed=0,scope='跟车试跑单项复算和原始关键帧回读，未启动桌面，未签发正式结果。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,allow_nan=False,indent=2))
