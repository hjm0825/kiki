"""只核新 Q26.8 两路监视的发布区间和实收时序。由 wait_pause_review 传入同一遍原件。"""
from collections import Counter
from datetime import datetime, timedelta
import re
import zlib

from block_review import count_item
from review_index import check, digest
from wait_order_trace import decode
from wait_terminal_review import CODE, WAIT, ZONE

META = ('source_timestamp_ns', 'received_timestamp_ns', 'publication_sequence_number',
        'take_mono_ns', 'take_wall_ns', 'round', 'phase', 'timeout_ns', 'round_started_ns',
        'round_wall_ns', 'round_clock_end_ns', 'sim_ms')
US = 1000
NANO = 10**9


def _positive(n):
    return type(n) is int and n > 0


def _grid(n):
    return type(n) in (int,float) and n >= 0 and n % 50 == 0


def _branches(lines, cycles, window):
    """输入为 parse(glog,False) 和同次 log_window 的结果。再次据原行核对周期、重置和墙钟。"""
    lo,hi = window['wall_bounds_ns']
    check(_positive(lo) and type(hi) is int and lo <= hi and lines and cycles, '缺控制周期或墙钟界限')
    check(window['branch_rows']==len(lines) and window['unread_before_end']==0 and
          window['read_rows']+window['after_end_rows']==len(lines), '末帧前存在未读控制行或两侧行数不符')
    base = datetime.fromtimestamp(lo//NANO,ZONE)
    dates = {d.strftime('%m%d').encode():d for d in (base-timedelta(days=1),base,base+timedelta(days=1))}
    here = []
    previous = previous_no = 0
    for j,(n,_,m) in enumerate(lines):
        check(n>previous_no and m[1] in dates,f'glog 第 {n} 行日期或行序异常')
        day = dates[m[1]].replace(hour=int(m[2]),minute=int(m[3]),second=int(m[4]),microsecond=0)
        wall = int(day.timestamp())*NANO + int(m[5])*US
        check(wall>=previous,f'glog 第 {n} 行控制时钟倒退')
        previous,previous_no = wall,n
        if j >= window['read_rows']:
            check(wall>hi+US,f'glog 第 {n} 行不能确认为末帧之后')
            continue
        check(wall+US<lo,f'glog 第 {n} 行不能确认为末帧之前')
        here.append((n,int(m[6]),m[7],wall))

    entries = []
    i = index = 0
    for cycle,(code,k) in enumerate(cycles,1):
        start = i
        def take(src):
            nonlocal i
            check(i<len(here) and here[i][1]==src, f'周期 {cycle} 缺少或错置 move_base.cpp:{src} 行')
            i += 1
            return here[i-1][2]
        branch = take(3226)
        check(re.fullmatch(rb'compute_velocity_command:[01] setlimitok:[01]',branch)
              and take(3227)==f'error_code:{code}'.encode(), f'周期 {cycle} 控制结果或错误码错位')
        if branch==b'compute_velocity_command:1 setlimitok:1':
            index = 0
            check(code!=4,f'周期 {cycle} 成功复位与等待矛盾')
        check((code==4)==(k is not None), f'周期 {cycle} 错误码与等待分支不符')
        if k is not None:
            check(type(k) is int and k==index and take(3274)==b'error_obstacle_stop',
                  f'周期 {cycle} 等待段或入口错位')
            if index%10==0:
                check(take(3299)==f'sleep {index//10} of 5000 seconds, and replan globalpath'.encode(),
                      f'周期 {cycle} 抽样计数错位')
            index += 1
        entries.append(dict(cycle=cycle,code=code,index=k,lines=[(r[0],r[1],r[3]) for r in here[start:i]]))
    check(i==len(here),'末帧前还有未配对的控制行')
    return entries


def _hold(claim,offsets,point,wall):
    if claim['status']=='unreached':
        return 'unreached'
    if point is None or point==0:
        return 'unknown'
    a,b = offsets if wall else (0,0)
    begin,end = claim['begin_ns'],claim['end_ns']
    if point < begin+a:
        return 'before'
    if point >= end+b:
        return 'after'
    if begin+b <= point < end+a:
        return 'during'
    return 'boundary_unknown'



def _monitor_limits(limits,offsets,stamp):
    # 正式入口在同一次 bounds 中构造两路明细。无明细只供合成检查，不伪造正式采样。
    if limits is None:
        return {}
    check(set(limits)=={'pressure','native-waits'},'两路时钟旁证明细不全')
    for name,x in limits.items():
        check(all(type(x[k]) is int for k in ('samples','first_mono_ns','last_mono_ns',
                                               'min_sample_upper_ns','max_sample_upper_ns')) and
              x['samples']>=2 and x['first_mono_ns']<stamp<x['last_mono_ns'] and
              x['min_sample_upper_ns']<=x['max_sample_upper_ns'],f'{name} 时钟旁证明细异常')
    check(min(x['min_sample_upper_ns'] for x in limits.values())==offsets[0]
          and max(x['max_sample_upper_ns'] for x in limits.values())==offsets[1],
          '两路时钟统计与原末帧包络不一致')
    return limits


def _round_clocks(events,limits,stamp):
    # 一轮只用本轮内独立的两种括界。跨轮允许偏移随时间变化，不求全程交集。
    issues=[]
    groups={}
    for event in events:
        q=event['observer']
        key=q['round']
        start,end=q['round_started_ns'],q['round_clock_end_ns']
        clock=q['round_wall_ns']
        a,b=clock-end,clock-start
        x,y=q['take_wall_ns']-event['wire_ns'],q['take_wall_ns']-q['take_mono_ns']
        record=groups.setdefault(key,dict(start=start,end=end,wall=clock,lower=a,upper=b,
                                          common_lower=a,common_upper=b,seq=event['sequence']))
        def problem(kind,**kw):
            issues.append(dict(kind=kind,cycle=event['cycle'],topic=event['topic'],round=key,
                               sequence=event['sequence'],round_limits=[a,b],take_limits=[x,y],**kw))
        if (start,end,clock)!=(record['start'],record['end'],record['wall']):
            problem('round_anchor',first_sequence=record['seq'])
        if max(a,x)>min(b,y) or not start<=end<=q['take_mono_ns'] or clock>q['take_wall_ns']:
            problem('take_clock')
            continue
        # 对于同一轮里的 E/W，仅分别与宽轮界相交还不够，二者也要有公共可行区间。
        left,right=max(record['common_lower'],x),min(record['common_upper'],y)
        if left>right:
            problem('round_clock',first_sequence=record['seq'],
                    previous_limits=[record['common_lower'],record['common_upper']])
            continue
        record['common_lower'],record['common_upper']=left,right
        for name,channel in limits.items():
            # 先采 mono 再采 wall 的差值只提供该次偏移的上界。
            # 每路用其上界集合中最大者交叉核对，绝不拿最小值作取数偏移的下界。
            if left>channel['max_sample_upper_ns']:
                problem('monitor_ceiling',channel=name,observed_max_upper_ns=channel['max_sample_upper_ns'],
                        common_lower=left)
    anchors=list(groups.values())
    lower=min(r['lower'] for r in anchors)
    upper=max(r['upper'] for r in anchors)
    return issues,dict(observed=len(anchors),round_envelope_ns=[lower,upper],
                       max_round_width_ns=max(r['end']-r['start'] for r in anchors),
                       first=anchors[0],last=anchors[-1],brackets_sha256=digest(groups),
                       monitor_samples=limits,terminal_mono_ns=stamp)


WRITER = 'move_base'
PROBE_WRITER = 'monitor_probe_source'
CHANNEL_TYPES = {CODE:'std_msgs/msg/Int16', WAIT:'geometry_msgs/msg/PointStamped'}


def _writer_name(name):
    check(type(name) is str and name in (WRITER,PROBE_WRITER),'只支持冻结 P1 或指定的合成发布节点')
    return name


def publisher_snapshots(wire,*,writer_name=WRITER):
    """逐回调检查图上发现的端点。快照不等于消息自带的发布者身份。"""
    _writer_name(writer_name)
    topics = {}
    owner = {}
    conflicts = []
    for name,kind in CHANNEL_TYPES.items():
        records = wire.get(name)
        if not isinstance(records,list) or not records:
            conflicts.append(dict(kind='publisher_unobserved',topic=name))
            topics[name] = dict(callbacks=0,verified=0)
            continue
        samples = []
        first_gid = None
        previous = 0
        for i,rec in enumerate(records,1):
            seq = rec.get('sequence')
            def reject(code,**extra):
                conflicts.append(dict(kind=code,topic=name,ordinal=i,sequence=seq,**extra))
            if rec.get('source')!='S.monitor' or rec.get('type')!=kind or not _positive(seq) or seq<=previous:
                reject('publisher_wire')
                continue
            previous = seq
            meta = rec.get('q26_observer')
            graph = meta.get('publishers_at_callback') if isinstance(meta,dict) else None
            if type(graph) is not list:
                reject('publisher_snapshot_missing')
                continue
            if len(graph)!=1:
                reject('publisher_count',count=len(graph))
                continue
            endpoint = graph[0]
            if type(endpoint) is not list or len(endpoint)!=4 or not all(type(s) is str for s in endpoint):
                reject('publisher_entry')
                continue
            ns,node,typ,gid = endpoint
            if node=='_NODE_NAME_UNKNOWN_':
                reject('publisher_unknown')
                continue
            if (ns,node,typ)!=('/',writer_name,kind):
                reject('publisher_identity',namespace=ns,name=node,type=typ)
                continue
            # 本次冻结 Humble 的 RMW_GID_STORAGE_SIZE 为 24，原记录来自 bytes(...).hex()。
            if not re.fullmatch('[0-9a-f]{48}',gid) or int(gid,16)==0:
                reject('publisher_gid',gid=gid)
                continue
            if first_gid is None:
                first_gid=gid
            if first_gid!=gid:
                reject('publisher_changed',first_gid=first_gid,gid=gid)
                continue
            if owner.setdefault(gid,name)!=name:
                reject('publisher_reused',first_topic=owner[gid],gid=gid)
                continue
            samples.append([seq,endpoint])
        topics[name]=dict(callbacks=len(records),verified=len(samples),type=kind,
                          endpoint_gid=first_gid,first_sequence=samples[0][0] if samples else None,
                          last_sequence=samples[-1][0] if samples else None,
                          verified_snapshots_sha256=digest(samples))
    return dict(ok=not conflicts,conflicts=conflicts,topics=topics,namespace='/',writer_name=writer_name,
                synthetic=writer_name==PROBE_WRITER,message_gid_verified=False,
                scope='仅确认逐次回调后发现的发布端点。未获得消息级 GID，不能证明每条消息的发布者身份。')


class Collector:
    """只读回调。逐话题保留原顺序，不能按希望的先后对实收记录排序。"""
    def __init__(self,*,writer_name=WRITER):
        self.writer_name = _writer_name(writer_name)
        self.wire = {CODE:[], WAIT:[]}

    def record(self,name,rec,t,prev,stamp):
        self.wire[name].append((rec,t,prev,stamp))

    def review(self,cycles,lines,window,errors,waits,rows,claim,*,clock_limits=None):
        try:
            check(clock_limits is None or self.writer_name==WRITER,'正式双监测不能使用合成发布者')
            report = self._review(cycles,lines,window,errors,waits,rows,claim,clock_limits)
            snapshots = publisher_snapshots({k:[r for r,*_ in rows_for_topic]
                                               for k,rows_for_topic in self.wire.items()},
                                              writer_name=self.writer_name)
            report['conflicts'].extend(snapshots.pop('conflicts'))
            report['publishers'] = snapshots
            report['ok'] = report['ok'] and snapshots['ok']
            return report
        except (ValueError,KeyError,TypeError,IndexError,OverflowError,zlib.error) as exc:
            return dict(ok=False,conflicts=[dict(kind='input',reason=str(exc))])

    def _review(self,cycles,lines,window,errors,waits,rows,claim,clock_limits):
        branches = _branches(lines,cycles,window)
        lo,hi = window['wall_bounds_ns']
        check(rows and all(type(r['ms']) is int and r['ms']==50*i and _positive(r['stamp'])
                           and (not i or rows[i-1]['stamp']<r['stamp']) for i,r in enumerate(rows)),
              '归档帧不完整或时钟非递增')
        offsets = lo-rows[-1]['stamp'],hi-rows[-1]['stamp']
        limits = _monitor_limits(clock_limits,offsets,rows[-1]['stamp'])
        check(claim['status']=='unreached' or claim['status']=='resumed'
              and 0 < claim['begin_ns'] < claim['end_ns'], '暂停凭证不完整')
        expected = {CODE:len(cycles), WAIT:sum(k is not None for _,k in cycles)}
        issues = []
        for name,projected in ((CODE,errors),(WAIT,waits)):
            if len(self.wire[name])!=expected[name] or len(projected)!=expected[name]:
                issues.append(dict(kind='count',topic=name,expected=expected[name],
                                   wire=len(self.wire[name]),projected=len(projected)))
        if issues:
            return dict(ok=False,conflicts=issues)

        events = []
        used = Counter()
        previous_stamp = -1
        for branch in branches:
            for topic in ((CODE,) if branch['index'] is None else (CODE,WAIT)):
                i = used[topic]
                rec,t,prev,stamp = self.wire[topic][i]
                used[topic] += 1
                seq,wire_ns = rec['sequence'],rec['monotonic_ns']
                tag = f"{topic} 第 {i+1} 条，周期 {branch['cycle']}，实收序号 {seq}"
                check(_grid(t) and _grid(rec['observed_sdk_ms']) and
                      _positive(seq) and _positive(wire_ns) and prev<wire_ns<stamp and
                      rec['source']=='S.monitor' and rec['clock']=='raw_only' and rec['clock_origin_ms']==1000
                      and rec['ros_ns'] is rec['sdk_ms'] is None,tag+' 的原始记录类型或边界异常')
                t = int(t)
                n = t//50
                check(n<len(rows) and rows[n]['stamp']==stamp and prev==(rows[n-1]['stamp'] if n else 0),
                      tag+' 的归档帧错位')
                msg = decode(topic,rec)
                sim_stamp = None
                if topic==CODE:
                    check(msg==branch['code'] and errors[i]==dict(code=msg,sequence=seq,monotonic_ns=wire_ns,
                          observed_ms=rec['observed_sdk_ms'],frame_ms=t),tag+' 与错误码原文或日志不符')
                else:
                    projected = count_item(rec,msg,t,branch['index'])
                    sim_stamp = projected['stamp_ms']
                    check(waits[i]==projected and sim_stamp>=previous_stamp,tag+' 与等待原文不符或仿真源戳倒退')
                    previous_stamp = sim_stamp
                event = dict(cycle=branch['cycle'],topic=topic,ordinal=i+1,sequence=seq,wire_ns=wire_ns,
                             frame_ms=t,observed_ms=rec['observed_sdk_ms'],stamp_ms=sim_stamp,
                             payload_sha256=digest(rec['cdr_zlib']))
                events.append(event)
                meta = rec.get('q26_observer')
                if not isinstance(meta,dict) or not all(k in meta for k in META):
                    issues.append(dict(kind='metadata_missing',**event,
                                  missing=[k for k in META if not isinstance(meta,dict) or k not in meta]))
                    continue
                if not (all(_positive(meta[k]) for k in ('round','round_started_ns','round_wall_ns',
                                                              'round_clock_end_ns','take_mono_ns','take_wall_ns'))
                        and _grid(meta['sim_ms']) and meta['phase'] in ('pre','post')
                        and type(meta['timeout_ns']) is int and meta['timeout_ns']>=0
                        and all(meta[k] is None or type(meta[k]) is int and meta[k]>=0 for k in META[:3])):
                    issues.append(dict(kind='metadata_invalid',**event))
                    continue
                event['observer'] = {k:meta[k] for k in META}
                event['prev_ns'] = prev
        if issues:
            return dict(ok=False,conflicts=issues)
        return _check_events(branches,events,rows,claim,offsets,lo,limits)


def _check_events(branches,events,rows,claim,offsets,end_lower,limits):
    """候选配对只按每个话题原位取，随后用独立日志与时间反证。跨话题实收仍按原门槛。"""
    issues,clocks = _round_clocks(events,limits,rows[-1]['stamp'])
    # 原末帧界不移动。新证据另用各轮外包络判断暂停边界和发布区间。
    # 不把只提供上界的监测最小样本解释为全程真实下界。
    rlo,rhi = clocks['round_envelope_ns']
    source_offsets = (rlo,max(rhi,offsets[1]))
    source_end = min(end_lower,rows[-1]['stamp']+rlo)
    missing = {k:Counter() for k in (CODE,WAIT)}
    held = {k:{clock:Counter() for clock in ('source','received','take','wire')} for k in (CODE,WAIT)}
    seen = {}
    publication = {}
    sources = {}
    rounds = set()
    per_round = set()
    min_margin = {}
    received_reverse = []
    previous = None
    for j,event in enumerate(events):
        cycle = event['cycle']
        topic = event['topic']
        b = branches[cycle-1]
        q = event['observer']
        source,received,pub = (q[k] for k in META[:3])
        take,wall = q['take_mono_ns'],q['take_wall_ns']
        frame = event['frame_ms']
        started = q['round_started_ns']
        key = q['round']
        seq = event['sequence']

        def conflict(kind,**detail):
            issues.append(dict(kind=kind,cycle=cycle,topic=topic,sequence=seq,
                               frame_ms=frame,lines=b['lines'],**detail))

        def margin(name,value):
            if name not in min_margin or value < min_margin[name]['ns']:
                min_margin[name] = dict(ns=value,cycle=cycle,sequence=seq)

        for field in META[:3]:
            if not q[field]:
                missing[topic][field] += 1
        if q['sim_ms']!=frame or event['observed_ms']!=frame-(50 if q['phase']=='pre' else 0):
            conflict('phase',observed_ms=event['observed_ms'],phase=q['phase'],sim_ms=q['sim_ms'])
        # 核实传给执行器的等待上界。handler 可以在等待返回后才执行，不拿它限制回调耗时。
        if q['timeout_ns']>(5_000_000 if q['phase']=='pre' else 2_000_000):
            conflict('timeout',phase=q['phase'],timeout_ns=q['timeout_ns'])
        if not event['prev_ns'] < started <= take <= event['wire_ns']:
            conflict('take_frame',prev_ns=event['prev_ns'],start=started,take=take,wire=event['wire_ns'])
        if received and (received>wall or (source and source>received)):
            conflict('received_clock',source=source,received=received,take_wall=wall)
        if source and source>wall:
            conflict('source_after_take',source=source,take_wall=wall)
        if pub:
            if topic in publication:
                previous_pub,ordinal = publication[topic]
                if pub<=previous_pub or (ordinal+1==event['ordinal'] and pub!=previous_pub+1):
                    conflict('publisher_sequence',current=pub,previous=previous_pub,previous_ordinal=ordinal)
            publication[topic] = pub,event['ordinal']
        if (topic,key) in per_round:
            conflict('repeat_subscription',round=key)
        per_round.add((topic,key))
        rounds.add(key)

        if not source:
            conflict('source_missing')
        else:
            if (topic,source) in seen:
                conflict('duplicate_source',source=source,other_sequence=seen[topic,source])
            seen[topic,source] = seq
            if topic in sources and source<=sources[topic]:
                conflict('topic_source_order',source=source,previous=sources[topic])
            sources[topic] = source
            if topic==CODE:
                # E 在本周期 3226 之前，上周期末行之后。首周期以下限约束启动后的实收。
                lower = (branches[cycle-2]['lines'][-1][2]+US if cycle>1
                         else rows[0]['stamp']+source_offsets[1])
                upper = b['lines'][0][2]
                prefix = 'E'
            else:
                # W 在 3274（有 3299 时为 3299）之后。下一条 E 之前，终周期早于末帧下界。
                lower = b['lines'][-1][2]+US
                upper = events[j+1]['observer']['source_timestamp_ns'] if j+1<len(events) else source_end
                prefix = 'W'
                at = event['stamp_ms']
                if at>0 and source<=rows[at//50-1]['stamp']+source_offsets[1]:
                    conflict('before_sim_clock',source=source,stamp_ms=at,
                             previous_frame_upper=rows[at//50-1]['stamp']+source_offsets[1])
            if not upper or not lower<source<upper:
                conflict('publication_window',source=source,lower_exclusive=lower,upper_exclusive=upper)
            if upper:
                margin(prefix+'_from_lower',source-lower)
                margin(prefix+'_to_upper',upper-source)

        if previous:
            p = previous['observer']
            past = previous['sequence']
            if not (past<seq and previous['wire_ns']<event['wire_ns'] and previous['frame_ms']<=frame):
                conflict('wire_order',previous_sequence=past,previous_wire=previous['wire_ns'],wire=event['wire_ns'])
            if previous['observed_ms']>event['observed_ms']:
                conflict('phase_order',previous_sequence=past,previous_observed=previous['observed_ms'],
                         observed=event['observed_ms'])
            if not (previous['wire_ns']<take and p['take_wall_ns']<=wall):
                conflict('take_order',previous_sequence=past,previous_wire=previous['wire_ns'],take=take,
                         previous_wall=p['take_wall_ns'],wall=wall)
            if key < p['round'] or (key==p['round'] and any(
                    q[k]!=p[k] for k in ('phase','timeout_ns','round_started_ns','sim_ms'))) or (
                    key>p['round'] and started<=previous['wire_ns']):
                conflict('round_order',previous_sequence=past,previous_round=p['round'],round=key,started=started)
            last_source = p['source_timestamp_ns']
            if source and last_source:
                if source<=last_source:
                    conflict('source_order',previous_sequence=past,previous_source=last_source,source=source)
                margin('source_gap',source-last_source)
            last_received = p['received_timestamp_ns']
            if received and last_received and received<last_received:
                # DDS 接收与 S 实收分列。无跨话题 DDS 串行保证。
                received_reverse.append(dict(previous=past,sequence=seq,lead_ns=last_received-received))
            margin('wire_gap',event['wire_ns']-previous['wire_ns'])
        previous = event

        for clock,point,on_wall in (('source',source,True),('received',received,True),
                                    ('take',take,False),('wire',event['wire_ns'],False)):
            held[topic][clock][_hold(claim,source_offsets,point,on_wall)] += 1

    return dict(ok=not issues,conflicts=issues,cycles=len(branches),errors=len(branches),
                waits=len(events)-len(branches),observed_rounds=len(rounds),
                phases=Counter(e['observer']['phase'] for e in events),
                unavailable=missing,clock_offsets_ns=list(offsets),round_clock=clocks,
                source_offsets_ns=list(source_offsets),pause=held,minimum_margins=min_margin,
                received_reverse=received_reverse,log_cycles_sha256=digest(branches),
                candidate_projection_sha256=digest(events),first=events[0],last=events[-1])
