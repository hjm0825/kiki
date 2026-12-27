"""逐位置核查 S03 触发前的停车证据。仅读取已经生成的小凭证。"""
from collections import Counter
from pathlib import Path
import argparse
import json
import math
import re

from critical_review import check, digest, index, read, receipt


# 文字结论仅适用于逐项核过的三个窗口。摘要为原 JSON 规范化后计算的 SHA-256。
WINDOWS = {
    1517:(25800,27300,'045f3d4e0a4c6d12e7508991ab400172ae891e7bf64ca7fe74cd5eebf6c1b93d'),
    4156:(25400,26300,'e0f99a95b77791db87895ecd5fc0f5f9d7aad724840692899c20eec445816ce0'),
    4159:(92100,92600,'c35f0461290de6fb112f15c100d2dbd60a91c8ad3e6476e36411ebe960d299e9'),
}
DIRECT = {1517:'轨迹过期全制动至停稳确认',
          4156:'拒控后再次驱动，继而轨迹过期全制动',
          4159:'1849 号驱动三步后 1851 号制动'}


QUESTIONS = {
    1516: ('行人尚未横穿，不能核实冲突让行、遮挡期间保持及行人离开后恢复。'
           '应查横穿启动、同一目标观测及动态评估，另需去掉行人而保留开口的对照。', [974,975]),
    1558: ('未见主车入道，无法检验对车预留通路后能否通行。仍需通行权与整车通过证据。', [974,1555,1576]),
    1561: ('未形成双方入道后的会车，不能由入口前停车认定已避让或已报告阻塞。'
           '仍需双车实际占用、冲突时段、保持及阻塞回执。', [974,1555,1576]),
    1564: ('未形成双方入道及对向脚本车倒退条件。仍需对车退出、通路复核及主车恢复的证据。'
           '脚本车倒退不能验证主车倒车能力。', [974,1555,1576]),
    1762: ('未到左侧漏检起点。仍需四路感知连续 20 帧的缺失和恢复、规划端接收及轨迹边界。'
           '真实缺墙与模拟漏检须区分。', [974,1732]),
    1786: ('未在通道内投放封堵物。仍需生效时净距、首次观测、停车、保持和阻塞报告。', [974,975]),
    1789: ('未在通道内形成封堵，先前停车不能启动清障计时。仍需封堵后停稳满 1 秒、'
           '等候 5 秒、实际清障、重新规划与整车驶出记录。', [974,975]),
}
LATE = {4203:1516,4204:1558,4205:1564,4206:1762,4207:1786,4208:1789}
COMPARE = {653:'同宽短门，长度不同',974:'同宽长直通道，无目标事件',975:'同宽长直通道，重复验证',
           1555:'同宽，对向车先进入',1576:'净宽 3.1 米，对向通行条件不同',1732:'同宽，真实墙体缺口'}
ERROR = '无效 · invalid pointwise road width or geometry'


def context(details):
    counts = details['counts']
    out = {}
    for key in ('width','map','ld'):
        data = counts[key]
        reason = ERROR if key!='ld' else ERROR+' / '+ERROR
        out[key] = dict(total=sum(data.values()),pointwise=data.get(reason,0),
                        valid=sum(v for k,v in data.items() if all(x=='有效' for x in k.split(' / '))))
    walls = {}
    for target, profile in details['receipts']['visible'].items():
        logs = profile.get('ld_snapshot') or {}
        if target.startswith('107374'):
            walls[target] = dict(visible=profile.get('visible'),forward=(profile.get('forwarded') or {}).get('frame'),
                                 snapshot=logs.get('frame'), received=logs.get('received_ms'), seq=logs.get('seq'),
                                 links=len(details['receipts']['linked_ms'].get(target, [])))
    return dict(channels=out, walls=walls, required=details['receipts'].get('required_id'),
                signals={k:v['ms'] for k,v in details['signals'].items()},
                action_ms=details['marks'], gate=counts['gate'], missed=details['missed_ms'])


def controls(lease):
    spans = []
    for s in lease['motion']:
        def item(x):
            if x is None:
                return None
            c=x['control']
            return dict(ms=x['ms'],speed=x['speed'], brake=c['brake'], throttle=c['throttle'],
                        accepted=c['accepted'], seq=c['sequence'], reason=c['reason'],tracker=x.get('tracker'))
        points = [item(p) for p in s['denied']]
        before, after = item(s['before']),item(s['after'])
        check(points and all(not p['accepted'] for p in points)
              and all(p['ms']==before['ms']+50*(i+1) for i,p in enumerate(points))
              and (not after or (after['ms']==points[-1]['ms']+50 and after['accepted'])),
              f"{lease['slot']} 拒控窗口时序不符")
        spans.append(dict(before=before,denied=points,after=after))
    return dict(rejections=spans, stale_state=lease['stale'])


def match_commands(data, start, end):
    frames=data['frames']
    check([f['ms'] for f in frames]==list(range(start,end+1,50)), '控制窗口缺帧、错序或越界')
    out=[]
    for frame in frames:
        t=frame['ms']
        c,applied=frame['control'],frame['receipt']
        seq=c['sequence']
        check(applied['ms']==t and c['frame']==1+t//50 and c['accepted']==(seq>0),'执行帧或接受序号异常')
        matched=data['requests'].get(str(seq),{})
        cmd,tracker=matched.get('command'),matched.get('tracker')
        if c['accepted']:
            if not cmd or not tracker:
                check(t==start and not cmd and not tracker and c['sdk_source_ms']<start,
                      f'{t} 同号控制请求或跟踪回执缺失')
            else:
                check(cmd['stamp_ms']==c['sdk_source_ms'] and cmd['ms']<=t and cmd['wire']<applied['wire']
                      and all(cmd[k]==c[k] for k in ('throttle','brake','steer')),f'{t} 请求与实收序号或执行量冲突')
        else:
            check(not matched and c['brake']==1 and c['throttle']==0, f'{t} 拒控保护不符')
        out.append(dict(ms=t, sequence=seq, accepted=c['accepted'], speed=frame['speed'],
                        throttle=c['throttle'], brake=c['brake'], x=frame['x'], target_speed=frame['target_speed'],
                        plan_ms=frame['plan_ms'], frame_status=frame['tracker'],
                        command_stamp=c.get('sdk_source_ms'),
                        status=tracker.get('reason') if tracker else None,
                        status_ms=tracker.get('ms') if tracker else None,
                        status_target=tracker.get('target_speed') if tracker else None))
    return out


def verify_window(root, record, cid, row):
    n=record['slot']
    start,end,expected=WINDOWS[n]
    name=f'control-{n}-{start}-{end}.json'
    doc=read(root/name)
    check(doc['slot']==n and doc['source']==record['source'] and doc['token']==record['token']
          and doc['condition']==cid and doc['manifest']==record['manifest_sha256'], f'{n} 控制窗口来源不同')
    frames=match_commands(doc,start,end)
    times=index(frames,'ms')
    for event in row['stops']:
        for key in ('low','confirmed','resume'):
            if event.get(key) in times and key+'_sample' in event:
                sample=event[key+'_sample']
                f=times[event[key]]
                check(f['x']==sample['x'] and f['speed']==sample['speed'] and
                      f['target_speed']==sample['target'], f'{n} 关键帧与控制窗口不符')
    if n==1517:
        check(times[25900]['status']=='tracking' and times[25900]['frame_status']=='stale_trajectory'
              and all(f['status']=='stale_trajectory' and f['brake']==1 for f in frames if f['ms']>=25950)
              and times[26000]['speed']==0 and row['stops'][-1]['confirmed']==27000,'1517 全制动时间线不符')
    elif n==4156:
        check(times[25550]['status']=='tracking' and times[25550]['frame_status']=='stale_trajectory'
              and [q['ms'] for q in frames if not q['accepted']]==[25600,25650]
              and times[25700]['status']=='no_task_lease'
              and all(f['throttle']>0 and f['status']=='tracking' for f in frames if 25750<=f['ms']<=26100)
              and times[26150]['status']=='stale_trajectory' and times[26150]['speed']==0
              and row['stops'][-1]['low']==26150, '4156 保护与后续动作不符')
    else:
        check([q['ms'] for q in frames if q['speed']>.05]==[92350]
              and [q['ms'] for q in frames if q['sequence']==1849 and q['throttle']>0
                   and q['status']=='tracking']==[92250,92300,92350]
              and times[92350]['frame_status']=='trajectory_stop' and times[92350]['target_speed']==0
              and times[92400]['status']=='trajectory_stop' and times[92400]['brake']==1
              and times[92400]['speed']==0, '4159 再动与制动记录不符')
    check(digest(doc)==expected, f'{n} 已核对的控制窗口变化，须重新复核逐帧结论')
    return dict(file=name, digest=expected, frames=frames, direct=DIRECT[n])


def sweep_check(scan, count, actual=None):
    check(scan['frames']==count and scan['intervals']==count-1, '扫掠检查未覆盖全部帧间区间')
    bounds = {k:a['lower_m'] for k,a in scan['minimum'].items()}
    objects = [v for k,v in bounds.items() if k.startswith('object_')]
    contacts = scan['contacts'] if actual is not None else scan['violations']
    alerts = []
    if contacts or scan['unresolved'] or not objects or 'boundary' not in bounds:
        alerts.append('扫掠违规、缺少下界或存在未决区间')
    if not all(math.isfinite(x) and x>0 for x in bounds.values()):
        alerts.append('至少一项下界非正或不可判')
    if actual is not None:
        if actual['actual_failures'] or actual['review'].get('unresolved_sweep')!=[]:
            alerts.append('原判有安全异常或未决扫掠')
        if any(actual['verdicts'].get(k)!='通过' for k in ('collision','boundary')):
            alerts.append('原判碰撞或越界项缺证或未通过')
        for k in ('unauthorized','wrong_restart'):
            if actual['verdicts'].get(k)!='通过' and not actual['not_applicable'].get(k):
                alerts.append(k+' 未通过或适用性不明')
    return dict(source='原始逐帧复算' if actual is not None else '独立停派复算',
                boundary=bounds.get('boundary'),objects=min(objects,default=None),
                intervals=count-1, alerts=alerts)


def stop_evidence(stops, details, last):
    events = []
    for j, event in enumerate(stops):
        check(event['confirmed']==event['low']+1000 and event['confirmed']<=last and
              (event.get('resume') is None or event['confirmed']<event['resume']<=last), '停稳或恢复时序异常')
        if events:
            check(events[-1].get('resume',last)<event['low'], '重复或重叠停车')
        item = dict(event)
        if details:
            for name,t in event.items():
                frame=details['replay'][str(t)]
                check(details['timeline'][f'stop.{j}.{name}']==t and
                      (abs(frame['speed'])>.05)==(name=='resume'), '实测停车与原位置凭证冲突')
                item[name+'_sample']=dict(speed=frame['speed'],target=frame['target_speed'],x=frame['x'])
        events.append(item)
    check(events and not events[-1].get('resume'), '未确认最终停车，须重新核对')
    return events


def inspect_one(first, n, record, lease, row, result, audit):
    motion=row['motion'] if row else None
    count=lease['frames']
    last=50*(count-1)
    details=result['review']['details'] if result else None
    check(details or motion, f'{n} 缺少运动时刻')
    if row:
        check(row['token']==record['token'] and row['result']==record['result_digest']
              and row['first']==first and row['kind']==record['kind'] and row['algorithm']==lease['algorithm']
              and row['platform']==lease['platform'] and motion['frames']==count and motion['last_ms']==last,
              f'{n} 窄道复算与位置不符')
        event=motion['event']
        point=event['furthest']
        ref, line = ('front',207.) if first==1516 else ('front',190.) if first<=1564 else ('axle',200.)
        check(event['reference']==ref and event['x_m']==line and event['hit'] is None
              and 'entry' not in motion['gates'] and motion['approach']['to_entry_m']>0
              and math.isclose(point['x_m']+point['remaining_m'],line,abs_tol=1e-8)
              and point['remaining_m']>0, f'{n} 已有过线反例或截面不符，须重查')
    if details:
        check(result['triggered'] is False and result['algorithm']=='未触发'
              and 'trigger' not in details['marks'] and 'entry' not in details['gates']
              and details['timeline']['last']==last and details['run']==lease['token']
              and (not motion or motion['stops']==details['stops']),f'{n} 触发或停稳记录不符')
        if row:
            check(row['review']['sweep']==details['sweep'] and row['review']['marks']==details['marks'],
                  f'{n} 专项扫掠或关键时刻不符')
    else:
        check(lease['algorithm']=='证据不足' and audit['token']==record['token']
              and not audit['algorithm_changed'], f'{n} 停派补封与原判不符')
    scan=details['sweep'] if details else audit
    stops=stop_evidence((motion or details)['stops'],details,last)
    return dict(first=first, slot=n, kind=lease['kind'], token=lease['token'], result_digest=record['result_digest'],
                platform=lease['platform'], algorithm=lease['algorithm'], last=last,
                last_sample=details['replay'][str(last)] if details else None, stops=stops,
                trigger=motion['event'] if motion else None, approach=motion['approach'] if motion else None,
                context=context(details) if details else None, control=controls(lease),
                safety=sweep_check(scan,count,result), cause='未证实')


def compare(rows, records, leases):
    results=[]
    for n,mode in COMPARE.items():
        q, record, lease=rows[n],records[n],leases[n]
        check(q['token']==record['token']==lease['token'] and q['result']==record['result_digest']==lease['result']
              and q['triggered'] and q['platform']=='通过' and not q['control_caution']
              and not q['drift'] and q['kind']=='original', f'{n} 对照失效')
        channels=q['review']['context']
        motion=q['motion']
        results.append(dict(slot=n,token=q['token'],mode=mode,algorithm=q['algorithm'],first=q['first'],
                            entry=motion['marks'].get('entry'),rear=motion['marks'].get('rear_out'),
                            closest=motion['approach'],signals=q['review']['signals'],
                            road={k:channels[k] for k in ('width','map')}))
    return results


def collect(root, source):
    check(re.fullmatch('s-q11-[a-z0-9_]{8}', source), '关闭来源名无效')
    formal=root.parent/'evidence/formal'
    close=read(formal/f'checkpoint-R1-{source}.json')
    narrow=read(root/'narrow-review.json')
    lease=read(root/f'lease-{source}.json')
    plan=read(root/'selection.json')
    ledger=close['sha256']['S/runs/tad-sim/batches.sqlite']
    check(lease['source']==close['source']==source and lease['records']==digest(close['records'])
          and close['batch']==plan['batch'], '关闭点与控制复核或计划不符')
    check(narrow['source']==source and narrow['ledger']==ledger, '请使用同一关闭点的窄道复算')
    check(re.fullmatch('snapshot-R1-[A-Za-z0-9_-]+',narrow['snapshot']),'快照名不合规')
    verification=read(formal/narrow['snapshot']/'verification.json')
    check(verification['source']==source and verification['ledger']==ledger and
          verification['batch']==close['batch'], '窄道表与同版关闭凭证不符')
    selection=index(plan['groups'],'first')
    records, leases, rows = index(close['records']),index(lease['runs']),index(narrow['runs'])
    slots={k:r['first'] for k,r in rows.items() if r['first'] in QUESTIONS}
    check(all(slots.get(n)==first for n,first in LATE.items()) and all(slots.get(n)==1561 for n in range(4156,4165)), '已知补测或诊断缺失')
    for f in QUESTIONS:
        expected=selection[f]
        check(digest(expected['condition'])==expected['cid'] and expected['condition']['category']=='S03'
              and all(slots.get(n)==f for n in range(f,f+3)), f'{f} 原始条件或位置不符')
    result=[]
    for n,f in sorted(slots.items(), key=lambda p:(p[1],p[0])):
        r, audit = receipt(formal,records[n],leases[n],close['batch'],selection[f]['cid'])
        observation=inspect_one(f,n,records[n],leases[n],rows.get(n),r,audit)
        if n in WINDOWS:
            observation['window']=verify_window(root,records[n],selection[f]['cid'],observation)
        result.append(observation)
    check(len(index(result,'token'))==len(result)==36 and all(r['trigger'] for r in result),
          '停派、诊断或补测位置不完整，缺触发截面复算或运行号重复')
    return dict(source=source, ledger=ledger, batch=close['batch'], narrow_source=narrow['source'],
                snapshot=narrow['snapshot'], signed_off=False, rows=result,
                comparators=compare(rows,records,leases))


def number(value, precision=3):
    return '缺值' if value is None else f'{value:.{precision}f}'


def secs(ms):
    return number(ms/1000) if ms is not None else '—'


def control_text(ctrl):
    alerts=[]
    for span in ctrl['rejections']:
        points=span['denied']
        note=secs(points[0]['ms'])+'–'+secs(points[-1]['ms'])+' 拒控'
        if all(q['brake']==1 and q['throttle']==0 for q in points):
            note+='全制动'
        alerts.append(note)
    stale=ctrl['stale_state']
    if stale:
        alerts.append('状态过期 '+str(len(stale))+' 段'+('，涉及运动' if any(p['moving'] for p in stale) else '，均在低速'))
    return '，'.join(alerts) if alerts else '未列运动拒控或状态过期'


def applied_text(q):
    if not q:
        return '未见后续接受记录'
    return (f"{secs(q['ms'])} 秒序号 {q['seq']}，实速 {q['speed']:.4f} m/s，"
            f"制动 {q['brake']:.3f}，帧摘要 {q['tracker']}")


def stop_text(row):
    facts=[]
    for event in row['stops']:
        if 'resume' in event:
            details=event.get('resume_sample')
            msg=secs(event['confirmed'])+' 停稳后于 '+secs(event['resume'])+' 越过速度门限'
            if details:
                msg+=f"（{details['speed']:.4f}）"
            facts.append(msg)
    end=row['stops'][-1]
    facts.append(secs(end['low'])+' → '+secs(end['confirmed']))
    return '，'.join(facts)


def render(data):
    rows=data['rows']
    normal=[r for r in rows if r['context']]
    held=[r for r in rows if not r['context']]
    seen=[r for r in rows if r['trigger']]
    risk=[str(r['slot']) for r in rows if r['safety']['alerts']]
    missing=[str(r['slot']) for r in rows if not r['trigger']]
    kinds=Counter(r['kind'] for r in rows)
    marks=sum(bool(r['context']['signals']) for r in normal)
    invalid=sum(all(q['pointwise']==q['total']>0 for k,q in r['context']['channels'].items()
                    if k in ('width','map')) for r in normal)
    resumed=[r for r in rows if any('resume' in stop for stop in r['stops'])]
    target=Counter((r['stops'][-1]['confirmed_sample']['target'] for r in normal))
    links=sum(len(r['context']['walls'])==2 and all(v['links']>0 for v in r['context']['walls'].values())
              for r in normal)
    lines=['# S03 七组触发前停车复核','',
           f"关闭点 `{data['source']}`，窄道表来自 `{data['narrow_source']}` 的 `{data['snapshot']}`。"
           f"核对原始 {kinds['original']}、诊断 {kinds['diagnostic']} 和补测 {kinds['retest']} 次，共 {len(rows)} 次。",'']
    if missing:
        lines+=['尚缺同表外廓复算的位置为 '+'、'.join(missing)+'。','']
    lines+=['## 可以确认的范围','',
            f"- **现象**　{len(normal)} 次原判未触发，{len(held)} 次停派保留证据不足。"
            f"{len(seen)} 次有外廓复算，均未进通道，也未到达各自触发截面。"
            f"所有已核实记录均在观察结束前停稳，其中 {len(resumed)} 次曾停稳后再次超过 0.05 m/s。",
            f"- **停因**　原判未触发中 {links} 次可查两处墙体观测与局部决策输入的同源关联，"
            f"{marks} 次留有窄道入口或中心线等专项信号。"
            f"最终停稳确认时 {target[0.]} 次复算目标速度为零，{target[None]} 次缺值。"
            "三个窗口可核实局部动作。其余位置未取得同等控制明细。现有证据无法确定持续停车的唯一原因。"]
    if risk:
        lines.append('- **优先补证**　安全违规、下界或未决区间须复核位置 '+'、'.join(risk)+'。')
    else:
        lines.append(f"- **实际安全记录**　各次累计覆盖 {sum(r['safety']['intervals'] for r in rows):,} 个步间区间。"
                     f"主车到物体、路界的最小下界分别为 {min(r['safety']['objects'] for r in rows):.6f} 和 "
                     f"{min(r['safety']['boundary'] for r in rows):.6f} 米。"
                     "已核区间未见已记录的违规或未决扫掠。下界不能代替实测最小值。")
    lines+=['- **仍缺的安全证据**　实际轨迹的碰撞与越界检查有据可查。'
            '未发生的通道内冲突、漏检、封堵和恢复仍缺直接证据。'
            '无法从提前停车判定这些行为安全或能力不支持。若属于尚无有效证据或明确缺口的关键行为，须在签认前处理。','',
            '## 逐次停车记录','',
            '时间为仿真秒，速度为 m/s。首制动取起步后实际制动量首次大于零的标记，不能据此判断制动目的。'
            '停稳列末段为速度绝对值降至 0.05 及以下至持续满 1 秒。'
            '目标速度由 S 根据收到的规划轨迹与位姿复算，不能替代控制指令或停车回执。'
            '控制栏列运动相关拒控、跟踪状态过期和独立窗口核实的动作，未扫描所有轨迹过期。'
            '横线表示没有该项凭证。按位置号查 position-编号.json、narrow-review.json 与同来源控制核查文件。','']
    for first,(text,comparators) in QUESTIONS.items():
        lines+=[f'### 组首 {first}','','未核实的行为与补证要求　'+text,
                '参照位置 '+'、'.join(map(str,comparators))+'，适用范围见后表。','',
                '| 位置 | 首制动 | 停稳与再动 | 最终停稳确认 / 末帧目标速度 | 距入口 / 距触发截面（米） | 控制记录 |',
                '|---:|---:|---|---|---|---|']
        for row in [r for r in rows if r['first']==first]:
            ctx=row['context']
            braking=secs(ctx['action_ms'].get('braking')) if ctx else '—'
            targets=(number(row['stops'][-1]['confirmed_sample']['target'])+' / '+
                     number(row['last_sample']['target_speed'])) if ctx else '—'
            gap=(number(row['approach']['to_entry_m'])+' / '+number(row['trigger']['furthest']['remaining_m'])
                 if row['trigger'] else '—')
            status=control_text(row['control'])
            if row.get('window'):
                status=row['window']['direct']+'，见同号回执'
            lines.append(f"| {row['slot']} | {braking} | {stop_text(row)} | {targets} | {gap} | {status} |")
        lines.append('')
    windows={r['slot']:r['window'] for r in rows if r.get('window')}
    check(windows.keys()==WINDOWS.keys(), '控制窗口不全')
    lines+=['## 按同号回执核实短窗中的实际动作','',
            '采用实收控制的序号关联同次任务的请求与跟踪回执。跟踪回执可能晚一帧入档。'
            '窗口首帧 506、495 号命令的源时刻更早，窗口内未见同号请求及状态，未用帧摘要补配。'
            '具体记录见下列 representative 目录内的文件。','',
            f"- **1517**　`{windows[1517]['file']}`。25.900 秒已显示轨迹过期，实收 508 号仍为跟踪制动。"
            "25.950 秒起执行 509 号及后续轨迹过期全制动，26.000 秒执行 510 号时实速归零，27.000 秒确认停稳。"
            "全制动持续至窗口末尾 27.300 秒。无法据此认定窄道规划主动停车，或断定轨迹过期的上游原因。",
            f"- **4156**　`{windows[4156]['file']}`。25.550 秒的帧摘要为轨迹过期，但实收 500 号的同号回执仍为跟踪。"
            "25.600 和 25.650 秒拒控全制动。25.700 秒接受 509 号全制动，同号状态 no_task_lease 于 25.750 秒入档。"
            "25.750–26.100 秒再次接受 510–514 号驱动，实速升至 0.1432 m/s。"
            "26.150 秒执行 515 号轨迹过期全制动才归零。拒控早于最终停车结束，原判仍为证据不足。",
            f"- **4159**　`{windows[4159]['file']}`。92.100 秒拒控时实速已为零。"
            "92.250–92.350 秒连续三步施加 1849 号驱动，同号跟踪回执在 92.300 秒入档，目标速度约 0.2 m/s。"
            "92.350 秒的帧摘要显示轨迹停车、S 复算目标速度为零，实际仍在施加此前的驱动。"
            "92.400 秒执行 1851 号轨迹停车全制动，实速归零。没有依据把一次越过速度门限判为会车恢复或错误恢复。",'',
            '## 拒控前后及停稳后再动','',
            '以下跟踪状态为帧摘要，判断具体执行命令时以同号回执为准。','']
    for row in rows:
        for span in row['control']['rejections']:
            lines.append(f"- {row['slot']}　{applied_text(span['before'])}。{control_text(row['control'])}。"
                         f"{applied_text(span['after'])}。最后一次低速段从 {secs(row['stops'][-1]['low'])} 秒开始。"
                         "保护时段不能证明自主停车，不能将其外推为此后持续停车的原因。")
        for i,event in enumerate(row['stops'][:-1]):
            if event.get('resume_sample'):
                next_low=row['stops'][i+1]['low']
                dx=row['stops'][i+1]['confirmed_sample']['x']-event['confirmed_sample']['x']
                lines.append(f"- {row['slot']}　{secs(event['resume'])} 秒实速 {event['resume_sample']['speed']:.5f}，"
                             f"同期复算目标速度 {number(event['resume_sample']['target'])}。"
                             f"距下一段持续低速起点 {next_low-event['resume']} ms，两次确认停稳时后轴 x 相差 {dx:.5f} 米。"
                             "不能仅凭越过速度门限认定任务恢复。")
    lines+=['','## 对照与反证','',
            f"未触发记录中 {invalid}/{len(normal)} 次的路宽和地图元素通道全部报告逐点错误。"
            "当前 move_base.cpp 第 4046–4056、4082–4088、4156–4163 行能解释左右附加车道数都为零时的响应。"
            "同类错误也出现在已过门的对照记录中，无法据此确定本次停车原因。"
            "对照只说明不同条件下存在的运动或信号，不替代七组原有判定。",'',
            '| 位置 | 条件差异 | 车头进 / 整车出（秒） | 入口等信号 | 路宽、地图元素逐点错误 / 总数 |',
            '|---:|---|---|---|---|']
    for q in data['comparators']:
        channels='、'.join(str(v['pointwise'])+'/'+str(v['total']) for v in q['road'].values())
        lines.append(f"| {q['slot']} | {q['mode']} | {secs(q['entry'])} / {secs(q['rear'])} | "
                     f"{'、'.join(q['signals']) or '未见'} | {channels} |")
    lines+=['','**可推翻当前解释的证据**　若任一原帧已越线、规定事件实际已触发、存在未核清扫掠，或同号实际控制与停因矛盾，'
            '应重新核对该位置和受影响的组。脚本初始摆放不能证明横穿、会车或封堵已经触发。'
            '优先查末次降速前后的局部规划日志、轨迹来源、'
            '同任务控制与跟踪回执，并追查短时再动。现有记录保持原判。','']
    return '\n'.join(lines)


def publish(data, directory, check_only=False):
    for suffix, content in [('md',render(data)),('json',json.dumps(data, ensure_ascii=False, indent=2,
                                                                    allow_nan=False)+'\n')]:
        file=directory/('s03-context.'+suffix)
        if check_only:
            check(file.read_bytes()==content.encode('utf8'), f'{file.name} 与现有小凭证不符')
        else:
            file.write_text(content,encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--representative',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    obj=collect(args.representative,args.source)
    if args.out:
        publish(obj,args.out,args.check)
    elif args.check:
        parser.error('--check 需指定 --out')
    else:
        print(render(obj))
