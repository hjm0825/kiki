"""多段续租事故须在原实例退出后另行复核。这里不参与运行时自动补测。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys
import time

from formal import BATCH, digest, require
from history import read_run


def intervals(samples,token,expected):
    """保留制动到静止时仍被门控的帧，不能跨过间隙查找最近的通过帧。"""
    spans=[]
    prior=active=None
    moving=[]
    count=0
    for f in samples:
        t=f['sim_ms']
        c=f['control']
        task=token+'/1'
        require(t==count*50 and f['outputs']['applied_task']==task and not f['collision']
                and math.isfinite(f['speed']), '帧序、任务或碰撞')
        count+=1
        age=c['lease_age']
        wall=age['wall_ms']
        sim=age['sim_ms']
        limit=age['wall_only_expired']
        renewal=age['confirming_renewal']
        if prior is None and not c['accepted']:
            require(abs(f['speed'])<=.05 and c['reason']=='control_not_allowed','起步前拒控')
            continue
        require(math.isfinite(wall) and math.isfinite(sim) and 0<=sim<=500 and wall>=0
                and limit==(wall>500),'控制时限')
        if c['accepted']:
            seq=c['sequence']
            require(not (limit or renewal) and c['reason']=='accepted' and type(seq) is int
                    and seq>0 and (prior is None or seq>=prior['sequence']),'正常控制回执')
            prior=dict(ms=t,sequence=seq)
            if active:
                require(seq>active['before']['sequence'] and active['last']+50==t,'恢复控制序号或时刻')
                active['after']=prior
                spans.append(active)
                active=None
            continue
        require(c['reason']=='control_not_allowed' and c['sequence']==0 and (limit or renewal)
                and (c['brake'],c['throttle'],c['steer'])==(1,0,0),'非续租拒控或未全制动')
        if not active:
            require(t==prior['ms']+50,'拒控前缺控制')
            active=dict(before=prior,first=t,frames=[])
        if abs(f['speed'])>.05:
            moving.append(dict(ms=t,command=c,speed=f['speed'],applied_task=task))
        active['last']=t
        active['frames'].append(dict(ms=t,speed=f['speed'],**age))
    require(not active and spans and moving and moving==[
            {k:x[k] for k in ('ms','command','speed','applied_task')} for x in expected],
            '拒控未恢复、缺失或与原件不符')
    return dict(frames=count,rejected_in_motion=len(moving),intervals=spans)


def wire_review(run,incident):
    from pilot_readback import wire, decode, CHANNELS, stamp
    from formal_review import readback
    epoch=readback(run)['epoch']
    commands,marks={},{}
    counts={k:Counter() for k in ('widths','rules','gp','lp','gate','forwarded_ids','distance_m')}
    lease='/sim/control_lease'
    task=run.run_id+'/1'
    grants=[]
    def samples():
        for f in run.frames(CHANNELS|{'wire:'+lease}):
            t=f['sim_ms']
            w=f['world']
            require(t==f['sdk_ms']==w['ms'] and w['token']==run.run_id and w['epoch']==epoch
                    and not f['manual_requests'] and not f['fixed_inputs'] and not f['tuning']['events'],
                    '时钟、场次、干预或参数变动')
            wire(f,counts,commands,marks)
            for row in f['wire'].get(lease,[]):
                msg=decode(row)
                ms=stamp(msg.header.stamp)-row['clock_origin_ms']
                require(row['source']=='S.tx' and row['sdk_ms']==ms==t and msg.scene_epoch==epoch
                        and msg.task_id==task and msg.sequence==len(grants)+1
                        and (not grants or grants[-1]['ms']<ms and
                             grants[-1]['monotonic_ns']<row['monotonic_ns']),'租约对应关系、时刻或序号')
                grants.append(dict(ms=t,sequence=msg.sequence,enabled=msg.enabled,monotonic_ns=row['monotonic_ns']))
            yield f
    data=intervals(samples(),run.run_id,incident['control_rejections'])
    require(sum(counts['gate'].values())==data['frames']==run.manifest['frame_count'],'逐步控制回执')
    for item in data['intervals']:
        first,last=item['first'],item['last']
        before=[g for g in grants if g['ms']<first][-2:]
        after=[g for g in grants if first<=g['ms']<=last]
        group=before+after
        require(len(before)==2 and after and all(g['enabled'] for g in group)
                and all(b['ms']-a['ms']==100 for a,b in zip(group,group[1:])),'拒控前后授权缺失或不连续')
        gaps=[(b['monotonic_ns']-a['monotonic_ns'])/1e6 for a,b in zip(group,group[1:])]
        require(max(gaps)>500,'未核实发布间隔超过 500 ms')
        item.update(grants=group,wall_intervals_ms=gaps)
    return dict(data,epoch=epoch,grants=len(grants),applied=dict(counts['gate']))


def inspect(source,slot):
    """从原停派、原始双流、控制请求与执行回执分别得到结论。"""
    from formal_archive import Catalog
    from formal_incident import evidence
    root=Path(__file__).resolve().parents[2]
    state=source/'S/runs/tad-sim'
    require((source/'after.json').read_bytes()==(source/'before.json').read_bytes()
            and (source/'pause').is_file(),'源实例未关闭或保护对象变化')
    incident=json.loads((state/f'incident-{slot}.json').read_bytes())
    require(incident.get('write_queue') and incident['source']==source.name and incident['slot']==slot
            and incident==evidence(state,slot),'异步停派与原始凭证')
    catalog=Catalog(state,root)
    token=incident['original']
    result=catalog.results[token]
    item=catalog.entries[token]
    completion=result['completion']
    require(item['origin']==source.name and item['slot']==slot and not result.get('gaps')
            and result['halt']==result['reason'] and result['halt'].rstrip().endswith('运动中拒控或任务错配')
            and not result['outcome']['collision'] and not result.get('drift') and
            all(completion[k]['blocked']==completion[k]['blocked_us']==0 for k in ('sdk','diagnostics')),
            '不是已核实的单一续租异常')
    run=catalog.recorded_run(token)
    prefix=root/'runs/tad-sim/modules/P1_Planning/install'
    proc=subprocess.run(['bash','-ec','''
        source /opt/ros/humble/setup.bash
        COLCON_CURRENT_PREFIX="$1" source "$1/local_setup.bash"
        export PYTHONPATH="$2/tools/tad_sim/probes:$2/maps:$2:$PYTHONPATH"
        exec "$3" -B "$4" --wire "$5"
        ''','--',prefix,root,sys.executable,__file__,run.path],
        input=json.dumps(incident),capture_output=True,text=True,timeout=300)
    require(proc.returncode==0,'原始消息复查 '+proc.stderr[-850:])
    return dict(kind='lease_review',original=token,slot=slot,source=source.name,original_digest=digest(incident),
                result_sha256=digest(result),completion=completion,entry=item,review=json.loads(proc.stdout))


def link(ledger,source,document,check):
    slot=document['slot']
    state=ledger.path.parent
    require(document.get('kind')=='lease_review' and document==inspect(source,slot),'独立复核不符')
    with ledger.transaction() as db:
        item=db.execute('SELECT * FROM slots WHERE slot=? AND batch=?',(slot,BATCH)).fetchone()
        require(item and digest(json.loads(item['result']))==document['result_sha256']
                and not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone()
                and not db.execute('SELECT 1 FROM formal_repairs WHERE original=?',(slot,)).fetchone(),
                '停派位置、未决尝试或重复关联')
    probes=[]
    for _ in range(5):
        time.sleep(5)
        probes.append(check(state,200))
        if len(probes)>=2 and all(p['ok'] for p in probes[-2:]):
            break
    require(len(probes)>=2 and all(p['ok'] for p in probes[-2:]),'未连续两轮通过写入核验')
    basis=dict(original=document['original'],original_digest=document['original_digest'],
               lease_review=document,probes=probes,
               remedy='原件复查同任务连续授权、全制动与控制恢复。双路完整，冷却并连续两轮核验，保留原判另行复测。')
    retry=ledger.repair_formal(slot,document['original'],json.dumps(basis,ensure_ascii=False))
    with (state/'repair.json').open('x') as stream:
        json.dump(dict(basis,retry_slot=retry),stream,ensure_ascii=False,indent=2)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('path',type=Path)
    parser.add_argument('--slot',type=int)
    parser.add_argument('--wire',action='store_true')
    args=parser.parse_args()
    path=args.path.resolve(strict=True)
    if args.wire:
        value=wire_review(read_run(path.parent,path.name),json.load(sys.stdin))
    else:
        value=inspect(path,args.slot)
    print(json.dumps(value,ensure_ascii=False,allow_nan=False))
