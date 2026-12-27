"""只读核对 4265。保留跨周期实收顺序及证据不足原判，不改受检资料。"""
import argparse
from collections import Counter
from datetime import datetime,timedelta
from heapq import merge
import json
from pathlib import Path
import re

from block_boundary import bounds
from block_review import callback_order,counter_log,freeze,movement,pause_due
from review_index import check,digest,read,sha,source_directory
from wait_order_trace import CID,TYPES,read_monitors
from wait_pause_review import monitor,order_context,pause_logs
from wait_terminal_review import CODE,WAIT,ZONE,log_window,parse

SLOT=4265
SOURCE='s-q11-9hra2esd'
TOKEN='3acb9b3e17bf43c9964569bdad520238'
WARNING='导航错误码或等待到达顺序不符'
RAW_DIGEST='c1f06ebaafd2020a7ba10187124fb80b0429355c20286b44b18e40c6204ce9d3'


def order(cycles,errors,waits):
    """按每个话题自身原序作位置投影，不声称重复载荷能唯一反查发布身份。"""
    known=order_context(cycles,errors,waits)
    def channel(topic,items):
        return ((topic,r) for r in items)
    raw=list(merge(channel(CODE,errors),channel(WAIT,waits),key=lambda r:r[1]['sequence']))
    expected=[]
    pairs=[]
    prior=None
    j=0
    crossing=[]
    for cycle,((code,idx),error) in enumerate(zip(cycles,errors,strict=True),1):
        if prior is not None and prior['sequence']>=error['sequence']:
            crossing.append(dict(cycle=cycle,previous=prior,error=error,
                                 lead_ns=prior['monotonic_ns']-error['monotonic_ns']))
        expected.append((CODE,error,cycle))
        prior=error
        if code==4:
            wait=waits[j]
            j+=1
            expected.append((WAIT,wait,cycle))
            pairs.append(dict(cycle=cycle,error=error,waiting=wait,
                              error_to_wait_ns=wait['monotonic_ns']-error['monotonic_ns']))
            prior=wait
    check(len(raw)==len(expected) and len(pairs)==len(waits),'逐通道原始序列未完全使用')
    rank={r['sequence']:i for i,(_,r,_) in enumerate(expected)}
    permutation=[rank[r['sequence']] for _,r in raw]
    check(sorted(permutation)==list(range(len(raw))),'实收序号没有一一对应')
    gaps=[]
    start=0
    high=-1
    for i,k in enumerate(permutation):
        high=max(high,k)
        if high==i:
            if start<i:
                lo,hi=expected[start][2],expected[i][2]
                entries=[dict(topic=topic,cycle=expected[rank[r['sequence']]][2],**r)
                         for topic,r in raw[start:i+1]]
                gaps.append(dict(first=start+1,last=i+1,first_cycle=lo,last_cycle=hi,
                                 cross=lo!=hi,events=entries))
            start=i+1
    reverse=[r for r in pairs if r['error_to_wait_ns']<0]
    cross=[g for g in gaps if g['cross']]
    note=dict(cycles=len(cycles),wait_first=len(reverse),error_first=len(pairs)-len(reverse),
              same_frame=sum(p['error']['frame_ms']==p['waiting']['frame_ms'] for p in pairs),
              min_ns=min((p['error_to_wait_ns'] for p in pairs),default=None),
              max_ns=max((p['error_to_wait_ns'] for p in pairs),default=None),
              mismatch_positions=sum(i!=k for i,k in enumerate(permutation)),blocks=len(gaps),
              cross_cycle_blocks=len(cross),boundaries=len(crossing),
              first_boundary=crossing[0] if crossing else None,last_boundary=crossing[-1] if crossing else None,
              first_reverse=reverse[0] if reverse else None,last_reverse=reverse[-1] if reverse else None,
              first_block=gaps[0] if gaps else None,last_block=gaps[-1] if gaps else None,
              permutation_sha256=digest(permutation),pair_deltas_sha256=digest([p['error_to_wait_ns'] for p in pairs]),
              cross_cycle_indices=[[q['first_cycle'],q['last_cycle']] for q in cross],
              interleaved_sha256=known['interleaved_sha256'],per_topic_match=known['per_topic_match'],
              paired=known['paired'],strict_order=known['strict_order'])
    check(known['paired']==(not cross) and known['strict_order']==(not gaps),
          '跨周期与逐对复核结果相互矛盾')
    return note,gaps,pairs


def temporal(rows,waits,errors,claim,token,lines,bound,stamp):
    due=pause_due(rows)
    check(claim['cid']==CID and due is not None and all(v['due']==(due if v['ms']>=due else None)
                                                       for v in rows),'冻结条件、时刻不符')
    pause,marks=freeze(rows,waits,claim,token,due)
    start,end=claim['begin_ns'],claim['end_ns']
    held=pause['at_hold']
    controls=pause['controls']
    def counts(records):
        return dict(before=sum(v['monotonic_ns']<start for v in records),
                    during=sum(start<=v['monotonic_ns']<end for v in records),
                    after=sum(v['monotonic_ns']>=end for v in records))
    stats=dict(elapsed_ns=end-start,errors=counts(errors),waiting=counts(waits),held=counts(held),
               logged=pause_logs(lines,claim,bound,stamp),
               rejected=[v['ms'] for v in controls if not v['accepted']],
               wall_only_expired=[v['ms'] for v in controls if v['age']['wall_only_expired']],
               confirming_renewal=[v['ms'] for v in controls if v['age']['confirming_renewal']],
               first_accepted_after=next((v['ms'] for v in controls[1:] if v['accepted']),None),
               full_brake=all(v['brake']==1 for v in controls),stationary=all(abs(v['speed'])<=.05 for v in controls))
    return pause,marks,stats


def strict_failure(cycles,codes,waits,observed):
    """按原控制分支逐项消费两路实收。与回调位置投影相互校验，不调用 S 的判定。"""
    check([r[0] for r in codes]==[c for c,_ in cycles] and
          [v['branch_index'] for v in waits]==[idx for _,idx in cycles if idx is not None],
          '错误码或等待分支与日志不符')
    last_seq=last_ns=j=0
    for i,((code,idx),(_,seq,ns)) in enumerate(zip(cycles,codes,strict=True),1):
        if seq<=last_seq or ns<=last_ns:
            first=observed['first_boundary']
            check(first is not None and first['cycle']==i and seq<last_seq and ns<last_ns
                  and first['error']['sequence']==seq and first['previous']['sequence']==last_seq
                  and first['lead_ns']==last_ns-ns,'首个冲突的分支、序号或时钟不一致')
            return dict(cycle=i,reason=WARNING,previous_sequence=last_seq,incoming_sequence=seq)
        last_seq,last_ns=seq,ns
        if idx is not None:
            q=waits[j]
            last_seq,last_ns=q['sequence'],q['monotonic_ns']
            check(code==4 and seq<last_seq and ns<last_ns,'较早的等待回调先于同周期错误码')
            j+=1
    raise ValueError('原顺序要求未再现本次异常')


def projected_order(report):
    """将独立计算的所有跨周期块映射到停派凭证中的六个前周期。"""
    w=report['waiting']
    o=w['order']
    blocks=report['interval']['cross_cycle_blocks']
    late=[]
    for block in blocks:
        a,b=block['events']
        check(a['topic']==CODE and b['topic']==WAIT and b['cycle']==block['first_cycle']
              and a['cycle']==b['cycle']+1==block['last_cycle'] and a['sequence']<b['sequence']
              and a['monotonic_ns']<b['monotonic_ns'] and a['frame_ms']==b['frame_ms'],
              '4265 跨周期块的原始次序、帧号或下标有变化')
        late.append(b['cycle'])
    check(late and len(late)==o['boundaries']==o['blocks']==o['cross_cycle_blocks']
          and o['mismatch_positions']==2*len(late) and o['wait_first']==0
          and o['per_topic_match'] is True and o['paired'] is False and o['strict_order'] is False,
          '4265 跨周期块总数或分话题投影变化')
    a,b=blocks[0]['events']
    first=dict(frame_ms=a['frame_ms'],error_sequence=a['sequence'],wait_sequence=b['sequence'],
               lead_ns=b['monotonic_ns']-a['monotonic_ns'])
    fields={k:o[k] for k in ('error_first','wait_first','same_frame','min_ns','max_ns')}
    return dict(**fields,late_wait_cycles=late,first_conflict=first,monitor_since_ms=w['monitor_since_ms'])


def check_trace(report,trace):
    """复核补封中原判、暂停、完整等待证据和停稳区间。独立报告保持原状。"""
    check(digest(report)==RAW_DIGEST,'4265 原始独立证据的摘要不符')
    detail=trace['details']
    w=report['waiting']
    p=report['clock_pause']
    frames=trace['frames']
    marks=report['marks']
    stop,=report['stops']
    at=stop['confirmed_ms']
    low=stop['low_ms']
    check(trace['triggered'] is None and trace['business_metrics']=={} and trace['drift'] is False
          and trace['arrived'] is False and trace['count']==trace['sweep']['frames']==report['frame_count']
          and trace['sweep']['intervals']==report['frame_count']-1
          and trace['purpose']=='仅核对停派事实，保留原判证据不足'
          and frames['start']==0 and frames['last']==w['end_ms']==frames['dispatch']+180000
          and frames['stopped']==frames['stop.0.confirmed']==at and frames['stop.0.low']==low
          and frames['wait_callback']==w['first']['frame_ms'] and frames['wait_source']==w['first']['stamp_ms']
          and {k:t for k,t in frames.items() if k.startswith('freeze_')}==marks
          and digest(detail['clock_pause'])==digest(p),'4265 原判、时间线或冻结回执不符')
    q,=detail['stops']
    check(q['low']==low and q['confirmed']==q['point']['ms']==at and 'resume' not in q
          and q['point']['task']==TOKEN+'/1' and abs(q['point']['speed'])<=.05 and q['point']['brake']==1
          and q['branch'] and q['branch']['authorized_change'] is None,'4265 停稳区间、同任务或保护记录不符')
    # 单一等待段，确认停稳后首项是第一条冻结同戳回调。此前一项在停稳之前。
    h=p['at_hold'][0]
    check(len(w['groups'])==1 and p['before']['stamp_ms']<at<=h['stamp_ms']
          and h['branch_index']==p['before']['branch_index']+1 and w['last']['branch_index']==w['calls']-1,
          '不能由单次停稳与完整等待段界定停稳后的等待数')
    span=dict(stop=0,start=at,first=h['stamp_ms'],last=w['last']['stamp_ms'],
              calls=w['calls']-h['branch_index'],branch=q['branch'])
    expected={k:v for k,v in w.items() if k not in ('monitor_since_ms','order')}
    expected.update(order=projected_order(report),stopped=[span])
    actual=detail['waiting']
    check(actual.keys()==expected.keys(),'4265 等待凭证存在缺项或额外分支')
    for key,value in expected.items():
        check(digest(actual[key])==digest(value),f'4265 等待凭证 {key} 与原件不符')


def inspect(source):
    from history import RecordedRun
    from recording_storage import open_binary,logs
    check(source==SOURCE,'非本次停派副本')
    origin=source_directory(source)
    closed=read(origin/'after.json')
    check(not closed['services'] and closed==read(origin/'before.json'),'副本未关段或前后清单不符')
    journal=[json.loads(line) for line in (origin/'progress.jsonl').read_bytes().splitlines()]
    i,=[k for k,v in enumerate(journal) if v['event']=='开始' and v.get('slot')==SLOT]
    start=journal[i]
    token=start['token']
    check(token==TOKEN and re.fullmatch('[0-9a-f]{32}',token) and i>0 and journal[i-1]['event']=='发车写盘检查'
          and journal[i-1]['ok'] and any(v['event']=='异常' and WARNING in v['error'] for v in journal[i:]),
          '原派发或异常停派记录不符')
    path=origin/'S/runs/tad-sim/runs'/token
    check(path.resolve()==path,'录制路径错位')
    run=RecordedRun(path)
    m=run.manifest
    seal=read(path/'formal-finished.json')
    sdk=read(path/'sdk-execution.json')
    c=m['campaign']
    manifest=sha((path/'manifest.json').read_bytes())
    check(seal['manifest_sha256']==manifest and seal['token']==m['run_id']==token
          and m['mode']=='formal' and m['recording']=='locked' and run.status=='complete' and m['events_complete']
          and c['slot']==SLOT and c['kind']=='retest' and c['rep']==1 and c['cid']==m['formal']['condition_sha256']==CID
          and c['versions']==dict(planning='P1.0.0',control='C1.0.0')
          and m['binding']['planning']['values']['move_base/obs_time']==5000.
          and m['step_ms']==50 and m['frame_count']==sdk['steps']==seal['sdk']['live_frames']
          and seal['sdk']['received']==seal['sdk']['committed'] and sdk['first_sdk_ms']==0
          and m['last_ms']==sdk['last_sdk_ms']==sdk['task_start_ms']+180000,
          '原件身份、锁定状态或时钟不符')
    file,=logs(path,'glog/*/move_base/move_base_2*')
    with open_binary(path,'native-planning.log') as stream:
        raw=stream.read()
    with open_binary(path,str(file.relative_to(path))) as stream:
        glog=stream.read()
    files,groups,indices=counter_log(path)
    rows,errors,waits,last=read_monitors(run,indices,sdk['task_start_ms'],observe=monitor)
    check(not last['arrived'] and not last['failed'],'末帧或任务终态错误')
    transfer=last['planning_log_read']
    cut,stamp=transfer['offset'],last['monotonic_ns']
    lo,hi,count=bounds(origin,token,SLOT,stamp)
    cycles,w=log_window(raw,glog,cut,(lo,hi))
    callback_order(waits,indices[:len(waits)])
    lines=parse(glog,False)
    anchors=sorted(stamp+round(r['wall']*1e9)-r['ns'] for r in journal[i-1:i+1])
    observed,blocks,pairs=order(cycles,errors,waits)
    check(cut<=transfer['transferred']<=len(raw) and len(indices)==len(waits)+w['after_end_waits']
          and not w['unread_before_end'] and w['after_end_waits']>0
          and w['last_before_ns']+1000<anchors[0]<=anchors[1]<w['first_after_ns']-1000,
          '原件读界与末帧时钟不能充分解释额外日志')
    pause,marks,interval=temporal(rows,waits,errors,seal['pause'],token,lines,(lo-stamp,hi-stamp),stamp)
    since={k:last['wire_status']['monitor_since_ms'][k] for k in TYPES}
    codes=[(r['code'],r['sequence'],r['monotonic_ns']) for r in errors]
    failure=strict_failure(cycles,codes,waits,observed)
    intervals=Counter(str(b['stamp_ms']-a['stamp_ms']) for a,b in zip(waits,waits[1:]))
    after=lines[w['read_rows']:]
    date=datetime.fromtimestamp(lo/1e9,ZONE)
    dates={d.strftime('%m%d').encode():d for d in (date,date-timedelta(days=1),date+timedelta(days=1))}
    def wall(m):
        day=dates[m[1]].replace(hour=int(m[2]),minute=int(m[3]),second=int(m[4]),microsecond=0)
        return int(day.timestamp())*10**9+int(m[5])*1000
    focus={c for a,b in observed['cross_cycle_indices'] for c in range(a,b+1)}
    nearby=[]
    cycle=0
    for n,_,m in lines[:w['read_rows']]:
        if m[6]==b'3226':
            cycle+=1
        if cycle in focus:
            nearby.append(dict(cycle=cycle,glog_line=n,line=int(m[6]),wall_ns=wall(m),text=m[7].decode()))
    check(cycle==len(cycles),'读界前控制周期重计与窗口内不符')
    interval.update(cross_cycle_pairs=[p for p in pairs if p['cycle'] in focus],cross_cycle_logs=nearby,
                    cross_cycle_blocks=[block for block in blocks if block['cross']])
    suffix=dict(cycles=w['after_end_errors'],waiting=w['after_end_waits'],first_glog_line=after[0][0],
                last_glog_line=after[-1][0],first_wall_ns=wall(after[0][2]),last_wall_ns=wall(after[-1][2]))
    waiting=dict(calls=len(waits),logged=len(indices),errors=len(errors),cycles=len(cycles),
                 missing_callbacks=dict(errors=len(cycles)-len(errors),waiting=len(indices)-len(waits)-suffix['waiting']),
                 order=observed,after_end=suffix,monitor_since_ms=since,groups=groups,
                 first=waits[0],last=waits[-1],sequence_sha256=digest(waits),errors_sha256=digest(codes),
                 last_error=list(codes[-1]),intervals_ms=dict(intervals),stamp=stamp,end_ms=last['sim_ms'],
                 offset=cut,transfer=transfer,tail_bytes=len(raw)-cut,dispatch_wall_bounds_ns=anchors,tail_sha256=sha(raw[cut:]),
                 log_hashes=dict(native=sha(raw),glog=sha(glog)),lines=w['branch_rows'],last_native_line=parse(raw,True)[-1][0],
                 last_glog_line=lines[-1][0],wall_bounds_ns=[lo,hi],clock_samples=count)
    def largest_gap(topic):
        a,b=max(zip(topic,topic[1:]),key=lambda pair:pair[1]['monotonic_ns']-pair[0]['monotonic_ns'])
        return dict(gap_ns=b['monotonic_ns']-a['monotonic_ns'],before=a,after=b)
    interval.update(largest_gaps={CODE:largest_gap(errors),WAIT:largest_gap(waits)})
    return dict(slot=SLOT,source=source,token=token,cid=CID,manifest=manifest,frame_count=len(rows),failure=failure,
                algorithm_changed=False,signed_off=False,admissible=False,waiting=waiting,clock_pause=pause,
                interval=interval,marks=marks,window=w,stops=movement(rows),code_counts=Counter(v['code'] for v in errors),
                scope='只按各话题实收原序与分支下标核查。重复载荷不能证明逐条发布身份、DDS 到达次序或差异成因。')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('--check',type=Path)
    p.add_argument('--trace',type=Path,help='另核对正式的 wait-count-4265.json，仅限已补封旁证')
    args=p.parse_args()
    result=inspect(args.source)
    check(digest(result)==RAW_DIGEST,'与原始独立复算的结果不符')
    if args.trace:
        check_trace(result,read(args.trace))
    if args.check:
        check(digest(read(args.check))==digest(result),'与上次导出的结果不同')
        print(args.source,SLOT,digest(result))
    else:
        print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
