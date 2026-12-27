"""锁定试跑的整条输入和执行记录复核，不合成正式凭证。"""
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from formal_passage_trace import trace
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = {digest(r):r for r in approved(closed/'S/runs/tad-sim')[0]}
    root = ROOT.parent/PILOT/'runs'
    docs = ROOT.parent/DOCS
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (docs/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'试跑摘要')
    files = [docs/'formal'/n for n in ('passage-check-21.json','entry-width-pilot.json','scene-readback-4092.json')]
    old,entry,config = [json.loads(p.read_bytes()) for p in files]
    require(old['plan']==entry['plan']==config['plan']==PLAN,'计划')
    records = []
    for a,b,c in zip(old['pilot'],entry['records'],config['pilot'],strict=True):
        token = a['token']
        review = reviews[token]
        require(token==b['token']==c['token'] and a['slot']==b['slot']==c['slot']==review['slot']
                and review['audit']=='verified' and not any((root/token/('history.db'+s)).exists()
                for s in ('-wal','-journal')),'试跑身份')
        run = read_run(root,token)
        require(a['manifest']==b['manifest']==c['manifest']==digest_file(run.path/'manifest.json')
                and run.manifest['pilot']==review['config'],'试跑文件')
        data = trace(run,rows[review['config']['condition_sha256']])
        ref = dict(a['passage'])
        ref.pop('interior_observations')
        require(data['passage']==ref and data['readback']==c['readback'] and data['motion']==b['motion'] and
                data['signals']['ld_entry']['ms']==b['first']['ms'],'分项证据和联合回读不一致')
        records.append(dict(slot=a['slot'],token=token,manifest=a['manifest'],**data))
    require([x['slot'] for x in records]==[7,8,9],'门洞范围')
    return dict(plan=PLAN,previous={p.name:digest_file(p) for p in files},records=records,formal_executed=0)


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
