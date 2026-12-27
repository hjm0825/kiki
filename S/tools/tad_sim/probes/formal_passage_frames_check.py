"""复算历史试跑的指标和关键帧。不启动桌面或服务。"""
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from formal_passage_frames import replay,timeline
from formal_passage_metrics import compare
from campaign_metrics import from_run
from history import read_run
from probes.formal_audit import timeline as delivery_timeline
from probes.formal_delivery import verify_metrics
from probes.isolated import ROOT
from release_store import digest_file


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rules = approved(closed/'S/runs/tad-sim')[3]
    folder = ROOT.parent/DOCS
    root = ROOT.parent/PILOT/'runs'
    files = [folder/'formal'/n for n in ('passage-trace-pilot.json','passage-metrics-pilot.json')]
    trace,measures = [json.loads(p.read_bytes()) for p in files]
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (folder/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS and measures['previous']==digest_file(files[0]) and
            measures['rules']==digest(rules) and trace['plan']==measures['plan']==PLAN,'试跑原件和规则')
    records = []
    for item,metrics in zip(trace['records'],measures['records'],strict=True):
        token = item['token']
        require(token==metrics['token'] and reviews[token]['slot']==item['slot']==metrics['slot']
                and reviews[token]['audit']=='verified' and
                not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑未关闭或条件不符')
        run = read_run(root,token)
        require(run.locked and run.status=='complete' and run.manifest['mode']=='pilot' and
                digest_file(run.path/'manifest.json')==item['manifest'],'试跑身份')
        current = compare(item,from_run(run),rules)
        require(all(digest(v)==digest(metrics[k]) for k,v in current.items()),'试跑指标复算变化')
        mapping = timeline(item,metrics)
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
        for point in metrics['peak']:
            s = samples[str(point['ms'])]
            require(all(s[k]==point[k] for k in ('speed','acceleration')),'加加速度回放变化')
        records.append(dict(token=token,slot=item['slot'],condition=run.manifest['pilot']['condition_id'],
                            mapping=mapping,samples=samples,manifest=item['manifest']))
    require([x['slot'] for x in records]==[7,8,9],'历史范围')
    return dict(plan=PLAN,previous={p.name:digest_file(p) for p in files},records=records,formal_executed=0,
                scope='锁定试跑按时刻回读。未启动桌面，未签发正式结果。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,allow_nan=False,indent=2))
