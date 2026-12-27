"""独立复查代表集的同任务墙钟过期，读取每步控制请求、执行及实际授权。"""
import argparse
from collections import Counter
import json

from formal import approved, digest, require
from formal_archive import Catalog
from formal_lease import intervals
from formal_writer import completion
from release_store import digest_file
from representative import EVIDENCE, ROOT, read
from representative_evidence import configuration


def reconstruct(run,epoch,incident):
    from probes.pilot_readback import wire,decode,stamp,APPLIED,CMD
    lease='/sim/control_lease'
    task=run.run_id+'/1'
    commands,marks,counts={},{},dict(gate=Counter())
    grants,samples=[],[]
    idle_gap=[]
    topics={'motion','control','navigation','world','decision','wire:'+CMD,'wire:'+APPLIED,'wire:'+lease}
    for f in run.frames(topics):
        t=f['sim_ms']
        world=f['world']
        require(t==f['sdk_ms']==world['ms'] and world['token']==run.run_id and world['epoch']==epoch
                and not f['manual_requests'] and not f['fixed_inputs'] and not f['tuning']['events']
                and not f['navigation']['commands'] and not f['navigation'].get('requested')
                and f['navigation']['task']==task,'原始时钟、身份、干预或导航异常')
        wire(dict(f,wire={k:f['wire'].get(k,[]) for k in (CMD,APPLIED)}),counts,commands,marks)
        for rec in f['wire'].get(lease,[]):
            msg=decode(rec)
            ms=stamp(msg.header.stamp)-rec['clock_origin_ms']
            if grants and t-grants[-1]['ms']!=100:
                # 模块同步回读发生在发任务之前。实录只证实这里有一次未使能的 150 ms 间隔。
                require(not idle_gap and t-grants[-1]['ms']==150 and not msg.enabled
                        and not any(g['enabled'] for g in grants) and f['speed']==0.,
                        '起步后、已授权或非单次的租约时间异常')
                idle_gap.append(t-50)
            require(rec['source']=='S.tx' and ms==t==rec['sdk_ms']==rec['observed_sdk_ms'] and
                    msg.scene_epoch==epoch and msg.task_id==task and msg.sequence==len(grants)+1 and
                    (not grants or grants[-1]['ms']<t and grants[-1]['monotonic_ns']<rec['monotonic_ns']),
                    '授权身份、序号或时钟不连续')
            grants.append(dict(ms=t,sequence=msg.sequence,enabled=msg.enabled,monotonic_ns=rec['monotonic_ns']))
        samples.append({k:f[k] for k in ('sim_ms','speed','collision','control','outputs')})
    data=intervals(samples,run.run_id,incident['control_rejections'])
    expected=[]
    for t in range(0,len(samples)*50,50):
        if t not in idle_gap and (not expected or t-expected[-1]>=100):
            expected.append(t)
    require(sum(counts['gate'].values())==data['frames']==run.manifest['frame_count']
            and [g['ms'] for g in grants]==expected,'执行回执或租约收尾缺失')
    for span in data['intervals']:
        first,last=span['first'],span['last']
        group=[g for g in grants if g['ms']<first][-2:]+[g for g in grants if first<=g['ms']<=last]
        gaps=[(b['monotonic_ns']-a['monotonic_ns'])/1e6 for a,b in zip(group,group[1:])]
        require(len(group)>=3 and all(g['enabled'] for g in group) and max(gaps)>500,
                '异常期间授权中断或无超过墙钟时限的发布间隔')
        span.update(grants=group,wall_intervals_ms=gaps)
    gaps=[(b['monotonic_ns']-a['monotonic_ns'])/1e6 for a,b in zip(grants,grants[1:])]
    return dict(data,epoch=epoch,grants=len(grants),applied=dict(counts['gate']),
                grant_digest=digest(grants),max_gap_ms=max(gaps),over_500=sum(x>500 for x in gaps),
                terminal_recovered=True,inactive_skip_ms=idle_gap)


def inspect(source,slot):
    state=source/'S/runs/tad-sim'
    incident=read(state/f'incident-{slot}.json')
    token=incident['original']
    require(source.parent==ROOT/'runs' and source.resolve(strict=True)==source and
            read(source/'before.json')==read(source/'after.json') and not read(source/'after.json')['services']
            and (source/'pause').is_file() and source.name==incident['source'] and slot==incident['slot']
            and incident['renewal_only'] is False and incident==read(source/f'verified/position-{slot}.json'),
            '停派来源、关闭或凭证不符')
    catalog=Catalog(state,ROOT)
    entry=catalog.entries[token]
    run=catalog.recorded_run(token)
    result=catalog.results[token]
    require(run.locked and run.status=='complete' and entry['slot']==slot and entry['origin']==source.name
            and entry['manifest']==digest_file(run.path/'manifest.json')
            and entry['result']==digest(result)==incident['result_sha256'] and entry['archive']==incident['archive_sha256']
            and result['platform']==result['algorithm']=='证据不足' and result['audit']=='verified'
            and result['completion']==completion(run) and not result.get('gaps') and not result.get('drift')
            and all(result['completion'][k]['blocked']==result['completion'][k]['blocked_us']==0 for k in ('sdk','diagnostics'))
            and not result['outcome']['collision'] and result['reason']==result['halt']
            and result['halt'].rstrip().endswith('运动中拒控或任务错配'),'锁定原件、原判或双路收尾异常')
    row,=[r for r in approved(state)[0] if digest(r)==entry['campaign']['cid']]
    setup=configuration(run,row)
    review=reconstruct(run,setup['epoch'],incident)
    return dict(kind='lease_review',source=source.name,slot=slot,original=token,original_digest=digest(incident),
                result_sha256=digest(result),completion=result['completion'],entry=entry,
                review=dict(review,setup_digest=digest(setup)))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('slot',type=int)
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    document=inspect(ROOT/'runs'/args.source,args.slot)
    dst=EVIDENCE/f'lease-review-{args.slot}.json'
    if dst.exists():
        require(read(dst)==document,'复核凭证变化')
    elif args.save:
        with dst.open('x') as f:
            json.dump(document,f,ensure_ascii=False,indent=2,allow_nan=False)
    r=document['review']
    print(digest(document),r['frames'],r['rejected_in_motion'],r['grants'],r['max_gap_ms'],r['over_500'])
    for item in r['intervals']:
        print(item['before'],item['first'],item['last'],item['after'],item['wall_intervals_ms'][:8])
