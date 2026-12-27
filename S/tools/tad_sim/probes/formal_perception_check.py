"""Q27 感知中断试跑复读。仅对已关闭的来源读取原始 ROS 消息。"""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import yaml

from adapter.scene_events import location_input
from first_trace import T100
from formal import BATCH,approved,digest,require
from formal_archive import ReadLedger
from formal_gate import DOCS,PILOT,_stamp
from formal_perception_gap import BUNDLE,check_observation,preflight,response,selected,gap_draft
from history import read_run
from pilot import INITIAL,validate
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap

TOPICS={'/perception/prediction/objects':'perception_fuse_msgs/msg/DetectedObjectArray',
        '/occupancy_grid':'nav_msgs/msg/OccupancyGrid','/segmented_cloud_pure':'sensor_msgs/msg/PointCloud2'}
LOC='/locate_type'


def fresh(o,t,origin):
    from pilot_readback import decode,stamp
    require(o['expires_ms']==t+500 and set(o['cdr_zlib'])==set(TOPICS),'观测有效期或实发消息不全')
    for topic,kind in TOPICS.items():
        msg=decode(dict(type=kind,cdr_zlib=o['cdr_zlib'][topic]))
        require(stamp(msg.header.stamp)==t+origin,'恢复后重发旧感知 '+topic)
        if topic=='/perception/prediction/objects':
            require(not msg.objects,'空场目标')
        elif topic=='/occupancy_grid':
            require(len(msg.data)==msg.info.width*msg.info.height>0 and not any(msg.data),'空场栅格')
        else:
            require(not len(msg.data),'空场点云')


def evidence(run,review,row):
    from first_wire import LD,APPLIED
    from pilot_readback import decode,stamp
    draft=gap_draft(row)
    command=draft['events']['q27_gap']['actions']['interrupt']['command']
    first=review['frames']['interrupted']
    end=first+command['frames']*50
    require(end==review['frames']['recovered'] and review['triggered'],'试跑恢复时刻')
    prior=None
    frames=[]
    actions=[]
    changes=[]
    decisions={}
    channels={'motion','world','control','observation','decision',*('wire:'+k for k in (LD,APPLIED,LOC))}
    for i,f in enumerate(run.frames(channels)):
        t=i*50
        w=f['world']
        require(f['sim_ms']==f['sdk_ms']==w['ms']==t and w['token']==run.run_id,'时钟或试跑代号')
        sim=location_input(draft['added'],SimpleNamespace(x=f['x'],y=f['y']))
        require(sim==f['location_input'],'模拟定位区')
        loc,=f['wire'][LOC]
        require(loc['source']=='S.tx' and decode(loc).data==sim['code'],'模拟定位输入')
        if not changes or changes[-1]['code']!=sim['code']:
            changes.append(dict(ms=t,code=sim['code'],s=f['x']-150.))
        actions.extend(w['results'])
        o=f['observation']
        check_observation(o,t,first,end)
        if t==first:
            require(prior<190<=f['x'] and 367<=f['y']<=373,'未越过中断触发线')
        prior=f['x']
        if t in (first-50,end):
            fresh(o,t,f['outputs']['clock_origin_ms'])
        if first-1000<=t<=end+1000:
            for rec in f['wire'].get(LD,[]):
                msg=decode(rec)
                source=round(msg.header.timestamp*1000)-rec['clock_origin_ms']
                require(rec['source']=='S.rx' and source<=t,'决策来源或时间')
                b=msg.behavior_decision
                decisions[source,msg.header.seq]=(b.decision_valid,b.decision_reason,b.need_stop)
        if first-50<=t<=end+1000:
            require(sim['code']==2,'模拟定位在感知中断时改变')
            ld=f['outputs']['ld']
            require(ld and decisions.get((ld['sdk_ms'],ld['seq']))==(ld['valid'],ld['reason'],ld['stop']),
                    '原始决策与实录对应关系')
            rec,=f['wire'][APPLIED]
            receipt=decode(rec)
            c=f['control']
            require(rec['source']=='S.tx' and stamp(receipt.header.stamp)-rec['clock_origin_ms']==t
                    and (receipt.scene_epoch,receipt.task_id,receipt.applied_frame)==(w['epoch'],run.run_id+'/1',i+1)
                    and (receipt.source_sequence,receipt.accepted,receipt.reason)==(c['sequence'],c['accepted'],c['reason'])
                    and all(getattr(receipt,k)==c[k] for k in ('brake','steer','throttle')),'执行回执')
            frames.append(f)
    require(i+1==run.manifest['frame_count'] and [a['code'] for a in changes]==[0,2,0]
            and len(actions)==1 and actions[0]['origin']=='event' and actions[0]['command']==command
            and not actions[0]['error'] and actions[0]['scene_epoch']==w['epoch']
            and actions[0]['trigger_ms']==actions[0]['dispatch_ms']==actions[0]['effective_ms']==first,
            '定位边界、动作或帧数')
    result=response(frames,first,end)
    for t in {first-50,first,end-50,end,*[m['ms'] for m in result['changes']]}:
        sample=run.at(t,observed=True)
        require(sample['status']=='ok' and not sample['gaps'] and sample['sample_ms']==t,'恢复过程回放')
    return dict(frames=i+1,location=changes,interrupted_ms=first,fresh_ms=end,response=result)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅检查已关闭实例')
    repo=ROOT.parent
    state=closed/'S/runs/tad-sim'
    stamp=_stamp(repo)
    source=state/'batches.sqlite'
    before=digest_file(source)
    with ReadLedger(state).transaction() as db:
        require(json.loads(db.execute('SELECT rules FROM batches WHERE id=?',(BATCH,)).fetchone()[0])['evidence']==stamp,
                '试跑监视值变化')
    rows=approved(state)[0]
    site=SiteMap.load(state,BUNDLE)
    data=preflight(site,rows,yaml.safe_load(T100.read_bytes())['envelope_m'])
    eligible={digest(r):r for r in rows if selected(r)}
    docs=[json.loads(p.read_bytes()) for p in (repo/DOCS/'pilot/reviews').glob('*.json')]
    checks=[]
    for d in sorted(docs,key=lambda v:v['slot']):
        if d['slot'] not in (25,26,27,29):
            continue
        root=repo/PILOT/'runs'
        require(not any((root/d['run_id']/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑未关闭')
        run=read_run(root,d['run_id'])
        m=run.manifest
        info=m['pilot']
        row=eligible[info['condition_sha256']]
        require(run.status=='complete' and run.locked and m['recording']=='locked' and m['mode']=='pilot'
                and m['campaign']['versions']==INITIAL and m['campaign']['slot']==d['slot']
                and info==d['config']==dict(validate(m['snapshot'],m['binding'],row),
                                           plan=info['plan'],admission=info['admission'])
                and m['binding']['observation']['hz']==20 and m['step_ms']==50
                and m['snapshot']['map_sha256']==site.bundle.map_sha256
                and m['snapshot']['xodr_sha256']==site.bundle.xodr_sha256,'感知中断试跑身份')
        if d['slot']==27:
            require(d['audit']=='missing' and len(d['gaps'])==1 and d['gaps'][0]['channel']=='diagnostics'
                    and d['gaps'][0]['sim_ms']==m['last_ms'],'原试跑末步缺证')
        else:
            require(d['audit']=='verified' and not d['gaps'],'试跑审计状态')
        checks.append(dict(slot=d['slot'],audit=d['audit'],gaps=d['gaps'],cid=digest(row),token=run.run_id,
                           manifest=digest_file(run.path/'manifest.json'),review_digest=digest(d),
                           **evidence(run,d,row)))
    require([(r['slot'],r['response']['during']['frames']) for r in checks]==[(25,2),(26,10),(27,40),(29,40)]
            and checks[-2]['cid']==checks[-1]['cid'] and digest_file(source)==before and _stamp(repo)==stamp,
            '试跑覆盖、补测或原件')
    return dict(data,closed=closed.name,monitor=stamp,pilot=checks)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    print(json.dumps(check(parser.parse_args().closed.resolve()),ensure_ascii=False,allow_nan=False))
