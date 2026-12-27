"""复核非自动续租停派。逐条区分控制请求、执行回执与同号跟踪状态。"""
import argparse
from bisect import bisect_right
from collections import Counter
import json
from math import hypot

from formal import require,digest
from formal_archive import Catalog
from representative import EVIDENCE,ROOT,read
from representative_old_plan import STATUS

LEASE='/sim/control_lease'


def summarize(frames,states,commands,grants,spans):
    times=[v['monotonic_ns'] for v in grants]
    require(all(a<b for a,b in zip(times,times[1:])),'授权顺序异常')
    missing=[]
    reasons=Counter()
    mismatches=[]
    accepted=0
    for f in frames:
        i=bisect_right(times,f['ns'])-1
        seq=f['sequence']
        if not f['accepted']:
            require(seq==0 and f['brake']==1 and f['throttle']==0,'拒控步不是全制动')
            continue
        accepted+=1
        require(i>=0 and grants[i]['enabled'] and 0<=f['ns']-times[i]<=500_000_000,
                '实际执行前无有效授权')
        require(seq in commands and commands[seq]['ns']<=f['ns']
                and all(commands[seq][k]==f[k] for k in ('throttle','brake','steer')),
                '实收控制与施加量不符')
        f['grant']=grants[i]['sequence']
        f['status']=states.get(seq)
        if seq not in states:
            missing.append(dict(ms=f['ms'],sequence=seq,positive=f['throttle']>0))
        else:
            reasons[states[seq]['reason']]+=1
            if states[seq]['reason']!=f['summary']:
                mismatches.append(dict(ms=f['ms'],sequence=seq,summary=f['summary'],status=states[seq]))
    result=[]
    for span in spans:
        lo,hi=span['before']['ms']//50,span['after']['ms']//50
        window=frames[lo:hi+1]
        require([f['ms'] for f in window[1:-1]]==[f['ms'] for f in span['frames']]
                and not any(f['accepted'] for f in window[1:-1])
                and all(frames[j]['accepted'] and frames[j]['sequence']==span[key]['sequence']
                        for j,key in [(lo,'before'),(hi,'after')]),'拒控区间与原始回执不同步')
        drive=next((f for f in frames[hi:] if f['accepted'] and f['throttle']>0),None)
        distance=sum(hypot(a['x']-b['x'],a['y']-b['y']) for a,b in zip(window,window[1:]))
        result.append(dict(steps=window,displacement_m=distance,first_drive=drive))
    return dict(frames=len(frames),accepted=accepted,commands=len(commands),statuses=len(states),
                matched_reasons=dict(reasons),missing=missing,summary_differences=mismatches,intervals=result)


def inspect(source,n):
    from probes.pilot_readback import decode,APPLIED,CMD,stamp
    lease=read(EVIDENCE/f'lease-review-{n}.json')
    require(source.parent==ROOT/'runs' and source.resolve(strict=True)==source and
            source.name==lease['source'] and lease['slot']==n and
            read(source/'before.json')==read(source/'after.json') and not read(source/'after.json')['services'],
            '待复核来源或关闭状态异常')
    token=lease['original']
    report=lease['review']
    db=Catalog(source/'S/runs/tad-sim',ROOT)
    run=db.recorded_run(token)
    require(run.status=='complete' and run.locked and db.entries[token]==lease['entry'],'实录身份变化')
    identity=report['epoch'],token+'/1'
    topics={'motion','control','decision','world',*('wire:'+k for k in (LEASE,CMD,STATUS,APPLIED))}
    states,commands={},{}
    steps,grants=[],[]
    for f in run.frames(topics):
        t=f['sim_ms']
        require(t==50*len(steps)==f['sdk_ms'] and f['world']['epoch']==identity[0]
                and f['outputs']['applied_task']==identity[1],'帧序或任务身份错误')
        c=f['control']
        for w in f['wire'].get(STATUS,[]):
            status=json.loads(decode(w).data)
            seq=status['sequence']
            require((status['scene_epoch'],status['task_id'])==identity and seq not in states,
                    '状态跨任务、代次或重复')
            states[seq]=dict(at=t,reason=status['reason'],ns=w['monotonic_ns'])
        for name in (LEASE,CMD,APPLIED):
            messages=f['wire'].get(name,[])
            if name==APPLIED:
                require(len(messages)==1,'施加回执计数异常')
            for w in messages:
                m=decode(w)
                require((m.scene_epoch,m.task_id)==identity,'命令、执行、授权身份不符')
                if name==LEASE:
                    grants.append(dict(ms=t,sequence=m.sequence,enabled=m.enabled,monotonic_ns=w['monotonic_ns']))
                elif name==CMD:
                    require(m.sequence not in commands,'同任务控制序号重复')
                    commands[m.sequence]=dict(ns=w['monotonic_ns'],throttle=m.throttle,brake=m.brake,steer=m.steer)
                else:
                    require(stamp(m.header.stamp)==t+w['clock_origin_ms'] and m.applied_frame==1+t//50 and
                            (m.source_sequence,m.accepted,m.reason)==(c['sequence'],c['accepted'],c['reason'])
                            and all(getattr(m,k)==c[k] for k in ('throttle','brake','steer')),'执行回执不符')
                    steps.append(dict(ms=t,ns=w['monotonic_ns'],x=f['x'],y=f['y'],speed=f['speed'],
                                      summary=f.get('tracker_reason'),sequence=m.source_sequence,accepted=m.accepted,
                                      throttle=m.throttle,brake=m.brake,steer=m.steer))
    require(len(steps)==report['frames'] and digest(grants)==report['grant_digest'],'实收数或授权序列不符')
    data=summarize(steps,states,commands,grants,report['intervals'])
    require(data['accepted']==report['applied']['accepted'],'接受回执计数不符')
    return dict(slot=n,token=token,source=source.name,lease=digest(lease),**data)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source')
    cli.add_argument('slot',type=int)
    cli.add_argument('--save',action='store_true')
    args=cli.parse_args()
    data=inspect(ROOT/'runs'/args.source,args.slot)
    path=EVIDENCE/f'lease-controls-{args.slot}.json'
    if path.exists():
        require(read(path)==data,'执行或控制凭证变化')
    elif args.save:
        with path.open('x') as stream:
            json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)
            stream.write('\n')
    print(digest(data),data['commands'],data['statuses'],data['accepted'],len(data['missing']),
          sum(v['positive'] for v in data['missing']))
    for item in data['intervals']:
        drive=item['first_drive']
        print(item['displacement_m'],item['steps'][-1],drive)
