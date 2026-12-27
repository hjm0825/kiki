"""S08。独立计算车头到分岔和障碍的余量，核对同帧清障与真实暂停下的等待回调。"""
import argparse
from collections import Counter
import json
import math

from business_records import inspect_category
from crossing_review import movement
from narrow_review import extents
from review_index import HERE,check,digest,read

FIRST=(3682,3703,3715,3799)
COUNT='/obstime_count'
WALL_A=(1<<30)+26
WALL_B=WALL_A+1


def position(row,shape):
    x,y,yaw=row['x'],row['y'],row['yaw']
    c,s=math.cos(yaw),math.sin(yaw)
    points=[(x+i*c-j*s,y+i*s+j*c) for i in (-shape['rear'],shape['front'])
            for j in (-shape['right'],shape['left'])]
    xs,ys=zip(*points)
    check(all(math.isfinite(z) for z in (*xs,*ys)),'停车姿态错位')
    return dict(rear_to_fork_m=192.-x,front_to_fork_m=192.-max(xs),front_to_wall_m=204.-max(xs),
                within_entry=min(xs)>=150 and max(xs)<192 and min(ys)>507 and max(ys)<513 and abs(yaw)<1.e-5)


def count_item(rec,msg,t,i):
    stamp=msg.header.stamp.sec*10**9+msg.header.stamp.nanosec
    check(not msg.header.frame_id and rec['clock']=='raw_only' and rec['source']=='S.monitor'
          and rec['type']=='geometry_msgs/msg/PointStamped' and rec['clock_origin_ms']==1000
          and rec['sdk_ms'] is None and rec['ros_ns'] is None and stamp%50_000_000==0,
          '等待话题来源、帧名或时钟无效')
    at=stamp//10**6-1000
    check(0<=at<=rec['observed_sdk_ms']<=t,'等待回调发生在原始输入之前')
    point=[msg.point.x,msg.point.y,msg.point.z]
    # 初始值 -1，第十次显示 1。保留每次发布值，另查与 SDK 时钟的偏差。
    check(point==[5000.,float((i+1)//10),5000.-((i+1)//10)],'等待参数、计次或余量不符')
    return dict(frame_ms=t,observed_ms=rec['observed_sdk_ms'],stamp_ms=at,sequence=rec['sequence'],
                monotonic_ns=rec['monotonic_ns'],payload_sha256=digest(rec['cdr_zlib']),point=point,branch_index=i)


def walls(first,objects,cleared):
    expected={} if cleared else {WALL_A:(205.,510.)}
    if first==3715:
        expected[WALL_B]=(213.5,537.7217460130578)
    check(len(objects)==len(expected) and set(expected)=={p['id'] for p in objects}
          and (not cleared or first==3703),'A/B 路障身份错误')
    for p in objects:
        check(p['source']=='S' and p['kind']=='static' and p['created_ms']==0 and p['speed']==p['yaw']==0
              and (p['x'],p['y'])==expected[p['id']] and (p['length'],p['width'],p['height'])==(2.,6.,1.),
              '路障创建时间、位置或全幅外廓不符')


def removal(rows):
    """按先前一步的箱体与当步姿态复算 S 清障事件。NAV 登记起点另查。"""
    moved=False
    low=None
    for i,v in enumerate(rows):
        t=v['ms']
        if abs(v['speed'])>.05:
            moved=True
        if not(i and moved and 179.<=v['x']<=204. and abs(v['y']-510.)<=3. and abs(v['speed'])<=.05):
            low=None
        elif low is None:
            low=t
        elif t-low==11000:
            return dict(low=low,confirmed=low+1000,remove=t)
    return {}


def receipt(t,world):
    event,=[e for e in world['events'] if e['event']=='q26_clear']
    q=event['actions']['remove']
    check(event['trigger_ms']==t and event['occurrence']==1 and q['status']=='done'
          and q['observation_source']=='sdk_world'
          and all(q[k]==t for k in ('requested_ms','sent_ms','effective_ms','observed_ms','completed_ms')),
          '清障请求、世界执行、回读未在同一步完成')


def clear_trace(rows):
    start=low=confirmed=remove=None
    for i,q in enumerate(rows):
        t=q['ms']
        valid=bool(i and rows[i-1]['box'])
        dx,dy=204-q['x'],510-q['y']
        near=valid and 0<=dx<=25 and abs(dy)<=3
        if start is None and q['dispatch'] is not None and t>q['dispatch'] and abs(q['speed'])>.05:
            start=t
        if remove is None:
            if start is not None and near and abs(q['speed'])<=.05:
                if low is None:
                    low=t
                if t-low>=1000:
                    confirmed=low+1000
                if t-low>=11000:
                    remove=t
            else:
                low=confirmed=None
        check(q['trace']==dict(started_ms=start,target_valid=valid,near=near,forward_m=dx,lateral_m=dy,
                               low_ms=low,confirmed_ms=confirmed,trigger_ms=remove)
              and q['box']==(remove is None),'清障的动作前目标、停稳或移除后世界错误')
    return remove


def pause_due(rows):
    moved=False
    low=None
    for r in rows:
        if abs(r['speed'])>.05:
            moved=True
            low=None
        elif not moved or not 150.<=r['x']<204. or abs(r['y']-510.)>3:
            low=None
        elif low is None:
            low=r['ms']
        elif r['ms']==low+1000:
            return r['ms']
    return None


def stopped(rows,counts,clear,detail,shape):
    stops=movement(rows)
    check(len(stops)==len(detail['stops']),'停稳次数不符')
    for i,(stop,ref) in enumerate(zip(stops,detail['stops'])):
        start=stop['confirmed_ms']
        check((stop['low_ms'],start,stop.get('resume_ms'))==(ref['low'],ref['confirmed'],ref.get('resume')),
              '低速、停稳或恢复时间错位')
        item=position(rows[start//50],shape)
        check(item['within_entry']==bool(ref['branch']) and (not ref['branch'] or
              all(abs(item[key]-ref['branch'][key])<1.e-8 for key in item if key.endswith('_m'))),
              '停车位置或分岔余量错位')
        stop.update(item)
        limit=min(stop.get('resume_ms',math.inf),clear if clear is not None else math.inf)
        part=[v for v in counts if start<=v['stamp_ms']<limit]
        stop['calls']=len(part)
        if part:
            stop.update(first_source=part[0]['stamp_ms'],last_source=part[-1]['stamp_ms'],
                        first_observed=part[0]['observed_ms'],last_observed=part[-1]['observed_ms'],
                        first_point=part[0]['point'],last_point=part[-1]['point'])
    pairs=[dict(stop=i,start=s['confirmed_ms'],first=s['first_source'],last=s['last_source'],calls=s['calls'],
                branch=detail['stops'][i]['branch']) for i,s in enumerate(stops) if s['calls']]
    check(pairs==detail['waiting']['stopped'],'同次停车期间的等待消息错配')
    return stops


def freeze(rows,counts,claim,token,due):
    check(claim['token']==token,'暂停运行号错误')
    if due is None:
        check(claim['status']=='unreached','暂停未触发却有执行凭证')
        return dict(receipt=claim),{}
    req,frozen=claim['request'],claim['frozen']
    begin,end=claim['begin_ns'],claim['end_ns']
    t=frozen['ms']
    check(claim['status']=='resumed' and claim['resume']==dict(token=token,phase='running')
          and req['due']==frozen['due']==due<=req['ms']<=t
          and req['stamp']<=claim['request_ns']<=begin<=end-2_000_000_000
          and rows[t//50]['stamp']<=begin and rows[t//50+1]['stamp']>=end
          and rows[t//50+1]['ms']==t+50,'暂停期间推进、恢复错位或持续不足')
    for q in (req,frozen):
        frame=rows[q['ms']//50]
        check((q['ms'],q['speed'],q['stamp'])==(frame['ms'],frame['speed'],frame['stamp']),'暂停回执与实测不符')
    check(all(abs(v['speed'])<=.05 for v in rows[due//50:t//50+1]),'暂停前重新运动')
    controls=[dict(ms=r['ms'],stamp=r['stamp'],speed=r['speed'],accepted=r['accepted'],age=r['age'],
                   sequence=r['sequence'],brake=r['brake'],reason=r['reason']) for r in rows if t<=r['ms']<=t+1000]
    received=[a for a in counts if begin<=a['monotonic_ns']<end]
    data=dict(receipt=claim,controls=controls,elapsed_ns=end-begin,simulation_advance_ms=0,
              received_during_hold=received,at_hold=[a for a in counts if a['stamp_ms']==t],
              before=next((a for a in reversed(counts) if a['stamp_ms']<t),None),
              after=next((a for a in counts if a['stamp_ms']>t),None))
    return data,dict(freeze_due=due,freeze_request=req['ms'],freeze_frozen=t,freeze_resumed=t+50)


def counter_log(path):
    """从每个原始分支及对应的十次间隔记录生成期望下标。"""
    from recording_storage import open_log,logs
    files=[]
    groups=[]
    indices=[]
    reset=None
    expected=None
    fresh=True
    for file in logs(path,'glog/*/move_base/move_base_2*'):
        name=str(file.relative_to(path))
        before=len(indices)
        with open_log(path,file) as stream:
            for no,line in enumerate(stream,1):
                if 'and replan globalpath' in line and 'sleep ' in line:
                    check(expected is not None and line.rstrip().endswith(
                        f'sleep {expected} of 5000 seconds, and replan globalpath'),'等待日志与计数分段不符')
                    groups[-1]['logged']+=1
                    expected=None
                check('obs time set to' not in line and 'obs wait over. start replan' not in line,
                      '存在参数改写或超时重规划')
                if 'compute_velocity_command:1 setlimitok:1' in line:
                    check(expected is None,'计数尚未发表即重置')
                    reset=dict(file=name,line=no)
                    fresh=True
                if 'error_obstacle_stop' not in line:
                    continue
                check(expected is None,'上次计数日志缺失')
                place=dict(file=name,line=no)
                if fresh:
                    groups.append(dict(first=place,reset=reset,calls=0,logged=0))
                    fresh=False
                g=groups[-1]
                index=g['calls']
                indices.append((g,index))
                g.update(calls=index+1,last=place)
                if index%10==0:
                    expected=index//10
        files.append(dict(file=name,calls=len(indices)-before,replans=[]))
    check(files and expected is None,'等待分支日志不完整')
    return files,groups,indices


def callback_order(counts,indices):
    check(len(counts)==len(indices),'等待回调与原始分支不齐')
    for i,(item,(group,index)) in enumerate(zip(counts,indices)):
        check(item['branch_index']==index,'等待复算与分支序号错位')
        if i:
            prior=counts[i-1]
            check(item['sequence']>prior['sequence'] and item['monotonic_ns']>prior['monotonic_ns']
                  and item['stamp_ms']>=prior['stamp_ms'],'等待原文重复或时钟倒序')
        if index==0:
            group['first_ms']=item['stamp_ms']
        group['last_ms']=item['stamp_ms']


def one(first,run,r,replay):
    from pilot_readback import decode
    check(run.manifest['binding']['planning']['values']['move_base/obs_time']==5000.,'原始等待参数不符')
    logged,groups,indices=counter_log(run.path)
    shape=extents(run.manifest['snapshot']['ego_geometry'])
    rows,counts=[],[]
    marks={}
    for i,f in enumerate(run.frames({'motion','control','world','observation','decision','wire:'+COUNT})):
        t=f['sim_ms']
        stamp=f['monotonic_ns']
        check(t==i*50==f['sdk_ms'] and (not i or stamp>rows[-1]['stamp']),'阻塞记录时序错误')
        w=f['world']
        for event in w['results']:
            if event['command']['op']=='remove':
                check(first==3703 and 'remove' not in marks and event['command']['id']==26,'意外清障')
                receipt(t,w)
                marks['remove']=t
        clear='remove' in marks
        walls(first,f['objects'],clear)
        obs=f['observation']
        ids=[a['id'] for a in obs['objects']]
        check(t==obs['sample_ms']==obs['delivered_ms']==obs['capture']['ms'] and ids==obs['capture']['ids']
              and set(ids)<={p['id'] for p in f['objects']} and obs['state']==('observed' if ids else 'empty'),
              '实测障碍物与观测输入错位')
        if ids:
            marks.setdefault('observed_objects',t)
        if clear:
            marks.setdefault('empty_after_remove',t)
            if f['speed']>.05:
                marks.setdefault('resumed_after_remove',t)
        if abs(f['y']-510)>3:
            marks.setdefault('left_route_A',t)
        for rec in f.get('wire',{}).get(COUNT,[]):
            check(len(counts)<len(indices),'额外等待消息')
            q=count_item(rec,decode(rec),t,indices[len(counts)][1])
            counts.append(q)
            marks.setdefault('wait_callback',t)
            marks.setdefault('wait_source',q['stamp_ms'])
        c=f['control']
        rows.append(dict(ms=t,stamp=stamp,x=f['x'],y=f['y'],yaw=f['yaw'],speed=f['speed'],visible=ids,
                         accepted=c['accepted'],age=c['lease_age'],sequence=c['sequence'],brake=c['brake'],
                         reason=c['reason'],due=f['representative_business'].get('freeze_due_ms'),
                         trace=w.get('clearances',{}).get('q26_clear'),dispatch=f['task_start_ms'],box=bool(f['objects'])))
    check(rows and len(rows)==run.manifest['frame_count'],'阻塞实录不完整')
    detail=r['details']
    q=detail['waiting']
    periods=Counter(str(b['stamp_ms']-a['stamp_ms']) for a,b in zip(counts,counts[1:]))
    check(q['calls']==len(counts) and q['sequence_sha256']==digest(counts) and q['intervals_ms']==periods
          and q['first']==(counts[0] if counts else None) and q['last']==(counts[-1] if counts else None),
          '原始等待回调数、分支时钟或序列不符')
    tail=None
    if 'after_frame' in q:
        from block_boundary import verify
        tail=verify(run,q['after_frame'],counts,indices)
        indices=indices[:-tail['calls']]
    callback_order(counts,indices)
    check(logged==q['branch_logs'] and groups==q['groups'],'实际等待分支日志计数或重置位置不同')
    stops=stopped(rows,counts,marks.get('remove'),detail,shape)
    if stops:
        marks['stopped']=stops[0]['confirmed_ms']
    for i,stop in enumerate(stops):
        if stop['calls']:
            marks.setdefault('simultaneous_stop_and_wait',stop['first_source'])
            marks['wait_stop.'+str(i)]=stop['last_source']
    series=dict(frames=len(rows),timeline=digest(rows),issues=r['issues'],stops=stops,marks=marks,
                calls=len(counts),counts=digest(counts),periods=periods,logs=logged,groups=groups)
    if tail:
        series['after_frame']=tail
    if first==3703:
        release=removal(rows)
        check(release.get('remove')==marks.get('remove')==clear_trace(rows),'清障事件未与 10 秒停稳延迟对齐')
        if release:
            t=release['remove']
            check(q['from_stop']==[t-s['confirmed_ms'] for s in stops
                    if s['confirmed_ms']<=t<=s.get('resume_ms',t)],'确认停稳到清障的差值不符')
            series.update(clear=release,before=rows[t//50-1],after=rows[t//50],
                          simultaneous=[v for v in counts if v['stamp_ms']==t])
    if first==3715:
        check(detail['alternative']['authorized'] is None,'备选分支授权状态改变')
    if first==3799:
        due=pause_due(rows)
        check(all(v['due']==(due if due is not None and v['ms']>=due else None) for v in rows)
              and (due is None or due in [v['confirmed_ms'] for v in stops]),'暂停触发与连续停稳不符')
        claim=read(run.path/'formal-finished.json')['pause']
        check(claim['cid']==run.manifest['campaign']['cid'],'原生暂停条件标识不符')
        pause,events=freeze(rows,counts,claim,run.run_id,due)
        check(pause==detail['clock_pause'],'暂停、控制或同戳计数不符')
        marks.update(events)
        series['pause']=pause
    expected={'stopped','observed_objects','wait_source','wait_callback','remove','empty_after_remove',
              'resumed_after_remove','left_route_A','simultaneous_stop_and_wait'}
    check(marks=={k:t for k,t in r['frames'].items() if k in expected or k.startswith(('wait_stop.','freeze_'))},
          '关键时刻与原判不符')
    for key,t in marks.items():
        check(replay['mapping']['review.'+key]==t and replay['samples'][str(t)]['x']==rows[t//50]['x'],
              '阻塞回放时刻错误')
    return series


def render(data):
    def at(ms):
        return str(ms) if ms is not None else '—'
    def stop(s):
        return f"{s['confirmed_ms']} / {s['front_to_fork_m']:.3f} / {s['calls']}"
    valid=[x for x in data['runs'] if 'frames' in x]
    lines=['# S08 持续阻塞与改路','',
           f"[关闭凭证](../evidence/formal/checkpoint-R1-{data['source']}.json)共 {len(data['runs'])} 份实录，"
           f"其中 {len(valid)} 份平台有效。已接入未执行的原始和附加位置共 {len(data['pending'])} 个。"
           '3820–3822 因缺少恢复预算耗尽的注入及计次回读，另列为[待接入](waiting-review.md)。'
           '见[逐次核对](block-review.json)。','',
           '起步后实速绝对值连续不超过 0.05 m/s 达 1 秒才记停稳。车头距分岔以 T100 外廓量到 x=192 米，'
           '正值表示车头尚未越过分岔。按原始消息源时刻统计停稳后、清障及恢复运动前的等待回调。各时刻均为仿真毫秒。'
           '空观测仅指 S 侧交付。等待消息数与 P1 分支日志次数分列，未对齐时保留疑点，不推断 NAV 已登记或超时。','',
           '| 位置 | 平台 / 算法 | 首次观测 | 首次等待源戳 | 停稳时刻 / 距分岔米数 / 区间回调次数 | 全部回调 / 日志次数 | 清障 / 空观测 / 恢复行驶 |',
           '|---:|---|---:|---:|---|---:|---|']
    for v in data['runs']:
        n=v['slot']
        m=v.get('marks',{})
        moves='、'.join(map(stop,v.get('stops',[]))) or '—'
        calls=f"{v['calls']} / {sum(z['calls'] for z in v['logs'])}" if 'logs' in v else '—'
        removed=' / '.join(at(m.get(k)) for k in ('remove','empty_after_remove','resumed_after_remove'))
        lines.append(f"| [{n}](review.html#slot={n}) | {v['platform']} / {v['algorithm']} | {at(m.get('observed_objects'))} | "
                     f"{at(m.get('wait_source'))} | {moves} | {calls} | {removed} |")
    lines+=['','S 侧只复算实际停稳时刻。10 秒须从停稳和 NAV 确认无法合法局部通行同时成立时起计。缺少后者时无法判定登记边界。'
            'B 道受阻且 C 道开放的用例还需从实际停车位置验证通行、候选生成和本次授权。','',
            '## 计数重置','',
            '只按控制计算和限速检查均成功的原始日志划段。下表列出每段日志调用数和实收消息的源戳范围。'
            '每段从零开始，第十次消息显示 1，计数值不能替代仿真钟或停稳时长。','',
            '| 位置 | 各段日志调用次数 | 实收消息首末源戳 / 毫秒 |','|---:|---|---|']
    for v in valid:
        calls='、'.join(str(g['calls']) for g in v['groups']) or '—'
        span='、'.join(f"{g['first_ms']}–{g['last_ms']}" if 'first_ms' in g else '仅收尾日志'
                     for g in v['groups']) or '—'
        lines.append(f"| {v['slot']} | {calls} | {span} |")
    lines+=['','当分支与回调数不等时，另查末帧已读的日志字节、导航错误码和两路时钟。'
            '末帧后的调用只计入日志。']
    for run in data['runs']:
        if run['slot']==4249:
            from wait_missing_4249 import notice
            lines+=['',notice(run),'']
        if run['slot']==4255:
            from wait_retry_4255 import notice
            lines+=['',notice(run),'']
        if run['slot']==4252:
            from wait_boundary_4252 import notice
            lines+=['',notice(run),'']
        if run['slot']==4265:
            from wait_retry_4265 import notice
            lines+=['',notice(run),'']
        if run['slot']==3801:
            from wait_order_3801 import notice
            lines+=['',notice(run),'']
    for v in valid:
        if tail:=v.get('after_frame'):
            lines.append(f"- {v['slot']} 实收 {tail['observed']} 条。末帧后另有 {tail['calls']} 次调用，"
                         f"最早晚 {tail['first_after_ns']/1e6:.3f} 毫秒。")
    lines+=['','## 原生暂停与等待回调','',
            '冻结区间按单调时钟计算。区间内收到的回调与带冻结仿真源戳的回调可能不同。后一列按到达顺序保留原始等待消息的 y 值，'
            '用于查验计数是否在同一仿真时刻发生变化。','',
            '| 位置 | 冻结 → 恢复首帧 | 冻结时长 / 秒 | 期间收到 | 冻结同戳 | 同戳计数值 |',
            '|---:|---|---:|---:|---:|---|']
    for v in valid:
        if 'pause' not in v:
            continue
        p=v['pause']
        m=v['marks']
        if 'elapsed_ns' not in p:
            lines.append(f"| {v['slot']} | 未触发 | — | — | — | — |")
            continue
        values='、'.join(f"{w['point'][1]:g}" for w in p['at_hold'])
        lines.append(f"| {v['slot']} | {m['freeze_frozen']} → {m['freeze_resumed']} | {p['elapsed_ns']/1e9:.6f} | "
                     f"{len(p['received_during_hold'])} | {len(p['at_hold'])} | {values or '—'} |")
    return '\n'.join(lines+[''])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('--save',action='store_true')
    args=p.parse_args()
    data=inspect_category(args.source,'S08',FIRST,one)
    check(data['runs'],'该库没有可复核的 S08 实录')
    for ext,value in [('json',json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+'\n'),('md',render(data))]:
        path=HERE/f'block-review.{ext}'
        if args.save:
            path.write_text(value,encoding='utf8')
        check(value==path.read_text(),'阻塞核对与原件不同')
    print(args.source,len(data['runs']),len(data['pending']),Counter(v['platform'] for v in data['runs']))
