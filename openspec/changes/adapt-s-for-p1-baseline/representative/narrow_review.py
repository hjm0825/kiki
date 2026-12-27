"""单独读取 S03 每一帧运动，按实测 T100 外廓和各出口切向复核进出、停稳与到达。"""
import argparse
from collections import Counter
import json
import math
import re

from review_index import (EVIDENCE, HERE, KINDS, check, digest, load_reports, read, sha,
                          source_directory, unique)

SHORT={652,1696,1699}
FIRST=(652,973,1066,1246,1426,1429,1516,1555,1558,1561,1564,1576,1696,1699,1732,1762,1786,1789)
GATES={'entry','front_out','rear_out','transition_front','transition_rear'}
TITLES=dict(confirmed_inputs='同源输入关联',drive='起步',whole_vehicle_exit='整车驶出',arrival='到达终点',
            entry_identified='入窄道前识别入口',safe_path='规划中心线或入口准备信号',
            single_wall_no_false_gate='单侧墙无错误入口准备信号',hidden_section_observed='两端出视域后持续可见双墙',
            endpoints_clipped='视域外端点已裁剪',both_walls_tracked='连续关联双墙',transition='整车通过窄侧截面',
            walls_visible='弯道各墙可见',observed_cross='观察到横穿',cleared='行人离开',
            yielded_then_resumed='让行后恢复',wait_at_entrance='入口等待让行',passage_after_yield='让行后重新行驶',
            meeting='观察到对车并交会',hold='会车后保持停车',blockage_report='阻塞报告',
            wait_for_opposing_exit='等对车退出后恢复',meeting_passed='并行会车并驶出',wall_restored='单侧漏检后恢复',
            block_received='封堵物可见',stopped='封堵后停稳',continued_hold='持续保持停车',restart_after_clear='清障后恢复')


def extents(geo):
    """从原生场景包围盒偏心量和尺寸独立还原四个非对称外伸量。"""
    d,c=geo['dimensions'],geo['boundingBoxCenter']
    a,b=d['length']/2,d['width']/2
    values=(a+c['x'],a-c['x'],b+c['y'],b-c['y'])
    check(all(math.isfinite(z) and z>0 for z in values),'T100 包围盒中心或尺寸不符')
    return dict(zip(('front','rear','left','right'),values))


def faces(first,params):
    # 原生综合场以 (150,370) 为道路 0 米点。单弯右转后出口向南，S 弯终点朝东。
    check(first in FIRST,'非冻结窄道条件')
    if first in SHORT:
        return 199.5,200.5,None,False
    if first in {1066,1246}:
        check(params['radius_m']==8 and params['tangent_link_m']==0 and
              params['turns_deg']==([-90] if first==1066 else [-90,90]),'转弯方向或半径不符')
        return 190.,-362. if first==1066 else 206.,None,first==1066
    k=None
    if first in {1426,1429}:
        check(params['transition_bounds_m']==[57.5,62.5] and
              params['widths_m']==([2,3] if first==1426 else [3,2]),'渐变段方向或区间')
        k=207.5 if first==1426 else 212.5
    return 150+params['entry_m'],150+params['exit_m'],k,False


def trigger_line(first):
    """冻结场地中的触发截面。这里不调用运行时触发器。"""
    if first==1516:
        return 'front',210.-3.
    if first==1555:
        return 'axle',205.-25.
    if first in {1558,1561,1564,1576}:
        return 'front',190.
    if first in {1762,1786,1789}:
        return 'axle',200.
    check(first is None or first in FIRST,'未知窄道触发条件')
    return None


def motion(frames,count,shape,layout,first=None):
    entry,exit_,taper,south=layout
    corners=[(a,b) for a in (shape['front'],-shape['rear']) for b in (shape['left'],-shape['right'])]
    marks,gates,stops={},{},[]
    low=None
    samples=0
    best=None
    line=trigger_line(first)
    previous=None
    event=dict(reference=line[0],x_m=line[1],before=None,hit=None,furthest=None) if line else None
    for i,f in enumerate(frames):
        t,x,y,v,yaw=(f[k] for k in ('sim_ms','x','y','speed','yaw'))
        check(t==f['sdk_ms']==50*i and all(math.isfinite(z) for z in (x,y,v,yaw)),'运动缺步或姿态异常')
        samples+=1
        c,s=math.cos(yaw),math.sin(yaw)
        xs=[x+c*a-s*b for a,b in corners]
        if line:
            reference=max(xs) if line[0]=='front' else x
            now=dict(ms=t,x_m=reference,remaining_m=line[1]-reference)
            if event['furthest'] is None or reference>event['furthest']['x_m']:
                event['furthest']=now
            if (not event['hit'] and previous and
                    previous['remaining_m']>0>=now['remaining_m']):
                event.update(before=previous,hit=now)
            previous=now
        axial=[-y-s*a-c*b for a,b in corners] if south else xs
        events={'entry':max(xs)>=entry,'front_out':max(axial)>exit_,'rear_out':min(axial)>exit_}
        if taper is not None:
            events.update(transition_front=max(xs)>taper,transition_rear=min(xs)>taper)
        for key,occurred in events.items():
            if occurred and key not in gates:
                gates[key]=dict(ms=t,x=x,y=y,speed=v,yaw=yaw)
                marks[key]=t
        short=entry-max(xs)
        if best is None or short<best['to_entry_m']:
            best=dict(ms=t,to_entry_m=short)
        for key in ('arrived','collision'):
            if f[key]:
                marks.setdefault(key,t)
        if abs(v)>.05:
            marks.setdefault('moving',t)
            if stops and 'resume' not in stops[-1]:
                stops[-1]['resume']=t
            low=None
        elif 'moving' in marks:
            if low is None:
                low=t
            elif t-low==1000:
                stops.append(dict(low=low,confirmed=t))
    check(count==samples and samples>0,'运动帧数与原件不符')
    return dict(marks=marks,gates=gates,stops=stops,approach=best if 'entry' not in gates else None,event=event,
                frames=samples,last_ms=t)


POINT_ERROR='无效 · invalid pointwise road width or geometry'
NO_REASON='无效 · 未给出原因'


def road_context(counts):
    """按原始通道统计。LD 帧带两个状态，与上游两种消息不按序号或数量强行配对。"""
    context={}
    for key in ('width','map','ld'):
        raw=counts[key]
        check(isinstance(raw,dict) and all(isinstance(name,str) and type(n) is int and n>0
                                          for name,n in raw.items()), '响应计数无效')
        nfields=2 if key=='ld' else 1
        parts={k:k.split(' / ') for k in raw}
        check(all(len(items)==nfields and all(a=='有效' or a.startswith('无效 · ') for a in items)
                  for items in parts.values()),'消息状态、通道或上下文数错误')
        context[key]=dict(total=sum(raw.values()),reasons=raw,
                          invalid=sum(n for k,n in raw.items() if any(a!='有效' for a in parts[k])),
                          pointwise=raw.get(' / '.join([POINT_ERROR]*nfields),0),
                          unspecified=raw.get(' / '.join([NO_REASON]*nfields),0))
    for key in ('gp','lp'):
        curves=counts[key]
        check(all(type(v['count']) is int and v['count']>0 and len(v['value'])==7 and
                  v['value'][2:5]==[6.,0,0] for v in curves),'冻结路段宽度、左右计数或条数变化')
        context[key]=dict(total=sum(v['count'] for v in curves),limits=curves)
    return context


def crosscheck(measured,review,replay):
    d=review['details']
    timeline=d['timeline']
    event=measured['event']
    hit=event['hit']['ms'] if event and event['hit'] else None
    check(hit==timeline.get('trigger')==d['marks'].get('trigger'),'首次越线与专项触发时刻不一致')
    check(d['gates']==measured['gates'] and d['stops']==measured['stops'] and
          {k:v for k,v in d['marks'].items() if k in GATES|{'arrived','moving','collision'}}==measured['marks'],
          '逐帧实测的截面穿越、到达、接触或停稳时刻不符')
    check(timeline['last']==measured['last_ms'] and all(replay['mapping'].get('review.'+k)==t
          and str(t) in replay['samples'] for k,t in timeline.items()),'有专项时刻未绑定同一回放')
    for k,pose in measured['gates'].items():
        frame=replay['samples'][str(pose['ms'])]
        check(timeline[k]==pose['ms'] and all(frame[name]==pose[name] for name in ('x','y','speed')),
              '入口、出口或渐变段位置回读异常')
    scan=d['sweep']
    check(scan['frames']==measured['frames'] and scan['intervals']==measured['frames']-1 and
          all(math.isfinite(a['lower_m']) and timeline['minimum.'+k]==a['ms']
              for k,a in scan['minimum'].items()),'扫掠间隔数或最小净距时刻不符')
    linked=d['receipts']['linked_ms']
    check(all(times==sorted(set(times)) and all(0<=t<=measured['last_ms'] and t%50==0 for t in times)
              for times in linked.values()),'目标同源关联时刻异常')
    context=road_context(d['counts'])
    return dict(trigger_ms=timeline.get('trigger'),issues=review['issues'],checks=review['checks'],
                marks=d['marks'],context=context,receipts=d['receipts']['counts'],
                pairs={k:len(times) for k,times in linked.items()},required_id=d['receipts'].get('required_id'),
                sweep=scan,signals={k:v['ms'] for k,v in d['signals'].items()})


def evaluate(path):
    from history import read_run
    from formal_native_inputs import frozen_car
    v,ck,reports,_=load_reports(path)
    spec={g['first']:g for g in read(HERE/'selection.json')['groups'] if g['condition']['category']=='S03'}
    check(tuple(sorted(spec))==FIRST,'窄道组首变化')
    records=unique(ck['records'],'slot')
    lease=read(HERE/('lease-'+v['source']+'.json'))
    check(lease['source']==v['source'] and lease['records']==digest(ck['records']),'控制扫描与关闭来源不一致')
    controls=unique(lease['runs'],'slot')
    car=frozen_car()['envelope_m']
    current=source_directory(v['source'])
    rows=[]
    for group in reports['九类专项']['S03']['groups']:
        first=min(g['slot'] for g in group['slots'])
        if first not in spec:
            check(not any((g['result'] or {}).get('executed') for g in group['slots']),'选样外出现窄道实录')
            continue
        condition=group['condition']
        check(condition==spec[first]['condition'],'原始窄道条件变化')
        for a in group['slots']:
            u=a['result']
            if not u or not u.get('executed'):
                continue
            n=a['slot']
            entry=records[n]
            token=entry['token']
            origin=source_directory(entry['source'])
            run=read_run(origin/'S/runs/tad-sim/runs',token)
            m=run.manifest
            control=controls[n]
            replay=read(current/f'verified/replay-{n}.json')
            check(sha((run.path/'manifest.json').read_bytes())==entry['manifest_sha256'] and
                  run.locked and run.status=='complete' and m['step_ms']==50 and
                  m['campaign']['slot']==n and m['campaign']['cid']==a['cid']==digest(condition) and
                  u['locked'] and digest(u)==entry['result_digest']==control['result'] and
                  u['run_id']==run.run_id==token==control['token']==replay['token'] and
                  digest(replay)==entry['replay'] and u['frame_count']==control['frames']==m['frame_count'],
                  f'{n} 归档、实录、位置或控制身份不一致')
            shape=extents(m['snapshot']['ego_geometry'])
            check(all(abs(z-car[k])<1e-9 for k,z in shape.items()),'实录外廓与冻结 T100 不一致')
            measured=motion(run.frames({'motion'}),m['frame_count'],shape,faces(first,condition['params']),first)
            detail=None
            if (u.get('review') or {}).get('details'):
                detail=crosscheck(measured,u['review'],replay)
            else:
                check(u['platform']!='通过','平台通过但缺窄道复算')
            caution=bool(control['motion'] or any(q['moving'] for q in control['stale']))
            rows.append(dict(slot=n,first=first,case=condition['cases'],token=token,result=entry['result_digest'],
                             kind=a['kind'],platform=u['platform'],algorithm=u['algorithm'],triggered=u.get('triggered'),
                             drift=bool(u.get('drift')),control_caution=caution,motion=measured,review=detail))
    rows.sort(key=lambda a:a['slot'])
    counts=Counter(v['kind'] for v in rows)
    coverage=reports['九类专项']['S03']['coverage']
    check(len(unique(rows,'slot'))==len(rows) and all(coverage[k]['executed']==counts[k] for k in KINDS),
          '窄道实跑与原始、补测、诊断计数不符')
    return dict(source=v['source'],ledger=v['ledger'],snapshot=path.name,kinds=dict(counts),
                frames=sum(r['motion']['frames'] for r in rows),runs=rows)


def render(data):
    def sec(t):
        return '—' if t is None else f'{t/1000:.2f}'
    def link(n):
        return f'[{n}](review.html#slot={n})'
    total=data['kinds']
    rows=data['runs']
    selected=[r for r in rows if r['kind']=='original']
    good=[r for r in selected if r['platform']=='通过' and r['triggered'] and not r['drift']]
    usable=[r for r in good if not r['control_caution']]
    sections=[r['review'] for r in rows if r['review']]
    widths=[d['context']['width'] for d in sections]
    lanes,sum_width=sum(w['invalid'] for w in widths),sum(w['total'] for w in widths)
    def seen(k):
        return sum(k in row['motion']['marks'] for row in usable)
    text=['# S03 窄道通行与证据复核','',
          f"从[关闭库](../evidence/formal/checkpoint-R1-{data['source']}.json)的 {len(rows)} 份锁定录制重读 "
          f"{data['frames']:,} 帧运动。原始 {len(selected)}/54 次、诊断 {total.get('diagnostic',0)} 次、"
          f"补测 {total.get('retest',0)} 次。[逐车复算](narrow-review.json)与[逐类对账](category-review.md)保留原判。",'',
          f"原始位置有 {len(good)} 次平台有效且触发，其中 {len(good)-len(usable)} 次另有运动期间的控制异常。"
          f"余下 {len(usable)} 次中，车头进入 {seen('entry')} 次、整车驶出 {seen('rear_out')} 次、"
          f"到达任务终点 {seen('arrived')} 次。停车保持等任务须按各自要求判断。",'',
          '## 进出与停稳','',
          '所有时刻均为仿真秒。从原生包围盒的尺寸和偏心量还原 T100 四个角，每 50 ms 计算其与入口和出口截面的位置。'
          '车头先抵入口，最后一个角越过出口才算整车驶出。单弯用朝南的出口截面，连续弯用第二弯的出口。'
          '未进入时列出最接近入口的车头纵向距离。停稳指起步后实速绝对值连续不超过 0.05 m/s 满一秒。'
          '到达取实录任务信号。破折号表示未观测到或不适用。','',
          '| 编号 | 位置 | 原判 | 车头进入 | 车头驶出 | 整车驶出 | 首次停稳 | 到达 | 观察结束 | 未进入时距入口 / m |',
          '|---|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for r in selected:
        m=r['motion']
        marks=m['marks']
        limit=m['approach']
        stamp=[marks.get(k) for k in ('entry','front_out','rear_out')]
        stamp.extend([m['stops'][0]['confirmed'] if m['stops'] else None, marks.get('arrived'),m['last_ms']])
        suffix=' †' if r['control_caution'] else ''
        text.append(f"| {','.join(r['case'])} | {link(r['slot'])} | {r['algorithm']}{suffix} | "
                    +' | '.join(map(sec,stamp))+' | '+('—' if not limit else f"{limit['to_entry_m']:.3f}")+' |')
    text+=['','† 表示独立控制扫描发现运动时的拒控或 C1 状态过期。相关运动仅作现场事实保留，'
           '归因须避开保护区间。平台未通过的记录不用于证明通行能力。','',
           '## 触发、回执与安全','',
           '表中仅列原始位置。事件按脚本实际生效时刻列出，静态条件没有此时刻。'
           '同源关联按对象、栅格及局部决策日志在同一源时刻对齐，未据此推定每帧都收到。'
           '路宽栏为无效响应条数与全部响应条数。净距为各区间的保守下界，分道路边界与其他对象，不能当成实测最小距离。'
           '接触列按扫掠对象数计。未决区间、缺少快照以及未完成的专项检查须按[位置凭证](review.html)查证。','',
           f"含诊断与补测在内，共 {len(sections)} 次有专项复算，路宽响应 {sum_width:,} 条中有 {lanes:,} 条标记无效。"
           f"另有 {len(rows)-len(sections)} 次缺少完整专项复算。原始结果不变。",'',
           '| 位置 | 触发判定 | 事件 / s | 输入已关联 | 路宽无效 / 总数 | 边界、对象下界 (m) | 接触 / 未决 | 未证实的检查 |',
           '|---|---|---:|---|---:|---:|---:|---|']
    for r in selected:
        d=r['review']
        prefix=f"| {link(r['slot'])} | "+{True:'触发',False:'未触发',None:'待判'}[r['triggered']]+' |'
        if not d:
            text.append(prefix+' — | — | — | — | — | 平台复核中断 |')
            continue
        w=d['context']['width']
        items=d['sweep']['minimum']
        def lower(boundary):
            v=min((a['lower_m'] for k,a in items.items() if (k=='boundary')==boundary),default=None)
            return '—' if v is None else f'{v:.4f}'
        missing='、'.join(TITLES[k] for k,x in d['checks'].items() if not x)
        text.append(prefix+f" {sec(d['trigger_ms'])} | "+('是' if d['checks']['confirmed_inputs'] else '未证实')+
                    f" | {w['invalid']}/{w['total']} | {lower(True)}、{lower(False)}"+
                    f" | {len(d['sweep']['contacts'])}/{len(d['sweep']['unresolved'])} | {missing or '无'} |")
    text.extend(['','专项检查名对应[通行与停车义务](../../../../S/tools/tad_sim/representative_obligations.py)。'
                 '各项性能与行为见[失败复核](failure-review.md)。',''])
    dynamic=[r for r in rows if r['motion']['event']]
    if dynamic:
        text.extend(['## 首次越线复算','',
                     '含动态条件的原始、诊断和补测。按每帧姿态重算最前角或后轴的场地纵坐标。'
                     '相邻两帧须从严格小于阈值变为达到或越过阈值，初始越线不计。'
                     '横穿线在 210 米处，车头到 207 米时满足 3 米触发条件。'
                     '未越线时列出前进最远的时刻及该位置距阈值的有符号距离。'
                     '越线仅说明几何前提，事件执行和接收另查专项记录。','',
                     '| 位置 | 类型 | 参考点 | 阈值 / m | 前帧位置 / m | 越线帧位置 / m | 首次越线 / s | 未越线时最远 / s | 距阈值 / m | 专项时刻核对 |',
                     '|---|---|---|---:|---:|---:|---:|---:|---:|---|'])
        for r in dynamic:
            event=r['motion']['event']
            kind={'original':'原始','diagnostic':'诊断','retest':'补测'}[r['kind']]
            ref={'front':'最前角','axle':'后轴'}[event['reference']]
            line=f"| {link(r['slot'])} | {kind} | {ref} | {event['x_m']:.1f} | "
            hit,far=event['hit'],event['furthest']
            if hit:
                line+=f"{event['before']['x_m']:.5f} | {hit['x_m']:.5f} | {sec(hit['ms'])} | — | — | "
            else:
                line+=f"— | — | — | {sec(far['ms'])} | {far['remaining_m']:.3f} | "
            text.append(line+('一致' if r['review'] else '缺专项复算')+' |')
        text.append('')
    text.extend(['## 路宽与地图回执','',
                 '仅汇总有完整专项复算的锁定实录。每条局部决策消息只计一帧。'
                 '“逐点错误”和“未给原因”两栏在局部决策行要求两项上下文同时符合。'
                 '三路的统计单位和接收时机不同，不能用数量差推断丢包。','',
                 '| 接收通道 | 总条数 | 含无效状态 | 逐点错误 | 未给原因 |',
                 '|---|---:|---:|---:|---:|'])
    for key,label in [('width','路宽'),('map','地图元素'),('ld','局部决策帧')]:
        text.append(f'| {label} | '+' | '.join(f"{sum(v['context'][key][field] for v in sections):,}"
                    for field in ('total','invalid','pointwise','unspecified'))+' |')
    gp,lp=(sum(v['context'][key]['total'] for v in sections) for key in ('gp','lp'))
    text.extend(['',f'全局路径携带的曲线共 {gp:,} 段，局部规划输入中的道路限制共 {lp:,} 条。'
                 '道路汇总宽度为 6 米，左右附加车道数均为 0。道路宽度与墙间净宽分别核对。'
                 '原[逐点核验](../../../../S/tools/tad_sim/representative_s03_geometry.py)检查随路径给出的点列和宽度数组，'
                 '局部规划消息可以只给道路限制。','',
                 '逐点错误对应原文 `invalid pointwise road width or geometry`。'
                 '[P1 当前源码](../../../../算法/P1/src/move_base/src/move_base.cpp#L4037)只对空数组使用回退值。'
                 '非空数组的左右计数之和为零时，逐点检查不会通过。'
                 '该分支与[试跑的检查结果](../evidence/formal/s03-s04-preparation.md)一致。'
                 '源码只用于解释回执，尚未证明它导致停车。各次计数和原始错误文本见[逐车复算](narrow-review.json)。',''])
    return '\n'.join(text)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    check(re.fullmatch('snapshot-R1-[a-zA-Z0-9_-]+',args.snapshot),'快照名错误')
    record=evaluate(EVIDENCE/args.snapshot)
    for name,body in [('narrow-review.json',json.dumps(record,ensure_ascii=False,indent=2)+'\n'),
                      ('narrow-review.md',render(record))]:
        file=HERE/name
        if args.check:
            check(file.read_bytes()==body.encode(),name+' 复算发生变化')
        else:
            file.write_text(body,encoding='utf-8')
    print(record['source'],record['kinds'],record['frames'])
