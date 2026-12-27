"""将停派实录中的实际控制、模块健康与紧停标记按消息序号和原始时刻分别核对。"""
import argparse
from collections import Counter
import json

from review_index import HERE, EVIDENCE, check, read, sha, source_directory

HEALTH='/sim/module_health'
TRAJECTORY='/trajectory_infos'
APPLIED='/sim/applied_control'


def scan(frames,decode):
    latest={}
    faults=[]
    recovered={}
    braking=[]
    stale=[]
    denials=[]
    issues=set()
    seen=set()
    counts=Counter()
    for index,f in enumerate(frames):
        t=f['sim_ms']
        check(t==index*50==f['sdk_ms'],'告警时序缺帧')
        c=f['control']
        raw=f['wire']
        applied,=raw[APPLIED]
        check(applied['sdk_ms']==t and applied['sequence'] not in seen,'执行回执重复或错位')
        seen.add(applied['sequence'])
        if not c['accepted'] and (c['lease_age']['confirming_renewal'] or c['lease_age']['wall_only_expired']):
            denials.append(dict(ms=t,ns=applied['monotonic_ns'],wire=applied['sequence'],speed=f['speed']))
        if f['tracker_reason']=='stale_trajectory':
            if not stale or stale[-1]['last']!=t-50:
                stale.append(dict(first=t,last=t))
            stale[-1]['last']=t
        severe=set()
        for mark in f['safety_events']:
            seq=mark['sequence']
            topic=mark['topic']
            check(seq not in seen,'安全标记重复')
            seen.add(seq)
            msg,=[m for m in raw.get(topic,[]) if m['sequence']==seq]
            if (mark['reason'],topic)==('emergency_stop',TRAJECTORY):
                check(msg['source']=='S.rx','紧停轨迹来源')
                braking.append(dict(ms=t,wire=seq))
            elif (mark['reason'],topic)==('severe',HEALTH):
                severe.add(seq)
            else:
                raise ValueError('其他安全事件须单独核实')
        for wire in raw.get(HEALTH,[]):
            h=decode(wire)
            name=h.module_id
            previous=latest.get(name)
            check(wire['source']=='S.monitor' and wire['type']=='module_diagnostics/msg/ModuleHealth'
                  and 0<h.published_monotonic_ns<=wire['monotonic_ns'],'模块观测来源或发布时间异常')
            check(not previous or (previous['instance']==h.source_instance_id and
                  previous['sequence']<h.snapshot_sequence and previous['published_ns']<h.published_monotonic_ns),
                  '模块实例变化或快照倒序')
            counts[name]+=1
            active=[dict(id=i.event_id,code=i.code,detected_ns=i.detected_monotonic_ns) for i in h.issues if i.active]
            latest[name]=dict(ms=t,wire=wire['sequence'],sequence=h.snapshot_sequence,epoch=h.scene_epoch,
                              instance=h.source_instance_id,health=h.health,published_ns=h.published_monotonic_ns,
                              received_ns=wire['monotonic_ns'],active=active)
            # 与录制时两个独立触发条件逐条对账。总状态 UNKNOWN 也能带活动严重问题。
            high=[dict(id=i.event_id,severity=i.severity) for i in h.issues if i.active and i.severity>=2]
            flagged=wire['sequence'] in severe
            check(flagged==(h.health=='FAULT' or bool(high)),'严重标记与原始健康状态不符')
            if flagged:
                severe.remove(wire['sequence'])
                item=dict(latest[name],module=name)
                if h.health!='FAULT':
                    item['severe_by_issue']=high
                faults.append(item)
                for i in active:
                    if i['code']=='WORK_PROGRESS_STALE':
                        issues.add(i['id'])
            for i in h.issues:
                if i.event_id in issues and not i.active:
                    recovered.setdefault(i.event_id,dict(ms=t,wire=wire['sequence'],module=name))
        check(not severe,'严重健康标记缺原件')
    return dict(frames=index+1,health_counts=dict(counts),final=latest,severe=faults,
                work_stalls=sorted(issues),first_inactive=recovered,lease_denied=denials,
                tracker_stale=stale,emergency_messages=braking)


def inspect(source,slot):
    from history import read_run
    from probes.pilot_readback import decode
    ck=read(EVIDENCE/f'checkpoint-R1-{source}.json')
    item,=[r for r in ck['records'] if r['slot']==slot]
    token=item['token']
    origin=source_directory(item['source'])
    root=origin/'S/runs/tad-sim/runs'
    run=read_run(root,token)
    check(ck['source']==source and not ck['pending_attempts'] and ck['before_after_equal']
          and run.locked and run.status=='complete' and run.run_id==token
          and run.manifest['campaign']['slot']==slot and item['manifest_sha256']==sha((root/token/'manifest.json').read_bytes()),
          '关闭实录与位置不符')
    data=scan(run.frames({'motion','control','decision',*('wire:'+k for k in (APPLIED,TRAJECTORY,HEALTH))}),decode)
    check(data['frames']==run.manifest['frame_count'],'告警复核未抵达终帧')
    return dict(source=source,slot=slot,record=item,**data)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('slot',type=int)
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    data=inspect(args.source,args.slot)
    path=HERE/f'diagnostics-{args.slot}.json'
    if path.exists():
        check(read(path)==data,'告警证据变化')
    elif args.save:
        with path.open('x',encoding='utf-8') as stream:
            json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)
    print(data['slot'],data['frames'],len(data['severe']),len(data['work_stalls']),len(data['first_inactive']),
          len(data['emergency_messages']),data['tracker_stale'])
