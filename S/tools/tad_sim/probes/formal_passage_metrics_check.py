"""将门洞三份历史试跑与原始 33 项指标逐一对应，不将试跑计入正式分母。"""
import json
from pathlib import Path
import sys

from campaign_metrics import from_run
from formal import PLAN,approved,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from formal_passage_metrics import compare,peak
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rules = approved(closed/'S/runs/tad-sim')[3]
    folder = ROOT.parent/DOCS
    previous = folder/'formal/passage-trace-pilot.json'
    trace = json.loads(previous.read_bytes())
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (folder/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS and trace['plan']==PLAN and trace['formal_executed']==0,'试跑原件')
    records = []
    root = ROOT.parent/PILOT/'runs'
    for row in trace['records']:
        token = row['token']
        require(not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑未关闭')
        run = read_run(root,token)
        require(run.locked and run.status=='complete' and reviews[token]['audit']=='verified' and
                run.manifest['mode']=='pilot' and digest_file(run.path/'manifest.json')==row['manifest'] and
                reviews[token]['slot']==row['slot']==run.manifest['campaign']['slot'],'试跑身份')
        raw = from_run(run)
        records.append(dict(token=token,slot=row['slot'],peak=peak(run,raw['jerk']),**compare(row,raw,rules)))
    require([r['slot'] for r in records]==[7,8,9],'试跑范围')
    return dict(plan=PLAN,rules=digest(rules),previous=digest_file(previous),formal_executed=0,records=records,
                scope='仅作试跑逐指标比较。缺失项保留，未裁定正式通过、失败或不支持。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,allow_nan=False,indent=2))
