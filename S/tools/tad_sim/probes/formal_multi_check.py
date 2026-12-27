"""Q20 多障碍物的几何、观测与通过过程。只读已关闭的试跑和正式录制。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

import yaml

from adapter.visibility import View
from adapter.adapter_core import Pose2D
from first_trace import T100,sensor
from formal import BATCH,PLAN,approved,digest,require
from formal_archive import Catalog,ReadLedger
from formal_gate import DOCS,PILOT,_stamp
from formal_multi import Passage,arrangement
from formal_obstacle_review import ObstacleAudit
from formal_scene import inputs,eligible
from formal_static_profile import ORIGIN
from history import read_run
from pilot import INITIAL,validate
from probes.formal_safety import scan
from probes.isolated import ROOT
from release_store import digest_file


def read(path):
    return json.loads(path.read_bytes())


def measure(run,row):
    from pilot_readback import OBJECTS,decode
    m=run.manifest
    cfg=m['binding']['observation']
    snap=m['snapshot']
    info=m[m['mode']]
    require(info['condition_sha256']==digest(row) and tuple(info['origin_m'])==ORIGIN
            and info['lateral_m']==[-1.5,4.5] and m['step_ms']==50 and
            snap['barriers']==m['binding']['barriers'],'多障碍道路、步长或实际输入')
    layout=arrangement(row,snap['barriers'])
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    epoch=read(run.path/'module-readback.json')['epoch']
    event=info.get('obstacle_trigger')
    require(bool(event)==('pending_add' in layout),'多障碍投放条件')
    audit=ObstacleAudit(event,shape,epoch,run.events) if event else None
    passage=Passage(shape,cfg)
    def frames():
        for f in run.frames({'motion','world','observation','wire:'+OBJECTS}):
            passage.sample(f)
            t=f['sim_ms']
            for rec in f.get('wire',{}).get(OBJECTS,[]):
                require(rec['source']=='S.monitor' and 0<=rec['observed_sdk_ms']<=t
                        and rec['type']=='ld_local_decision_output_msgs/msg/ObstacleInfoArrayMsg',
                        '多障碍消息来源或接收帧')
                msg=decode(rec)
                at=round(msg.header.timestamp*1000)-rec['clock_origin_ms']
                ids=[o.obstacle_id for o in msg.obstacles]
                require(all(sum(len(p.points) for p in o.predicted_trajectories)==101
                            for o in msg.obstacles),'多障碍预测长度')
                passage.forwarded(t,at,ids,dict(sequence=rec['sequence'],observed_ms=rec['observed_sdk_ms'],
                                   payload_sha256=digest(rec['cdr_zlib'])))
            yield f
    ox,oy=ORIGIN
    result=scan(frames(),bounds=(ox,ox+100,oy-1.5,oy+4.5),shape=shape,
                token=run.run_id,epoch=epoch,barriers=snap['barriers'],event=audit)
    details=passage.finish()
    require(result['frames']==m['frame_count']==details['frames'],'总帧数')
    times={m['last_ms']}
    for key,item in details['objects'].items():
        low=result['minimum']['object_'+key]
        require(low['lower_m']<=item['closest']['distance_m']+1.e-8,'扫掠下界大于实测净距')
        times.update([item['created_ms'],item['closest']['ms'],low['ms']])
        for name in ('in_view','visible','sections'):
            for part in item[name]:
                times.update([part['first_ms'],part['last_ms']])
        if item['passed_ms'] is not None:
            times.add(item['passed_ms'])
        if item['forwarded']:
            times.update([item['forwarded']['ms'],item['forwarded']['source_ms']])
    for part in details['left_lane_visits']:
        times.update([part['first_ms'],part['last_ms']])
    if details['first_full_return']:
        times.add(details['first_full_return']['ms'])
    view=View(cfg)
    samples=[]
    for ms in sorted(times):
        sample=run.at(ms,observed=True)
        require(sample['status']=='ok' and not sample['gaps'] and sample['sample_ms']==ms,'实测关键帧')
        f=sample['frame']
        ids,counts,objects,_=sensor(f)
        pose=Pose2D(f['x'],f['y'],f['yaw'])
        targets,_,_,_=view.observe(pose,f['objects'])
        require(ids==[o['id'] for o in targets] and all(
            math.isclose(a[k],b[k],abs_tol=1.e-4) for a,b in zip(objects,targets)
            for k in ('x','y','width','length')),'实际感知序列化目标与遮挡复算不一致')
        samples.append(dict(ms=ms,ids=ids,counts=counts,s_m=pose.x-ox,lateral_m=pose.y-oy))
    return dict(layout=layout,trace=details,sweep=result,keyframes=samples)


def match_earliest(detail,marks,topic):
    objects=detail['trace']['objects']
    visible=min((e['visible'][0]['first_ms'] for e in objects.values() if e['visible']),default=None)
    sent=min((e['forwarded']['ms'] for e in objects.values() if e['forwarded']),default=None)
    require(visible==marks.get('visible') and sent==marks.get(topic),'首次观测或首次转发与原记录不符')


def pilot_check(repo,rows):
    tests=[]
    docs=[read(f) for f in (repo/DOCS/'pilot/reviews').glob('*.json')]
    for d in sorted(docs,key=lambda it:it['slot']):
        if d['slot'] not in (4,5,6):
            continue
        root=repo/PILOT/'runs'
        require(not any((root/d['run_id']/('history.db'+s)).exists() for s in ('-wal','-journal')),
                '未关闭的试跑日志')
        run=read_run(root,d['run_id'])
        m=run.manifest
        info=m['pilot']
        row=rows[info['condition_sha256']]
        require(run.status=='complete' and run.locked and m['recording']=='locked' and m['mode']=='pilot'
                and m['campaign']['versions']==INITIAL and m['campaign']['slot']==d['slot']
                and d['config']==info and info==dict(validate(m['snapshot'],m['binding'],row),
                   plan=info['plan'],admission=info['admission']) and d['audit']=='verified','多障碍试跑身份')
        detail=measure(run,row)
        match_earliest(detail,d['frames'],'forwarded_objects')
        sweep=detail['sweep']
        near=min(v['lower_m'] for k,v in sweep['minimum'].items() if k.startswith('object_'))
        counts={k:i['messages'] for k,i in detail['trace']['objects'].items() if i['messages']}
        require(sweep['frames']==d['count'] and not sweep['violations'] and not sweep['unresolved']
                and abs(near-d['extrema']['static_sweep_lower_m']['value'])<1.e-8
                and counts=={w['value']:w['count'] for w in d['statistics']['forwarded_ids']},
                '试跑净距、转发计数或扫掠与原记录不一致')
        tests.append(dict(slot=d['slot'],clause=row['clause'],token=run.run_id,cid=digest(row),
                          manifest=digest_file(run.path/'manifest.json'),review_digest=digest(d),**detail))
    require([r['clause'] for r in tests]==['Q20.1','Q20.2','Q20.6'],'试跑条件覆盖')
    return tests


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '只核对已退出实例')
    repo=ROOT.parent
    stamp=_stamp(repo)
    state=closed/'S/runs/tad-sim'
    ledger=state/'batches.sqlite'
    before=digest_file(ledger)
    with ReadLedger(state).transaction() as db:
        require(json.loads(db.execute('SELECT rules FROM batches WHERE id=?',(BATCH,)).fetchone()[0])['evidence']==stamp
                and not db.execute('SELECT count(*) FROM attempts WHERE result IS NULL').fetchone()[0],
                '原件监视值变化或待完成的尝试')
    frozen,candidates,_,_=approved(state)
    rows={digest(r):r for r in frozen if r['category']=='S02'}
    require(len(rows)==121 and all(eligible(r,candidates) for r in rows.values()),'多障碍条件覆盖')
    plan=[dict(cid=digest(r),clause=r['clause'],condition=r['id'],positions=[3*i+j for j in (1,2,3)],
               layout=arrangement(r,inputs(r)['barriers'])) for i,r in enumerate(frozen) if digest(r) in rows]
    require(Counter(r['clause'] for r in plan)=={f'Q20.{i+1}':k for i,k in enumerate((30,31,16,14,19,7,4))}
            and {n for r in plan for n in r['positions']}==set(range(271,634)),'Q20 各组或原始位置')
    pilots=pilot_check(repo,rows)
    catalog=Catalog(state,ROOT)
    records=[]
    for token,entry in catalog.entries.items():
        group=entry['campaign']
        if group['cid'] not in rows:
            continue
        result=catalog.results[token]
        require(group['batch']==BATCH and entry['result']==digest(result) and result['run_id']==token,
                '多障碍实录与原判')
        item=dict(token=token,entry=entry,platform=result['platform'],algorithm=result['algorithm'])
        if result['platform']=='通过':
            run=catalog.recorded_run(token)
            detail=measure(run,rows[group['cid']])
            original=result['review']
            match_earliest(detail,original['frames'],'forwarded')
            for key,o in detail['trace']['objects'].items():
                source=original['objects'][key]
                require((o['visible'][0]['first_ms'] if o['visible'] else None)==source.get('visible')
                        and (o['forwarded'] or {}).get('ms')==source.get('forwarded')
                        and abs(detail['sweep']['minimum']['object_'+key]['lower_m']-
                                source['clearance_lower_m']['value'])<1.e-8,'逐目标观测、转发或扫掠下界')
            item.update(detail)
        else:
            item.update(excluded=result.get('reason','平台未通过'))
        records.append(item)
    require(_stamp(repo)==stamp and digest_file(ledger)==before,'原件或台账变化')
    return dict(batch=BATCH,closed=closed.name,plan=PLAN,ledger=before,monitor=stamp,
                vehicle=digest_file(T100),layouts=plan,pilot=pilots,formal=records)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    print(json.dumps(check(parser.parse_args().closed.resolve()),ensure_ascii=False,allow_nan=False))
