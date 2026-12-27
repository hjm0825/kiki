"""只读比较当前静障回读与候选回读，窄通道只读试跑。"""
from collections import Counter
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_archive import Catalog
from formal_gate import DOCS,PILOT,REVIEWS
from formal_review import readback
from formal_scene_readback import identity,inspect
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    state = closed/'S/runs/tad-sim'
    rows = {digest(r):r for r in approved(state)[0]}
    repo = ROOT.parent
    reports = {p.stem:json.loads(p.read_bytes()) for p in (repo/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reports)==REVIEWS,'试跑材料')
    pilot = []
    root = repo/PILOT/'runs'
    for token,d in sorted(reports.items(),key=lambda x:x[1]['slot']):
        if d['slot'] not in (7,8,9):
            continue
        require(not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑未关闭')
        run = read_run(root,token)
        info = identity(run.manifest,rows[d['config']['condition_sha256']])
        require(info==d['config'] and d['audit']=='verified' and run.manifest['campaign']['slot']==d['slot'],
                '试跑来源或位置')
        pilot.append(dict(slot=d['slot'],token=token,manifest=digest_file(run.path/'manifest.json'),
                          condition=info['condition_id'],readback=inspect(run,info)))
    require(len(pilot)==3,'门洞试跑')
    db = state/'batches.sqlite'
    stamp = digest_file(db)
    catalog = Catalog(state,ROOT)
    archived = []
    for token,entry in catalog.entries.items():
        run = catalog.recorded_run(token)
        info = run.manifest['formal']
        require(info['roads']==['static'] and info['condition_sha256'] in rows,'旧记录范围')
        old = readback(run)
        new = inspect(run,info)
        require(old==new,'静障回读差异 '+token)
        archived.append(dict(slot=entry['slot'],token=token,kind=entry['campaign']['kind'],
                             manifest=entry['manifest'],readback=digest(new)))
    require(archived and stamp==digest_file(db),'关闭台账')
    return dict(source=closed.name,plan=PLAN,ledger=stamp,counts=Counter(r['kind'] for r in archived),
                archived=archived,pilot=pilot,formal_executed=0,scope='仅比较既有静障及试跑的回读，不改变准入。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
