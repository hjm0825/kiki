"""仅复算已有停派证据，不向正式判定提供后备路径。"""
from datetime import datetime
from hashlib import sha256

from formal import digest, require
from probes.formal_wait_check import verify_order
from recording_storage import logs, open_binary
from representative import ROOT
from representative_business_findings import Findings, paired_wait
from representative_wait_window import CODE, ZONE, align, branch_rows, cycles, monitor_offsets, partition


def unmatched(rows, errors, items):
    """已收部分逐条交错核验，单列剩余的一个完整控制周期。"""
    seq = cycles(rows)
    require(len(seq)==len(errors)+1 and seq[-1]['code']==4 and seq[-1]['wait']
            and sum(bool(s['wait']) for s in seq)==len(items)+1, '实收与控制、等待分支差额不符')
    align(seq[:-1],errors,items)
    return seq


def check_lines(raw, glog, offset):
    require(0<offset<len(raw) and raw[offset-1]==10 and glog.endswith(b'\n'), '等待缺口日志读取边界不完整')
    before=branch_rows(raw[:offset],native=True)
    after=branch_rows(raw[offset:],native=True)
    rows=branch_rows(glog,native=False)
    require(before and not after and [e[1] for e in before]==[e[1] for e in rows]
            and raw[:offset].endswith(before[-1][1]+b'\n'), '等待缺口双日志、已读边界或收尾发生变化')
    return before,rows


def unread_lines(raw,glog,off,errors,items):
    """一整个周期处于读界外。只拿已读部分与实收对齐，不把未读部分算作末帧后。"""
    prefix,suffix=partition(raw,glog,off)
    align(cycles(prefix),errors,items)
    tail=cycles(suffix)
    require(glog.endswith(b'\n') and [r[2] for r in suffix]==[3226,3227,3274]
            and len(tail)==1 and tail[0]['code']==4 and tail[0]['wait'] and not tail[0]['sleep'],
            '读界之外不是独立的一轮等待')
    native=branch_rows(raw,native=True)
    return native,prefix+suffix,dict(read_rows=len(prefix),unread_rows=len(suffix),
        cycles=len(tail),waiting=1,first_glog_line=suffix[0][0],last_glog_line=suffix[-1][0])


def drain_receipt(prev,last):
    """核实原末帧一次零超时收取的八条消息。日志时刻不能用来推定回调就绪。"""
    d=last['wait_terminal_drain']
    require(prev['sim_ms']+50==last['sim_ms']==d['ms']==d['dispatch_ms']+180000
            and prev['planning_log_read']['offset']==d['offset_before']<=d['offset_after']==last['planning_log_read']['offset']
            and prev['monotonic_ns']<d['start_ns']<d['end_ns']<last['monotonic_ns']
            and prev['wire_status']['last_sequence']<=d['sequence_before']<d['sequence_after']==last['wire_status']['last_sequence'],
            '4252 末帧收取边界不符')
    rows=sorted((x['sequence'],k,x['monotonic_ns'],x['observed_sdk_ms'],x['source'])
                for k,group in last['wire'].items() for x in group if x['sequence']>d['sequence_before'])
    require(len(rows)==8 and [r[0] for r in rows]==list(range(d['sequence_before']+1,d['sequence_after']+1))
            and all(k not in (CODE,'/obstime_count') and t==d['ms'] and source in ('S.monitor','S.rx')
                    and d['start_ns']<=ns<=d['end_ns'] for _,k,ns,t,source in rows)
            and all(a[2]<=b[2] for a,b in zip(rows,rows[1:])), '4252 末轮收取的回调、顺序或时钟不符')
    return d


def reverse_pairs(prefix,errors,frames,items):
    """只读核明 3801 的原始跨话题先后，任何一侧缺项或交叠仍不能解释。"""
    require(len(prefix)==len(errors)==len(frames) and errors and
            [r['code'] for r in prefix]==[x[0] for x in errors] and
            sum(bool(r['wait']) for r in prefix)==len(items)>0,'3801 错误码或等待与控制周期不符')
    previous=(0,0)
    spans=[]
    for row,(code,seq,ns),frame_ms in zip(prefix,errors,frames):
        seq0,ns0=previous
        require(seq0<seq and ns0<ns,'3801 错误码收取倒序')
        if row['wait']:
            item=items[len(spans)]
            require(code==4 and item['frame_ms']==frame_ms and seq0<item['sequence']<seq
                    and ns0<item['monotonic_ns']<ns,'3801 窗口内原始顺序、同帧或话题对应关系变化')
            spans.append(ns-item['monotonic_ns'])
        previous=seq,ns
    return dict(wait_first=len(spans),same_frame=len(spans),min_ns=min(spans),max_ns=max(spans))


def interleaved_pairs(prefix,errors,frames,items):
    """4265 只按两路各自的序位复现原拒绝。未提供共同周期号，不认定发布身份。"""
    from itertools import pairwise
    require(len(prefix)==len(errors)==len(frames)>0 and
            [r['code'] for r in prefix]==[x[0] for x in errors] and
            sum(bool(r['wait']) for r in prefix)==len(items)>0,
            '4265 通道原文或数量与窗口不符')
    try:
        align(prefix,errors,items)
    except ValueError as exc:
        require(str(exc).endswith('导航错误码或等待到达顺序不符'),'4265 未复现同一停派原因')
    else:
        raise ValueError('4265 应保留原始窗口顺序核验失败')
    require(all(a[1]<b[1] and a[2]<b[2] for a,b in pairwise(errors))
            and all(a['sequence']<b['sequence'] and a['monotonic_ns']<b['monotonic_ns']
                    for a,b in pairwise(items)),'4265 单话题顺序不符')
    spans=[]
    same=0
    late=[]
    first=None
    for i,row in enumerate(prefix):
        if not row['wait']:
            continue
        code,s,t=errors[i]
        item=items[len(spans)]
        seq,ns=item['sequence'],item['monotonic_ns']
        require(code==4 and s<seq and t<ns and frames[i]<=item['frame_ms'],
                '4265 等待相对同序位错误码的关系不符')
        spans.append(ns-t)
        same+=frames[i]==item['frame_ms']
        if i+1<len(errors):
            _,next_seq,next_ns=errors[i+1]
            if next_seq<seq:
                require(seq==next_seq+1 and next_ns<ns and frames[i+1]==item['frame_ms']
                        and (i+2==len(errors) or seq<errors[i+2][1] and ns<errors[i+2][2]),
                        '4265 交错区间非相邻两周期')
                late.append(i+1)
                if first is None:
                    first=dict(frame_ms=frames[i+1],error_sequence=next_seq,wait_sequence=seq,lead_ns=ns-next_ns)
            else:
                require(seq<next_seq and ns<next_ns and item['frame_ms']<=frames[i+1],
                        '4265 非交错区间有未解释的到达差异')
    return dict(error_first=len(items),wait_first=0,same_frame=same,min_ns=min(spans),max_ns=max(spans),
                late_wait_cycles=late,first_conflict=first)


def reversed_order(run,items,groups,errors,frames,f,raw,glog,hashes,case):
    """保留原复核失败，分开列示双日志、真实回调和窗口外周期，不走正常判定。"""
    from probes.formal_block_check import COUNT
    from representative_wait_window import wall_window,check_offsets
    from representative_guard import events
    stamp=f['monotonic_ns']
    end=f['planning_log_read']
    off=end['offset']
    from representative_wait_recovery import INTERLEAVED
    cross=case is INTERLEAVED
    expected=(
        'eccbb8439bc7cdc504caf91e79cddb8de268884626f482e1b3edc395e6b3cd40',
        'e9737bd625fb213377b481a64fe240e9dd861ea03bc5f16f223de95c21274fcc') if cross else (
        'a514b70fca0941a0d5d4c8bb6f1d5f8a9cfb91026b8dc3281ad55b4e6a0fa953',
        'd84bcf32f72ad6953752c89efc758cde014ff934f5178c71ffaaba56560285b3')
    require((hashes['native'],hashes['glog'])==expected
        and b'obs time set to' not in glog and b'obs wait over. start replan' not in glog,
            f'{case.SLOT} 双日志、等待时长或超时重规划变化')
    before,after=partition(raw,glog,off)
    pre,post=cycles(before),cycles(after)
    order=(interleaved_pairs if cross else reverse_pairs)(pre,errors,frames,items)
    require(len(before)==(5230 if cross else 5231) and [q[2] for q in after]==[3226,3227,3274]
            and len(post)==1 and post[0]['wait'] and not post[0]['sleep']
            and sum(g['calls'] for g in groups)==len(items)+1,f'{case.SLOT} 双日志或末帧后分支不符')
    actual=run.at(f['sim_ms'],observed=True)['frame']
    order['monitor_since_ms']={key:actual['wire_status']['monitor_since_ms'][key] for key in (CODE,COUNT)}
    require(actual['monotonic_ns']==stamp and actual['planning_log_read']==end,f'{case.SLOT} 末帧交叉回读错位')
    offsets=monitor_offsets(run.path.parents[4],case.SLOT,case.TOKEN,stamp)
    bounds=check_offsets(stamp,offsets,before,after)
    journal=events(run.path.parents[4])
    require(journal[-4]['event']=='开始' and journal[-4]['token']==case.TOKEN and
            journal[-5]['event']=='发车写盘检查' and journal[-5]['ok'],f'{case.SLOT} 缺少派发锚点')
    anchors=wall_window(journal[-5:-3],stamp,before,after)
    def ns(q):
        wall=datetime.strptime('2026'+q[3],'%Y%m%d %H:%M:%S.%f').replace(tzinfo=ZONE)
        return int(wall.timestamp())*10**9+wall.microsecond*1000
    tail=dict(cycles=len(post),waiting=sum(bool(r['wait']) for r in post),
              first_glog_line=after[0][0],last_glog_line=after[-1][0],
              first_wall_ns=ns(after[0]),last_wall_ns=ns(after[-1]))
    intervals=verify_order(items)
    return dict(calls=len(items),logged=sum(g['calls'] for g in groups),errors=len(errors),cycles=len(pre),
                missing_callbacks=dict(errors=len(pre)-len(errors),waiting=sum(bool(r['wait']) for r in pre)-len(items)),
                groups=groups,first=items[0],last=items[-1],sequence_sha256=digest(items),
                errors_sha256=digest(errors),last_error=errors[-1],intervals_ms={str(k):v for k,v in intervals.items()},
                stamp=stamp,end_ms=f['sim_ms'],offset=off,transfer=end,tail_bytes=len(raw)-off,
                log_hashes=hashes,lines=len(before)+len(after),last_native_line=branch_rows(raw,native=True)[-1][0],
                last_glog_line=after[-1][0],wall_bounds_ns=bounds,clock_samples=len(offsets),
                order=order,after_end=tail,dispatch_wall_bounds_ns=anchors,tail_sha256=sha256(raw[off:]).hexdigest())


def terminal_rejection(waiting,run):
    """先走原始正式核验。正常通过或其他故障均不得转作 4259。"""
    from representative_wait_recovery import TERMINAL
    try:
        waiting.finish(run)
    except ValueError as exc:
        require(str(exc)=='正式采集核验失败 · '+TERMINAL.WARNING and waiting.tail is None,
                '4259 未复现原始分区拒绝')
    else:
        raise ValueError('4259 正式窗口未拒绝，不得套用停派旁证')


def terminal_prefix(control,wire,items):
    """只用实收前缀复算 4259 同车独立复核的源时投影。末轮不生成事件。"""
    from probes.formal_block_check import COUNT
    fields=('source_timestamp_ns','received_timestamp_ns','publication_sequence_number',
            'take_mono_ns','take_wall_ns','round','phase','timeout_ns','round_started_ns',
            'round_wall_ns','round_clock_end_ns','sim_ms')
    require(len(wire[CODE])+1==len(control) and len(wire[COUNT])==len(items)>0
            and sum(bool(c['wait']) for c in control)==len(items)+1 and control[-1]['wait'],
            '4259 实收前缀和末轮缺口不符')
    entries=[]
    spans=[]
    offsets=[]
    previous=mono=source=0
    for i,cycle in enumerate(control[:-1],1):
        for topic in ((CODE,COUNT) if cycle['wait'] else (CODE,)):
            j=i-1 if topic==CODE else len(spans)
            rec,ms,prev,end=wire[topic][j]
            q=rec['q26_observer']
            seq,ns=rec['sequence'],rec['monotonic_ns']
            require(seq>previous and ns>mono and prev<q['take_mono_ns']<=ns<end
                    and source<q['source_timestamp_ns']<=q['received_timestamp_ns']<=q['take_wall_ns']
                    and q['sim_ms']==ms and rec['observed_sdk_ms'] in (ms-50,ms)
                    and rec['source']=='S.monitor' and rec['clock']=='raw_only'
                    and rec['clock_origin_ms']==1000 and rec['sdk_ms'] is rec['ros_ns'] is None,
                    '4259 监视顺序、归帧或源时不符')
            payload=digest(rec['cdr_zlib'])
            stamp=None
            if topic==COUNT:
                item=items[j]
                require(entries[-1]['frame_ms']==ms==item['frame_ms']
                        and entries[-1]['observer']['round']==q['round']
                        and (seq,ns,payload)==(item['sequence'],item['monotonic_ns'],item['payload_sha256']),
                        '4259 同轮等待及其原文错配')
                stamp=item['stamp_ms']
                spans.append(ns-mono)
            previous,mono,source=seq,ns,q['source_timestamp_ns']
            offsets.extend(q['round_wall_ns']-q[k] for k in ('round_clock_end_ns','round_started_ns'))
            entries.append(dict(cycle=i,topic=topic,ordinal=j+1,sequence=seq,frame_ms=int(ms),
                    wire_ns=ns,observed_ms=rec['observed_sdk_ms'],prev_ns=prev,stamp_ms=stamp,
                    payload_sha256=payload,observer={k:q[k] for k in fields}))
    order=dict(error_first=len(spans),same_frame=len(spans),min_ns=min(spans),max_ns=max(spans))
    return digest(entries),order,offsets


def terminal_bounds(run,case,stamp,wire,control,items,status):
    from probes.formal_block_check import COUNT
    from representative_guard import events
    proof,order,offsets=terminal_prefix(control,wire,items)
    # 同一录制在 wait-stop-4259.json 中按每周期的独立源时上下界验证过此投影。
    require(proof=='bd3fd88ddc1aba8164522a78290c1750065125bcce697cb39f1edce18d136ff3',
            '4259 实收前缀与独立源时核验不符')
    order['monitor_since_ms']={k:status['monitor_since_ms'][k] for k in (CODE,COUNT)}
    journal=events(run.path.parents[4])
    i,=[j for j,e in enumerate(journal) if e['event']=='开始' and e['slot']==case.SLOT and e['token']==case.TOKEN]
    require(i>0 and journal[i-1]['event']=='发车写盘检查' and journal[i-1]['ok']
            and journal[i-1]['ns']<journal[i]['ns']<stamp,'4259 缺少发车锚点')
    dispatch=sorted(stamp+round(e['wall']*1e9)-e['ns'] for e in journal[i-1:i+1])
    return dict(order=order,source_sha256=proof,dispatch_wall_bounds_ns=dispatch,
                missing_cycle=len(control),wait_call_before_end=None),offsets


def missing(run, items, groups):
    from pilot_readback import decode
    from representative_wait_recovery import MISSING, REPEAT, UNREAD, ORDERED, INTERLEAVED, TERMINAL, BY_SLOT
    case=BY_SLOT[run.manifest['campaign']['slot']]
    require(case in (MISSING, REPEAT, UNREAD, ORDERED, INTERLEAVED, TERMINAL) and run.run_id==case.TOKEN,'等待缺口不属于已核实的停派记录')
    errors=[]
    frames=[]
    channels={'motion','navigation','decision','wire:'+CODE}
    if case is TERMINAL:
        from probes.formal_block_check import COUNT
        channels.update({'control','wire:'+COUNT})
        wire={CODE:[],COUNT:[]}
        prev=0
    for f in run.frames(channels):
        if case is TERMINAL:
            status=f['wire_status']
            for k in wire:
                require(status['monitor_since_ms'][k]==0 and k in status['watched'] and k not in status['unsupported'],
                        '4259 监听状态变化')
                wire[k].extend((r,f['sim_ms'],prev,f['monotonic_ns']) for r in f.get('wire',{}).get(k,[]))
            prev=f['monotonic_ns']
        for x in f.get('wire',{}).get(CODE,[]):
            require(x['type']=='std_msgs/msg/Int16' and x['source']=='S.monitor'
                    and x['clock']=='raw_only' and x['observed_sdk_ms']<=f['sim_ms'],'等待缺口错误码来源不符')
            errors.append((decode(x).data,x['sequence'],x['monotonic_ns']))
            frames.append(f['sim_ms'])
    end=f['planning_log_read']
    stamp=f['monotonic_ns']
    off=end['offset']
    # 合计传输量包括可能重复读取的半行，整行边界一律使用 offset。
    limit={MISSING:(5343787,5343787,1778857293457),REPEAT:(5378934,5378980,4036471894267),
           UNREAD:(5413222,5413222,7475910686121),ORDERED:(5475973,5475973,12749360291215),
           INTERLEAVED:(5475986,5475986,15056322277521),TERMINAL:(5479016,5479016,21529074326627)}[case]
    require(f['sim_ms']==run.manifest['last_ms']==(case.FRAMES-1)*50 and (off,end['transferred'],stamp)==limit
            and max(errors[-1][2],items[-1]['monotonic_ns'])<stamp,
            f'{case.SLOT} 原始末帧、日志偏移或监视回调时序不符')
    file,=logs(run.path,'glog/*/move_base/move_base_2*')
    with open_binary(run.path,'native-planning.log') as stream:
        raw=stream.read()
    with open_binary(run.path,str(file.relative_to(run.path))) as stream:
        glog=stream.read()
    hashes=dict(native=sha256(raw).hexdigest(),glog=sha256(glog).hexdigest())
    if case in (ORDERED,INTERLEAVED):
        return reversed_order(run,items,groups,errors,frames,f,raw,glog,hashes,case)
    expected=(('c72d32408ccee026d90e087754b8fa0e8180d27abdb07660df18ab9549468856',
               '6c18778af7a7e8a8b0ffde4bb2c89afa71e8f6c98ec56392447e00c65881b8ff') if case is MISSING else
              ('6e5aca864ba9cb93a28b0cf4d89839da90ee4031743254d40910ff41d102eb48',
               '92b1eb2c3b6069a71e66c1946b96138a4d1c8872ba13275ad9f35d29a45c1d28'))
    if case is UNREAD:
        expected=('b9945a473d92d246890fe3463bfa1b2b78a68fc297cea339f71e69c887e3cfd4',
                  '0da0e747283e8ca459e015cbdb5a7a213195d98163da4b660272e21493333eb2')
    if case is TERMINAL:
        expected=('8f7b5281d3c6fe29b783b36de716947fac648e9ddbb7784b274201b8b7998e77',
                  'e5784cd42b533ff130d1e4f4a3998b9c168ddbdef534170c69b25c8a14585127')
    require((hashes['native'],hashes['glog'])==expected,f'{case.SLOT} 日志原件摘要不符')
    extra={}
    if case is UNREAD:
        native,rows,extra['unread_before_end']=unread_lines(raw,glog,off,errors,items)
        prev,last=[run.at(f['sim_ms']-step,observed=True)['frame'] for step in (50,0)]
        require(last['monotonic_ns']==stamp and last['planning_log_read']==end,'4252 末帧读取不一致')
        extra['drain']=drain_receipt(prev,last)
    else:
        native,rows=check_lines(raw,glog,off)
    control=unmatched(rows,errors,items)
    intervals=verify_order(items)
    require(len(rows)=={UNREAD:5167,TERMINAL:5234}.get(case,5169)
            and b'obs time set to' not in glog and b'obs wait over. start replan' not in glog,
            f'{case.SLOT} 日志行数、等待时长或重规划发生变化')
    if case is TERMINAL:
        require([r[2] for r in rows[-3:]]==[3226,3227,3274]
                and len(control)==1822 and len(items)==1444 and len(errors)==1821
                and [(g['calls'],g['logged'],g['last']['line']) for g in groups]==[(1445,145,36518)]
                and rows[-1][0]==36518 and native[-1][0]==57526 and len(raw)-off==6748,
                '4259 已读末轮、实收数或等待段不符')
        entrance=rows[-1]
        extra,round_offsets=terminal_bounds(run,case,stamp,wire,control,items,f['wire_status'])
        extra['tail_sha256']=sha256(raw[off:]).hexdigest()
    elif case is MISSING:
        require([r[2] for r in rows[-3:]]==[3226,3227,3274]
                and len(groups)==1 and groups[0]['calls']==1424 and groups[0]['logged']==143
                and rows[-1][0]==groups[0]['last']['line']==36095 and native[-1][0]==56863,
                '4249 等待段、计数、末行不符')
        entrance=rows[-1]
    elif case is UNREAD:
        require([(g['calls'],g['logged'],g['last']['line']) for g in groups]==[(2,1,220),(1420,142,36091)]
                and rows[-1][0]==36091 and native[-1][0]==56859,'4252 等待分段、计数、末行不符')
        entrance=rows[-1]
    else:
        require([r[2] for r in rows[-4:]]==[3226,3227,3274,3299]
                and [(g['calls'],g['logged'],g['last']['line']) for g in groups]==[(2,1,219),(1421,143,36091)]
                and rows[-2][0]==36091 and rows[-1][0]==36092 and native[-1][0]==56859
                and rows[-1][4]==b'sleep 142 of 5000 seconds, and replan globalpath',
                '4255 等待分段、计数、末行不符')
        entrance=rows[-2]
    logged=sum(g['calls'] for g in groups)
    offsets=monitor_offsets(run.path.parents[4],case.SLOT,case.TOKEN,stamp)
    bounds=[stamp+min(offsets),stamp+max(offsets)]
    def wall_ns(row):
        wall=datetime.strptime('2026'+row[3],'%Y%m%d %H:%M:%S.%f').replace(tzinfo=ZONE)
        return int(wall.timestamp())*10**9+wall.microsecond*1000
    last_ns=wall_ns(entrance)
    require(items[-1]['monotonic_ns']+max(offsets)+1000<last_ns<=wall_ns(rows[-1])<bounds[0]-1000,
            f'{case.SLOT} 末条已收等待、最后等待日志与末帧时钟边界不清')
    if case is TERMINAL:
        envelope=[*bounds,*extra['dispatch_wall_bounds_ns'],stamp+min(round_offsets),stamp+max(round_offsets)]
        extra['conservative_bounds_ns']=[min(envelope),max(envelope)]
        require(wall_ns(rows[-3])<wall_ns(rows[-2])<last_ns and last_ns+1000<min(envelope),
                '4259 末次控制和等待入口未能与原末帧分开')
    if case is REPEAT:
        extra['last_count_wall_ns']=wall_ns(rows[-1])
    if case is UNREAD:
        d=extra['drain']
        require(d['start_ns']+max(offsets)+1000<wall_ns(rows[-3])<wall_ns(rows[-2])<last_ns
                <d['end_ns']+min(offsets)-1000,'4252 末轮日志写入与收取的先后不清')
    return dict(calls=len(items),logged=logged,errors=len(errors),cycles=len(control),
                missing_callbacks=dict(errors=len(control)-len(errors),waiting=logged-len(items)),**extra,
                groups=groups,first=items[0],last=items[-1],sequence_sha256=digest(items),
                errors_sha256=digest(errors),last_error=errors[-1],intervals_ms={str(k):v for k,v in intervals.items()},
                stamp=stamp,end_ms=f['sim_ms'],offset=off,transfer=end,tail_bytes=len(raw)-off,
                log_hashes=hashes,lines=len(rows),last_native_line=native[-1][0],last_glog_line=rows[-1][0],
                last_wait_wall_ns=last_ns,wall_bounds_ns=bounds,clock_samples=len(offsets),
                last_wait_before_frame_ns=[t-last_ns for t in bounds])


class StopFindings(Findings):
    def blockage(self):
        from representative_wait_recovery import Missing, ORDERED, INTERLEAVED, TERMINAL
        w=self.waiting
        if getattr(self,'case',None) is TERMINAL:
            terminal_rejection(w,self.recording)
        facts=missing(self.recording,w.items,w.groups)
        facts['stopped']=paired_wait(self.stops,w.items,None)
        self.data['waiting']=facts
        if getattr(self,'case',None) in (ORDERED,INTERLEAVED,TERMINAL):
            pause,marks,occurred=self.pause.finish(w.items)
            require(occurred and pause['simulation_advance_ms']==0,f'{self.case.SLOT} 缺少暂停、冻结或同任务恢复证据')
            self.data['clock_pause']=pause
            self.marks.update(marks)
        self.notes.append(getattr(self,'case',Missing).NOTE)
        return None


def stopped_trace(run,case):
    from representative_business_trace import Audit
    from representative_cases import active_row
    from representative_evidence import Controls,configuration,mode,sweep_times
    from representative_wait_recovery import MISSING, REPEAT, UNREAD, ORDERED, INTERLEAVED, TERMINAL
    row=active_row(run.manifest)
    out=ROOT/'runs'/case.SOURCE
    require(case in (MISSING,REPEAT,UNREAD,ORDERED,INTERLEAVED,TERMINAL) and run.run_id==case.TOKEN and run.path==out/'S/runs/tad-sim/runs'/case.TOKEN
            and run.manifest['campaign']['slot']==case.SLOT and run.manifest['frame_count']==case.FRAMES
            and digest(row)==case.CID and row['clause']==('Q26.8' if case in (ORDERED,INTERLEAVED,TERMINAL) else 'Q26.1')
            and (out/'after.json').is_file(),'4249 只读复核或 4255、4252、3801、4265、4259 复核的条件、停服状态或运行号不符')
    setup=configuration(run,row)
    audit=Audit(run,row,setup,Controls(run.run_id,setup['epoch']))
    audit.issues=StopFindings(row,run)
    audit.issues.case=case
    for f in run.frames(audit.channels()):
        audit.step(f)
    data=audit.result(run)
    # 此处只展示已锁定的事实，不能将未完整核验的窗口判作触发或未触发。
    data['triggered']=None
    last=run.manifest['last_ms']
    sample=run.at(last,observed=True)
    require(sample['status']=='ok' and not sample['gaps'] and sample['sample_ms']==last
            and sample['frame']['arrived']==run.outcome['arrived']
            and sample['frame']['collision']==run.outcome['collision']
            and not data['drift'] and data['sweep']['frames']==case.FRAMES,
            '等待缺口帧数、条件、终态或安全扫掠不符')
    marks=data['frames']
    marks.update(start=0,dispatch=setup['dispatch_ms'],last=last)
    sweep_times(marks,data['sweep'])
    require(all(type(v) in (int,float) and 0<=v<=last and v%50==0 for v in marks.values()),'等待缺口关键帧越界')
    data['frames']={k:int(v) for k,v in marks.items()}
    return dict(data,configuration=setup,mode=mode(row),count=case.FRAMES,arrived=run.outcome['arrived'],
                purpose='仅核对停派事实，保留原判证据不足')
