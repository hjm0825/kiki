"""973 停派原件的独立复核。末段明确记为未恢复，不能进入自动补测。"""
from collections import Counter
import math
from formal import approved,digest,require
from formal_archive import Catalog
from formal_lease import intervals
from representative import ROOT,read
from representative_evidence import configuration
from release_store import digest_file


def blocked_tail(samples,token,expected):
    """闭合区间复用原规则。只允许 973 已知的静止末段没有后续控制。"""
    split=max(i for i,f in enumerate(samples) if f['control']['accepted'])+1
    result=intervals(samples[:split],token,expected)
    final=samples[split:]
    require(len(samples)==3645 and split==3587 and len(final)==58 and
            result['rejected_in_motion']==12,'末段边界或运动拒控不符')
    previous=samples[split-1]
    seq=previous['control']['sequence']
    tail=dict(before=dict(ms=previous['sim_ms'],sequence=seq),first=split*50,
              last=182200,after=None,frames=[])
    require(previous['speed']==0,'拒控前未停稳')
    for i,f in enumerate(final,split):
        t=f['sim_ms']
        c=f['control']
        age=c['lease_age']
        wall,sim=age['wall_ms'],age['sim_ms']
        require(t==i*50 and f['speed']==0 and not f['collision'] and
                f['outputs']['applied_task']==token+'/1' and c['accepted'] is False and
                c['reason']=='control_not_allowed' and c['sequence']==0 and
                (c['brake'],c['throttle'],c['steer'])==(1,0,0) and
                age['wall_only_expired'] is False and age['confirming_renewal'] is True and
                0<=wall<=500 and 0<=sim<=500,'末段不是连续静止、同任务、续租确认中全制动')
        tail['frames'].append(dict(ms=t,speed=f['speed'],**age))
    result['intervals'].append(tail)
    result.update(frames=len(samples),terminal_recovered=False)
    return result


def check_grants(grants,samples):
    require(len(grants)==1823 and len(samples)==3645 and
            all(g['ms']==i*100 and g['sequence']==i+1 and g['enabled'] is (i>=23)
                for i,g in enumerate(grants)),'授权缺漏或有效区间不符')
    gaps=[(b['monotonic_ns']-a['monotonic_ns'])/1e6 for a,b in zip(grants,grants[1:])]
    require(all(gap>0 for gap in gaps),'授权单调时间')
    for i,f in enumerate(samples):
        c=f['control']
        # 先执行上步已收到的授权，再发布本步授权。最后一次没有后续仿真步。
        if i<47:
            require(not c['accepted'] and abs(f['speed'])<=.05,'未授权起步')
            continue
        index=(i-1)//2
        age=c['lease_age']
        delayed=index>23 and gaps[index-1]>500
        require(math.isclose(age['sim_ms'],(i-1)*50-grants[index]['ms'],abs_tol=1e-6)
                and 0<=age['wall_ms']<=500 and not age['wall_only_expired'] and
                age['confirming_renewal'] is delayed and c['accepted'] is not delayed,
                '同任务发布间隔与下一步实测确认状态不符')
    return dict(intervals=len(gaps),over_500_ms=sum(g>500 for g in gaps),
                peak_ms=max(gaps),first_enabled_ms=2300,first_applied_ms=2350,
                last_grant_applied=False)


def inspect():
    from probes.pilot_readback import wire,decode,stamp,APPLIED,CMD
    source=ROOT/'runs/s-q11-yo2qfkhd'
    state=source/'S/runs/tad-sim'
    incident=read(state/'incident-973.json')
    token=incident['original']
    require(read(source/'before.json')==read(source/'after.json') and
            not read(source/'after.json')['services'] and (source/'pause').is_file() and
            token=='1a74edfd239b47b1bd15d5f4daa177ac' and incident['renewal_only'] is False and
            digest(incident)=='fdd0bd14525ced20d6b2ed928c7edf335ebaeccab03314d53f71a42c33138bf0' and
            incident==read(source/'verified/position-973.json'),'停派证据不符')
    catalog=Catalog(state,ROOT)
    item=catalog.entries[token]
    run=catalog.recorded_run(token)
    result=catalog.results[token]
    require(run.locked and run.status=='complete' and item['slot']==973 and item['origin']==source.name
            and item['manifest']==digest_file(run.path/'manifest.json') and
            item['result']==digest(result)==incident['result_sha256'] and item['archive']==incident['archive_sha256']
            and digest(result['completion'])=='deaf57b8a55e400470600bba030c71ffea71b4aa3ebbaa6d6ab204a2d62696e9'
            and not result.get('gaps') and not result['outcome']['collision'] and not result.get('drift')
            and result['reason']==result['halt'] and result['halt'].rstrip().endswith('运动中拒控或任务错配'),
            '锁定原件、结果或双路收尾')
    rows=approved(state)[0]
    row,=[v for v in rows if digest(v)==item['campaign']['cid']]
    setup=configuration(run,row)
    epoch=setup['epoch']
    commands,marks,counts={},{},dict(gate=Counter())
    lease='/sim/control_lease'
    task=token+'/1'
    grants,samples=[],[]
    for f in run.frames({'motion','control','navigation','world','decision','wire:'+CMD,'wire:'+APPLIED,'wire:'+lease}):
        t=f['sim_ms']
        world=f['world']
        require(t==f['sdk_ms']==world['ms'] and world['token']==token and world['epoch']==epoch and
                not f['manual_requests'] and not f['fixed_inputs'] and not f['tuning']['events'] and
                not f['navigation']['commands'] and not f['navigation'].get('requested'),'时钟、身份或干预')
        wire(dict(f,wire={k:f['wire'].get(k,[]) for k in (CMD,APPLIED)}),counts,commands,marks)
        for rec in f['wire'].get(lease,[]):
            msg=decode(rec)
            ms=stamp(msg.header.stamp)-rec['clock_origin_ms']
            require(rec['source']=='S.tx' and ms==t==rec['sdk_ms'] and msg.scene_epoch==epoch and
                    msg.task_id==task,'授权身份和时钟')
            grants.append(dict(ms=t,sequence=msg.sequence,enabled=msg.enabled,monotonic_ns=rec['monotonic_ns']))
        samples.append({k:f[k] for k in ('sim_ms','speed','collision','control','outputs')})
    data=blocked_tail(samples,token,incident['control_rejections'])
    require(sum(counts['gate'].values())==data['frames']==run.manifest['frame_count'],'回执数量')
    stats=check_grants(grants,samples)
    for span in data['intervals']:
        start,end=span['first'],span['last']
        group=grants[(start-50)//100-1:end//100+1]
        gaps=[(b['monotonic_ns']-a['monotonic_ns'])/1e6 for a,b in zip(group,group[1:])]
        require(all(g['enabled'] for g in group) and group[1]['ms']==start-50 and gaps[0]>500,
                '拒控首个授权间隔未超限')
        span.update(grants=group,wall_intervals_ms=gaps)
    review=dict(data,epoch=epoch,grants=len(grants),applied=dict(counts['gate']),grant_timing=stats,
                grant_digest=digest(grants),setup_digest=digest(setup))
    return dict(kind='lease_review',original=token,slot=973,source=source.name,original_digest=digest(incident),
                result_sha256=digest(result),completion=result['completion'],entry=item,review=review)
