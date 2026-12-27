"""Q26.8 新副本原核验停派后只看单车。只输出终端旁证，禁止作为证据放行。"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import zlib

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT/'S/tools/tad_sim'))
from block_boundary import bounds
from block_review import callback_order,counter_log,pause_due
from review_index import check,digest,read,sha,source_directory
from wait_order_trace import CID,SOURCE,read_monitors
from wait_order_trace_4265 import order as explain_conflict, temporal
from wait_pause_review import DIAGNOSTICS,INCIDENT_SOURCE,monitor,strict_order
from wait_source_review import Collector,_branches,publisher_snapshots
from wait_terminal_review import CODE,WAIT,log_window,parse


FAILURES=(ValueError,KeyError,TypeError,IndexError,AttributeError,OverflowError,OSError,sqlite3.Error,zlib.error)
SCOPE = dict(diagnostic_only=True,unresolved=True,signed_off=False,allow_continue=False,
             scope='仅供追查。保留 S 原判，未读取正式台账，未补封，不构成准入。')


def preflight(origin,slot,token):
    check(origin.name not in (SOURCE,INCIDENT_SOURCE) and slot in DIAGNOSTICS|{4266}
          and re.fullmatch('[a-f0-9]{32}',token),'只接受历史异常之后的新 Q26.8 单车')
    ticket=read(origin/'dispatch')
    after=read(origin/'after.json')
    previous=source_directory(ticket['source'])
    check(after==read(origin/'before.json')==read(previous/'after.json')
          and previous!=origin and not after['services'],'服务未退出或交接前后清单不一致')
    check(ticket==read(origin/'prepare') and digest(ticket)==read(origin/'watch.json')['ticket']
          and ticket['out']==origin.name and ticket['stage_index']==2 and ticket['preview_only'] is False
          and CID in ticket['scope'] and slot in ticket['queue'],'来源、副本、阶段或范围错配')
    journal=[json.loads(line) for line in (origin/'progress.jsonl').read_bytes().splitlines()]
    starts=[(i,e) for i,e in enumerate(journal) if e['event']=='开始']
    check(starts and len([1 for i,e in starts if e['slot']==slot or e['token']==token])==1,
          '本车运行号或位置重复或缺失')
    i,start=starts[-1]
    check(i>0 and start['slot']==slot and start['token']==token and start['cid']==CID
          and start['recover'] is False and [e['event'] for e in journal[i-1:]]==
          ['发车写盘检查','开始','回读','归档对账','异常'],'非末车原核验停派或事件不完整')
    pre,_,reply,posted,failure=journal[i-1:]
    warning=posted['result']['warning']
    check(pre['ok'] is True and reply['slot']==slot and reply['token']==token
          and reply['audit']=='verified' and reply['platform']==reply['algorithm']=='证据不足'
          and posted['result']['completed']==1 and warning.strip() and warning.strip() in failure['error']
          and all(a['ns']<b['ns'] for a,b in zip(journal[i-1:],journal[i:])),
          '原始审计、缺证原判、停派异常或发车时序不符')
    return (pre,start,reply),dict(source=origin.name,slot=slot,token=token,ticket=digest(ticket),
           progress=digest(journal),warning=warning,platform=reply['platform'],algorithm=reply['algorithm'],
           implementation=ticket['implementation'])


def identity(run,slot,token,manifest,seal,sdk,start):
    m=run.manifest
    c=m['campaign']
    check(run.status=='complete' and not run.sdk_error and m['schema']==2 and m['events_complete'] is True
          and m['mode']=='formal' and m['recording']=='locked' and c['slot']==slot
          and seal['manifest_sha256']==manifest and seal['token']==run.run_id==m['run_id']==token
          and c['cid']==m['formal']['condition_sha256']==CID and c['rep']==start['rep']
          and (c['kind'],c['rep'])==(('retest',2) if slot==4266 else ('diagnostic',slot-4257))
          and c['versions']==dict(planning='P1.0.0',control='C1.0.0')
          and m['binding']['planning']['values']['move_base/obs_time']==5000.
          and m['step_ms']==50 and m['formal']['observation_ms']==180000 and sdk['first_sdk_ms']==0
          and m['last_ms']==sdk['last_sdk_ms']==50*(m['frame_count']-1)
          and m['frame_count']==sdk['steps']==seal['sdk']['live_frames']
          and seal['sdk']==m['write_queue']
          and seal['sdk']['received']==seal['sdk']['committed']==m['frame_count']+m['event_count']>0
          and seal['diagnostics']['received']==seal['diagnostics']['committed']>0
          and seal['pause']['token']==token and seal['pause']['cid']==CID,
          '单车锁定、清单、参数、位置、暂停或 SDK 身份不符')


def snapshot(origin,run,slot,token):
    """从已停止的未压缩原件读取。共享锁仅使用已存在的 .writer 文件。"""
    from recording_storage import STORE
    import evidence_blocks,retention
    paths=[origin/p for p in ('dispatch','prepare','watch.json','progress.jsonl','before.json','after.json',
                             f'pressure/{slot}-{token}.json',f'native-waits/{slot}-{token}.json')]
    paths.extend(run/p for p in ('manifest.json','sdk-execution.json','formal-finished.json','.writer',
                                   'history.db','sdk.blocks','native-planning.log'))
    file,=run.glob('glog/*/move_base/move_base_2*')
    paths.append(file)
    check(not any(os.path.lexists(run/p) for p in ('history.db-journal','history.db-wal','history.db-shm',STORE))
          and not retention.active(run) and not evidence_blocks.diagnostics_active(run),
          '车库正在写入、有临时事务文件或已转存，拒绝读取')
    out={}
    for p in paths:
        check(p.is_file() and p.resolve(strict=True)==p,'文件缺失或指向外部 '+str(p))
        s=p.stat()
        out[str(p.relative_to(origin))]=(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    return out


def attempt(doc,key,fun,*args,**kwargs):
    try:
        value=fun(*args,**kwargs)
    except FAILURES as e:
        doc['gaps'].append(dict(check=key,reason=str(e),error=type(e).__name__))
        return None
    doc[key]=True if value is None else value
    return value


def pause_details(rows,waits,errors,claim,token,lines,offsets,stamp):
    if claim['status']=='unreached':
        check(set(claim)=={'status','token','cid'} and pause_due(rows) is None
              and all(r['due'] is None for r in rows),'暂停未触发回执与帧不符')
        return dict(status='unreached')
    _,marks,stats=temporal(rows,waits,errors,claim,token,lines,offsets,stamp)
    return dict(status='resumed',anchors=marks,**stats)


def excerpts(collector,cycles,lines,window,focus,errors,waits):
    """只在日志可分界、两路计数和内容与周期候选都吻合时才展示位置投影。"""
    branches=_branches(lines,cycles,window)
    pos={CODE:0,WAIT:0}
    projected=[]
    for b in branches:
        events=[]
        for k in ([CODE] if b['index'] is None else [CODE,WAIT]):
            rec,t,*_=collector.wire[k][pos[k]]
            received=(errors if k==CODE else waits)[pos[k]]
            pos[k]+=1
            check(received['sequence']==rec['sequence'] and t==received['frame_ms'],'摘录顺序错位')
            events.append(dict(topic=k,ordinal=pos[k],received=received,observer=rec.get('q26_observer')))
        if b['cycle'] in focus:
            projected.append(dict(**b,candidate=events))
    return projected


def diagnose(run,origin,slot,seal,sdk,anchors):
    from recording_storage import open_binary,logs
    doc=dict(**SCOPE,gaps=[])
    token=run.run_id
    obj=Collector()
    try:
        _,groups,indices=counter_log(run.path)
        rows,errors,waits,last=read_monitors(run,indices,sdk['task_start_ms'],observe=monitor,collect=obj.record)
        stamp=last['monotonic_ns']
        pre,start,reply=anchors
        check(start['ns']<stamp<reply['ns'] and len(rows)==sdk['steps'] and last['sim_ms']==sdk['last_sdk_ms']
              and (last['arrived'] or last['failed'] or last['sim_ms']==sdk['task_start_ms']+180000),
              '末帧、观察窗或前后时间界不符')
        doc.update(frames=len(rows),dispatch_ms=sdk['task_start_ms'],end_ms=last['sim_ms'],stamp=stamp,
                   errors=len(errors),waits=len(waits),logged=len(indices),sequence_sha256=digest([errors,waits]))
        attempt(doc,'wait_prefix_checked',callback_order,waits,indices[:len(waits)])
        doc['groups']=groups
        lo,hi,_=_bounds(origin,token,slot,stamp,doc)
        limits=doc['clock_limits']
        file,=logs(run.path,'glog/*/move_base/move_base_2*')
        with open_binary(run.path,'native-planning.log') as f:
            raw=f.read()
        with open_binary(run.path,str(file.relative_to(run.path))) as f:
            glog=f.read()
        lines=parse(glog,False)
        claim=seal['pause']
        attempt(doc,'pause',pause_details,rows,waits,errors,claim,token,lines,(lo-stamp,hi-stamp),stamp)
        transfer=last['planning_log_read']
        cut=transfer['offset']
        doc.update(transfer=transfer,raw_bytes=len(raw),glog_rows=len(lines),
                   raw_sha256=sha(raw),glog_sha256=sha(glog))
        check(0<cut<=transfer['transferred']<=len(raw),'原生日志传输偏移不符')
        cycles,w=log_window(raw,glog,cut,(lo,hi))
        doc['window']=w
        doc['expected']=dict(errors=len(cycles),waits=sum(k is not None for _,k in cycles))
        walls=sorted(stamp+round(x['wall']*1e9)-x['ns'] for x in (pre,start))
        doc['dispatch_wall_bounds_ns']=walls
        if w['unread_before_end'] or w['last_before_ns']+1000>=walls[0] or (
                w['first_after_ns'] and walls[1]+1000>=w['first_after_ns']):
            doc['gaps'].append(dict(check='terminal',reason='存在帧前未读记录或派发时钟界无法独立分隔'))
        if len(indices)!=len(waits)+w['after_end_waits']:
            doc['gaps'].append(dict(check='count',reason='等待总数与实收、帧后总和不符'))
        src=attempt(doc,'source_time',obj.review,cycles,lines,w,errors,waits,rows,claim,clock_limits=limits)
        if src and not src['ok']:
            doc['gaps'].append(dict(check='source_time',reason='参见源时间或发布端点冲突'))
        passed=attempt(doc,'strict_order',strict_order,cycles,errors,waits)
        if not passed:
            note,_,_=explain_conflict(cycles,errors,waits)
            doc['order_conflict']=note
        focus={1,len(cycles)}
        for part in ('first_block','last_block'):
            block=doc.get('order_conflict',{}).get(part)
            if block:
                focus.update([block['first_cycle'],block['last_cycle']])
        for r in doc.get('source_time',{}).get('conflicts',[])[:4]:
            if type(r.get('cycle')) is int:
                focus.add(r['cycle'])
        doc['projection_note']='只按话题原序作候选，实收顺序看 sequence。不可据此补填缺失的发布身份。'
        attempt(doc,'cycle_evidence',excerpts,obj,cycles,lines,w,{i+j for i in focus for j in (-1,0,1)},
                errors,waits)
    except FAILURES as exc:
        doc['gaps'].append(dict(check='single_run',reason=str(exc),error=type(exc).__name__))
    def sample(item):
        r,t,previous,stamp=item
        return dict(sequence=r['sequence'],wire_ns=r['monotonic_ns'],frame_ms=t,
                    prior_frame_ns=previous,frame_ns=stamp,observed_ms=r['observed_sdk_ms'],
                    observer=r.get('q26_observer'),payload_sha256=digest(r['cdr_zlib']))
    doc['wire_excerpt']={k:dict(collected=len(v),complete_scan='frames' in doc,
                               first=sample(v[0]) if v else None,last=sample(v[-1]) if v else None)
                         for k,v in obj.wire.items()}
    if 'publishers' not in doc.get('source_time',{}):
        attempt(doc,'publisher_context',publisher_snapshots,{k:[r[0] for r in v] for k,v in obj.wire.items()})
    return doc


def _bounds(origin,token,slot,stamp,doc):
    limits={}
    lo,hi,n=bounds(origin,token,slot,stamp,clock_limits=limits)
    check(set(limits)=={'pressure','native-waits'} and sum(r['samples'] for r in limits.values())==n,
          '两路监测不齐')
    doc.update(clock_limits=limits,clock_samples=n,end_wall_bounds_ns=[lo,hi])
    return lo,hi,n


def inspect(source,slot,token,manifest):
    from history import RecordedRun
    origin=source_directory(source)
    check(origin.resolve(strict=True)==origin and re.fullmatch('[a-f0-9]{64}',manifest),
          '来源指向外部或缺少独立留存的清单摘要')
    anchors,info=preflight(origin,slot,token)
    path=origin/'S/runs/tad-sim/runs'/token
    state=snapshot(origin,path,slot,token)
    with (path/'.writer').open('rb') as lock:
        fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        check(snapshot(origin,path,slot,token)==state,'加共享锁时原件变化')
        check(sha((path/'manifest.json').read_bytes())==manifest,'停派原清单摘要变化')
        run=RecordedRun(path)
        seal=read(path/'formal-finished.json')
        sdk=read(path/'sdk-execution.json')
        identity(run,slot,token,manifest,seal,sdk,anchors[1])
        doc=diagnose(run,origin,slot,seal,sdk,anchors)
        check(snapshot(origin,path,slot,token)==state and preflight(origin,slot,token)==(anchors,info),
              '复核期间原件、服务或停派状态变化，丢弃结果')
    return dict(**doc,incident=info,manifest_sha256=manifest)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',required=True)
    p.add_argument('--slot',type=int,required=True)
    p.add_argument('--token',required=True)
    p.add_argument('--manifest-sha256',required=True)
    args=p.parse_args()
    try:
        doc=inspect(args.source,args.slot,args.token,args.manifest_sha256)
    except FAILURES as exc:
        doc=dict(**SCOPE,blocked=str(exc),error=type(exc).__name__)
    print(json.dumps(doc,ensure_ascii=False,indent=2,allow_nan=False))
    return 2 if 'blocked' in doc else 1  # 即使没有发现冲突也不产生成功放行信号。


if __name__=='__main__':
    raise SystemExit(main())
