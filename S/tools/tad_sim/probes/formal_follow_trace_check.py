"""Q22.2 复核三份历史锁定试跑。"""
from pathlib import Path
import json
import sys

from formal import PLAN,approved,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from formal_follow_trace import trace
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = {digest(r):r for r in approved(closed/'S/runs/tad-sim')[0]}
    root = ROOT.parent/PILOT/'runs'
    folder = ROOT.parent/DOCS
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (folder/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'原试跑复核')
    records = []
    for token,d in sorted(reviews.items(),key=lambda pair:pair[1]['slot']):
        if d['slot'] not in (10,11,12):
            continue
        require(d['audit']=='verified' and not any((root/token/('history.db'+s)).exists()
                for s in ('-wal','-journal')),'关闭试跑或审计')
        run = read_run(root,token)
        require(d['config']==run.manifest['pilot'] and d['run_id']==token and
                run.manifest['campaign']['slot']==d['slot'],'试跑身份')
        data = trace(run,rows[d['config']['condition_sha256']])
        require(data['marks']['forwarded']==d['frames']['forwarded_objects'] and
                all(data['marks'][k]==d['frames'][k] for k in ('dispatch','started')) and
                abs(d['extrema']['gap_m']['value']-data['min_gap_m'])<1e-8,'复核时刻或实际净距')
        records.append(dict(manifest=digest_file(run.path/'manifest.json'),**data))
    require([x['slot'] for x in records]==[10,11,12],'匀速跟车范围')
    return dict(plan=PLAN,records=records,formal_executed=0,scope='按源帧、转发、动态决策和最终行为分列，未判定稳定跟随。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,allow_nan=False,indent=2))
