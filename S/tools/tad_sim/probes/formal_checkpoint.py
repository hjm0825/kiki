"""只读汇总已退出批次的完整位置、独立凭证、原件指纹及待续位置。"""
import argparse
import json
from pathlib import Path

from formal import APPROVAL,BATCH,digest,require
from formal_archive import Catalog,ReadLedger
from formal_gate import DOCS
from formal_gaps import reconcile
from probes.formal_progress import report
from probes.isolated import ROOT
from release_store import digest_file


def read(path):
    return json.loads(path.read_bytes())


def collect(out):
    state=out/'S/runs/tad-sim'
    before=read(out/'before.json')
    require(before==read(out/'after.json') and not before['services'],'原库指纹或仍有服务')
    old=ROOT.parent/DOCS/'formal'
    catalog=Catalog(state,ROOT)
    ledger=ReadLedger(state)
    with ledger.transaction() as db:
        require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok' and not
                db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),'台账或未决运行')
        meta,=db.execute('SELECT * FROM batches').fetchall()
        facts=json.loads(meta['rules'])
        rows={v['slot']:v for v in ledger._positions(db,BATCH)}
        gaps={}
        for file in ('confirmed-gaps.json','direction-gaps.json'):
            checked=reconcile(db,read(old/file))
            require(set(gaps).isdisjoint(checked) and all(rows[k]['result']==v for k,v in checked.items()),
                    '缺口不符或与既有位置重叠')
            gaps.update(checked)
        bound={row['cid']:dict(seal=row['seal'],implementation=json.loads(row['data'])['implementation'])
               for row in db.execute('SELECT * FROM formal_scenes WHERE batch=?',(BATCH,))}
        pending=[s for s,r in rows.items() if not r['result'] and r['cid'] in bound]
        attempts=[dict(id=r['id'],slot=r['slot'],reason=json.loads(r['result'])['reason']) for r in db.execute(
            "SELECT * FROM attempts WHERE json_extract(result,'$.executed')=0")]
        extra=[dict(r) for r in db.execute("SELECT original,retry FROM formal_repairs ORDER BY retry")]
    records=[]
    for token,item in catalog.entries.items():
        n=item['slot']
        replay=read(out/'verified'/f'replay-{n}.json')
        file=old/f'position-{n}.json'
        if not file.exists():
            file=out/'verified'/file.name
        proof=read(file)
        require(replay['entry']==item and replay['token']==token and replay['proof']==digest(proof)
                and item['result']==digest(rows[n]['result'])==proof['result_sha256']
                and proof['archive_sha256']==item['archive'] and replay['samples']
                and set(map(int,replay['samples']))==set(replay['mapping'].values()),'关键帧与位置证据不符')
        records.append(dict(slot=n,kind=rows[n]['kind'],token=token,source=item['origin'],
                            manifest_sha256=item['manifest'],result_digest=item['result'],
                            archive_digest=item['archive'],replay=digest(replay),samples=len(replay['samples'])))
    interrupted=list(catalog.interruptions.values())
    covered=[*gaps,*(v['slot'] for v in records+interrupted)]
    require(len(set(covered))==len(covered) and set(covered)=={n for n,r in rows.items() if r['result']}
            and all(v['result_digest']==digest(rows[v['slot']]['result']) for v in interrupted),
            '完整回放、中断和能力缺口未互斥覆盖逐项原判')
    progress=report(out)
    require(not progress['active'] and progress['original']['planned']==4026,'未决任务或分母')
    events=[json.loads(l) for l in (out/'progress.jsonl').read_text().splitlines()]
    files=['before.json','after.json','progress.jsonl',*('S/runs/tad-sim/'+k for k in
           ('batches.sqlite','prior-archives.json','precheck.json'))]
    unbound=[n for n,r in rows.items() if r['kind']=='original' and not r['result'] and r['cid'] not in bound]
    versions={e['implementation'] for e in bound.values()}
    require(len(versions)==1,'当前场景绑定来自多个部署')
    return dict(source=out.name,previous=catalog.roots[1].parents[2].name,batch=meta['id'],plan=meta['config'],
                approval=APPROVAL,implementation=versions.pop(),admission=facts['evidence'],
                before_after_equal=True,services=[],pending_attempts=0,first_pending_bound=min(pending,default=None),
                first_unbound=min(unbound,default=None),bindings=bound,unexecuted_attempts=attempts,
                remaining_bound_diagnostics=[n for n in pending if rows[n]['kind']=='diagnostic'],
                confirmed_gap_slots=len(gaps),records=records,repair_links=extra,
                **(dict(interruptions=interrupted) if interrupted else {}),
                storage=progress['forecast'],minimum_logged_GiB=round(min(e['free'] for e in events)/2**30,2),
                archival=[e['result'] for e in events if e['event']=='归档对账'],
                last_dispatch=[e for e in events if e['event']=='开始'][-1:],
                sha256={name:digest_file(out/name) for name in files},
                **{k:progress[k] for k in ('original','groups','repairs','free_GiB','warning','last_event')})


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    args=parser.parse_args()
    print(json.dumps(collect(args.directory.absolute()),ensure_ascii=False,indent=2))
