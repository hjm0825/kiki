"""核对已复读匀速试跑的同步实测序列。"""
from pathlib import Path
import json

import yaml

from first_trace import T100
from formal import PLAN,digest,require
from formal_follow_motion import motion,sample
from formal_gate import DOCS,PILOT,REVIEWS
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def check():
    folder = ROOT.parent/DOCS
    source = folder/'formal/follow-trace-pilot.json'
    prior = json.loads(source.read_bytes())
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (folder/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS and prior['plan']==PLAN and
            [x['slot'] for x in prior['records']]==[10,11,12],'试跑范围或复核记录')
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    root = ROOT.parent/PILOT/'runs'
    records = []
    for entry in prior['records']:
        token = entry['token']
        review = reviews[token]
        require(not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'档案写入中')
        run = read_run(root,token)
        require(run.locked and run.status=='complete' and run.outcome['status']=='observed' and
                digest_file(run.path/'manifest.json')==entry['manifest'] and review['slot']==entry['slot'] and
                run.manifest['pilot']==review['config'] and entry['cid']==review['config']['condition_sha256']
                and entry['parameters']==[2.,.6,2.5],'试跑身份或参数')
        series = [sample(f,shape,entry['parameters']) for f in run.frames({'world','control','plan'})]
        info = motion(series,review['frames']['dispatch'],review['frames']['started'])
        stats = info['windows']['whole']['stats']
        for field,key,extreme in [('gap_m','gap','min'),('gap_max_m','gap','max'),('speed_mps','ego','max')]:
            value = review['extrema'][field]
            require(abs(stats[key][extreme+'imum']-value['value'])<1e-8 and
                    stats[key][extreme+'_ms']==value['ms'],'速度或净距极值与试跑不符')
        records.append(dict(token=token,slot=entry['slot'],cid=entry['cid'],**info))
    return dict(plan=PLAN,records=records,formal_executed=0,trace=digest_file(source),
                scope='实际外廓纵向净距与速度门限对照，不代替内部投影、预测冲突或稳定跟随判定。')


if __name__=='__main__':
    print(json.dumps(check(),ensure_ascii=False,allow_nan=False,indent=2))
