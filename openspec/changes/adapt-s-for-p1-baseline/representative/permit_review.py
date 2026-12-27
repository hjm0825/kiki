"""S05 许可。按实收 ROS 报文、P1 日志和实测后轴轨迹独立核对入区、发令与过点。"""
import argparse
from collections import Counter
import json
import math

from review_index import HERE,digest,unique,check

REGIONAL='/ui/traffic_state'
REPLY=REGIONAL+'/reply'
GLOBAL='/up_control'
FIRST=(3181,3193,3208,3214,3226,3238,3271)


def messages(frame,topic):
    from pilot_readback import decode
    t=frame['sim_ms']
    # 仅请求三个稀疏主题。当前步三者均无人收发时，录制读取器省略 wire。
    for packet in frame.get('wire',{}).get(topic,[]):
        incoming=topic==REPLY
        check(packet['source']==('S.rx' if incoming else 'S.tx')
              and packet['observed_sdk_ms'] in ((t-50,t) if incoming else (t,)),
              '区域报文来源或接收步错位')
        msg=decode(packet)
        stamp=msg.header.stamp
        check(msg.header.frame_id=='map' and msg.point.y==msg.point.z==0.
              and math.isfinite(msg.point.x) and 0<=stamp.nanosec<10**9,'区域报文载荷异常')
        if not incoming:
            check(stamp.sec*10**9+stamp.nanosec==(t+1000)*10**6,'发送时间戳与当前步不同')
        raw=dict(header=dict(frame_id=msg.header.frame_id,stamp=dict(sec=stamp.sec,nanosec=stamp.nanosec)),
                 point=dict(x=msg.point.x,y=msg.point.y,z=msg.point.z))
        yield packet['observed_sdk_ms'],raw


def project(run,p):
    timeline=[]
    flags={}
    sends=[]
    globals_=[]
    unmatched=[]
    for i,f in enumerate(run.frames({'motion','navigation','wire:'+REGIONAL,'wire:'+REPLY,'wire:'+GLOBAL})):
        t=f['sim_ms']
        check(f['sdk_ms']==t==50*i and all(math.isfinite(f[k]) for k in ('x','y','speed')),
              '许可复算缺帧或位姿无效')
        timeline.append((t,f['x'],f['y'],f['speed']))
        for v in f['navigation']['checks']:
            flags.setdefault(v['kind'],t)
        for _,raw in messages(f,REGIONAL):
            sends.append(dict(ms=t,raw=raw,seq=len(sends)+1,x=f['x']))
        for _,raw in messages(f,GLOBAL):
            globals_.append((t,raw))
        for observed,raw in messages(f,REPLY):
            matches=[s for s in sends if s['raw']==raw]
            if len(matches)!=1:
                unmatched.append(t)
            else:
                check(matches[0]['ms']<=observed<=t,'许可回显早于原始发令')
                matches[0].setdefault('responses',[]).append(t)
    check(len(timeline)==run.manifest['frame_count'] and timeline,'区域录制帧数不全')
    check(globals_==[(v['ms'],v['raw']) for v in p['global_sends']]
          and unmatched==p['unmatched_ms'] and [v['seq'] for v in sends if v.get('responses')]==p['echoed']
          and sends==[{k:v for k,v in x.items() if k not in ('visit','valid')} for x in p['sends']],
          '区域、全局或回显与原始报文不一致')
    return timeline,flags


def visits(timeline,elements,p,marks):
    """按已锁定的矩形及竖直入口求位置。相同仿真步才发出的指令不算越线前授权。"""
    areas={k:v for k,v in elements.items() if v['kind']=='traffic' and v.get('enabled',True)}
    check(set(areas) in ({'A'},{'A','B'}),'非代表集区域')
    result={}
    for name,area in areas.items():
        pts=area['points']
        l,r=min(x for x,y in pts),max(x for x,y in pts)
        lo,hi=min(y for x,y in pts),max(y for x,y in pts)
        check(pts==[[l,lo],[r,lo],[r,hi],[l,hi]] and l<r and lo<hi and
              (l,r,area['zone'])=={'A':(180.,210.,23),'B':(220.,240.,24)}[name],
              '区域边界或编号变化')
        inside=[i for i,(_,x,y,_) in enumerate(timeline) if l<=x<r and lo<=y<hi]
        if not inside:
            continue
        start,finish=inside[0],inside[-1]+1
        check(start>0 and len(inside)==finish-start,'缺入口前帧或区域多次访问')
        _,x0,y0,_=timeline[start-1]
        at,x1,y1,_=timeline[start]
        check(x0<l<=x1,'本组从非预设方向入区')
        y=y0+(y1-y0)*(l-x0)/(x1-x0)
        points=[]
        for tag,stop in area['entries'].items():
            (a,b),(c,d)=elements[tag]['points']
            check(a==c==l and elements[stop]['area']==name,'非本区域入口与停车点')
            if min(b,d)<=y<=max(b,d):
                points.append((tag,stop,elements[stop]['points'][0][0]))
        check(points,'没有跨过预设入口')
        key=name+'.1'
        exit_=timeline[finish][0] if finish<len(timeline) else None
        line=max(item[2] for item in points)
        cross=next((i for i in range(start,min(len(timeline),finish+1))
                    if timeline[i-1][1]<=line<timeline[i][1]),None)
        crossed=timeline[cross][0] if cross is not None else None
        entry,stop=points[0][:2] if len(points)==1 else (None,None)
        q=p['visits'][key]
        check(q['name']==name and q['zone']==area['zone'] and q['entry']==entry and q['stop']==stop
              and sorted(q['candidates'])==sorted(x[0] for x in points)
              and at==q['entered']==marks['entry.'+key] and exit_==q['exited']==marks.get('exit.'+key)
              and crossed==q['cross']==marks.get('cross.'+key),'访问身份、入区、离区或过点不符')
        if crossed is not None:
            check((timeline[cross-1][1],timeline[cross][1],line)==(q['before'],q['after'],q['stop_x'])
                  and marks['before_cross.'+key]==crossed-50,'越线前后后轴位置或时刻不符')
        result[key]=dict(entry=at,exit=exit_,cross=crossed,candidates=len(points),line=line,
                         maximum_x=max(s[1] for s in timeline[start:finish]),before=[],echo=[])
    check(result.keys()==p['visits'].keys(),'访问清单不一致')
    for s in p['sends']:
        name,visit_id=s['visit'].split('.')
        current=result.get(name+'.1')
        check(name in areas and visit_id==('1' if current and current['entry']<=s['ms'] else '0'),
              '许可所属访问与发令时刻不符')
        visit=result.get(s['visit'])
        valid=bool(visit and visit['entry']<=s['ms'] and
                   (visit['exit'] is None or s['ms']<visit['exit']) and visit['candidates']==1
                   and s['raw']['point']['x']==areas[s['visit'].split('.')[0]]['zone'])
        check(s['valid'] is valid,'非当前访问许可或错区命令')
        if valid and visit['cross'] is not None and s['ms']<visit['cross']:
            visit['before'].append(s['seq'])
            if any(t<visit['cross'] for t in s.get('responses',())):
                visit['echo'].append(s['seq'])
    for key,z in result.items():
        if z['cross'] is not None:
            reported=p['visits'][key]
            check(reported['permit_before']==next(iter(z['before']),None)
                  and reported['echo_before']==z['echo'],'越线前许可或回显不符')
    return result


def callback_order(trace):
    """按同一份日志的原始行号列回调、段末及随后的检查，不把回显当成放行。"""
    result=[]
    last=0
    for event in trace:
        line=event['line']
        check(type(line) is int and line>last,'区域许可日志行号重复或倒序')
        last=line
        if 'topic' in event:
            name=event.get('area','全局')+' · 运行标记 '+str(int(event['run']))
        elif 'curve_end' in event:
            name=event['curve_end']
        else:
            check(event.get('check') in ('allow','wait'),'未知许可检查')
            name='放行' if event['check']=='allow' else '等待'
            if result and result[-1]['event']==name:
                result[-1]['last']=line
                result[-1]['count']+=1
                continue
        result.append(dict(first=line,last=line,event=name,count=1))
    return result


def log_calls(run,reports):
    from formal_permit_conflict import callbacks
    from recording_storage import open_log,logs
    traces={}
    for path in logs(run.path,'glog/move_base*'):
        if path.is_dir():
            continue
        with open_log(run.path,path) as stream:
            trace=list(callbacks(stream))
        traces[str(path.relative_to(run.path))]=trace
    ledger=unique(reports,'file')
    check(ledger.keys()==traces.keys(),'P1 回调原始日志数量不符')
    result=[]
    for file,trace in traces.items():
        calls=[v for v in trace if 'topic' in v]
        check(calls==ledger[file]['messages'] and digest(trace)==ledger[file]['sequence_sha256']
              and Counter(v['check'] for v in trace if 'check' in v)==ledger[file]['checks'],
              '回调顺序、消息或停车点检查不一致')
        result.append(dict(file=file,calls=calls,checks=ledger[file]['checks'],
                           sequence_sha256=digest(trace),order=callback_order(trace)))
    return result


def pedestrian_at_send(f,command,received,ids):
    """只计已收到的决策。同一源戳用实收序号区分，不用帧尾摘要替换。"""
    t=f['sim_ms']
    check(len({v['sequence'] for v in received}|{command})==len(received)+1,
          '决策与发令序号冲突')
    prior=[v for v in received if v['sequence']<command]
    latest=max(prior,key=lambda v:(v['sdk_ms'],v['sequence']),default=None)
    key=3758096407
    actors=[a for a in f['objects'] if a['id']==key]
    check(len(actors)<=1 and all(a['kind']=='pedestrian' and a['script_id']==23 for a in actors),
          '行人身份重复或错位')
    person=next(iter(actors),None)
    inside=bool(person and 418.5<=person['y']<=421.5 and person['x']>=f['x'])
    current=bool(latest and latest['valid'] and latest['stop'] and latest['object']==str(key)
                 and 0<=t-latest['sdk_ms']<=500)
    held=inside and key in ids and abs(f['speed'])<=.05 and current
    return dict(ms=t,person=person,decision=latest,occupied=inside,verified=held)


def person_trace(run,review):
    from pilot_readback import decode
    decision_topic='/local_decision/local_decision_frame'
    objects_topic='/perception/prediction/objects'
    info=review['details']
    sends=info['permits']['sends']
    marks=review['frames']
    if not sends:
        check('other_stop_at_send' not in info and 'person_hold_at_send' not in marks,'无许可仍标记行人停因')
        return None
    check(len(sends)==1,'行人叠加应只发送一次区域许可')
    received=[]
    for f in run.frames({'world','observation','wire:'+decision_topic,'wire:'+REGIONAL}):
        t=f['sim_ms']
        for packet in f.get('wire',{}).get(decision_topic,[]):
            msg=decode(packet)
            b=msg.behavior_decision
            origin=round(msg.header.timestamp*1000)-packet['clock_origin_ms']
            check(packet['source']=='S.rx' and packet['observed_sdk_ms'] in (t-50,t)
                  and packet['clock_origin_ms']==1000 and packet['sdk_ms']==origin
                  and (not received or packet['sequence']>received[-1]['sequence']),
                  'P1 行为决策时戳、来源或实收次序有误')
            received.append(dict(sequence=packet['sequence'],sdk_ms=origin,object=b.target_obstacle_id,
                                 reason=b.decision_reason,valid=b.decision_valid,stop=b.need_stop,
                                 target=b.target_speed))
        if t!=sends[0]['ms']:
            continue
        packet,=f['wire'][REGIONAL]
        obs=f['observation']
        objects=decode(dict(type='perception_fuse_msgs/msg/DetectedObjectArray',
                            cdr_zlib=obs['cdr_zlib'][objects_topic]))
        stamp=objects.header.stamp
        ids=[v.id for v in objects.objects]
        check(objects.header.frame_id=='map' and stamp.sec*10**9+stamp.nanosec==(t+1000)*10**6
              and obs['sample_ms']==obs['delivered_ms']==t and len(set(ids))==len(ids)
              and [(v.id,v.label) for v in objects.objects if v.valid]
                  ==[(v['id'],v['kind']) for v in obs['objects']] and len(ids)==len(obs['objects']),
              '发令当步原始对象与感知输出不符')
        stop=pedestrian_at_send(f,packet['sequence'],received,ids)
        check(stop==info['other_stop_at_send'] and marks.get('person_hold_at_send')==
              (t if stop['verified'] else None),'发令前同一行人停车依据不符')
        return dict(stop,command=packet['sequence'],speed=f['speed'],published=ids,
                    leave=marks.get('action.one/1/leave'),resume=marks.get('stop.0.resume'))
    raise ValueError('缺少区域许可发送步')


def review(run,r,replay):
    info=r['details']
    p=info['permits']
    marks=r['frames']
    snap=run.manifest['snapshot']
    check(digest(snap['business'])==snap['business_sha256'],'业务布置变化')
    timeline,flags=project(run,p)
    for key,at in flags.items():
        check(marks.get('nav.'+key)==at,'导航回执时刻错误')
    for key,at in marks.items():
        if key.startswith(('entry.','exit.','cross.','before_cross.','permit.','global.','nav.')):
            check(replay['mapping'].get('review.'+key)==at and str(at) in replay['samples'],
                  '许可回放时刻缺证')
            if key.startswith('nav.'):
                check(flags.get(key[4:])==at,'导航回执缺失')
            if key.startswith(('entry.','exit.','cross.','before_cross.')):
                check(replay['samples'][str(at)]['x']==timeline[at//50][1],'许可后轴回放位置不同')
    return dict(visits=visits(timeline,snap['business']['elements'],p,marks),navigation=flags,
                sends=p['sends'],unmatched=p['unmatched_ms'],global_sends=p['global_sends'],
                logs=log_calls(run,info['traffic_logs']),frames=len(timeline),trajectory=digest(timeline),
                issues=r.get('issues',[]))


def inspect(source):
    from business_records import inspect_category

    def one(first,run,r,replay):
        result=review(run,r,replay)
        if first==3238:
            result['pedestrian']=person_trace(run,r)
        return result

    return inspect_category(source,'S05',FIRST,one)


def render(report):
    def label(t):
        if isinstance(t,bool):
            return '是' if t else '否'
        return '—' if t is None else str(t)
    def listing(values):
        return '、'.join(map(str,values)) or '—'
    valid=[r for r in report['runs'] if r['platform']=='通过']
    text=['# S05 区域许可核对','',
          f"[关闭凭证](../evidence/formal/checkpoint-R1-{report['source']}.json)已有 {len(report['runs'])} 份代表实录，"
          f"其中 {len(valid)} 份平台有效。未执行的代表原始及已登记附加位置共 {len(report['pending'])} 个。"
          '见[逐次报文和回调](permit-review.json)。','',
          '发送与回显逐条匹配完整报文和时戳。发令列依次为区域编号、仿真毫秒和本次访问有效性。'
           '全局命令另标“全局”。P1 回调中的区域名照录，运行标记取自回调日志，1 为真，0 为假。'
           '回调按同一原始日志行号排列，各日志之间不推断先后。'
          '放行列为首次读到 P1 放行日志的仿真步。无回显、未过点或缺证均用横线表示。','',
          '| 位置 | 类型 | 平台 / 算法 | 发令 | 回显 / ms | P1 回调区域与运行标记 | 首次放行 / ms |',
          '|---:|---|---|---|---|---|---:|']
    for r in report['runs']:
        n=r['slot']
        kinds={'original':'原始','diagnostic':'诊断','retest':'补测'}
        sends=[(s['ms'],f"{s['raw']['point']['x']:g} · {s['ms']} · "+('有效' if s['valid'] else '无效'))
               for s in r.get('sends',[])]
        sends.extend((s['ms'],f"全局 {s['raw']['point']['x']:g} · {s['ms']}") for s in r.get('global_sends',[]))
        echoes=sorted(t for s in r.get('sends',[]) for t in s.get('responses',[]))
        logs=[' → '.join((v.get('area','全局')+' · '+str(int(v['run']))) for v in k['calls'])
              for k in r.get('logs',[]) if k['calls']]
        text.append(f"| [{n}](review.html#slot={n}) | {kinds[r['kind']]} | {r['platform']} / {r['algorithm']} | "
                    f"{listing(v for t,v in sorted(sends))} | {listing(echoes)} | {listing(logs)} | "
                    f"{label(r.get('navigation',{}).get('allow'))} |")
    text+=['','## 实测后轴与许可','',
           '用各次实际装载的区域边界、入口线和停车点复算。多候选入口只列越过最远候选点的时刻。'
           '过点前只计本次访问有效且严格早于该步的报文。回显只证明报文匹配，无法单独证明 P1 采纳了该许可。'
           '未发生访问的场景不列入此表。','',
           '| 位置 | 访问 | 入口数 | 入区 / ms | 停车点 x / m | 过点 / ms | 未过点最近余距 / m | 过点前发令序号 | 此前回显序号 | 离区 / ms |',
           '|---:|---|---:|---:|---:|---:|---:|---|---|---:|']
    for r in valid:
        for name,z in r['visits'].items():
            gap='—' if z['cross'] is not None else f"{z['line']-z['maximum_x']:.3f}"
            text.append(f"| {r['slot']} | {name} | {z['candidates']} | {z['entry']} | {z['line']:g} | "
                        f"{label(z['cross'])} | {gap} | {listing(z['before'])} | {listing(z['echo'])} | {label(z['exit'])} |")
    holds=[r for r in valid if r.get('pedestrian')]
    if holds:
        text+=['','## 行人占用时的发令先后','',
               '行人编号 3758096407。逐步重读仿真对象和感知输出，核对发令当步车速。'
               'P1 决策只取发令序号之前实收且源戳最新的一条，同源戳按实收序号取末条。'
               '时刻单位为毫秒。独立停因要求车道前方仍有该行人、感知已发布该目标、实速绝对值不超过 0.05 m/s，'
               '且 500 毫秒内同目标有效决策要求停车。离开列为脚本命令时刻，恢复列为首次停稳后实速重新超过 0.05 m/s 的时刻。','',
               '| 位置 | 占用 / 已发布 | 车速 m/s | 决策序号 / 源戳 | 有效 / 停车 / 目标 | 决策原因 | 发令序号 / 时刻 | 独立停因 | 离开 / 恢复 |',
               '|---:|---|---:|---|---|---|---|---|---|']
        for r in holds:
            h=r['pedestrian']
            b=h['decision'] or {}
            status='已核实' if h['verified'] else '未核实'
            text.append(f"| {r['slot']} | {label(h['occupied'])} / {label(3758096407 in h['published'])} | "
                        f"{h['speed']:.4f} | {label(b.get('sequence'))} / {label(b.get('sdk_ms'))} | "
                        f"{label(b.get('valid'))} / {label(b.get('stop'))} / {b.get('object') or '—'} | "
                        f"{b.get('reason') or '—'} | {h['command']} / {h['ms']} | {status} | "
                        f"{label(h['leave'])} / {label(h['resume'])} |")
    focus=[v for v in valid if v['first'] in (3226,3238)]
    if focus:
        text+=['','## 区域识别、放行和独立停因','',
               '以下按每份原始导航日志内部的行号顺序排列。连续同类检查合并，括号列次数。'
               '区域回调的运行标记与停车点的放行检查分开计。原始日志文件名和顺序摘要见[明细](permit-review.json)。','',
               '| 位置 | 原始日志行号与动作 | 访问 | 首次等待 / ms | 首次放行 / ms |',
               '|---:|---|---|---:|---:|']
        for row in focus:
            nav=row['navigation']
            for log in row['logs']:
                parts=[]
                for event in log['order']:
                    start,end=event['first'],event['last']
                    prefix=str(start) if start==end else f'{start}–{end}'
                    parts.append(prefix+' '+event['event']+(f"（{event['count']} 次）" if event['count']>1 else ''))
                text.append(f"| [{row['slot']}](review.html#slot={row['slot']}) | "+' → '.join(parts)
                            +f" | {listing(row['visits'])} | {label(nav.get('wait'))} | {label(nav.get('allow'))} |")
        text+=['','3226 组先查回调的区域是否与许可 23 对应。'
               '[P1 区域回调](../../../../算法/P1/src/move_base/src/move_base.cpp#L753)仅在名称匹配时回显。'
               '`XXXX` 表示这次回调未匹配到区域，无法据此判断当时的定位误差或接收时延。'
               '没有 B 区实际访问时，跨区沿用许可的拒绝行为未得到验证。','',
               '3238 组还要查发令前最后一份相关决策的有效性和目标身份。'
               '[动态决策分支](../../../../算法/P1/src/local_decision/src/local_decision_engine.cpp#L413)中，'
               '`dynamic_skipped_detected_narrow` 表示识别到窄通道后跳过了本周期动态评估。'
               '目标为空的无效停车决策不能证明因该行人停车。'
               '[P1 切换路段时](../../../../算法/P1/src/move_base/src/move_base.cpp#L3034)会清除区域运行标记。'
               '回显早于段末时仍须查后续放行日志与实测后轴过点。']
    return '\n'.join(text)+'\n'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    report=inspect(args.source)
    for ext,value in [('json',json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2)+'\n'),
                      ('md',render(report))]:
        path=HERE/f'permit-review.{ext}'
        if args.save:
            path.write_text(value,encoding='utf8')
        check(value==path.read_text(),'许可核对与原件不同')
    print(args.source,len(report['runs']),len(report['pending']),Counter(v['platform'] for v in report['runs']))
