"""只读正式批次进度。原始位置、复测、诊断和未决尝试分别统计。"""
from contextlib import closing
import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import time


def estimate(groups,free,runs):
    """用试跑的各类均值估算剩余录制。运行中按一整车计，已结项按磁盘实余计。"""
    gib=2**30
    pending={'original':0,'diagnostic':0,'retest':0}
    for group in groups:
        sizes=[row['bytes_after'] for row in runs if row['category']==group['category']]
        if len(sizes)!=3 or min(sizes)<=0:
            raise ValueError('缺少该类三次试跑的无损归档容量')
        remaining=group['planned']-group['recorded']
        pending[group['kind']]+=remaining*sum(sizes)/len(sizes)
    return dict(pilot_remaining_GiB={k:round(v/gib,2) for k,v in pending.items()},
                reserve_GiB=50,headroom_GiB=round((free-sum(pending.values()))/gib-50,2))


def report(out):
    state=out.resolve(strict=True)/'S/runs/tad-sim'
    uri=(state/'batches.sqlite').as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True,timeout=5)) as db:
        db.row_factory=sqlite3.Row
        db.execute('BEGIN')
        batch,=db.execute("SELECT id,warning FROM batches WHERE stage='formal'").fetchall()
        result=dict(batch=batch['id'],warning=batch['warning'])
        result['groups']=[dict(r) for r in db.execute("""
            SELECT json_extract(c.data,'$.category') AS category, s.kind, count(*) AS planned,
                sum(f.cid IS NOT NULL) AS bound,count(s.result) AS recorded,
                sum(CASE WHEN json_extract(s.result,'$.executed') THEN 1 ELSE 0 END) AS executed,
                sum(CASE WHEN json_extract(s.result,'$.platform')='通过' THEN 1 ELSE 0 END) AS platform_ok,
                sum(CASE WHEN json_extract(s.result,'$.algorithm')='通过' THEN 1 ELSE 0 END) AS passed,
                sum(CASE WHEN json_extract(s.result,'$.algorithm')='失败' THEN 1 ELSE 0 END) AS failed,
                sum(CASE WHEN json_extract(s.result,'$.storage') IS NOT NULL THEN 1 ELSE 0 END) AS sealed
            FROM slots s JOIN batches b ON s.batch=b.id JOIN conditions c ON b.config=c.config AND s.cid=c.cid
            LEFT JOIN formal_scenes f ON f.batch=s.batch AND f.cid=s.cid WHERE s.batch=?
            GROUP BY category,s.kind ORDER BY category,s.kind""",(batch['id'],))]
        result['repairs']=[dict(r) for r in db.execute("""
            SELECT f.original, s.kind AS source_kind, f.retry,
                   json_extract(s.result,'$.platform') AS source_platform,
                   json_extract(a.result,'$.platform') AS retry_platform,
                   json_extract(a.result,'$.algorithm') AS retry_algorithm
              FROM formal_repairs f JOIN slots s ON s.slot=f.original JOIN slots a ON a.slot=f.retry
              WHERE s.batch=? ORDER BY f.retry""",(batch['id'],))]
        result['active']=[dict(r) for r in db.execute("""
            SELECT s.slot,s.kind,s.rep,a.id AS run_id,json_extract(c.data,'$.name') AS name
            FROM attempts a JOIN slots s ON s.slot=a.slot JOIN batches b ON s.batch=b.id
            JOIN conditions c ON c.config=b.config AND c.cid=s.cid WHERE s.batch=? AND a.result IS NULL
            """,(batch['id'],))]
        result['last']=[dict(r) for r in db.execute("""
            SELECT s.slot,a.id,json_extract(a.result,'$.platform') AS platform,
            json_extract(a.result,'$.algorithm') AS algorithm,json_extract(a.result,'$.reason') AS reason
            FROM attempts a JOIN slots s ON a.slot=s.slot WHERE a.result IS NOT NULL AND s.batch=?
            ORDER BY a.rowid DESC LIMIT 3""",(batch['id'],))]
    totals={key:sum(row[key] for row in result['groups'] if row['kind']=='original')
            for key in ('planned','bound','recorded','executed','platform_ok','passed','failed','sealed')}
    if totals['planned']!=4026:
        raise ValueError('正式位置数不符')
    free=shutil.disk_usage(state).free
    pilot=(Path(__file__).resolve().parents[4]/'openspec/changes/adapt-s-for-p1-baseline'
           /'evidence/pilot/storage.json')
    if pilot.is_file():
        result['forecast']=estimate(result['groups'],free,json.loads(pilot.read_bytes())['runs'])
    lines=(out/'progress.jsonl').read_text().splitlines()
    events=[json.loads(line) for line in lines if line.endswith('}')]
    latest=next(e for e in reversed(events) if e['event']!='磁盘')
    result.update(original=totals,free_GiB=round(free/2**30,2),disk='停派' if free<51*2**30 else
                  '预警' if free<80*2**30 else '正常',pause=(out/'pause').exists(),
                  last_event=latest['event'],last_update_s=round(time.time()-events[-1]['wall']))
    result['last_activity_s']=round(time.time()-latest['wall'])
    if latest['event']=='异常':
        result['error']=latest['error']
    return result


def standby(out):
    """仿真因异常退出后只保留一份磁盘状态，新的正式监控接管时退出。"""
    import os
    out=out.resolve(strict=True)
    if not (out/'after.json').is_file() or report(out)['last_event']!='停派':
        raise ValueError('仅对已退出并核查的停派目录启用独立监控')
    path=out/'disk-monitor.json'
    start=time.time()
    low=None
    while True:
        status=report(out)
        stamp=time.time()
        low=status['free_GiB'] if low is None else min(low,status['free_GiB'])
        reason=None
        for other in out.parent.glob('s-q11-*/progress.jsonl'):
            if other.parent==out or other.stat().st_mtime<start:
                continue
            if any(e['wall']>=start and e['event'] in ('磁盘','磁盘预警') for e in
                   (json.loads(line) for line in other.read_text().splitlines() if line.endswith('}'))):
                reason='新批次监控接管'
                break
        if (out/'stop-disk-monitor').exists():
            reason='手动停止'
        data=dict(pid=os.getpid(),started=start,checked=stamp,minimum_GiB=low,
                  monitoring=reason is None,reason=reason,free_GiB=status['free_GiB'],
                  state=status['disk'],forecast=status.get('forecast'),dispatch='停派')
        tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2))
        tmp.replace(path)
        if reason:
            return
        if status['disk']!='正常':
            print(status['disk'],status['free_GiB'],'GiB',flush=True)
        time.sleep(30)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('--standby',action='store_true')
    args=parser.parse_args()
    if args.standby:
        standby(args.directory)
    else:
        print(json.dumps(report(args.directory),ensure_ascii=False,indent=2))
