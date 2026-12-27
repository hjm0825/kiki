"""4259 专用、独立、只读。仅 history.RecordedRun._sample 用于解包，不调用原核验或归档过程。"""
import base64
from bisect import bisect_right
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone, timedelta
import fcntl
import hashlib
import heapq
import json
import os
from pathlib import Path
import re
import sqlite3
import struct
import sys
import zlib

ROOT=Path(__file__).resolve().parents[5]
O=ROOT/'S/runs/s-q11-qiys2knz'
PREV=ROOT/'S/runs/s-q11-os3mos4a'
TOKEN='94ab04fef38145e18659bfbb55c91a6c'
P=O/'S/runs/tad-sim/runs'/TOKEN
CID='b8364b1720ec4b54d745724cc128b6f1939fb068bf24a5260e66ad78eba2a881'
MANIFEST='5a13b4454c4a51887f98c1f34cfbfbd9ee74cf13826fc19343606a1cf4746531'
TICKET='7c3d6c383627a2e46224a54101bdf7a98befb4ebaf9725f84a203ed39d3e592b'
JOURNAL='962442b54c1932486acfc9f3eb850df04122c3334c696c2c5c669ef8205621e1'
E='/nav_error_code'
W='/obstime_count'
TYPES={E:'std_msgs/msg/Int16',W:'geometry_msgs/msg/PointStamped'}
DAY=int(datetime(2026,12,26,tzinfo=timezone(timedelta(hours=8))).timestamp())*10**9
PATTERN=re.compile(rb'move_base\.cpp:(3204|3226|3227|3274|3299)\]')
LINE=re.compile(rb'I1226 (\d\d):(\d\d):(\d\d)\.(\d{6}) +(\d+) move_base\.cpp:(\d+)\] (.+)')
US=1000


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def sha(buf):
    return hashlib.sha256(buf).hexdigest()


def digest(o):
    return sha(json.dumps(o,sort_keys=True,allow_nan=False,separators=(',',':'),ensure_ascii=False).encode())


def doc(p):
    return json.loads(p.read_bytes())


def metadata():
    paths=[O/k for k in ('before.json','after.json','prepare','dispatch','watch.json','progress.jsonl',
          f'pressure/4259-{TOKEN}.json',f'native-waits/4259-{TOKEN}.json')]
    paths.extend(P/k for k in ('.writer','history.db','manifest.json','sdk-execution.json','formal-finished.json',
                                'sdk.blocks','native-planning.log'))
    glog,=P.glob('glog/*/move_base/move_base_2*')
    paths.extend([glog,PREV/'after.json'])
    for p in [P/'history.db-journal',P/'history.db-wal',P/'history.db-shm',P/'.zstd-v1',
              P.parent/f'.active-{TOKEN}',P.parent/f'.diagnostics-{TOKEN}']:
        require(not os.path.lexists(p),'存在活动、事务或转存标记 '+str(p))
    state={}
    for p in paths:
        require(p.resolve(strict=True)==p and p.is_file(),'路径异常 '+str(p))
        s=p.stat()
        state[str(p.relative_to(ROOT))]=[s.st_dev,s.st_ino,s.st_size,s.st_ctime_ns,s.st_mtime_ns]
    after=doc(O/'after.json')
    require(not after['services'] and after==doc(O/'before.json')==doc(PREV/'after.json'),'未确认服务退出')
    return state,glog


def identity():
    t=doc(O/'dispatch')
    require(t==doc(O/'prepare') and digest(t)==TICKET==doc(O/'watch.json')['ticket']
            and t['stage_index']==2 and t['out']==O.name and t['source']==PREV.name
            and t['preview_only'] is False and 4259 in t['queue'] and CID in t['scope'],'派发来源变化')
    raw=(O/'progress.jsonl').read_bytes()
    require(sha(raw)==JOURNAL,'停派日志变化')
    journal=[json.loads(r) for r in raw.splitlines()]
    pre,start,read,post,stop=journal[-5:]
    require([e['event'] for e in journal[-5:]]==['发车写盘检查','开始','回读','归档对账','异常']
            and pre['ok'] and start['token']==read['token']==TOKEN and start['cid']==CID
            and start['slot']==read['slot']==4259 and start['rep']==2 and read['audit']=='verified'
            and read['platform']==read['algorithm']=='证据不足'
            and post['result']['completed']==1 and '两份原始控制、错误与等待日志不符' in stop['error']
            and [r for r in journal if r['event']=='开始']==[start],'停派链错配')
    m=doc(P/'manifest.json')
    seal=doc(P/'formal-finished.json')
    sdk=doc(P/'sdk-execution.json')
    c=m['campaign']
    require(sha((P/'manifest.json').read_bytes())==MANIFEST==seal['manifest_sha256']
            and seal['token']==m['run_id']==TOKEN and m['schema']==2 and m['recording']=='locked'
            and m['status']=='complete' and m['events_complete'] is True and m['mode']=='formal'
            and (c['slot'],c['kind'],c['rep'],c['side'])==(4259,'diagnostic',2,0)
            and c['versions']==dict(planning='P1.0.0',control='C1.0.0')
            and c['cid']==CID==m['formal']['condition_sha256'] and m['formal']['observation_ms']==180000
            and m['binding']['planning']['values']['move_base/obs_time']==5000
            and seal['sdk']==m['write_queue'] and m['step_ms']==50 and sdk['first_sdk_ms']==0
            and sdk['steps']==m['frame_count']==seal['sdk']['live_frames']==3646
            and m['last_ms']==sdk['last_sdk_ms']==sdk['task_start_ms']+180000==182250
            and seal['sdk']['received']==seal['sdk']['committed']==m['event_count']+m['frame_count']
            and seal['diagnostics']['received']==seal['diagnostics']['committed']>0,'单车清单或双流身份错配')
    pause=seal['pause']
    require(pause['token']==TOKEN and pause['cid']==CID and pause['status']=='resumed'
            and pause['end_ns']>=pause['begin_ns']+2*10**9,'冻结任务身份或回执不符')
    return sdk,pause,(pre,start,read)


def parse_logs(data,raw=False):
    require(b'obs time set to' not in data and b'obs wait over. start replan' not in data,'存在改参或重规划')
    records=[]
    offset=0
    for n,row in enumerate(data.split(b'\n'),1):
        offset+=len(row)+1
        if not PATTERN.search(row):
            continue
        require(offset<=len(data),f'日志 {n} 行无结束符')
        if raw:
            head=re.match(rb'\[move_base-\d+\] ',row)
            require(head,f'原生日志 {n} 行前缀错误')
            row=row[head.end():]
        m=LINE.fullmatch(row)
        require(m,f'控制日志 {n} 行异常')
        h,mi,s,us,tid,k=map(int,m.groups()[:6])
        require(h<24 and mi<60 and s<60,'日志时间非法')
        stamp=DAY+((h*3600+mi*60+s)*1000000+us)*US
        require(not records or records[-1]['time']<=stamp,'日志时钟逆行')
        records.append(dict(line=n,offset=offset,raw=row,body=m[7],time=stamp,tid=tid,k=k))
    return records


def pair_logs(native,glog):
    a,b=parse_logs(native,True),parse_logs(glog)
    require(b and [q['raw'] for q in a]==[q['raw'] for q in b],'双日志五类标识、顺序或正文不符')
    require(len({q['tid'] for q in b})==1,'控制线程变更')
    for x,y in zip(a,b):
        y.update(native_line=x['line'],native_end=x['offset'])
    return b


def brackets(rows):
    """按本车同线程 3204 序列建不重叠的发布区间。禁用实收位置作为周期键。"""
    cycles=[]
    for q in rows:
        if q['k']==3204:
            cycles.append([])
        require(cycles,'控制组缺少 3204')
        cycles[-1].append(q)
    spans=[]
    index=0
    for no,group in enumerate(cycles,1):
        require([x['k'] for x in group[:3]]==[3204,3226,3227] and
                group[0]['body']==b'move_base:published DeciderOutput',f'{no} 控制组起始错误')
        cmd=re.fullmatch(rb'compute_velocity_command:([01]) setlimitok:1',group[1]['body'])
        err=re.fullmatch(rb'error_code:(-?\d+)',group[2]['body'])
        require(cmd and err,f'{no} 非正常规划结果路径')
        code=int(err[1])
        if cmd[1]==b'1':
            require(code!=4,f'{no} 成功分支不得进入障碍等待')
            index=0
        info=dict(cycle=no,code=code,glog=[r['line'] for r in group],
                  native=[r['native_line'] for r in group],
                  source_lines=[(r['k'],r['time']) for r in group])
        spans.append(dict(**info,topic=E,low=group[0]['time']+US,high=group[1]['time']))
        if code!=4:
            require(len(group)==3,f'{no} 非等待路径多出等待行')
            continue
        logged=index%10==0
        require(len(group)==4+logged and group[3]['k']==3274 and group[3]['body']==b'error_obstacle_stop',
                f'{no} 等待入口或行数不符')
        if logged:
            expected=f'sleep {index//10} of 5000 seconds, and replan globalpath'.encode()
            require(group[4]['k']==3299 and group[4]['body']==expected,f'{no} 十次抽样计数不符')
        # 没有下一条 3204 时不制造最后 W 的发布上界。
        spans.append(dict(**info,topic=W,index=index,low=group[-1]['time']+US,
                          high=cycles[no][0]['time'] if no<len(cycles) else None))
        index+=1
    require(all(x['high'] is None or x['low']<x['high'] for x in spans)
            and all(x['high']<=y['low'] for x,y in zip(spans,spans[1:])),'日志发布区间不唯一')
    return spans


def clocks(stamp,anchors):
    pre,start,read=anchors
    require(pre['ns']<start['ns']<stamp<read['ns'],'发车锚或回读时钟错误')
    dispatch=[stamp+round(x['wall']*1e9)-x['ns'] for x in (pre,start)]
    monitor={}
    for name,label in [('pressure','mono_ns'),('native-waits','monotonic_ns')]:
        item=doc(O/name/f'4259-{TOKEN}.json')
        rows=item['samples']
        require(item['stage']==O.name and item['token']==TOKEN and item['slot']==4259
                and item['columns'][:2]==[label,'wall_ns'] and rows[0][0]<stamp<rows[-1][0]
                and all(a[0]<b[0] for a,b in zip(rows,rows[1:])),'监测时钟不覆盖末帧')
        delta=[b-a for a,b,*_ in rows]
        monitor[name]=dict(count=len(rows),start=rows[0][0],end=rows[-1][0],
                           min_upper=min(delta),max_upper=max(delta))
    return dict(dispatch=[min(dispatch),max(dispatch)],sampled=monitor,
                shell=[stamp+min(v['min_upper'] for v in monitor.values()),
                       stamp+max(v['max_upper'] for v in monitor.values())])


def decode(topic,encoded):
    body=base64.b64decode(encoded,validate=True)
    d=zlib.decompressobj()
    cdr=d.decompress(body)+d.flush()
    require(d.eof and not d.unused_data and not d.unconsumed_tail and cdr[:4]==b'\0\1\0\0','CDR 封装错误')
    if topic==E:
        require(len(cdr)==8,'E 字节宽度异常')
        return dict(code=struct.unpack_from('<h',cdr,4)[0])
    require(topic==W and len(cdr)==44,'W 字节宽度异常')
    s,ns,n=struct.unpack_from('<iII',cdr,4)
    require(n==1 and cdr[16]==0 and 0<=ns<10**9 and ns%50000000==0,'W 消息头错误')
    return dict(stamp_ms=(s-1)*1000+ns//10**6,point=list(struct.unpack_from('<ddd',cdr,20)))


def raw_records(run,db,sdk):
    """每个通道内部保持原位，仅按原 S sequence 归并已分通道的帧。"""
    events=[]
    frames=[]
    previous=lastseq=0
    keys={'motion','wire:'+E,'wire:'+W}
    for t,block in db.execute('SELECT t,block FROM frames ORDER BY t'):
        f,gaps=run._sample(db,t,block,keys)
        require(not gaps and f and len(frames)*50==t==f['sim_ms']==f['sdk_ms']
                and f['task_start_ms']==(None if t<sdk['task_start_ms'] else sdk['task_start_ms'])
                and f['representative_business']['cid']==CID and f['representative_business']['ms']==t
                and 'wait_terminal_drain' not in f and previous<f['monotonic_ns'],f'{t} 帧不完整或任务变化')
        status=f['wire_status']
        stamp=f['monotonic_ns']
        require(status['last_sequence']>=lastseq,'帧末总序号倒退')
        def stream(name):
            require(name in status['watched'] and status['monitor_since_ms'][name]==0 and
                    name not in status['unsupported'],'监测非首帧生效')
            floor=lastseq
            for r in f.get('wire',{}).get(name,[]):
                require(r['source']=='S.monitor' and r['type']==TYPES[name] and r['clock']=='raw_only'
                        and r['clock_origin_ms']==1000 and r['sdk_ms'] is None and r['ros_ns'] is None
                        and type(r['sequence']) is int and floor<r['sequence']<=status['last_sequence']
                        and previous<r['monotonic_ns']<stamp,'监视记录顺序或来源异常')
                floor=r['sequence']
                yield dict(topic=name,seq=floor,mono=r['monotonic_ns'],obs=r['observed_sdk_ms'],
                           frame=int(t),previous=previous,at=stamp,q=r['q26_observer'],
                           value=decode(name,r['cdr_zlib']),payload=digest(r['cdr_zlib']))
        now=list(heapq.merge(stream(E),stream(W),key=lambda e:e['seq']))
        events.extend(now)
        read=f['planning_log_read']
        require(read['offset']<=read['transferred'] and (not frames or frames[-1]['offset']<=read['offset']),
                '计划日志读取偏移回退')
        frames.append(dict(ms=int(t),mono=stamp,offset=read['offset'],seq=status['last_sequence'],
                           callbacks=[x['seq'] for x in now]))
        previous,lastseq=stamp,status['last_sequence']
    require(len(frames)==sdk['steps'] and not f['arrived'] and not f['failed'],'帧数或终态不符')
    return events,frames,read


def observe(events,frames,clock):
    """先核各回调的固有证据，完全不看期望周期。"""
    order=mono=wall=source=round_no=0
    last_source={E:0,W:0}
    last_stamp=-1
    gids={}
    groups={}
    missing=Counter()
    phases=Counter()
    rev=[]
    ceiling=min(v['max_upper'] for v in clock['sampled'].values())
    min_wire=min_src=None
    endpoints=Counter()
    for i,e in enumerate(events):
        topic=e['topic']
        q=e['q']
        s=q['source_timestamp_ns']
        recv=q['received_timestamp_ns']
        n=q['round']
        start,anchor,end=q['round_started_ns'],q['round_wall_ns'],q['round_clock_end_ns']
        take,real=q['take_mono_ns'],q['take_wall_ns']
        require(type(s) is int and s>last_source[topic] and s<=real,f'{i} 同话题源时钟重复、缺失或倒退')
        require(e['seq']>order and mono<take<=e['mono'] and wall<=real and n>=round_no,
                f'{i} 全局实收、取出时钟或轮次异常')
        if i:
            min_wire=min(min_wire or 10**18,e['mono']-mono)
            min_src=min(min_src or 10**18,s-source)
            before=events[i-1]['q']['received_timestamp_ns']
            if recv and before and before>recv:
                rev.append([order,e['seq']])
        require(recv is None or recv==0 or s<=recv<=real,f'{i} DDS 接收时钟不符')
        if not recv:
            missing['received:'+topic]+=1
        if q['publication_sequence_number'] in (None,0):
            missing['publication:'+topic]+=1
        else:
            raise ValueError('本机发布序号提供情况变化，另查')
        require(n>0 and e['previous']<start<=end<=take<=e['mono']<e['at'] and anchor<=real
                and (n==round_no or start>mono),'执行轮次越过帧或前一条记录')
        phase=q['phase']
        require(phase in ('pre','post') and q['sim_ms']==e['frame'] and
                e['obs']==e['frame']-(50 if phase=='pre' else 0)
                and 0<=q['timeout_ns']<=(5000000 if phase=='pre' else 2000000),'观察步号或阶段不符')
        phases[phase]+=1
        info=(start,anchor,end,phase,e['frame'],q['timeout_ns'])
        g=groups.setdefault(n,dict(anchor=info,lo=anchor-end,hi=anchor-start,seen=[]))
        require(g['anchor']==info and topic not in g['seen'],'同轮锚点不同或同一订阅重复')
        g['lo']=max(g['lo'],real-e['mono'])
        g['hi']=min(g['hi'],real-take)
        require(g['lo']<=min(ceiling,g['hi']),'同轮与取出、监控时钟不相容')
        g['seen'].append(topic)
        writer,=q['publishers_at_callback']
        gid=writer[3]
        require(writer==['/','move_base',TYPES[topic],gid] and re.fullmatch('[0-9a-f]{48}',gid)
                and int(gid,16)>0 and gids.setdefault(topic,gid)==gid,'发布者图快照异常')
        endpoints[topic]+=1
        if topic==W:
            require(last_stamp<=e['value']['stamp_ms']<=e['obs'] and e['value']['stamp_ms']>=0,'仿真源戳异常')
            last_stamp=e['value']['stamp_ms']
        last_source[topic]=s
        order,mono,wall,source,round_no=e['seq'],e['mono'],real,s,n
    require(len(set(gids.values()))==2,'双路发布端点缺失或相同')
    offsets=[min(g['anchor'][1]-g['anchor'][2] for g in groups.values()),
             max(g['anchor'][1]-g['anchor'][0] for g in groups.values())]
    upper=max(offsets[1],clock['shell'][1]-frames[-1]['mono'])
    for e in events:
        if e['topic']==W and e['value']['stamp_ms']:
            prev=frames[e['value']['stamp_ms']//50-1]
            require(prev['mono']+upper<e['q']['source_timestamp_ns'],'W 早于对应仿真时钟可能的发送时刻')
    return dict(rounds=len(groups),round_offsets_ns=offsets,rounds_sha256=digest(groups),gids=gids,
                snapshots=endpoints,missing_fields=missing,phases=phases,dds_reversal=rev,
                minimum_wire_gap_ns=min_wire,minimum_source_gap_ns=min_src,message_gid_known=False)


def match(spans,events,end_low):
    """按实收行走，使用源时钟而非实收序号猜测的周期定位。序号仅验证原序。"""
    floors=[p['low'] for p in spans]
    position={}
    matches=[]
    edges={}
    prev=-1
    seq=mono=0
    frame=-1
    for e in events:
        source=e['q']['source_timestamp_ns']
        k=bisect_right(floors,source)-1
        require(k>=0 and source<end_low,f"序号 {e['seq']} 无窗口内发布时间")
        p=spans[k]
        require(p['low']<source and (p['high'] is None or source<p['high'])
                and e['topic']==p['topic'],f"序号 {e['seq']} 发布时刻不落在同一话题的唯一日志区间")
        require(k not in position,f"重复顶替周期 {p['cycle']} 的 {p['topic']}")
        require(k>prev and seq<e['seq'] and mono<e['mono'] and frame<=e['frame'],
                f"实收顺序有交错或逆序，序号 {e['seq']}")
        if p['topic']==E:
            require(e['value']['code']==p['code'],'错误码 CDR 与日志不符')
        else:
            y=(p['index']+1)//10
            require(e['value']['point']==[5000.,float(y),5000.-y],'等待 CDR 与控制计数不符')
        high=p['high'] if p['high'] is not None else end_low
        for side,margin in [('lower',source-p['low']),('upper',high-source)]:
            name=f"{p['topic']}:{side}"
            if name not in edges or edges[name]['ns']>margin:
                edges[name]=dict(ns=margin,cycle=p['cycle'],sequence=e['seq'])
        position[k]=e
        matches.append(dict(cycle=p['cycle'],topic=p['topic'],sequence=e['seq'],source_ns=source,
                            frame=e['frame'],monotonic_ns=e['mono'],value=e['value']))
        seq,mono,frame,prev=e['seq'],e['mono'],e['frame'],k
    gaps=[v for i,v in enumerate(spans) if i not in position]
    counts=Counter(v['topic'] for v in spans)
    got=Counter(v['topic'] for v in events)
    both=[]
    for i,v in enumerate(spans):
        if v['topic']==W and i in position and i-1 in position:
            a,b=position[i-1],position[i]
            both.append((a['frame']==b['frame'],a['q']['round']==b['q']['round'],b['mono']-a['mono']))
    return dict(expected=counts,observed=got,empty_intervals=gaps,
                complete_pairs=len(both),same_frame=sum(x[0] for x in both),same_round=sum(x[1] for x in both),
                min_ew_ns=min((r[2] for r in both),default=None),max_ew_ns=max((r[2] for r in both),default=None),
                minimum_margins=edges,coverage_sha256=digest(matches),first=matches[:2],last=matches[-4:])


def hold_report(pause,events,frames,rows,lo,hi):
    h=pause['frozen']
    i=h['ms']//50
    a,b=pause['begin_ns'],pause['end_ns']
    require(frames[i]['mono']==h['stamp']<a<b<=frames[i+1]['mono'],'冻结期间帧推进或旁证不一致')
    def phase(ns,wall=True):
        if ns is None or ns==0:
            return 'unknown'
        x,y=(lo,hi) if wall else (0,0)
        if ns<a+x:
            return 'before'
        if ns>=b+y:
            return 'after'
        if a+y<=ns<b+x:
            return 'during'
        return 'boundary'
    info={k:{m:Counter() for m in ('source','received','take','wire')} for k in TYPES}
    frozen=Counter()
    for e in events:
        q=e['q']
        for name,point,is_wall in [('source',q['source_timestamp_ns'],True),
                                     ('received',q['received_timestamp_ns'],True),
                                     ('take',q['take_mono_ns'],False),('wire',e['mono'],False)]:
            info[e['topic']][name][phase(point,is_wall)]+=1
        if e['value'].get('stamp_ms')==h['ms']:
            frozen[(phase(q['source_timestamp_ns'])+'->'+phase(e['mono'],False))]+=1
    entries=[x for x in rows if x['k']==3274]
    return dict(held_ms=h['ms'],resume_ms=frames[i+1]['ms'],elapsed_ns=b-a,
                same_stamp_source_to_wire=frozen,topics=info,
                waiting_lines_during=sum(a+hi<x['time'] and x['time']+US<b+lo for x in entries))


def inspect():
    sys.path.insert(0,str(ROOT/'S/tools/tad_sim'))
    from history import RecordedRun
    before,glog=metadata()
    with (P/'.writer').open('rb') as handle:
        fcntl.flock(handle,fcntl.LOCK_SH|fcntl.LOCK_NB)
        require(metadata()==(before,glog),'原件变化')
        sdk,pause,anchors=identity()
        m=RecordedRun(P)
        require(not m.sdk_error and m.status=='complete','录制未正常关闭')
        native=(P/'native-planning.log').read_bytes()
        text=glog.read_bytes()
        records=pair_logs(native,text)
        slots=brackets(records)
        uri=(P/'history.db').as_uri()+'?mode=ro&immutable=1'
        with closing(sqlite3.connect(uri,uri=True)) as db:
            db.execute('PRAGMA query_only=ON')
            require(db.execute('PRAGMA query_only').fetchone()==(1,),'单车库未开启只读模式')
            events,frames,transfer=raw_records(m,db,sdk)
        require(metadata()==(before,glog),'读取前后原件、服务或活动标记变化')
    stamp=frames[-1]['mono']
    clock=clocks(stamp,anchors)
    evidence=observe(events,frames,clock)
    bounds=[*clock['shell'],*clock['dispatch'],*(stamp+k for k in evidence['round_offsets_ns'])]
    low,high=min(bounds),max(bounds)
    cut=transfer['offset']
    require(0<cut<=transfer['transferred']<=len(native) and native[cut-1]==10,'末帧已读日志未在整行处截止')
    require(records[-1]['native_end']<=cut and records[-1]['time']+US<low,
            '末帧前未全部读到控制日志或时序有重叠')
    found=match(slots,events,low)
    counts=Counter(r['k'] for r in records)
    last_decider=next(r for r in reversed(records) if r['k']==3204)
    last_command=next(r for r in reversed(records) if r['k']==3226)
    require(last_command['tid']==last_decider['tid'] and last_decider['line']<last_command['line']
            and frames[-2]['offset']<last_decider['native_end']<=records[-1]['native_end']<=cut,
            '最后周期同线程顺序或最后两帧已读范围不符')
    summary=dict(source=O.name,slot=4259,token=TOKEN,cid=CID,manifest_sha256=MANIFEST,ticket=TICKET,
                 journal_sha256=JOURNAL,diagnostic_only=True,admissible=False,signed_off=False,
                 raw_sha256=sha(native),glog_sha256=sha(text),raw_bytes=len(native),readback=transfer,
                 tail_bytes=len(native)-cut,tail_sha256=sha(native[cut:]),thread=records[0]['tid'],
                 log_counts=counts,normal_branch_rows=len(records)-counts[3204],all_parsed_records=len(records),
                 native_after_cut=sum(r['native_end']>cut for r in records),clock=clock,
                 envelope_ns=[low,high],last_branch_margin_ns=low-records[-1]['time']-US,
                 last_cycle_native_ends={r['k']:r['native_end'] for r in records if r['line']>=last_decider['line']},
                 last_e_call_envelope_ns=[last_decider['time'],last_command['time']+US],
                 last_e_latest_margin_ns=low-last_command['time']-US,
                 note='空位的 low/high 为核实已收消息所用的开区间。缺失消息没有观测时间。'
                      'E 调用取时范围按起始日志下界及后继日志上界另列。W 仅证等待入口。',
                 observation=evidence,matching=found,wire_projection_sha256=digest(events),frames=len(frames),
                 tail_frames=frames[-4:],last_callbacks=events[-2:],
                 pause=hold_report(pause,events,frames,records,low-stamp,high-stamp))
    return summary


if __name__=='__main__':
    print(json.dumps(inspect(),indent=2,ensure_ascii=False,allow_nan=False))
