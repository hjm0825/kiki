"""与控制拒收区间分开核查所有授权发送间隔，包括发车前尚未使能的区间。"""
import argparse
import json

from formal import digest,require
from formal_archive import Catalog
from representative import EVIDENCE,ROOT,read


def inspect(source,slot):
    from probes.pilot_readback import decode,stamp
    info=read(EVIDENCE/f'lease-review-{slot}.json')
    require(info['source']==source.name and info['slot']==slot and source.parent==ROOT/'runs'
            and source.resolve(strict=True)==source and read(source/'before.json')==read(source/'after.json')
            and not read(source/'after.json')['services'],'续租复核来源或关闭凭据错误')
    task=info['original']+'/1'
    report=info['review']
    store=Catalog(source/'S/runs/tad-sim',ROOT)
    run=store.recorded_run(info['original'])
    require(run.locked and run.status=='complete' and store.entries[run.run_id]==info['entry'],
            '授权原件未锁定或与原复核不一致')
    channel='/sim/control_lease'
    grants,steps=[],[]
    for f in run.frames({'motion','control','world','navigation','wire:'+channel}):
        t=f['sim_ms']
        require(t==50*len(steps)==f['sdk_ms'] and f['world']['epoch']==report['epoch']
                and f['navigation']['task']==task,'间隔内存在错帧或任务变动')
        c=f['control']
        steps.append(dict(ms=t,accepted=c['accepted'],speed=f['speed'],sequence=c['sequence'],
                          throttle=c['throttle'],brake=c['brake']))
        for r in f.get('wire',{}).get(channel,[]):
            m=decode(r)
            require(r['source']=='S.tx' and m.task_id==task and m.scene_epoch==report['epoch']
                    and m.sequence==len(grants)+1 and stamp(m.header.stamp)-r['clock_origin_ms']==t
                    and r['observed_sdk_ms']==r['sdk_ms']==t,'发送身份、顺序或时间不符')
            grants.append(dict(ms=t,sequence=m.sequence,enabled=m.enabled,monotonic_ns=r['monotonic_ns']))
    require(len(steps)==report['frames'] and len(grants)==report['grants']
            and digest(grants)==report['grant_digest'],'帧数、授权总数或原始序列变化')
    gaps=[]
    for a,b in zip(grants,grants[1:]):
        dt=b['monotonic_ns']-a['monotonic_ns']
        require(dt>0 and b['ms']>a['ms'],'授权时钟倒退')
        if dt>500_000_000:
            gaps.append(dict(before=a,after=b,elapsed_ns=dt,steps=steps[a['ms']//50:b['ms']//50+1]))
    require(len(gaps)==report['over_500'] and max(g['elapsed_ns'] for g in gaps)/1e6==report['max_gap_ms'],
            '授权超时数量或峰值不同')
    return dict(lease=digest(info),grants=len(grants),enabled=sum(g['enabled'] for g in grants),gaps=gaps)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('slot',type=int)
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    data=inspect(ROOT/'runs'/args.source,args.slot)
    path=EVIDENCE/f'lease-gaps-{args.slot}.json'
    if path.exists():
        require(read(path)==data,'间隔复核凭证变化')
    elif args.save:
        with path.open('x') as file:
            json.dump(data,file,ensure_ascii=False,indent=2,allow_nan=False)
    print(digest(data),data['grants'],data['enabled'])
    for gap in data['gaps']:
        print(gap['elapsed_ns'],gap['before']['enabled'],gap['after']['enabled'],gap['steps'])
