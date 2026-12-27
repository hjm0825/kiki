"""仅复算 3801 原件。跨话题顺序不符合原准入要求，旁证不能替代正式结果。"""
import argparse
import base64
from collections import Counter
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import struct
from types import SimpleNamespace as NS
import zlib

from block_boundary import bounds
from block_review import callback_order, count_item, counter_log, freeze, movement, pause_due
from review_index import check, digest, read, sha, source_directory
from wait_terminal_review import CODE, WAIT, DRAIN, ZONE, log_window, parse

SOURCE='s-q11-q4tdl6zz'
TOKEN='1ae8b041ad4049129d8491907a9adada'
CID='b8364b1720ec4b54d745724cc128b6f1939fb068bf24a5260e66ad78eba2a881'
MANIFEST='e33c0614b4a72c4ccd25378713e888650a94aacd60abf2997a95a5432ed1b259'
LOGS=dict(native='a514b70fca0941a0d5d4c8bb6f1d5f8a9cfb91026b8dc3281ad55b4e6a0fa953',
          glog='d84bcf32f72ad6953752c89efc758cde014ff934f5178c71ffaaba56560285b3')
TYPES={CODE:'std_msgs/msg/Int16',WAIT:'geometry_msgs/msg/PointStamped'}


def decode(topic,r):
    """按本车原始 CDR 读取。错误码没有源时间，不能从同帧的等待消息补写。"""
    data=zlib.decompress(base64.b64decode(r['cdr_zlib'],validate=True))
    check(data[:4]==b'\x00\x01\x00\x00' and r['type']==TYPES[topic],'CDR 格式或话题类型变化')
    if topic==CODE:
        check(len(data)==8,'错误码 CDR 长度错误')
        return struct.unpack_from('<h',data,4)[0]
    check(len(data)==44 and data[16]==0,'等待计数 CDR 长度或坐标系错误')
    sec,ns,size=struct.unpack_from('<iII',data,4)
    check(size==1 and 0<=ns<10**9 and ns%50_000_000==0,'等待计数源戳错误')
    x,y,z=struct.unpack_from('<ddd',data,20)
    return NS(header=NS(frame_id='',stamp=NS(sec=sec,nanosec=ns)),point=NS(x=x,y=y,z=z))


def read_monitors(run,indices,dispatch,observe=None,collect=None):
    """只读帧目录及运动、控制、两个监视通道。原始顺序不改动。"""
    rows,errors,waits=[],[],[]
    keys={'motion','control','wire:'+WAIT,'wire:'+CODE}
    prev=floor=0
    dbfile=run.path/'history.db'
    check(dbfile.is_file() and dbfile.resolve()==dbfile and not any(
        dbfile.with_name(dbfile.name+s).exists() for s in ('-journal','-wal')), '单车库未关闭')
    with closing(sqlite3.connect(dbfile.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        for t,ref in db.execute('SELECT t,block FROM frames ORDER BY t'):
            f,gaps=run._sample(db,t,ref,keys)
            check(not gaps and f['sim_ms']==f['sdk_ms']==t==50*len(rows) and DRAIN not in f
                  and f['task_start_ms']==(dispatch if dispatch is not None and t>=dispatch else None)
                  and f['monotonic_ns']>prev,
                  '帧时钟、派发、录制通道或收尾模式不符')
            stamp=f['monotonic_ns']
            status=f['wire_status']
            if observe is not None:
                observe(status,t)
            for name in TYPES:
                for rec in f.get('wire',{}).get(name,[]):
                    seq,ns=rec['sequence'],rec['monotonic_ns']
                    check(rec['source']=='S.monitor' and rec['clock']=='raw_only' and rec['clock_origin_ms']==1000
                          and rec['sdk_ms'] is rec['ros_ns'] is None and rec['observed_sdk_ms'] in (t-50,t)
                          and prev<ns<stamp and floor<seq<=status['last_sequence']
                          and type(ns) is int and type(seq) is int,'监视回调来源或接收边界不符')
                    msg=decode(name,rec)
                    if collect is not None:
                        collect(name,rec,t,prev,stamp)
                    if name==CODE:
                        errors.append(dict(code=msg,sequence=seq,monotonic_ns=ns,frame_ms=int(t),
                                           observed_ms=rec['observed_sdk_ms']))
                    else:
                        check(len(waits)<len(indices),'额外等待消息')
                        waits.append(count_item(rec,msg,int(t),indices[len(waits)][1]))
            c,extra=f['control'],f['representative_business']
            check(extra['cid']==CID and extra['ms']==t,'冻结专项身份变化')
            rows.append(dict(ms=int(t),stamp=stamp,speed=f['speed'],x=f['x'],y=f['y'],
                             due=extra.get('freeze_due_ms'),accepted=c['accepted'],age=c['lease_age'],
                             sequence=c['sequence'],brake=c['brake'],reason=c['reason']))
            prev,floor=stamp,status['last_sequence']
    check(rows and len(rows)==run.manifest['frame_count'],'帧计数不符')
    return rows,errors,waits,f


def order(cycles,errors,waits,since):
    """逐话题比对整段值序列，再按分支下标报告实收先后。无跨话题的发布序号。"""
    check([e['code'] for e in errors]==[code for code,i in cycles]
          and [a['branch_index'] for a in waits]==[i for code,i in cycles if i is not None]
          and all((i is not None)==(code==4) for code,i in cycles),'已读分支与实收数量或内容不一致')
    for records in (errors,waits):
        check(all(x['sequence']<y['sequence'] and x['monotonic_ns']<y['monotonic_ns']
                  and x['frame_ms']<=y['frame_ms'] for x,y in zip(records,records[1:])),'单话题实收错序')
    j=0
    leads=[]
    for i,e in enumerate(errors):
        if e['code']!=4:
            continue
        a=waits[j]
        j+=1
        check(a['frame_ms']==e['frame_ms'] and a['sequence']<e['sequence']
              and a['monotonic_ns']<e['monotonic_ns'] and (not i or
              (errors[i-1]['sequence']<a['sequence'] and errors[i-1]['monotonic_ns']<a['monotonic_ns'])),
              '3801 既有等待先收、同帧及不交叠的实收特征被改写')
        leads.append(e['monotonic_ns']-a['monotonic_ns'])
    check(leads and j==len(waits),'没有可独立复核的反序记录')
    return dict(wait_first=j,same_frame=j,min_ns=min(leads),max_ns=max(leads),monitor_since_ms=since)


def log_segment(glog,claim,offsets):
    """同一主机的整段时钟偏差范围，加上日志 1 微秒分辨率。"""
    lo,hi=offsets
    limits=[(claim[k]+lo,claim[k]+hi) for k in ('begin_ns','end_ns')]
    inside=[]
    suffix=[]
    for n,_,m in parse(glog,False):
        text='2026'+m[1].decode()+' '+':'.join(v.decode() for v in m.group(2,3,4))+'.'+m[5].decode()
        wall=datetime.strptime(text,'%Y%m%d %H:%M:%S.%f').replace(tzinfo=ZONE)
        ns=int(wall.timestamp())*10**9+wall.microsecond*1000
        check(all(ns+1000<a or ns>b+1000 for a,b in limits),'日志与暂停边界重叠')
        if limits[0][1]<ns<limits[1][0]:
            inside.append((n,int(m[6]),ns))
        if n>=36516:
            suffix.append((n,int(m[6]),ns))
    check([(n,line) for n,line,_ in suffix]==[(36516,3226),(36517,3227),(36518,3274)],
          '收尾分支或日志行号变化')
    after=dict(cycles=1,waiting=1,first_glog_line=suffix[0][0],last_glog_line=suffix[-1][0],
               first_wall_ns=suffix[0][2],last_wall_ns=suffix[-1][2])
    check(Counter(src for _,src,_ in inside)=={3226:20,3227:20,3274:20,3299:2},'暂停段日志变化')
    return after,dict(wall_bounds_ns=limits,wait_calls=20,sleep_rows=2,first=inside[0],last=inside[-1])


def pause_detail(rows,errors,waits,claim):
    due=pause_due(rows)
    check(due==40850 and movement(rows)==[dict(low_ms=39850,confirmed_ms=40850)]
          and all(r['due']==(due if r['ms']>=due else None) for r in rows)
          and claim['cid']==CID and claim['request']['ms']==40850 and claim['frozen']['ms']==40900,
          '低速、停稳、请求或冻结位置不符')
    pause,marks=freeze(rows,waits,claim,TOKEN,due)
    held=pause['at_hold']
    start,end=claim['begin_ns'],claim['end_ns']
    check(end-start==2001580338 and not pause['received_during_hold']
          and not any(start<=r['monotonic_ns']<end for r in errors)
          and len(held)==22 and held[0]['monotonic_ns']<start<end<held[1]['monotonic_ns']
          and (held[0]['frame_ms'],held[-1]['frame_ms'])==(40900,41450)
          and pause['before']['stamp_ms']==40800 and pause['after']['stamp_ms']==40950,
          '冻结段实收、同戳条目或暂停后序列不符')
    controls=pause['controls']
    check([r['ms'] for r in controls if not r['accepted']]==[40950,41000,41050,41100]
          and all(c['accepted'] is False and c['reason']=='control_not_allowed' for c in controls[1:5])
          and [r['ms'] for r in controls if r['age']['wall_only_expired']]==[40950,41000]
          and [r['ms'] for r in controls if r['age']['confirming_renewal']]==[41050,41100]
          and all(r['speed']==0 and r['brake']==1 for r in controls)
          and controls[5]['sequence']==851 and controls[5]['accepted'],'控制保护或恢复时刻变化')
    return pause,marks


def dispatch_bounds(journal,stamp,window):
    hits=[i for i,r in enumerate(journal) if r['event']=='开始' and r.get('slot')==3801]
    check(len(hits)==1 and hits[0]>0,'3801 派发次数或位置不符')
    i=hits[0]
    pair=journal[i-1:i+1]
    check(pair[0]['event']=='发车写盘检查' and pair[0]['ok'] and pair[1]['token']==TOKEN
          and [r['event'] for r in journal[i:i+4]]==['开始','回读','归档对账','异常']
          and journal[i+1]['token']==TOKEN and '等待回调早于错误码' in journal[i+3]['error']
          and pair[0]['ns']<pair[1]['ns']<stamp<journal[i+1]['ns'],'3801 原派发与停派记录不符')
    anchors=sorted(stamp+round(r['wall']*1e9)-r['ns'] for r in pair)
    check(window['last_before_ns']+1000<anchors[0] and anchors[1]+1000<window['first_after_ns'],
          '发车锚点无法分开日志前缀和末帧后周期')
    return anchors


def inspect():
    from history import RecordedRun
    from recording_storage import open_binary,logs
    origin=source_directory(SOURCE)
    path=origin/'S/runs/tad-sim/runs'/TOKEN
    check(path.resolve()==path and sha((path/'manifest.json').read_bytes())==MANIFEST,'3801 原清单变化')
    run=RecordedRun(path)
    m=run.manifest
    seal=read(path/'formal-finished.json')
    clock=read(path/'sdk-execution.json')
    c=m['campaign']
    check(seal['manifest_sha256']==MANIFEST and seal['token']==m['run_id']==TOKEN
          and m['mode']=='formal' and m['recording']=='locked' and run.status=='complete' and m['events_complete']
          and c['slot']==3801 and c['kind']=='original' and c['rep']==3 and c['cid']==m['formal']['condition_sha256']==CID
          and c['versions']==dict(planning='P1.0.0',control='C1.0.0')
          and m['binding']['planning']['values']['move_base/obs_time']==5000.
          and m['step_ms']==50 and m['frame_count']==clock['steps']==seal['sdk']['live_frames']==3647
          and seal['sdk']['received']==seal['sdk']['committed'] and clock['first_sdk_ms']==0
          and m['last_ms']==clock['last_sdk_ms']==clock['task_start_ms']+180000==182300,
          '3801 采集身份、原参数、时钟或锁定状态不符')
    file,=logs(path,'glog/*/move_base/move_base_2*')
    with open_binary(path,'native-planning.log') as stream:
        raw=stream.read()
    with open_binary(path,str(file.relative_to(path))) as stream:
        glog=stream.read()
    check(dict(native=sha(raw),glog=sha(glog))==LOGS,'3801 两份原始日志摘要变化')
    _,groups,indices=counter_log(path)
    rows,errors,waits,last=read_monitors(run,indices,clock['task_start_ms'])
    check(len(rows)==3647 and not last['arrived'] and not last['failed'],'3801 末帧或任务终态错误')
    transfer=last['planning_log_read']
    cut,stamp=transfer['offset'],last['monotonic_ns']
    lo,hi,samples=bounds(origin,TOKEN,3801,stamp)
    cycles,w=log_window(raw,glog,cut,(lo,hi))
    journal=[json.loads(line) for line in (origin/'progress.jsonl').read_bytes().splitlines()]
    anchors=dispatch_bounds(journal,stamp,w)
    after,inside=log_segment(glog,seal['pause'],(lo-stamp,hi-stamp))
    check(cut==transfer['transferred']==5475973 and len(raw)-cut==9497 and stamp==12749360291215
          and (lo,hi,samples)==(1798267266691121213,1798267266691147418,4453)
          and (w['branch_rows'],w['read_rows'],w['unread_before_end'],w['after_end_rows'])==(5234,5231,0,3)
          and w['after_end_waits']==w['after_end_errors']==1 and w['first_after_ns']==after['first_wall_ns']
          and w['last_before_ns']+1000<lo<=hi<after['first_wall_ns']-1000
          and parse(raw,True)[-1][0]==57526 and len(indices)==1445
          and len(cycles)==len(errors)==1821 and len(waits)==1444,
          '末帧、读取字节、末帧后日志或窗口内实收不符')
    # 仅从已证实属于末帧之后的日志末尾排除一次，不更改实收顺序。
    callback_order(waits,indices[:-1])
    since={k:last['wire_status']['monitor_since_ms'][k] for k in TYPES}
    received=order(cycles,errors,waits,since)
    check(received==dict(wait_first=1444,same_frame=1444,min_ns=66581,max_ns=21725580,
                        monitor_since_ms={CODE:800.,WAIT:600.}), '3801 注册或实收顺序变化')
    pause,marks=pause_detail(rows,errors,waits,seal['pause'])
    stopped=[t['stamp_ms'] for t in waits if t['stamp_ms']>=marks['freeze_due']]
    span=dict(stop=0,start=marks['freeze_due'],first=stopped[0],last=stopped[-1],calls=len(stopped))
    codes=[(r['code'],r['sequence'],r['monotonic_ns']) for r in errors]
    intervals=Counter(str(b['stamp_ms']-a['stamp_ms']) for a,b in zip(waits,waits[1:]))
    waiting=dict(calls=len(waits),logged=len(indices),errors=len(errors),cycles=len(cycles),
                 missing_callbacks=dict(errors=0,waiting=0),order=received,after_end=after,
                 groups=groups,first=waits[0],last=waits[-1],sequence_sha256=digest(waits),
                 errors_sha256=digest(codes),last_error=list(codes[-1]),intervals_ms=dict(intervals),
                 stamp=stamp,end_ms=last['sim_ms'],offset=cut,transfer=transfer,tail_bytes=len(raw)-cut,
                 dispatch_wall_bounds_ns=anchors,tail_sha256=sha(raw[cut:]),
                 log_hashes=LOGS,lines=w['branch_rows'],last_native_line=57526,last_glog_line=36518,
                 wall_bounds_ns=[lo,hi],clock_samples=samples)
    paired=[e for e in errors if e['code']==4]
    leads=[e['monotonic_ns']-a['monotonic_ns'] for e,a in zip(paired,waits)]
    pairs={k:dict(error=paired[i],waiting=waits[i],lead_ns=leads[i])
           for k,i in [('first',0),('last',-1),('shortest',leads.index(min(leads))),('longest',leads.index(max(leads)))]}
    return dict(slot=3801,source=SOURCE,token=TOKEN,cid=CID,manifest=MANIFEST,frame_count=len(rows),
                algorithm_changed=False,signed_off=False,admissible=False,waiting=waiting,clock_pause=pause,
                interval=inside,marks=marks,window=w,examples=pairs,stopped=span,
                scope='两话题各自的实收序列与窗口内日志对齐，跨话题接收顺序不满足原准入。'
                      '相同内容的消息没有共用发布序号，不能由分支下标证明逐条发布身份、DDS 到达时刻或缺口成因。')


def check_trace(report,trace):
    detail=trace['details']
    wait=detail['waiting']
    check(report['slot']==3801 and report['token']==TOKEN and report['admissible'] is False
          and report['algorithm_changed'] is False and report['signed_off'] is False
          and trace['triggered'] is None and trace['business_metrics']=={} and not trace['drift']
          and trace['count']==trace['sweep']['frames']==report['frame_count']==3647
          and trace['frames']['last']==182300 and all(trace['frames'].get(k)==v for k,v in report['marks'].items())
          and digest(detail['clock_pause'])==digest(report['clock_pause']) and len(wait['stopped'])==1
          and all(wait['stopped'][0].get(k)==v for k,v in report['stopped'].items())
          and 'after_frame' not in wait and 'unread_before_end' not in wait
          and all(k in wait and digest(wait[k])==digest(v)
                                              for k,v in report['waiting'].items()),
          '3801 补封旁证与独立复算的判定边界、暂停、实收或末帧证据不同')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--trace',type=Path,help='另与正式补封的 wait-count-3801.json 核对')
    p.add_argument('--check',type=Path,help='与既有只读复算核对。省略时仅打印 JSON')
    args=p.parse_args()
    data=inspect()
    if args.trace:
        check_trace(data,read(args.trace))
    if args.check:
        check(digest(data)==digest(read(args.check)),'3801 独立复算发生变化')
        print(3801,digest(data))
    else:
        print(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2))
