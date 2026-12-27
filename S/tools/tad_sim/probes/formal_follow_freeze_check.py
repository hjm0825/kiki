"""临时地图工作区的草稿往返，原生对象始终为空。"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import yaml

from business_elements import InvalidDraft,freeze,write
from first_trace import T100
from formal import PLAN,approved,digest,require
from formal_follow import inputs,matches
from formal_follow_freeze import candidate,recheck
from formal_gate import DOCS,PILOT,REVIEWS
from formal_scene import BUNDLE
from history import read_run
from map_store import MapStore
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap


def pilot_snapshots():
    folder = ROOT.parent/DOCS
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (folder/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'原试跑复核')
    root = ROOT.parent/PILOT/'runs'
    for token,v in reviews.items():
        if v['slot'] in (10,11,12):
            require(not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'归档写入中')
            run = read_run(root,token)
            require(run.locked and run.status=='complete' and run.manifest['pilot']==v['config'],'试跑身份')
            yield v['config']['condition_sha256'],(v['slot'],run.manifest['snapshot'])


def check(closed,prior):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    state = closed/'S/runs/tad-sim'
    site = SiteMap.load(state,BUNDLE)
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    pilots = dict(pilot_snapshots())
    reference = json.loads(prior.read_bytes())
    require(reference['source']==closed.name and reference['plan']==PLAN and reference['formal_executed']==0,
            '旧引用检查范围')
    records = []
    with TemporaryDirectory() as root:
        store = MapStore(root)
        rows = [(i,row) for i,row in enumerate(approved(state)[0]) if matches(row)]
        with store.transaction() as db:
            for i,row in rows:
                write(db,i+1,0,BUNDLE,inputs(row)['draft'])
        for (i,row),ref in zip(rows,reference['records'],strict=True):
            cid = digest(row)
            require(ref['cid']==cid and ref['positions']==[3*i+j for j in (1,2,3)],'旧位置')
            try:
                old = freeze(store,i+1,site,[])
            except InvalidDraft as e:
                require(e.info['issues']==ref['original_issues'] and len(e.info['issues'])==1,'额外引用错误')
                old = None
            require((old is None)==bool(ref['original_issues']),'当前冻结结果改变')
            data = candidate(store,i+1,site,row,shape)
            require(old is None or data==old,'已支持配置发生变化')
            snapshot = dict(scene_id=i+1,bundle_id=BUNDLE,scene_objects=[],traffic_events=[],barriers=[],**data)
            recheck(MapStore(root),site,row,shape,json.loads(json.dumps(snapshot)))
            slot = None
            if cid in pilots:
                slot,s = pilots.pop(cid)
                require(all(s[k]==v for k,v in data.items()),'原试跑冻结不一致')
            records.append(dict(cid=cid,positions=ref['positions'],current_freeze=old is not None,
                                candidate_sha256=data['business_sha256'],pilot=slot))
    require(not pilots and len(records)==112 and sum(x['current_freeze'] for x in records)==25,'覆盖')
    return dict(plan=PLAN,records=records,source=closed.name,prior=digest_file(prior),formal_executed=0,
                scope='隔离临时草稿写入、现有冻结、候选冻结、重开复核。未注册到正式流程。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(p).resolve() for p in sys.argv[1:]]),ensure_ascii=False,indent=2))
