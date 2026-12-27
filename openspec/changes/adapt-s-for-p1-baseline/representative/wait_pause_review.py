"""Q26.8 新副本关段后只读复算。逐条检查实收先后，不继承 3801 的异常顺序。"""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
from heapq import merge
import hashlib
import json
import re
import sqlite3

from block_boundary import bounds
from block_review import callback_order, counter_log, freeze, pause_due
from review_index import EVIDENCE, HERE, check, digest, read, sha, source_directory, unique
from wait_order_trace import CID, SOURCE, TOKEN, read_monitors
from wait_terminal_review import CODE, WAIT, ZONE, log_window, parse, receipt_order

ORIGINALS={3799,3800,3801}
DIAGNOSTICS=set(range(4258,4265))
INCIDENT_SOURCE='s-q11-9hra2esd'
INCIDENT_TOKEN='3acb9b3e17bf43c9964569bdad520238'
INCIDENT_RESULT='ebb3f34468437e2ee951cd0bd593847f612b1f127f744bbe279096627cb4ca2c'
INCIDENT_TRACE='7126fe18ffa2a88402d0228b8a29fccb2b40b7a4fbeedcb33028b14d6d4a7498'
PARENT_RESULT='a1d2b1742e95e648c660290a410d339fdf34ce82a8aae704e2a5bea63d84641f'


def order_basis(waiting):
    """按 WaitSequence.finish 还原实际走过的核验分支。仅适用于 S 已通过的原判。"""
    logs=waiting['branch_logs']
    calls=waiting['calls']
    check(logs and type(calls) is int and calls>=0
          and all(type(r['calls']) is int and r['calls']>=0 for r in logs),'等待日志或实收次数无效')
    total=sum(r['calls'] for r in logs)
    after=total-calls
    check(after>=0 and ('after_frame' in waiting)==(after>0),'等待日志、实收与收尾核验分支不符')
    if after:
        tail=waiting['after_frame']
        check(type(tail['observed']) is int and type(tail['after_calls']) is int
              and tail['observed']==calls and tail['after_calls']==after,'收尾凭证未解释全部差额')
    return dict(logged=total,received=calls,after_calls=after,s_checked_cross_topic_order=after>0)


class OrderConflict(ValueError):
    """只留旁证，仍列入 unresolved，不能给 runs 添加记录。"""

    def __init__(self,reason,facts):
        super().__init__(reason)
        self.facts=facts


def order_context(cycles,errors,waits):
    """核对单话题原序后按真实接收序号合并，绝不按源戳或预期顺序配对。"""
    check(all((code==4)==(idx is not None) for code,idx in cycles)
          and [e['code'] for e in errors]==[code for code,_ in cycles]
          and [w['branch_index'] for w in waits]==[idx for _,idx in cycles if idx is not None],
          '分话题数量或值不符，不能解释为单纯的跨话题先后差异')
    def channel(name,key,rows):
        seq=0
        for r in rows:
            check(type(r['sequence']) is int and r['sequence']>seq,'单话题实收序号重复或倒序')
            seq=r['sequence']
            yield name,r[key],seq,r['monotonic_ns'],r['frame_ms']
    raw=list(merge(channel(CODE,'code',errors),channel(WAIT,'branch_index',waits),key=lambda r:r[2]))
    seq=ns=0
    frame=-1
    for _,_,s,n,t in raw:
        check(type(n) is int and seq<s and ns<n and frame<=t,'跨话题实收序号、单调时钟或帧号冲突')
        seq,ns,frame=s,n,t
    facts=dict(cycles=len(cycles),waits=len(waits),interleaved_sha256=digest(raw),
               per_topic_match=True,strict_order=False)
    try:
        paired=receipt_order(cycles,[r[:4] for r in raw])
    except ValueError as exc:
        # 两路各自数量、内容吻合，仍不能将跨周期交错拆成若干独立反序对。
        facts.update(paired=False,pairing_error=str(exc))
        return facts
    facts.update(paired=True,**paired)
    if paired['wait_first']:
        # 只在逐周期相邻性成立后描述差值。这里比较监视回调时刻，不是 P1 的发布时间。
        blocks=((i,e) for i,e in enumerate(errors,1) if e['code']==4)
        reverse=[(i,e,w) for (i,e),w in zip(blocks,waits) if w['sequence']<e['sequence']]
        check(len(reverse)==paired['wait_first'] and digest([i for i,_,_ in reverse])==paired['reverse_cycles_sha256'],
              '实收顺序的两种复算冲突')
        leads=[e['monotonic_ns']-w['monotonic_ns'] for _,e,w in reverse]
        def sample(item):
            cycle,error,wait=item
            return dict(cycle=cycle,error=error,wait=wait)
        facts.update(reverse_same_frame=sum(e['frame_ms']==w['frame_ms'] for _,e,w in reverse),
                     wait_lead_min_ns=min(leads),wait_lead_max_ns=max(leads),
                     first_reverse_sample=sample(reverse[0]),last_reverse_sample=sample(reverse[-1]))
    return facts


def audited_order(cycles,errors,waits,facts):
    """所有新副本保留原有严格复核。先后异常单列所获旁证，不替原判下结论。"""
    try:
        return strict_order(cycles,errors,waits)
    except ValueError as exc:
        context=order_context(cycles,errors,waits)
        basis=('与 S 收尾核验冲突' if facts['order_basis']['s_checked_cross_topic_order']
               else 'S 原判仅核等待单话题，独立核验发现跨话题差异')
        raise OrderConflict(f'{basis}。{exc}',dict(facts,order=context)) from exc


def monitor(status,t):
    for topic in (CODE,WAIT):
        since=status['monitor_since_ms'].get(topic)
        check(type(since) in (int,float) and since==0 and topic in status['watched']
              and topic not in status['unsupported'],f'{t} ms {topic} 未从首帧登记或监听状态变化')


def strict_order(cycles,errors,waits):
    """按各通道原序逐次消费，不按源戳重排。相邻控制周期之间可以跨帧。"""
    check(len(errors)==len(cycles),'窗口内导航错误码数量不符')
    last_seq=last_ns=0
    last_frame=-1
    spans=[]
    same=0
    sequence=[]
    for i,((code,idx),err) in enumerate(zip(cycles,errors),1):
        check(err['code']==code and (code==4)==(idx is not None),'控制分支和导航错误码错位')
        batch=[(CODE,code,err)]
        if idx is not None:
            check(len(spans)<len(waits),'窗口内等待回调缺失')
            item=waits[len(spans)]
            check(item['branch_index']==idx,'窗口内等待段错位')
            batch.append((WAIT,idx,item))
            same+=item['frame_ms']==err['frame_ms']
            spans.append(item['monotonic_ns']-err['monotonic_ns'])
        for name,value,r in batch:
            seq,ns,frame=r['sequence'],r['monotonic_ns'],r['frame_ms']
            check(last_seq<seq and last_ns<ns and last_frame<=frame,
                  f'第 {i} 个周期的 {name} 出现跨话题实收错序或重叠，须保留原判并独立追查')
            last_seq,last_ns,last_frame=seq,ns,frame
            sequence.append((name,value,seq,ns,frame))
    check(len(waits)==len(spans),'实收等待回调多于窗口内分支')
    return dict(cycles=len(cycles),waits=len(waits),error_first=len(spans),same_frame=same,
                min_ns=min(spans,default=None),max_ns=max(spans,default=None),interleaved_sha256=digest(sequence))


def pause_check(rows,waits,errors,claim,token,review):
    due=pause_due(rows)
    check(review['triggered'] is (due is not None)
          and claim['cid']==CID and all(r['due']==(due if due is not None and r['ms']>=due else None)
                                  for r in rows),'暂停条件或触发时刻不符')
    detail,marks=freeze(rows,waits,claim,token,due)
    actual={k:v for k,v in review['frames'].items() if k.startswith('freeze_')}
    check(actual==marks and digest(detail)==digest(review['details']['clock_pause']),
          '暂停回执、同戳等待、控制保护或同任务恢复不符')
    data=dict(status=claim['status'],anchors=marks,sha256=digest(detail))
    if due is None:
        check(set(claim)=={'status','token','cid'},'未触发时夹带暂停回执')
        return data
    start,end=claim['begin_ns'],claim['end_ns']
    held=detail['at_hold']
    controls=detail['controls']
    data.update(elapsed_ns=end-start,simulation_advance_ms=0,
                received_errors=sum(start<=e['monotonic_ns']<end for e in errors),
                received_waits=len(detail['received_during_hold']),same_stamp=len(held),
                same_stamp_before=sum(q['monotonic_ns']<start for q in held),
                same_stamp_during=sum(start<=q['monotonic_ns']<end for q in held),
                same_stamp_after=sum(end<=q['monotonic_ns'] for q in held),
                control_rejected_ms=[v['ms'] for v in controls if not v['accepted']],
                wall_only_expired_ms=[v['ms'] for v in controls if v['age']['wall_only_expired']],
                confirming_renewal_ms=[v['ms'] for v in controls if v['age']['confirming_renewal']])
    return data


def pause_logs(lines,claim,offsets,stamp):
    """对照全程两路样本。边缘日志若与暂停端点重叠，其归属单列，不挪入任何时段。"""
    if claim['status']=='unreached':
        return None
    lo,hi=offsets
    begin,end=claim['begin_ns'],claim['end_ns']
    date=datetime.fromtimestamp((stamp+lo)/1e9,ZONE)
    dates={d.strftime('%m%d').encode():d for d in (date,date-timedelta(days=1),date+timedelta(days=1))}
    calls=[]
    uncertain=[]
    for n,_,m in lines:
        if m[6]!=b'3274':
            continue
        check(m[1] in dates,'等待日志与暂停所在日期错位')
        wall=dates[m[1]].replace(hour=int(m[2]),minute=int(m[3]),second=int(m[4]),microsecond=0)
        ns=int(wall.timestamp())*10**9+int(m[5])*1000
        if begin+hi+1000<ns and ns+1000<end+lo:
            calls.append(n)
        elif not (ns+1000<begin+lo or ns>end+hi+1000):
            uncertain.append(n)
    return dict(wait_lines=calls,boundary_unknown=uncertain)


def tail_check(waiting,window,errors,stamp,end_ms,raw,lines,journal,slot,token):
    """末帧后没有等待时，非等待尾行无需等待分段凭证。"""
    n=window['after_end_waits']
    check(('after_frame' in waiting)==(n>0),'末帧后等待凭证缺失或多余')
    if n==0:
        return None
    tail=waiting['after_frame']
    cut=window['offset']
    after=lines[window['read_rows']:]
    later=[i for i,_,m in after if m[6]==b'3274']
    codes=[(q['code'],q['sequence'],q['monotonic_ns']) for q in errors]
    check(window['unread_before_end']==0 and len(after)==window['after_end_rows']
          and tail['observed']==waiting['calls'] and tail['cycles']==len(errors)
          and tail['errors_sha256']==digest(codes) and tail['end_ms']==end_ms and tail['stamp']==stamp
          and tail['offset']==cut and tail['tail_bytes']==len(raw)-cut and tail['tail_sha256']==sha(raw[cut:])
          and tail['after_cycles']==window['after_end_errors'] and tail['after_calls']==n==len(later)
          and tail['first_line']==later[0] and tail['last_line']==later[-1]
          and tail['after_sleep']==sum(m[6]==b'3299' for _,_,m in after),'末帧整行读界、错误码或尾部调用不符')
    starts=[i for i,r in enumerate(journal) if r['event']=='开始' and r.get('token')==token and r['slot']==slot]
    check(len(starts)==1 and starts[0]>0,'发车回执缺失或重复')
    i=starts[0]
    pre,start=journal[i-1:i+1]
    anchors=sorted(stamp+round(x['wall']*1e9)-x['ns'] for x in (pre,start))
    check(pre['event']=='发车写盘检查' and pre['ok'] and pre['ns']<start['ns']<stamp
          and tail['wall_bounds_ns']==anchors and window['last_before_ns']+1000<anchors[0]
          and anchors[1]+1000<window['first_after_ns'],'独立的发车锚点与日志边界错位')
    return dict(calls=n,dispatch_wall_bounds_ns=anchors,proof=digest(tail))


def stream_check(run,origin,slot,sdk,log,result):
    from recording_storage import open_binary,logs
    token=run.run_id
    review=result['review']
    q=review['details']['waiting']
    logged,groups,indices=counter_log(run.path)
    from wait_source_review import Collector
    # split_closed 已分离 3801、4265。仅后继的新监视副本强制核源时间。
    check(origin.name not in (SOURCE,INCIDENT_SOURCE),'旧异常只按其历史版本单独核验')
    collector=Collector()
    rows,errors,waits,last=read_monitors(run,indices,sdk['task_start_ms'],observe=monitor,
                                       collect=collector.record)
    stamp=last['monotonic_ns']
    cut=last['planning_log_read']['offset']
    check(last['planning_log_read']==log['final'] and last['sim_ms']==result['last_ms']
          and len(rows)==result['frame_count']==sdk['steps']==log['frames']
          and (last['arrived'] or last['failed'] or last['sim_ms']==sdk['task_start_ms']+180000),
          '末帧、观察窗或日志回执不符')
    clock_limits={}
    lo,hi,count=bounds(origin,token,slot,stamp,clock_limits=clock_limits)
    check(set(clock_limits)=={'pressure','native-waits'}
          and sum(c['samples'] for c in clock_limits.values())==count,'正式双路时钟旁证或样本数不符')
    file,=logs(run.path,'glog/*/move_base/move_base_2*')
    with open_binary(run.path,'native-planning.log') as stream:
        raw=stream.read()
    with open_binary(run.path,str(file.relative_to(run.path))) as stream:
        glog=stream.read()
    check(log['log_sha256']==sha(raw) and log['bytes']==len(raw)
          and log['consumed_sha256']==sha(raw[:cut]),'原始日志或已读前缀摘要变化')
    lines=parse(glog,False)
    cycles,window=log_window(raw,glog,cut,(lo,hi))
    callback_order(waits,indices[:len(waits)])
    check(len(indices)==len(waits)+window['after_end_waits'] and groups==q['groups'] and logged==q['branch_logs']
          and q['calls']==len(waits) and q['sequence_sha256']==digest(waits)
          and q['first']==(waits[0] if waits else None) and q['last']==(waits[-1] if waits else None)
          and q['intervals_ms']==Counter(str(b['stamp_ms']-a['stamp_ms']) for a,b in zip(waits,waits[1:])),
          '等待计数、重置段、源戳或日志分支与原判不符')
    journal=[json.loads(r) for r in (origin/'progress.jsonl').read_bytes().splitlines()]
    tail=tail_check(q,window,errors,stamp,last['sim_ms'],raw,lines,journal,slot,token)
    seal=read(run.path/'formal-finished.json')
    check(seal['token']==token and seal['manifest_sha256']==log['manifest'],'原任务冻结回执错位')
    pause=pause_check(rows,waits,errors,seal['pause'],token,review)
    pause['logs']=pause_logs(lines,seal['pause'],(lo-stamp,hi-stamp),stamp)
    facts=dict(frames=len(rows),dispatch_ms=sdk['task_start_ms'],end_ms=last['sim_ms'],
                monitor_since_ms={name:last['wire_status']['monitor_since_ms'][name] for name in (CODE,WAIT)},
                order_basis=order_basis(q),sequence_sha256=q['sequence_sha256'],clock_samples=count,
                clock_pause=pause,window=window,after_frame=tail)
    facts['source_time']=collector.review(cycles,lines,window,errors,waits,rows,seal['pause'],
                                          clock_limits=clock_limits)
    order=audited_order(cycles,errors,waits,facts)
    if not facts['source_time']['ok']:
        raise OrderConflict('同车源时间或收取周期未唯一核清，保留原判',dict(facts,order=order))
    return dict(facts,order=order)


def jobs_for_group(entries,records):
    """先核三次原始和关联。只将新副本的实录交给正序核验。"""
    group=unique(entries,'slot')
    check({n for n,r in group.items() if r['kind']=='original'}==ORIGINALS
          and {n for n,r in group.items() if r['kind']=='diagnostic'}==DIAGNOSTICS
          and 4265 in group and group[4265]['parent']==3801 and group[4265]['rep']==1,
          'Q26.8 三次原始、七次诊断或 3801 补测关联不符')
    jobs=[]
    pending=[]
    prior=[]
    for slot,e in sorted(group.items()):
        kind=e['kind']
        if slot in ORIGINALS or slot in DIAGNOSTICS:
            check(e['parent'] is None and e['rep']==slot-(3798 if slot in ORIGINALS else 4257),
                  'Q26.8 重复序号或补测来源错位')
        else:
            check(kind=='retest' and e['parent'] in group and e['parent']<slot,'Q26.8 补测关联缺失')
        result=e['result']
        check((slot in records)==(result is not None),'Q26.8 已执行位置与关闭凭证不符')
        if result is None:
            check(slot not in ORIGINALS,'Q26.8 原始位置缺项')
            pending.append(slot)
            continue
        r=records[slot]
        check(r['kind']==kind and result['condition']==CID and r['token']==result['run_id']
              and r['result_digest']==digest(result) and result['executed'] is True and result['locked'] is True
              and result['audit']=='verified','Q26.8 位置、锁定或结果摘要不符')
        if slot in ORIGINALS:
            check(r['source']==SOURCE,'Q26.8 原始位置来源错配')
            if slot==3801:
                check(r['token']==TOKEN and result['platform']==result['algorithm']=='证据不足'
                      and result.get('triggered') is None and result['halt'].rstrip().endswith('等待回调早于错误码'),
                      '3801 反序缺证原判变化')
            prior.append(dict(slot=slot,token=r['token'],platform=result['platform'],algorithm=result['algorithm'],
                              result=r['result_digest']))
        else:
            check(r['source']!=SOURCE and r['token']!=TOKEN,'新监视位置复用旧副本')
            jobs.append((e,r))
    check(len({records[n]['token'] for n in group if n in records})==len(jobs)+len(prior),'运行号重复')
    return jobs,prior,pending


def stopped_4265(entry,record,report,trace,proof,replay):
    """只认独立复算、正式旁证和已关段档案绑定的这一次停派。保留两项证据不足。"""
    from wait_order_trace_4265 import check_trace
    check_trace(report,trace)
    result=entry['result']
    link=replay['entry']
    campaign=link['campaign']
    check(entry['slot']==record['slot']==link['slot']==proof['slot']==campaign['slot']==report['slot']==4265
          and entry['kind']==record['kind']==campaign['kind']=='retest' and entry['parent']==3801
          and type(entry['rep']) is int and entry['rep']==campaign['rep']==1
          and result['condition']==report['cid']==campaign['cid']==CID
          and campaign['versions']==dict(planning='P1.0.0',control='C1.0.0')
          and record['source']==report['source']==proof['source']==link['origin']==INCIDENT_SOURCE
          and record['token']==report['token']==result['run_id']==proof['original']==replay['token']==INCIDENT_TOKEN,
          '4265 停派原件身份、版本或重复编号错配')
    check(result['platform']==result['algorithm']==proof['platform']==proof['algorithm']
          ==replay['platform']==replay['algorithm']=='证据不足' and result.get('triggered') is None
          and result['executed'] is True and result['locked'] is True and result['audit']=='verified'
          and result['halt'].rstrip().endswith(report['failure']['reason'])
          and proof['kind']=='wait_interleave_review' and proof['review_frames']==trace['frames']
          and result['frame_count']==report['frame_count']==proof['frame_count']
          and result['last_ms']==report['waiting']['end_ms'],'4265 原判或停派事实变化')
    check(record['manifest_sha256']==report['manifest']==link['manifest']
          and record['result_digest']==link['result']==proof['result_sha256']==digest(result)==INCIDENT_RESULT
          and record['archive_digest']==link['archive']==proof['archive_sha256']
          and record['replay']==digest(replay) and digest(proof)==replay['proof']
          and digest(trace)==proof['trace']==INCIDENT_TRACE,'4265 结果、旁证或归档摘要不符')
    return dict(slot=4265,parent=3801,kind=entry['kind'],rep=entry['rep'],source=record['source'],
                token=record['token'],manifest=report['manifest'],result=record['result_digest'],trace=proof['trace'],
                independent=digest(report),replay=record['replay'],platform=result['platform'],
                algorithm=result['algorithm'],triggered=None,halt=result['halt'],admissible=False,
                order=trace['details']['waiting']['order'],after_end=report['waiting']['after_end'])


def incident(root,entry,record):
    origin=source_directory(INCIDENT_SOURCE)
    report=read(HERE/'wait-order-4265.json')
    trace=read(EVIDENCE/'wait-count-4265.json')
    proof=read(EVIDENCE/'position-4265.json')
    replay=read(origin/'verified/replay-4265.json')
    ready=read(origin/'timing/4265.ready')
    check(digest(proof)==digest(read(origin/'verified/position-4265.json'))
          and digest(replay)==digest(read(root/'verified/replay-4265.json'))==ready['replay']
          and digest(ready)=='ec858c3dcb435eb9cd866e7a865404f98489a364dfc42ee9cbfc72529791c3f7'
          and ready['token']==INCIDENT_TOKEN and ready['slot']==4265 and ready['manifest']==report['manifest']
          and digest(read(origin/'timing/4265.json'))==ready['timing']
          and digest(read(EVIDENCE/'log-receipt-4265.json'))==ready['log'],
          '4265 补封凭证或逐次移交回放摘要不符')
    return stopped_4265(entry,record,report,trace,proof,replay)


def split_closed(root,ck,entries,records):
    """旧库 4266 仅为下一张票据的投影，不能虚构已有位置。"""
    jobs,prior,pending=jobs_for_group(entries,records)
    group=unique(entries,'slot')
    check(records[3801]['result_digest']==PARENT_RESULT and group[4265]['result'] is not None,
          '3801 已锁定原判变化或缺少 4265 停派原件')
    links=[(e['parent'],e['slot']) for e in sorted(entries,key=lambda e:e['slot']) if e['kind']=='retest']
    closed_links=[(q['original'],q['retry']) for q in ck['repair_links']
                  if q['original'] in group or q['retry'] in group]
    check(links==closed_links and all(group[n]['rep']==i and group[a]['result'] is not None
          and group[a]['result'].get('halt') for i,(a,n) in enumerate(links,1)),
          'Q26.8 台账补测、重复次序或原停派关联变化')
    if root.name==INCIDENT_SOURCE:
        rec=ck['recovery']
        check(links==[(3801,4265)] and pending==sorted(DIAGNOSTICS)
              and rec['source']==root.name and rec['slot']==4265 and rec['original']==INCIDENT_TOKEN
              and rec['retry']==4266 and rec['trace']==INCIDENT_TRACE,'4265 原库不得把 4266 投影当成已登记')
    else:
        check(links[:2]==[(3801,4265),(4265,4266)],'新副本缺少 4265 的单独关联补测 4266')
    old=incident(root,group[4265],records[4265])
    new=[(e,r) for e,r in jobs if e['slot']!=4265]
    check(all(r['source']!=INCIDENT_SOURCE for _,r in new),'新实录误用 4265 已关段副本')
    return new,dict(prior=prior,pending=pending,stopped=[old],retry=dict(slot=4266,parent=4265,
                    registered=4266 in group,executed=4266 in records))


def closed(root):
    ck=read(EVIDENCE/f'checkpoint-R1-{root.name}.json')
    key='S/runs/tad-sim/batches.sqlite'
    path=root/key
    check(path.resolve()==path and ck['source']==root.name and ck['before_after_equal']
          and not ck['pending_attempts'] and not ck['services']
          and not any(path.with_name(path.name+s).exists() for s in ('-journal','-wal')),
          '须先关闭本段来源和数据库')
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for buf in iter(lambda:stream.read(1<<20),b''):
            h.update(buf)
    check(h.hexdigest()==ck['sha256'][key],'关闭来源台账摘要变化')
    records=unique(ck['records'],'slot')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        rows=db.execute("""SELECT s.slot,s.kind,s.rep,s.result,r.original
                           FROM slots s LEFT JOIN retests r ON r.slot=s.slot
                           WHERE s.batch=? AND s.cid=? ORDER BY s.slot""",(ck['batch'],CID))
        entries=[dict(slot=n,kind=k,rep=rep,result=None if raw is None else json.loads(raw),parent=parent)
                 for n,k,rep,raw,parent in rows]
    jobs,info=split_closed(root,ck,entries,records)
    return jobs,dict(source=root.name,cid=CID,ledger=h.hexdigest(),**info,runs=[],unresolved=[],signed_off=False)


def verify(root,entry,record):
    from history import RecordedRun
    origin=source_directory(record['source'])
    slot,token=entry['slot'],record['token']
    result=entry['result']
    check(result['platform']=='通过' and result.get('halt') is None and not result.get('drift')
          and type(result['triggered']) is bool and result['review']['triggered'] is result['triggered'],
          f'{slot} 平台原判或条件漂移另查，不能借本工具放行')
    check(re.fullmatch('[a-f0-9]{32}',token),'运行号无效')
    path=origin/'S/runs/tad-sim/runs'/token
    check(path.resolve()==path and sha((path/'manifest.json').read_bytes())==record['manifest_sha256'],
          '运行清单来源或摘要错误')
    run=RecordedRun(path)
    m=run.manifest
    sdk=read(path/'sdk-execution.json')
    replay=read(root/f'verified/replay-{slot}.json')
    proof=read(origin/f'verified/position-{slot}.json')
    ticket=read(origin/'dispatch')
    log=read(EVIDENCE/f'log-receipt-{slot}.json')
    timing=read(origin/f'timing/{slot}.json')
    ready=read(origin/f'timing/{slot}.ready')
    link=replay['entry']
    check(origin.name==link['origin']==ticket['out']==timing['origin'] and CID in ticket['scope']
          and ticket['stage_index']==2 and ticket['preview_only'] is False
          and token==run.run_id==log['token']==timing['token']==replay['token']==proof['run_id']
          and slot==timing['slot']==log['slot']==link['slot']
          and record['result_digest']==proof['result_sha256']==link['result']==digest(proof['result'])
          and record['archive_digest']==proof['archive_sha256']==link['archive']
          and record['manifest_sha256']==link['manifest']==timing['manifest']==log['manifest']
          and digest(replay)==record['replay']==digest(read(origin/f'verified/replay-{slot}.json'))
          and digest(proof)==replay['proof'] and result['algorithm']==replay['algorithm']
          and result['platform']==replay['platform']==timing['platform']
          and ready==dict(slot=slot,token=token,ticket=digest(ticket),manifest=link['manifest'],
                          replay=digest(replay),timing=digest(timing),log=digest(log)),
          '逐车凭证、来源回放与关闭台账错配')
    c=m['campaign']
    check(c==link['campaign'] and c['cid']==m['formal']['condition_sha256']==CID
          and c['slot']==slot and c['kind']==entry['kind'] and c['rep']==entry['rep']
          and c['versions']==dict(planning='P1.0.0',control='C1.0.0')
          and run.status=='complete' and m['recording']=='locked' and m['events_complete']
          and m['mode']=='formal' and m['binding']['planning']['values']['move_base/obs_time']==5000.
          and m['step_ms']==50 and m['formal']['observation_ms']==180000 and sdk['first_sdk_ms']==0
          and m['last_ms']==sdk['last_sdk_ms']==result['last_ms']==50*(m['frame_count']-1)
          and sdk['task_start_ms']==result['review']['frames']['dispatch'],'正式条件、参数、派发或步长错配')
    facts=stream_check(run,origin,slot,sdk,log,result)
    return dict(slot=slot,kind=c['kind'],rep=c['rep'],parent=entry['parent'],source=origin.name,token=token,
                result=link['result'],manifest=link['manifest'],ready=digest(ready),implementation=ticket['implementation'],
                platform=result['platform'],algorithm=result['algorithm'],triggered=result['triggered'],**facts)


def unresolved(entry,record,exc):
    result=entry['result']
    row=dict(slot=entry['slot'],source=record['source'],token=record['token'],result=record['result_digest'],
             manifest=record.get('manifest_sha256'),platform=result['platform'],algorithm=result['algorithm'],
             triggered=result.get('triggered'),halt=result.get('halt'),reason=f'{type(exc).__name__} {exc}')
    if isinstance(exc,OrderConflict):
        row['independent_evidence']=exc.facts
    return row


def select_jobs(jobs,doc,partial,slots):
    available={e['slot'] for e,r in jobs}
    check(not slots or partial and len(set(slots))==len(slots) and set(slots)<=available,
          '仅中间复核可点选本次已关闭的新位置，每个编号只能核对一次')
    chosen=set(slots) if slots else available
    doc.update(scope='subset' if slots else 'checkpoint' if partial else 'full',
               selected=sorted(chosen),not_reviewed=sorted(available-chosen))
    return [(e,r) for e,r in jobs if e['slot'] in chosen]


def finish(doc):
    """是否完成整组离线核对与原始平台、算法结论各自独立。"""
    examined=[v['slot'] for key in ('runs','unresolved') for v in doc[key]]
    check(sorted(examined)==doc['selected'],'本次所选位置存在漏核、重复或越界')
    full=doc['scope']=='full'
    doc['complete']=bool(full and not doc['pending'] and not doc['not_reviewed'] and not doc['unresolved']
                         and doc['retry']['executed'] and (DIAGNOSTICS|{4266})<=set(examined))
    return int(bool(doc['unresolved'] or full and not doc['complete']))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',help='有关闭快照的源目录名')
    p.add_argument('--partial',action='store_true',help='中间关闭点可保留尚未执行的诊断，仍逐项列出')
    p.add_argument('--slot',action='append',type=int,help='与 --partial 合用。只核对指定的已关闭新位置，可重复指定')
    p.add_argument('--check',help='与上次导出的 JSON 比对')
    args=p.parse_args()
    root=source_directory(args.source)
    jobs,doc=closed(root)
    for entry,record in select_jobs(jobs,doc,args.partial,args.slot):
        try:
            doc['runs'].append(verify(root,entry,record))
        except (ValueError,TypeError,KeyError,RuntimeError,IndexError,OSError,sqlite3.Error) as exc:
            doc['unresolved'].append(unresolved(entry,record,exc))
    status=finish(doc)
    if args.check:
        from pathlib import Path
        check(digest(doc)==digest(read(Path(args.check))),'新副本 Q26.8 等待复算发生变化')
        print(root.name,doc['scope'],doc['complete'],len(doc['runs']),len(doc['pending']),
              len(doc['not_reviewed']),len(doc['unresolved']),digest(doc))
    else:
        print(json.dumps(doc,ensure_ascii=False,allow_nan=False,indent=2))
    return status


if __name__=='__main__':
    raise SystemExit(main())
