"""S06 实录。复算有限月台边缘到车身的距离，区分模拟发值、分支日志、轨迹目标和实速。"""
import argparse
from collections import Counter
import json
import math
from statistics import median

from business_records import inspect_category
from narrow_review import extents
from review_index import HERE,check,digest,unique

FIRST=(3382,3406,3430,3466,3481,3499,3517)
DISTANCE='/environment/static_obs/distance'


def gear(value):
    if value is None:
        return '断流'
    check(math.isfinite(value) and value>=0,'净距不能是负值或非有限数')
    return next((v for upper,v in ((.05,0.),(.35,.1),(.50,.3),(1.,.5)) if value<=upper),None)


def segment_gap(a,b,bounds):
    """车身局部坐标系。线段到矩形的距离是分段二次函数开方，逐段取极小值。"""
    changes={0.,1.}
    delta=[v-u for u,v in zip(a,b)]
    for p,d,pair in zip(a,delta,bounds):
        if d:
            changes.update((edge-p)/d for edge in pair if 0<(edge-p)/d<1)
    def distance(t):
        return math.hypot(*(max(lo-p-d*t,0.,p+d*t-hi)
                            for (lo,hi),p,d in zip(bounds,a,delta)))
    cut=sorted(changes)
    best=min(distance(t) for t in cut)
    for start,end in zip(cut,cut[1:]):
        slope=square=0.
        for (lo,hi),p,d in zip(bounds,a,delta):
            at=p+d*(start+end)/2
            if not lo<=at<=hi:
                slope+=d*(p-(lo if at<lo else hi))
                square+=d*d
        if square and start < -slope/square < end:
            best=min(best,distance(-slope/square))
    return best


def geometry(f,shape,points):
    x,y,yaw=f['x'],f['y'],f['yaw']
    check(all(math.isfinite(v) for v in (x,y,yaw,f['speed'])),'车辆位姿或实速异常')
    c,s=math.cos(yaw),math.sin(yaw)
    bounds=((-shape['rear'],shape['front']),(-shape['right'],shape['left']))
    xs=[x+c*u-s*v for u in bounds[0] for v in bounds[1]]
    along=min(xs)<=points[-1][0] and max(xs)>=points[0][0]
    local=[((u-x)*c+(v-y)*s,(v-y)*c-(u-x)*s) for u,v in points]
    return min(segment_gap(a,b,bounds) for a,b in zip(local,local[1:])),along


def compare_input(first,t,d,actual,along,wire,cut):
    check(abs(d['measured_m']-actual)<1e-8 and d['parallel']==along and d['side']=='左'
          and d['topic']==DISTANCE and d['direction']==('仅左侧' if first==3481 else '全方向'),
          '实测月台几何、方向或测距话题不匹配')
    exact=first==3406 and along
    value=None if cut is not None else .35 if exact else d['measured_m']
    check(d['source']==('S模拟精确输入' if exact else 'S轮廓复算') and d['input_m']==value
          and d.get('interrupted_ms')==cut and wire==([] if value is None else [value])
          and d['expected_mps']==(None if value is None else gear(value)),
          f'{t} ms 实发 Float64、断流或月台速度档位与原件不符')
    return gear(value)


def distribution(pairs):
    if not pairs:
        return dict(samples=0)
    a,b=min(pairs),max(pairs)
    return dict(samples=len(pairs),minimum=a[0],minimum_ms=a[1],median=median(p[0] for p in pairs),
                maximum=b[0],maximum_ms=b[1])


def restricted(rows,gears):
    """只纳入该档首帧之后新出的规划。控制与实际运动按执行步统计，不推断延迟因果。"""
    out=[]
    for i,change in enumerate(gears):
        if change['limit'] not in (0.,'断流'):
            continue
        start=change['ms']
        end=gears[i+1]['ms'] if i+1<len(gears) else rows[-1]['ms']+50
        part=rows[start//50:end//50]
        check(part and all(v['ms']==start+j*50 and gear(v['sent'])==change['limit'] for j,v in enumerate(part))
              and part[-1]['ms']==end-50,'零速或断流区间错误')
        recent=[q for q in part if q['valid'] and q['plan'] is not None and start<q['plan']<=q['ms']
                and q['request'] is not None]
        brakes=[q for q in part if q['accepted'] and q['brake']>0]
        drive=[q for q in part if q['accepted'] and q['brake']==0 and q['throttle']>0]
        slow=longest=0
        for q in part:
            slow=slow+1 if abs(q['speed'])<=.05 else 0
            longest=max(longest,slow)
        out.append(dict(start=start,last=end-50,limit=change['limit'],observations=len(part),
                        last_sent_before=rows[start//50-1]['sent'] if start else None,
                        new_plans=len({q['plan'] for q in recent}),positive_steps=sum(q['request']>0 for q in recent),
                        target_zero=next((q['ms'] for q in recent if q['request']==0),None),
                        target_peak=max((q['request'] for q in recent),default=None),
                        first_brake=brakes[0] if brakes else None,brakes=len(brakes),drive=len(drive),
                        first_drive=drive[0] if drive else None,rejected=sum(not q['accepted'] for q in part),
                        measured=distribution([(abs(q['speed']),q['ms']) for q in part]),
                        longest_slow_samples=longest,net_m=part[-1]['x']-part[0]['x']))
    return out


def overlay(rows,traffic):
    """对照本次访问内连续低速触发、延时单发与停车点前后的月台限制。"""
    visit=traffic['visits'].get('A.1')
    low=confirmed=send=resume=None
    if visit:
        check(visit['line']==190. and visit['candidates']==1,'叠加许可的停车点或入口不符')
        for v in rows:
            t=v['ms']
            if not (visit['entry']<=t and (visit['exit'] is None or t<visit['exit'])):
                continue
            if confirmed is None:
                if abs(v['speed'])>.05:
                    low=None
                elif low is None:
                    low=t
                elif t-low>=1000:
                    confirmed=t
            elif abs(v['speed'])>.05 and resume is None:
                resume=t
    if confirmed is not None and confirmed+5000<=rows[-1]['ms']:
        send=confirmed+5000
    check([a['ms'] for a in traffic['sends']]==([] if send is None else [send])
          and all(a['visit']=='A.1' and a['valid'] for a in traffic['sends']) and not traffic['global_sends'],
          '本次入区停稳后的发令次数、时刻或区域不符')
    times=dict(confirmed=confirmed,send=send,echo=next((k for a in traffic['sends'] for k in a.get('responses',[])),None),
               wait=traffic['navigation'].get('wait'),allow=traffic['navigation'].get('allow'),
               resume=resume,cross=visit['cross'] if visit else None)
    return dict(times=times,samples={k:dict(rows[t//50],limit=gear(rows[t//50]['sent']))
                         for k,t in times.items() if t is not None})


def handler(raw):
    """同一线程的日志成对保留。打印值本身不证明精确发值，也不推断对应的仿真步。"""
    waiting={}
    for line,text in enumerate(raw,1):
        if 'platform_scene_handler.cpp:' not in text:
            continue
        prefix,body=text.split('] ',1)
        thread=int(prefix.split()[-2])
        if body.startswith('platform_static_obs_distance:'):
            check(thread not in waiting,'月台同一线程前次输入未配对')
            waiting[thread]=(line,float(body.split(':')[-1]))
        if body.startswith('platform_target_v:'):
            check(thread in waiting,'月台输出没有对应输入')
            n,distance=waiting.pop(thread)
            yield dict(input_line=n,formatted_m=distance,output_line=line,mps=float(body.split(':')[-1]),
                       thread=thread)
    check(not waiting,'月台输入缺少配对输出')


def branches(run,reported):
    from recording_storage import open_log,logs
    evidence=unique(reported,'file')
    pairs=[]
    for path in logs(run.path,'glog/*/move_base/move_base_2*'):
        with open_log(run.path,path) as stream:
            rows=list(handler(stream))
        item=evidence.pop(str(path.relative_to(run.path)))
        check(item['pairs']==len(rows) and item['sequence_sha256']==digest(rows),'月台处理器回读错位')
        first={}
        for row in rows:
            first.setdefault((row['formatted_m'],row['mps']),row)
        check(list(first.values())==item['first_by_input_target'],'分支日志行号或输入目标错位')
        pairs.extend(rows)
    check(not evidence,'月台处理器日志缺失')
    targets=Counter(v['mps'] for v in pairs if v['formatted_m']==.35)
    return dict(count=len(pairs),formatted_035=[dict(target=z,count=n) for z,n in sorted(targets.items())])


def exact_plans(rows):
    """只纳入进入精确段后新生成且已收到的有效规划。保留浮点原值和不同口径的计数。"""
    first=rows[0]['ms']
    recent=[v for v in rows if v['valid'] and v['request'] is not None and v['plan'] is not None
            and first<v['plan']<=v['ms']]
    excess=[v for v in recent if v['request']>.1]
    cited=[v for v in recent if v['request']>.1+1.e-7]
    return dict(received_steps=len(recent),plans=len({v['plan'] for v in recent}),
                above_raw=len(excess),above_report=len(cited),over_limit=cited[0]['ms'] if cited else None,
                peak=max(recent,key=lambda v:v['request'],default=None))


def duplicate_plans(frames,topic):
    """先遍历完整录制。后续才到达的同戳报文也会使该时刻的配对不唯一。"""
    stamps={}
    seq=set()
    for f in frames:
        for v in f.get('wire',{}).get(topic,[]):
            at=v['sdk_ms']
            check(v['source']=='S.rx' and type(at) in (int,float) and 0<=at<=f['sim_ms'] and at%50==0
                  and v['sequence'] not in seq and v['observed_sdk_ms']<=f['sim_ms'],'轨迹时刻或接收序号错位')
            seq.add(v['sequence'])
            stamps.setdefault(int(at),[]).append(dict(frame=f['sim_ms'],sequence=v['sequence'],
                observed=v['observed_sdk_ms'],payload=digest(v['cdr_zlib'])))
    return {t:packets for t,packets in stamps.items() if len(packets)>1}


def trace_center(f,token,states,paths,series,skipped,duplicates=None,ambiguous=None):
    from adapter.tracker_core import State
    from first_wire import TRAJ
    from formal_dock_control import measure,precision,stamp as tracker_stamp
    from pilot_readback import decode
    t=f['sim_ms']
    states[t]=State(f['x'],f['y'],f['yaw'],f['speed'])
    for rec in f.get('wire',{}).get(TRAJ,[]):
        path=decode(rec)
        stamp=path.header.stamp
        at=stamp.sec*1000+stamp.nanosec/1e6-rec['clock_origin_ms']
        check(rec['source']=='S.rx' and at==rec['sdk_ms'] and at in states
              and at not in paths and rec['observed_sdk_ms']<=t,'规划轨迹帧或来源不符')
        if duplicates and at in duplicates:
            check(any(q['sequence']==rec['sequence'] and q['payload']==digest(rec['cdr_zlib'])
                      for q in duplicates[at]),'同戳轨迹二次读取不一致')
        else:
            paths[at]=path
    if 185<=f['x']<=205:
        tr=f['outputs'].get('tracker') or {}
        if not (f['control']['accepted'] and f['plan_valid'] and tr.get('reason')=='tracking'
                and tr.get('sequence')==f['control']['sequence'] and not tr.get('fault')):
            skipped.append(t)
        elif duplicates and (f['plan_ms'] in duplicates or
                tracker_stamp(tr['trajectory_stamp'],f['outputs']['clock_origin_ms']) in duplicates):
            ambiguous.append(dict(ms=t,plan=f['plan_ms'],sequence=tr['sequence'],
                trajectory=tracker_stamp(tr['trajectory_stamp'],f['outputs']['clock_origin_ms'])))
            skipped.append(t)
        else:
            point=measure(f,states,paths,token)
            for role,at,odom in [('planner',point['plan_ms'],point['plan_ms']),
                                 ('tracker',point['trajectory_ms'],point['odom_ms'])]:
                fields=paths[at].trajectory.points[0].get_fields_and_field_types()
                check(fields['longitudinal_velocity_mps'] in ('float','float32'),'目标速度并非单精度')
                point[role+'_kind']=precision(paths[at],states[odom],.1)
            series.append(point)
    for old in list(paths):
        if old<t-2000:
            del paths[old]


def center_summary(series,skipped):
    return dict(matched=len(series),unpaired=skipped,sha256=digest(series),
                precision={k:dict(Counter(s[k+'_kind'] for s in series)) for k in ('planner','tracker')},
                maximum={k:max(series,key=lambda s:s[k],default=None) for k in ('planner','tracker','speed')})


def one(first,run,r,replay):
    from first_wire import TRAJ
    from formal_native_inputs import frozen_car
    from pilot_readback import decode
    snap=run.manifest['snapshot']
    shape=extents(snap['ego_geometry'])
    car=frozen_car()['envelope_m']
    check(all(abs(z-car[k])<1.e-9 for k,z in shape.items())
          and digest(snap['business'])==snap['business_sha256'],'车体或月台布置摘要发生变化')
    elem=snap['business']['elements']['q24_dock']
    edge=elem['points']
    exact=first==3406
    check(elem['mode']==('exact' if exact else 'geometry') and (not exact or elem['distance']==.35)
          and len(edge)==(3 if first==3466 else 2) and all(a[0]<b[0] for a,b in zip(edge,edge[1:]))
          and abs(sum(map(math.dist,edge,edge[1:]))-30)<1.e-8,'月台长度、方向或精确发值变化')
    channels={'motion','decision','plan','control','wire:'+DISTANCE}
    if exact:
        channels.update({'world','wire:'+TRAJ})
    duplicates=duplicate_plans(run.frames({'motion','wire:'+TRAJ}),TRAJ) if exact else {}
    ambiguous=[]
    rows,parallel,gears,series,skipped=[],[],[],[],[]
    states,paths,marks={},{},{}
    cut=low=zero=None
    moved=False
    for i,f in enumerate(run.frames(channels)):
        t=f['sim_ms']
        check(i*50==t==f['sdk_ms'],'月台时钟不完整')
        d=f['representative_business']['dock']
        actual,along=geometry(f,shape,edge)
        if first==3499 and cut is None and f['x']>=190.:
            cut=t
        wire=[]
        for pkt in f.get('wire',{}).get(DISTANCE,[]):
            check(pkt['source']=='S.tx' and pkt['observed_sdk_ms']==t and pkt['type']=='std_msgs/msg/Float64',
                  '距离报文来源、时刻或类型不符')
            wire.append(decode(pkt).data)
        limit=compare_input(first,t,d,actual,along,wire,cut)
        if not gears or limit!=gears[-1]['limit']:
            gears.append(dict(ms=t,limit=limit))
            marks['gear.'+str(len(gears)-1)]=t
        a=dict(ms=t,x=f['x'],speed=f['speed'],request=f['target_speed'],plan=f['plan_ms'],
               valid=f['plan_valid'],at_plan=f['plan_speed'],tracker=(f['outputs'].get('tracker') or {}).get('target_speed'),
               measured=d['measured_m'],sent=d['input_m'],faces=d['faces'])
        c=f['control']
        a.update({key:c[key] for key in ('accepted','sequence','brake','throttle','reason')})
        rows.append(a)
        if along:
            marks.setdefault('parallel',t)
            parallel.append(a)
        if abs(f['speed'])>.05:
            low=None
            moved=True
        elif moved and low is None:
            low=t
        if limit==0.:
            if zero is None:
                zero=t
            marks.setdefault('stop_required',t)
            if a['valid'] and a['request']==0 and a['plan'] is not None and zero<a['plan']<=t:
                marks.setdefault('target_stopped',t)
            if low is not None and t-low>=1000:
                marks.setdefault('measured_stopped',t)
        else:
            zero=None
        if cut is not None:
            marks.setdefault('distance_missing',t)
        if first==3382 and 180<=f['x']<210 and 367<=f['y']<373:
            marks.setdefault('area',t)
        if exact:
            trace_center(f,run.run_id,states,paths,series,skipped,duplicates,ambiguous)
    details=r['details']
    check(len(rows)==run.manifest['frame_count'] and rows,'月台实录缺帧')
    best=min(rows,key=lambda v:v['measured'])
    marks['closest']=best['ms']
    ref=details['closest']
    check(best['measured']==ref['dock']['measured_m'] and best['ms']==ref['ms'] and
          gears==[dict(ms=v['frame']['ms'],limit=v['limit']) for v in details['gear']],'最近点或速度档序列不符')
    keys={'speed':'speed','requested':'request','speed_at_plan':'at_plan','tracker_target':'tracker'}
    stats={k:distribution([(q[v],q['ms']) for q in parallel if q[v] is not None]) for k,v in keys.items()}
    check(stats==details['parallel'],'平行段实速或目标速度统计不符')
    pairs=branches(run,details['dock_handler'])
    result=dict(frames=len(rows),edge=edge,geometry_and_input=digest(rows),closest=best,parallel=stats,
                restricted=restricted(rows,gears),
                transitions=gears,marks=marks,handler=pairs,issues=r['issues'])
    if exact and parallel:
        emitted=details['exact']
        check(emitted==dict(value=.35,hex=(.35).hex(),first=parallel[0]['ms'],last=parallel[-1]['ms'])
              and len(parallel)*50==emitted['last']-emitted['first']+50,'精确段输入位型或连续性不符')
        comparison=exact_plans(parallel)
        if comparison['over_limit'] is not None:
            marks['over_limit']=comparison['over_limit']
        wrong=any(a['target']>.1+1.e-7 for a in pairs['formatted_035']) and bool(comparison['above_report'])
        metric=r['business_metrics'].get('wrong_decision')
        check(bool(metric)==wrong and (not metric or metric['value']==1 and metric['ms']==marks['over_limit']
              and metric['samples']==comparison['received_steps']),'超限规划与错误决策依据不符')
        result.update(exact=emitted,plans=comparison,center=center_summary(series,skipped))
        result['center'].update(duplicates=duplicates,ambiguous=ambiguous)
    if first==3517:
        from permit_review import review
        result['traffic']=review(run,r,replay)
        result['overlay']=overlay(rows,result['traffic'])
    check(marks=={k:t for k,t in r['frames'].items() if k.startswith('gear.') or k in (
          'parallel','area','closest','stop_required','target_stopped','measured_stopped','distance_missing',
          'over_limit')},'原始档位、停稳或规划时刻变化')
    for key,t in marks.items():
        check(replay['mapping']['review.'+key]==t and replay['samples'][str(t)]['x']==rows[t//50]['x'],
              '月台回放关键帧错误')
    return result


def render(data):
    def show(v):
        return '—' if v is None else str(v)

    def peak(item):
        if not item['samples']:
            return '—'
        return f"{item['maximum']:.6g} @ {item['maximum_ms']}"

    def label(v):
        return '无月台限速' if v is None else str(v)

    active=[v for v in data['runs'] if v['platform']=='通过']
    text=['# S06 月台实测核对','',
          f"[关闭来源](../evidence/formal/checkpoint-R1-{data['source']}.json)共 {len(data['runs'])} 份月台实录，"
          f"其中 {len(active)} 份平台有效。未实跑的选中原始和已登记附加位置共 {len(data['pending'])} 个。"
          '表中时刻均为仿真毫秒，距离为米，速度为 m/s。横线表示未发生或缺少对应证据。'
          '核验范围和未通过项见[逐车凭证](dock-review.json)。','',
          '从实际装载的主车包围盒和逐步后轴姿态计算到有限月台边缘的最近距离。'
          '车体横向边界、直线段端点与折线拐点都参与计算。'
          '平行段按车身在道路纵轴上的投影与月台区间相交取样。'
          '各列峰值独立统计，@ 后的时刻可以不同。档位依据实发标量，断流单列。','',
          '| 位置 | 类型 | 平台 / 算法 | 最小净距 @ 时刻 | 最近部位 | 档位顺序 | 平行段规划峰值 | 平行段实速峰值 |',
          '|---:|---|---|---|---|---|---|---|']
    kinds=dict(original='原始',retest='补测',diagnostic='诊断')
    for v in data['runs']:
        n=v['slot']
        row=f"| [{n}](review.html#slot={n}) | {kinds[v['kind']]} | {v['platform']} / {v['algorithm']} |"
        if v['platform']!='通过':
            text.append(row+' — | — | — | — | — |')
            continue
        z=v['closest']
        gears=' → '.join(label(a['limit']) for a in v['transitions'])
        text.append(row+f" {z['measured']:.6f} @ {z['ms']} | {'、'.join(z['faces']) or '—'} | {gears} | "
                    f"{peak(v['parallel']['requested'])} | {peak(v['parallel']['speed'])} |")
    text+=['','## 精确 0.350 米输入','',
           '3406 组平行段核对实发 Float64 的精确值，限速 0.1 m/s。'
           'P1 处理器日志使用打印距离，按线程配对统计目标值与次数，不能将每一条打印值绑定到同一时刻的精确发值。'
           '规划列只统计进入精确段之后新生成且在该段收到的有效规划。'
           '分别列出严格超过 0.1 的步数和按采集器原有单精度差异处理后超过 0.1000001 的步数。'
           '后轴 x 在 185–205 米的区间另用原始轨迹与控制器里程计重新投影，未配对的步数另列。'
           '多条轨迹可能共用同一时戳。对整份实录先查重，凡规划或控制轨迹无法唯一匹配，均不计入配对。'
           '目标值与实速分开，不从单次分支推断车辆运动的唯一原因。','',
           '| 位置 | 精确段 | 日志目标 × 次数 | 新规划时戳数 / 有效步数 | 超原值 / 超采集比较值 | 首个超采集比较值 | 中央段控制配对 / 未配对 | 全程重复时戳数 / 中央段因此排除的步数 |',
           '|---:|---|---|---:|---:|---:|---:|---:|']
    for v in active:
        if 'exact' not in v:
            continue
        p=v['plans']
        h='、'.join(f"{a['target']:g} × {a['count']}" for a in v['handler']['formatted_035'])
        text.append(f"| {v['slot']} | {v['exact']['first']}–{v['exact']['last']} | {h or '—'} | "
                    f"{p['plans']} / {p['received_steps']} | {p['above_raw']} / {p['above_report']} | "
                    f"{show(p['over_limit'])} | {v['center']['matched']} / {len(v['center']['unpaired'])} | "
                    f"{len(v['center']['duplicates'])} / {len(v['center']['ambiguous'])} |")
    text+=['','## 停车与异常输入','',
           '零速档下单独核对新规划首次请求零速、实速连续一秒不超过 0.05 m/s 的时刻。'
           '断流后的缺测不能当作远距。仅左侧过滤是 S 的测距设置，实发的距离标量不携带方向。','',
           '| 位置 | 首次零速档 | 新规划零速 | 实测停稳 | 首次断流 | 补充观察 |','|---:|---:|---:|---:|---:|---|']
    for v in active:
        times=[v['marks'].get(k) for k in ('stop_required','target_stopped','measured_stopped','distance_missing')]
        if any(t is not None for t in times) or v['issues']:
            text.append(f"| {v['slot']} | "+' | '.join(map(show,times))+' | '+('。'.join(v['issues']) or '—')+' |')
    text+=['','## 零速与测距中断时的实际执行','',
           '首末时刻按本档实发样本取值，断流时取没有距离消息的连续区间。只统计区间开始后新生成、在区间内收到的有效规划。'
           '正目标按收到的仿真步计数。同一步的制动和驱动按执行端已接受的命令分别统计，拒控另列。'
           '实速取绝对值，连续低速按不超过 0.05 m/s 的样本数统计，21 个连续样本才跨满 1 秒。'
           '纵向位移是区间末帧与首帧后轴 x 坐标之差，单位米。时序本身不能证明 P1 已处理断流。','',
           '| 位置 | 档位 | 首末时刻 | 新规划数 | 正目标步数 | 制动 / 驱动 / 拒控步数 | 最低实速 | 最长连续低速样本 | 纵向位移 |',
           '|---:|---|---|---:|---:|---:|---:|---:|---:|']
    for v in active:
        for q in v['restricted']:
            text.append(f"| {v['slot']} | {label(q['limit'])} | {q['start']}–{q['last']} | {q['new_plans']} | "
                        f"{q['positive_steps']} | {q['brakes']} / {q['drive']} / {q['rejected']} | "
                        f"{q['measured']['minimum']:.6f} | {q['longest_slow_samples']} | {q['net_m']:.3f} |")
    combined=[v for v in active if 'overlay' in v]
    if combined:
        text+=['','## 月台与区域许可叠加','',
               '区内首次连续低速满 1 秒后延时 5 秒发令。回显按完整原文匹配，另查导航放行记录和后轴过点。'
               '过点档位与实速按相同步骤取样，过点时区域许可和月台限速各自判断。','',
               '| 位置 | 等待 | 停稳 | 发令 | 回显 | 放行记录 | 恢复运动 | 后轴过点 | 过点档位 / 实速 m/s |',
               '|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for v in combined:
        part=v['overlay']
        crossing=part['samples'].get('cross')
        at=f"{label(crossing['limit'])} / {crossing['speed']:.6f}" if crossing else '—'
        seq=[show(part['times'][k]) for k in ('wait','confirmed','send','echo','allow','resume','cross')]
        text.append(f"| {v['slot']} | "+' | '.join(seq)+f' | {at} |')
    return '\n'.join(text)+'\n'


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('--save',action='store_true')
    args=p.parse_args()
    data=inspect_category(args.source,'S06',FIRST,one)
    check(data['runs'],'该库没有可复核的 S06 实录')
    for ext,value in [('json',json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+'\n'),('md',render(data))]:
        path=HERE/f'dock-review.{ext}'
        if args.save:
            path.write_text(value,encoding='utf8')
        check(value==path.read_text(),'月台核对与原件不同')
    print(args.source,len(data['runs']),len(data['pending']),Counter(v['platform'] for v in data['runs']))
