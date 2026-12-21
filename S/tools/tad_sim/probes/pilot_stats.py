"""Q28.1 试跑实测，分开统计仿真时长、墙钟开销和每帧同步录制写入。"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from statistics import mean, median

from campaign_gate import COUNTS
from pilot import check_plan, digest, require


def distribution(values):
    if not values:
        return None
    values=sorted(values)
    return dict(n=len(values),minimum=values[0],median=median(values),mean=mean(values),
                p95=values[math.ceil(len(values)*.95)-1],p99=values[math.ceil(len(values)*.99)-1],
                maximum=values[-1])


def measure(path):
    return sum(f.stat().st_size for f in path.rglob('*') if f.is_file() and
               not f.name.endswith(('-shm','-wal')))


def fingerprint(path):
    entries=[]
    for f in sorted(path.rglob('*')):
        if not f.is_file() or f.name.endswith(('-shm','-wal')):
            continue
        sha=hashlib.sha256()
        with f.open('rb') as stream:
            for part in iter(lambda:stream.read(2**20),b''):
                sha.update(part)
        entries.append((str(f.relative_to(path)),sha.hexdigest()))
    return digest(entries)


def observations(run,entry):
    """从运动、天气及业务原始档另查实测值。日志行号不能充当仿真时刻。"""
    cat=entry['category']
    params=entry['condition']['params']
    origin=run.manifest['pilot']['origin_m'][0]
    report={}
    channels={'motion','weather','decision','control'}
    if cat=='S06':
        channels.add('plan')
    if cat=='S09':
        channels.add('observation')
    speeds,targets,missing,interrupted=[],[],[],[]
    control=Counter()
    for f in run.frames(channels):
        t=f['sdk_ms']
        w=f['weather']
        require(w['setting']==dict(rain_mmh=0.,sun_lux=80000.,visibility_m=30000.)
                and w['override'] is None,'天气改写')
        if w['native']['quality']=='missing':
            missing.append(t)
        else:
            require(w['native']['quality']=='valid' and w['native']['values']==w['setting'],'天气不一致')
        if abs(f['speed'])>.05:
            require(f['outputs']['applied_task']==run.run_id+'/1','运动中任务身份')
        if cat=='S06' and 35<=f['x']-origin<=55:
            speeds.append(f['speed'])
            targets.append(f['target_speed'])
        if cat=='S09':
            o=f['observation']
            ld=(f['outputs'].get('ld') or {}).get('reason','')
            if (o['state']=='interrupted' or interrupted) and (not report.get('ld_changes')
                    or report['ld_changes'][-1]['reason']!=ld):
                report.setdefault('ld_changes',[]).append(dict(ms=t,reason=ld,speed=f['speed'],
                    accepted=f['control']['accepted'],tracker=f['tracker_reason']))
            if o['state']=='interrupted':
                require(f['location_input']['code']==2 and not o['capture'] and
                        o['delivered_ms'] is None,'断流期间仍有新观测或定位区错误')
                interrupted.append(t)
                speeds.append(f['speed'])
                control[f['tracker_reason'],f['control']['accepted']]+=1
            elif o.get('recovered_delivery_ms')==t:
                require(o['sample_ms']==o['delivered_ms']==t and o['capture']['ms']==t,'未恢复新观测')
                report['fresh_ms']=t
    report['missing_native_weather_ms']=missing
    if cat=='S09':
        report.update(interrupted_ms=interrupted,speeds=distribution(speeds),
                      controls=[dict(reason=k,accepted=a,n=n) for (k,a),n in control.items()])
    if cat=='S06':
        report.update(s35_55_speed=distribution(speeds),s35_55_target=distribution(targets))
    if cat in ('S05','S06'):
        traces=[]
        from recording_storage import logs, open_log
        for path in logs(run.path,'glog/*/move_base/move_base_2*'):
            with open_log(run.path,path) as stream:
                lines=stream.read().splitlines()
            indices=[i for i,line in enumerate(lines) if ('robot_area_id:' in line if cat=='S05'
                     else line.endswith('platform_static_obs_distance:'+str(params['clearance_m'])))]
            if indices:
                i=indices[len(indices)//2]
                traces.append(dict(file=str(path.relative_to(run.path)),matches=len(indices),
                                   line=i+1,excerpt=lines[i:i+(1 if cat=='S05' else 6)]))
        report['p1_log']=traces
    return report


def collect(out):
    state=out/'S/runs/tad-sim'
    plan=json.loads((out/'plan.json').read_bytes())
    check_plan(plan)
    progress=[json.loads(line) for line in (out/'progress.jsonl').read_text().splitlines()]
    batch,=[e['batch'] for e in progress if e['event']=='已准入']
    if (out/'original-progress.jsonl').exists():
        prior=[json.loads(line) for line in (out/'original-progress.jsonl').read_text().splitlines()]
        require([e['batch'] for e in prior if e['event']=='已准入']==[batch],'复测批次')
        progress=prior+progress
    starts={e['token']:e for e in progress if e['event']=='开始'}
    ends={e['token']:e for e in progress if e['event']=='结束'}
    conn=sqlite3.connect((state/'batches.sqlite').as_uri()+'?mode=ro',uri=True)
    try:
        summaries=conn.execute("""SELECT s.slot,cid,result,kind,r.original FROM slots s
                                  LEFT JOIN retests r ON s.slot=r.slot WHERE batch=? ORDER BY s.slot""",
                               (batch,)).fetchall()
    finally:
        conn.close()
    rows=[]
    snapshots={}
    writes=[]
    per_class=defaultdict(list)
    original={s:i for i,(s,_,_,kind,_) in enumerate(summaries) if kind=='original'}
    require(len(original)==27,'原始计划位置')
    effective={}
    for slot,cid,raw,kind,source in summaries:
        require(kind=='original' or (kind=='retest' and source in original),'复测关系')
        entry=plan['conditions'][original[source or slot]]
        require(cid==digest(entry),'位置与计划')
        if not raw:
            continue
        result=json.loads(raw)
        token=result['run_id']
        folder=state/'runs'/token
        m=json.loads((folder/'manifest.json').read_bytes())
        require(m['request_id']==token and m['campaign']['batch']==batch and
                m['campaign']['slot']==slot and m['campaign']['cid']==cid,'录制身份')
        require(result['audit'] in ('verified','missing') and result['locked'] and m['status']=='complete'
                and m['recording']=='locked','缺锁定录制')
        require(len(m['frame_write_us'])==m['frame_count'] and
                m['last_ms']==(m['frame_count']-1)*50,'帧数')
        require(not (folder/'history.db-wal').exists() or
                (folder/'history.db-wal').stat().st_size==0,'录制尚有未归并写入')
        per_frame=[v/1000 for v in m['frame_write_us']]
        writes.extend(per_frame)
        snapshot=state/'scene-snapshots'/m['snapshot']['scene_digest']
        require(snapshot.is_dir(),'快照缺失')
        from campaign_metrics import from_run
        from history import read_run
        valid=result['audit']=='verified'
        run=read_run(state/'runs',token)
        recomputed=from_run(run) if valid else {}
        snapshots[snapshot.name]=measure(snapshot)
        row=dict(slot=slot,condition=entry['condition']['id'],run_id=token,category=entry['category'],
                 kind=kind,original=source,audit=result['audit'],gaps=result.get('gaps',[]),
                 sim_s=m['last_ms']/1000,frames=m['frame_count'],drive_and_audit_s=ends[token]['elapsed_s'],
                 free_before=starts[token]['free'],free_after=ends[token]['free'],bytes=measure(folder),
                 snapshot_bytes=snapshots[snapshot.name],sha256=fingerprint(folder),
                 observations=observations(run,entry),
                 write_ms=distribution(per_frame),writes_over_step=sum(t>50 for t in per_frame),
                 slow_frames=[dict(ms=i*50,write_ms=v) for i,v in enumerate(per_frame) if v>50],
                 peak_ms={k:item['ms'] for k,item in recomputed.items() if item['value'] is not None},
                 updated={k:dict(previous=result['metrics'][k]['value'],current=item['value'])
                          for k,item in recomputed.items() if item['value']!=result['metrics'][k]['value']},
                 metrics={k:item['value'] for k,item in recomputed.items()})
        rows.append(row)
        if valid:
            require(cid not in effective,'同条件多次有效，须单独复核')
            effective[cid]=row
            per_class[row['category']].append(row)
    def summary(items):
        return {key:distribution([r[key] for r in items]) for key in ('sim_s','drive_and_audit_s','bytes')}
    forecast={}
    if len(effective)==27:
        for key in ('drive_and_audit_s','bytes'):
            forecast[key]=sum(COUNTS[cat]*3*mean(r[key]+(r['snapshot_bytes']/3 if key=='bytes' else 0)
                                                for r in items)
                              for cat,items in per_class.items())
        largest=max(r['bytes']+r['snapshot_bytes'] for r in rows)
        forecast['bytes_at_largest']=largest*4026
        forecast['suggest_estimate_bytes']=math.ceil(largest*1.5/2**20)*2**20
    return dict(batch=batch,plan=digest(plan),groups=len(original),attempts=len(rows),
                verified_slots=[r['slot'] for r in effective.values()],rows=rows,overall=summary(rows),
                categories={cat:summary(items) for cat,items in per_class.items()},
                write_ms=distribution(writes),writes_over_step=sum(t>50 for t in writes),
                total_bytes=sum(r['bytes'] for r in rows),unique_snapshot_bytes=sum(snapshots.values()),
                shared_bytes={k:measure(state/k) for k in ('maps','sites','map-workspace','campaign-evidence')},
                forecast=forecast,
                metrics={k:distribution([r['metrics'][k] for r in rows if r['metrics'].get(k) is not None])
                         for k in sorted({key for r in rows for key in r['metrics']})})


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    print(json.dumps(collect(args.out.resolve()),ensure_ascii=False,indent=2,allow_nan=False))
