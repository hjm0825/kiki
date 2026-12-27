"""Q19 原始宽度、横向位置与缩窄道路对照。只对已封存实例执行。"""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path

import yaml

from first_trace import T100
from formal import BATCH,PLAN,approved,digest,require
from formal_archive import Catalog,ReadLedger
from formal_static_profile import comparison,matches,recorded,summarize
from probes.isolated import ROOT
from release_store import digest_file


def check(closed):
    require(closed.parent==ROOT/'runs' and
            (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),'仅检查已关闭的采集实例')
    state=closed/'S/runs/tad-sim'
    source=state/'batches.sqlite'
    before=digest_file(source)
    rows,candidates,*_=approved(state)
    selected={digest(r):(i,r) for i,r in enumerate(rows) if matches(r)}
    require(len(selected)==79 and set(selected)<=candidates,'单静障固定左借条件')
    catalog=Catalog(state,ROOT)
    actual=defaultdict(list)
    with ReadLedger(state).transaction() as db:
        require(db.execute('SELECT count(*) FROM attempts WHERE result IS NULL').fetchone()[0]==0,
                '有进行中的尝试')
        slots=db.execute('SELECT slot,cid,kind,rep,result FROM slots ORDER BY slot').fetchall()
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    for n,cid,kind,rep,raw in slots:
        if cid not in selected or raw is None:
            continue
        _,row=selected[cid]
        result=json.loads(raw)
        require(result['executed'] and result['run_id'] in catalog.entries,'固定左借单障无执行原件')
        token=result['run_id']
        info=catalog.entries[token]
        require(info['slot']==n and info['result']==digest(result) and
                all(info['campaign'][k]==v for k,v in dict(cid=cid,kind=kind,rep=rep,batch=BATCH).items()),
                '原始、诊断、复测的运行身份')
        run=catalog.recorded_run(token)
        detail=recorded(run,row,result,shape)
        actual[cid].append(dict(slot=n,token=token,kind=kind,rep=rep,source=info,
                                platform=result['platform'],algorithm=result['algorithm'],**detail))
    groups=[]
    for cid,(i,row) in selected.items():
        p=row['params']
        records=actual[cid]
        measured=[r['actual'] for r in records if 'actual' in r]
        require(all(m==measured[0] for m in measured),'同组实测地图或障碍几何不同')
        groups.append(dict(id=row['id'],cid=cid,clause=row['clause'],case=row['cases'][0],
                           positions=[3*i+j for j in (1,2,3)],planned={k:p[k] for k in
                           ('lane_m','road_m','left_m','right_m','obstacles')},
                           actual=measured[0] if measured else None,records=records,summary=summarize(records)))
    require(digest_file(source)==before,'核对期间原台账发生变化')
    return dict(batch=BATCH,source=closed.name,ledger=before,plan=PLAN,vehicle=digest_file(T100),
                groups=groups,comparison=comparison(groups),coverage=Counter(r['kind'] for g in groups for r in g['records']))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    print(json.dumps(check(parser.parse_args().closed.resolve()),ensure_ascii=False,allow_nan=False))
